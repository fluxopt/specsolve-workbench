"""The model tree is the spec: every entry, with its what it is made from, and what runs have of it."""

import shutil
from pathlib import Path

import pytest
import yaml
from conftest import added, only

from workbench import ProjectError, entries, solve
from workbench.runs import find


def tree(project, runs: Path) -> tuple[dict, dict]:
    found = entries.read(project, runs)
    return {one.table: one for one in found['entries']}, {one['name']: one for one in found['dimensions']}


def test_an_entry_has_its_math_and_what_it_is_made_from(solved):
    found, dims = tree(*solved)
    opex = found['expression.opex']
    assert opex.uses == ['source.weight', 'source.cost', 'primal.p'], 'in the order the math names them'
    assert opex.tex.startswith(r'\mathit{opex}_{g,s,y} = ')
    assert opex.dims == ['year', 'generator'], 'what the sweep goes along is first'
    assert found['source.weight'].dims == ['day'], 'and an input that every year shares has none'
    assert (found['source.load'].file, 'raw.load_shape' in found['source.load'].text) == ('sources/load.sql', True)
    assert dims['year']['labels'] == [2030, 2035, 2040, 2045]
    assert [name for name, one in dims.items() if one['is_axis']] == ['year'], 'the sweep goes along that one alone'
    assert dims['day']['labels'] == ['winter', 'shoulder', 'summer'], 'labels come in the order of their source'
    assert (dims['hour']['kind'], dims['day']['kind']) == ('number', 'text')


def test_an_entry_of_one_archive_says_whose_it_is(solved, tmp_path: Path):
    project, runs = solved
    shutil.copytree(runs, tmp_path / 'runs')
    old = tmp_path / 'runs' / 'before'
    shutil.copytree(runs / find(project, runs, 'base').run.run, old)
    spec = yaml.safe_load((old / 'spec.yaml').read_text())
    del spec['constraints']['no_new_gas']
    (old / 'spec.yaml').write_text(yaml.safe_dump(spec))
    shutil.rmtree(old / 'answer' / 'dual' / 'no_new_gas')
    found, _ = tree(project, tmp_path / 'runs')
    assert found['dual.no_new_gas'].only == ['spec.yaml']
    assert found['dual.balance'].only == [], 'every model has it'
    one = entries.expression(project, tmp_path / 'runs', 'dual(no_new_gas)')
    assert one.only == ['spec.yaml'], 'and an expression over it too'


def test_what_a_condition_a_bound_and_a_price_name_counts_as_used(dispatch, tmp_path: Path):
    """A ``dual()`` keeps the name it reads under another field than every other reference."""
    more = """
        parameters:
          open: {dims: [unit], dtype: bool}
        constraints:
          least: {dims: [scenario, time, unit], where: open and cost > 0, expression: p >= 0}
        expressions:
          price: {expression: dual(balance)}
        """
    found, dims = tree(dispatch(added(more)), tmp_path / 'runs')
    assert found['primal.p'].uses == ['source.size'], 'its upper bound'
    assert found['dual.least'].uses == ['primal.p', 'source.open', 'source.cost'], 'its condition too'
    assert found['expression.price'].uses == ['dual.balance']
    assert dims['time'] == {
        'name': 'time',
        'kind': 'time',
        'is_axis': False,
        'description': '',
        'labels': [],
        'colors': {},
        'counted_by': None,
        'has_places': False,
    }, 'nothing has run yet'


def test_a_model_that_does_not_load_leaves_the_archives(dispatch, tmp_path: Path):
    found, _ = solve(dispatch({}), only('base'), runs=tmp_path / 'runs')
    (tmp_path / 'runs' / f'{found.run}.json').unlink()
    found, _ = tree(dispatch({'spec.yaml': 'variables: {'}), tmp_path / 'runs')
    assert 'primal.p' in found


def test_an_entry_is_aggregated_as_its_math_has_it(solved):
    """What the model multiplies is a rate, what a year hands on is a stock, and where the math is silent nobody guesses."""
    found, dims = tree(*solved)
    usual = {table: {dim: one.aggregation for dim, one in entry.usual.items()} for table, entry in found.items()}
    assert usual['primal.p'] == dict.fromkeys(['year', 'day', 'hour', 'generator'], 'sum')
    assert usual['primal.total'] == {'year': 'mean', 'generator': 'sum'}, 'plants of two kinds add up, two years do not'
    assert usual['source.load'] == dict.fromkeys(['year', 'day', 'hour'], 'sum'), 'it stands beside the output'
    assert usual['source.avail'] == dict.fromkeys(['day', 'hour', 'generator'], 'mean'), 'the model multiplies it'
    assert usual['dual.balance'] == dict.fromkeys(['year', 'day', 'hour'], 'mean')
    assert found['primal.total'].usual['year'].why == 'a stock along year'
    assert [found[table].unit for table in ('primal.p', 'dual.balance')] == ['MW', None], (
        'units.yaml has none of the price'
    )
    assert {name: one['counted_by'] for name, one in dims.items() if one['counted_by']} == {'day': 'weight'}


def test_a_product_of_two_inputs_says_nothing_of_either(dispatch, tmp_path: Path):
    more = """
        parameters:
          part: {dims: [time, unit]}
        constraints:
          least: {dims: [scenario, time, unit], expression: p <= size * part}
        """
    found, _ = tree(dispatch(added(more)), tmp_path / 'runs')
    assert found['source.part'].usual == {}, 'either could be the amount, and the other the rate'


def test_what_the_model_only_divides_by_is_a_rate(dispatch, tmp_path: Path):
    more = """
        parameters:
          share: {dims: [unit]}
        expressions:
          fuel: {expression: p / share}
        """
    found, _ = tree(dispatch(added(more)), tmp_path / 'runs')
    assert found['source.share'].usual['unit'].aggregation == 'mean', 'an efficiency does not add up'


def test_an_expression_over_the_entries_is_an_entry_too(solved):
    one = entries.expression(*solved, 'sum(weight * p, over=day)')
    assert (one.table, one.dims) == ('evaluate.sum(weight * p, over=day)', ['year', 'generator', 'hour'])
    assert one.uses == ['source.weight', 'primal.p']
    assert one.tex.startswith(r'\sum_{d \in \mathcal{D}}'), 'it has no name, so nothing stands before it'
    assert {dim: usual.aggregation for dim, usual in one.usual.items()} == dict.fromkeys(one.dims, 'sum')
    assert (one.unit, one.only) == ('MW', []), 'a count of days leaves the unit, and every model can work it out'


def test_a_price_by_what_it_is_counted_by_is_a_ratio(solved):
    one = entries.expression(*solved, 'dual(balance) / weight')
    assert {usual.aggregation for usual in one.usual.values()} == {'mean'}
    assert one.uses == ['dual.balance', 'source.weight']


@pytest.mark.parametrize(
    ('text', 'message'),
    [
        pytest.param('weight * q', "'q' not found", id='no such entry'),
        pytest.param('weight * ', 'Expected', id='no expression'),
        pytest.param('existing + build', "reads 'existing'", id='what a sweep hands on'),
    ],
)
def test_an_expression_that_no_model_can_work_out_says_why(solved, text: str, message: str):
    with pytest.raises(ProjectError, match=message):
        entries.expression(*solved, text)
