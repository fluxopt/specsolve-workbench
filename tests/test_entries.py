"""The model tree is the spec: every entry, with its maths, what it is made from, and what runs have of it."""

from pathlib import Path

import pytest
from conftest import ask

from workbench import ProjectError, entries, run


def tree(project, runs: Path) -> tuple[dict, dict]:
    found = entries.read(project, runs)
    return {one.table: one for one in found['entries']}, {one['name']: one for one in found['dimensions']}


def test_an_entry_has_its_maths_and_what_it_is_made_from(solved):
    found, dims = tree(*solved)
    opex = found['expression.opex']
    assert opex.uses == ['source.weight', 'source.cost', 'primal.p'], 'in the order the maths names them'
    assert opex.tex.startswith(r'\mathit{opex}_{g} = ')
    assert opex.dims == ['year', 'generator'], 'the sweep cuts it by year, which the spec does not declare'
    assert found['source.weight'].dims == ['day'], 'and an input that every year shares has none'
    assert (found['source.load'].file, 'raw.load_shape' in found['source.load'].text) == ('bindings/load.sql', True)
    assert dims['year']['labels'] == [2030, 2035, 2040, 2045]
    assert dims['day']['labels'] == ['winter', 'shoulder', 'summer'], 'labels come in the order of their binding'
    assert (dims['hour']['kind'], dims['day']['kind']) == ('number', 'text')


def test_an_entry_of_one_scenario_says_whose_it_is(solved):
    found, _ = tree(*solved)
    assert found['dual.no_new_gas'].scenarios == ['no_new_gas']
    assert found['dual.balance'].scenarios == [], 'every scenario has it'


def test_what_a_condition_a_bound_and_a_price_name_counts_as_used(dispatch, tmp_path: Path):
    """A ``dual()`` keeps the name it reads under another field than every other reference."""
    project = dispatch({
        'patches/more.yaml': """
            parameters:
              open: {dims: [unit], dtype: bool}
            constraints:
              least: {dims: [time, unit], where: open and cost > 0, expression: p >= 0}
            expressions:
              price: {expression: dual(balance)}
            """,
    })  # fmt: skip
    found, dims = tree(ask(project.root, base={'patches': ['more']}), tmp_path / 'runs')
    assert found['primal.p'].uses == ['source.size'], 'its upper bound'
    assert found['dual.least'].uses == ['primal.p', 'source.open', 'source.cost'], 'its condition too'
    assert found['expression.price'].uses == ['dual.balance']
    assert dims['time'] == {
        'name': 'time',
        'kind': 'time',
        'swept': False,
        'description': '',
        'labels': [],
        'counted': None,
        'placed': False,
    }, 'nothing has run yet'


def test_a_scenario_that_does_not_load_leaves_the_others(pathway, tmp_path: Path):
    project = ask(pathway({}).root, broken={'patches': ['nope']})
    run(project, 'base', runs=tmp_path / 'runs')
    found, _ = tree(project, tmp_path / 'runs')
    assert 'primal.p' in found


def test_an_entry_is_put_together_as_its_maths_has_it(solved):
    """What the model multiplies is a rate, what a year hands on is a stock, and where the maths is silent nobody guesses."""
    found, dims = tree(*solved)
    usual = {table: {dim: one.how for dim, one in entry.usual.items()} for table, entry in found.items()}
    assert usual['primal.p'] == dict.fromkeys(['year', 'day', 'hour', 'generator'], 'sum')
    assert usual['primal.total'] == {'year': 'mean', 'generator': 'sum'}, 'plants of two kinds add up, two years do not'
    assert usual['source.load'] == dict.fromkeys(['year', 'day', 'hour'], 'sum'), 'it stands beside the output'
    assert usual['source.avail'] == dict.fromkeys(['day', 'hour', 'generator'], 'mean'), 'the model multiplies it'
    assert usual['dual.balance'] == dict.fromkeys(['year', 'day', 'hour'], 'mean')
    assert found['primal.total'].usual['year'].why == 'a stock along year'
    assert [found[table].unit for table in ('primal.p', 'dual.balance')] == ['MW', None], (
        'units.yaml has none of the price'
    )
    assert {name: one['counted'] for name, one in dims.items() if one['counted']} == {'day': 'weight'}


def test_a_product_of_two_inputs_says_nothing_of_either(dispatch, tmp_path: Path):
    project = dispatch({'patches/more.yaml': """
        parameters:
          part: {dims: [time, unit]}
        constraints:
          least: {dims: [time, unit], expression: p <= size * part}
        """})  # fmt: skip
    found, _ = tree(ask(project.root, base={'patches': ['more']}), tmp_path / 'runs')
    assert found['source.part'].usual == {}, 'either could be the amount, and the other the rate'


def test_what_the_model_only_divides_by_is_a_rate(dispatch, tmp_path: Path):
    project = dispatch({'patches/more.yaml': """
        parameters:
          share: {dims: [unit]}
        expressions:
          fuel: {expression: p / share}
        """})  # fmt: skip
    found, _ = tree(ask(project.root, base={'patches': ['more']}), tmp_path / 'runs')
    assert found['source.share'].usual['unit'].how == 'mean', 'an efficiency does not add up'


def test_an_expression_over_the_entries_is_an_entry_too(solved):
    one = entries.expression(*solved, 'sum(weight * p, over=day)')
    assert (one.table, one.dims) == ('maths.sum(weight * p, over=day)', ['year', 'generator', 'hour'])
    assert one.uses == ['source.weight', 'primal.p']
    assert one.tex.startswith(r'\sum_{d \in \mathcal{D}}'), 'it has no name, so nothing stands before it'
    assert {dim: usual.how for dim, usual in one.usual.items()} == dict.fromkeys(one.dims, 'sum')
    assert (one.unit, one.scenarios) == ('MW', []), (
        'a count of days leaves the unit, and every scenario can work it out'
    )


def test_a_price_by_what_it_is_counted_by_is_a_ratio(solved):
    one = entries.expression(*solved, 'dual(balance) / weight')
    assert {usual.how for usual in one.usual.values()} == {'mean'}
    assert one.uses == ['dual.balance', 'source.weight']


def test_an_expression_that_one_scenario_has_says_whose_it_is(solved):
    assert entries.expression(*solved, 'dual(no_new_gas)').scenarios == ['no_new_gas']


@pytest.mark.parametrize(
    ('text', 'message'),
    [
        pytest.param('weight * q', "'q' not found", id='no such entry'),
        pytest.param('weight * ', 'Expected', id='no expression'),
        pytest.param('existing + build', "reads 'existing'", id='what a sweep hands on'),
    ],
)
def test_an_expression_that_no_scenario_can_work_out_says_why(solved, text: str, message: str):
    with pytest.raises(ProjectError, match=message):
        entries.expression(*solved, text)
