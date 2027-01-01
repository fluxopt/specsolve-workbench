"""The terms of a balance: each by a short name, with its sign, wherever the balance is."""

import shutil
import textwrap
from pathlib import Path

import polars as pl
import pytest
import yaml
from conftest import PATHWAY, added, only, write

from workbench import Project, computed, dashboards, entries, solve, terms
from workbench.model import Model
from workbench.project import ProjectError, Tile
from workbench.runs import find
from workbench.warehouse import Warehouse

MODEL = """
    dimensions:
      time: {dtype: int, ordered: true}
      unit: {dtype: str}
      site: {dtype: str}
    mappings:
      unit: {located: {dim: site}}
    parameters:
      load: {dims: [time]}
      eff: {dims: []}
      need: {dims: [time, site]}
    variables:
      p: {dims: [time, unit]}
      q: {dims: [time]}
      r: {dims: [time]}
    expressions:
      total: {expression: "sum(p, over=unit)"}
    constraints:
      rule: {dims: [time], expression: "%s"}
    objective: {sense: minimize, expression: "sum(q)"}
"""


def model(rule: str) -> Model:
    return Model(textwrap.dedent(MODEL % rule), None)


@pytest.mark.parametrize(
    ('rule', 'found'),
    [
        pytest.param('sum(p, over=unit) + q == load', {'p': 1, 'q': 1, 'load': -1}, id='what is given is below zero'),
        pytest.param('load == sum(p, over=unit) + q', {'p': 1, 'q': 1, 'load': -1}, id='on whichever side it is written'),
        pytest.param('q == r + 0', {'q': 1, 'r': -1}, id='as it is written where nothing is given'),
        pytest.param('q - r == 0', {'q': 1, 'r': -1}, id='a zero is no term'),
        pytest.param('q - (r - load) == 0', {'q': -1, 'r': 1, 'load': -1}, id='a sign goes through brackets'),
        pytest.param('0.9 * eff * q - r / eff == load', {'q': 1, 'r': -1, 'load': -1}, id='a factor is not in the name'),
        pytest.param('total == load', {'total': 1, 'load': -1}, id='a named expression is one term'),
        pytest.param("q - shift(q, along=time, offset=1, edge='wrap') == load", {'q': 1, 'q 1 before': -1, 'load': -1}, id='the step before'),
        pytest.param("q - shift(q, along=time, offset=-2, edge='wrap') == load", {'q': 1, 'q 2 after': -1, 'load': -1}, id='steps after'),
    ],
)  # fmt: skip
def test_the_terms_of_a_balance(rule: str, found: dict):
    some = terms.of(model(rule), 'rule')
    assert {one.name: one.sign for one in some} == found
    assert {one.name for one in some if one.is_data} == {'load'} & found.keys(), 'the data alone decide a load'


@pytest.mark.parametrize(
    ('rule', 'why'),
    [
        pytest.param('q <= load', "'rule' is a limit and no balance", id='a limit'),
        pytest.param('q == 0', "'rule' has one term alone", id='one term'),
    ],
)
def test_what_is_no_balance_says_why(rule: str, why: str):
    with pytest.raises(ProjectError, match=why):
        terms.of(model(rule), 'rule')
    assert why in terms.refused(model(rule))['rule']


def test_a_dimension_called_term_keeps_its_name():
    declared = {
        'dimensions': {'term': {'dtype': 'str'}},
        'variables': {'x': {'dims': ['term']}, 'y': {'dims': ['term']}},
        'constraints': {'rule': {'dims': ['term'], 'expression': 'x == y'}},
        'objective': {'sense': 'minimize', 'expression': 'sum(x)'},
    }
    with pytest.raises(ProjectError, match="'rule' has a dimension 'term' of its own"):
        terms.of(Model(yaml.safe_dump(declared), None), 'rule')


def test_what_a_sweep_hands_on_is_in_no_run(solved):
    """Of ``total == existing + build``, a run has no ``existing`` but the first."""
    project, _ = solved
    refused = terms.refused(Model.of_project(project))
    assert "'accumulate' reads 'existing', which each year takes from the one before it" in refused['accumulate']
    assert 'accumulate' not in terms.refused(Model(project.spec.to_yaml(), None)), 'as one solve it would be a balance'
    assert 'balance' not in refused


#: Units at two sites, and a load that one of the sites has only at times.
SITES = {
    'dashboards/overview.yaml': 'compare: scenario',
    'data/scenario.csv': 'scenario,demand\nbase,1.0\nmore,1.2\n',
    'units.yaml': '{q: MW}',
    'spec.yaml': """
        dimensions:
          scenario: {dtype: str}
          time: {dtype: int, ordered: true}
          unit: {dtype: str}
          site: {dtype: str}
        mappings:
          unit: {located: {dim: site}}
        parameters:
          load: {dims: [scenario, time, site], missing: absent}
          cost: {dims: [unit]}
          can: {dims: [time, unit], dtype: bool}
        variables:
          p: {dims: [scenario, time, unit], where: can, bounds: {lower: 0, upper: 10}}
          q: {dims: [scenario, time, site], bounds: {lower: 0}}
          r: {dims: [scenario, time, site], bounds: {lower: 0}}
          s: {dims: [scenario, time], bounds: {lower: 1}}
          made: {dims: [scenario, unit]}
        constraints:
          met: {dims: [scenario, time, site], where: load, expression: "load - q == sum(p, over=unit, by=unit[located])"}
          whole: {dims: [scenario, time], where: "time > 1", expression: "sum(q, over=site) + s + s == sum(r, over=site) + 2 * s"}
          all: {dims: [scenario, unit], expression: "made == sum(p, over=time)"}
        objective: {sense: minimize, expression: "sum(p * cost) + sum(100 * q) + sum(s)"}
        """,
    'sources/scenario.sql': 'select scenario from raw.scenario order by scenario',
    'sources/time.sql': 'select unnest([1, 2, 3]) as time order by time',
    'sources/unit.sql': "select unnest(['a', 'b', 'c']) as unit order by unit",
    'sources/site.sql': "select unnest(['x', 'y']) as site order by site",
    'sources/unit.located.sql': "select * from (values ('a', 'x'), ('b', 'x'), ('c', 'y')) as t(unit, located)",
    'sources/load.sql': "select scenario, time, site, value * demand as value from (values (1, 'x', 5.0), (2, 'x', 19.0), (3, 'x', 3.0), (1, 'y', 2.0)) as t(time, site, value) cross join raw.scenario",
    'sources/cost.sql': "select * from (values ('a', 1.0), ('b', 2.0), ('c', 3.0)) as t(unit, value)",
    'sources/can.sql': "select time, unit, unit <> 'a' or time < 3 as value from (select unnest([1, 2, 3]) as time) cross join (select unnest(['a', 'b', 'c']) as unit)",
}  # fmt: skip


@pytest.fixture(scope='module')
def sites(tmp_path_factory: pytest.TempPathFactory) -> tuple[Project, Path]:
    root = tmp_path_factory.mktemp('sites')
    project, runs = write(root / 'project', SITES), root / 'runs'
    for scenario in ('base', 'more'):
        assert solve(project, only(scenario), runs=runs)[0].status == 'optimal'
    return project, runs


@pytest.fixture(scope='module')
def regional(tmp_path_factory: pytest.TempPathFactory) -> tuple[Project, Path]:
    """The ten regions, in steps of six hours."""
    root = tmp_path_factory.mktemp('regional')
    shutil.copytree(PATHWAY.parent / 'regions', root / 'regions', ignore=shutil.ignore_patterns('runs'))
    project = write(root / 'regions', {'data/step.csv': 'hours\n6\n'})
    solve(project, only('base'), runs=root / 'runs')
    return project, root / 'runs'


def answer(solved: tuple[Project, Path], table: str) -> pl.DataFrame:
    return pl.read_parquet(solved[1] / find(*solved, 'base').run.run / f'{table}.parquet')


def test_a_term_has_a_number_wherever_the_rule_is_and_nowhere_else(sites):
    """Site ``y`` has a load at one time, and its unit runs beside it at others, where nothing has to balance."""
    warehouse = Warehouse(*sites)
    found = warehouse.query("select time, site, term, value from terms.met where scenario = 'base'")
    met = {(1, 'x'), (2, 'x'), (3, 'x'), (1, 'y')}
    assert set(found.select('time', 'site').iter_rows()) == met
    assert found.height == 3 * len(met), 'a unit that cannot run at a site is a zero there, and no gap'
    assert found.group_by('time', 'site').agg(pl.col('value').sum())['value'].to_list() == pytest.approx([0] * len(met))
    p = answer(sites, 'answer/primal/p').join(answer(sites, 'sources/unit.located'), on='unit')
    made = p.group_by('time', site='located').agg(pl.col('value').sum())
    wanted = {(time, site): value for time, site, value in made.iter_rows() if (time, site) in met}
    have = found.filter(pl.col('term') == 'p').select('time', 'site', 'value').iter_rows()
    assert {(time, site): value for time, site, value in have} == pytest.approx(wanted), 'output is above zero'


def test_a_name_that_two_terms_have_is_spelled_out(sites):
    """Both sums are over the sites, and ``s`` is there three times, twice as the very same term."""
    warehouse = Warehouse(*sites)
    names = [one.name for one in warehouse.terms('whole')]
    assert names == ['q x', 'q y', 'r x', 'r y', 's', '2 * s'], 'labels come first'
    found = warehouse.query("select term, value from terms.whole where term in ('s', '2 * s')")
    assert set(found.iter_rows()) == {('s', 2.0), ('2 * s', -2.0)}, 'what is there twice is one number'
    times = warehouse.query('select distinct time from terms.whole order by time')['time'].to_list()
    assert times == [2, 3], 'the rule is not there at first, though all its terms are'


def test_a_sum_over_time_is_one_term(sites):
    assert [one.name for one in Warehouse(*sites).terms('all')] == ['made', 'p'], 'hours are a scale, and no names'


@pytest.mark.parametrize(
    ('units', 'names'),
    [
        pytest.param(8, [*'abcdefgh', 'load'], id='as many as there are colours'),
        pytest.param(9, ['p', 'load'], id='more than there are colours'),
    ],
)
def test_a_sum_is_as_many_terms_as_a_chart_can_tell_apart(dispatch, tmp_path: Path, units: int, names: list[str]):
    rows = '\n'.join(f'{one},north,{20 + at},50' for at, one in enumerate('abcdefghi'[:units]))
    project = dispatch({'data/units.csv': f'unit,site,cost,size\n{rows}\n'})
    solve(project, only('base'), runs=tmp_path)
    found = Warehouse(project, tmp_path).terms('balance')
    assert [one.name for one in found] == names
    assert {one.dim for one in found if one.label} <= {'unit'}


def test_terms_are_evaluated_once_and_for_the_scenarios_that_are_drawn(dispatch, tmp_path: Path, monkeypatch):
    project = dispatch({})
    for scenario in ('base', 'peak'):
        solve(project, only(scenario), runs=tmp_path)
    tile = Tile(title='t', show='terms.balance', mark='bar', x='time', color='term', at={'scenario': 'peak'})
    before = dashboards.draw(Warehouse(project, tmp_path), tile)['rows']
    assert [file.parent.name for file in tmp_path.glob(f'{computed.FOLDER}/*/*')] == [
        find(project, tmp_path, 'peak').run.run
    ]
    monkeypatch.setattr(terms, 'rows', lambda *_: pytest.fail('it is in the file'))
    assert dashboards.draw(Warehouse(project, tmp_path), tile)['rows'].equals(before)


def test_a_dashboard_widens_what_is_evaluated_tile_by_tile(dispatch, tmp_path: Path):
    project = dispatch({
        'dashboards/both.yaml': """
            title: Both
            tiles:
              - {title: One, show: terms.balance, mark: bar, x: time, color: term, at: {scenario: base}}
              - {title: Other, show: terms.balance, mark: bar, x: time, color: term, at: {scenario: peak}}
            """
    })  # fmt: skip
    for scenario in ('base', 'peak'):
        solve(project, only(scenario), runs=tmp_path)
    one, other = dashboards.read(project, 'both', {}, runs=tmp_path)['tiles']
    loads = [found['rows'].filter(pl.col('term') == 'load')['value'].to_list() for found in (one, other)]
    assert loads == [[-40, -90], pytest.approx([-56, -126])]


def test_a_run_without_a_solution_has_no_terms(dispatch, tmp_path: Path):
    project = dispatch({})
    tile = Tile(title='t', show='terms.balance', mark='bar', x='time', color='term', facet='scenario')
    solve(project, only('impossible'), runs=tmp_path)
    found = dashboards.draw(Warehouse(project, tmp_path), tile)
    assert found['problem'] == "No run has a solution to evaluate 'balance' at"
    solve(project, only('base'), runs=tmp_path)
    found = dashboards.draw(Warehouse(project, tmp_path), tile)
    assert found['rows']['scenario'].unique().to_list() == ['base'], 'and it does not keep the others from theirs'


def test_a_sweep_without_a_solution_has_no_terms_either(pathway, tmp_path: Path):
    never = (PATHWAY / 'spec.yaml').read_text().replace('expression: build <= 0', 'expression: build <= -1')
    project = pathway({'spec.yaml': never})
    solve(project, only('no_new_gas'), runs=tmp_path)
    at = {'year': 2030, 'day': 'winter', 'scenario': 'no_new_gas'}
    tile = Tile(title='t', show='terms.balance', mark='bar', x='hour', color='term', at=at)
    found = dashboards.draw(Warehouse(project, tmp_path), tile)
    assert found['problem'] == "No run has a solution to evaluate 'balance' at"


@pytest.mark.parametrize(
    ('tile', 'problem'),
    [
        pytest.param({'show': 'terms.limit'}, "'limit' is a limit and no balance", id='a limit'),
        pytest.param({'show': 'terms.nope'}, "No run has a balance 'nope' yet", id='no such constraint'),
        pytest.param({'show': 'terms.balance', 'over': {'term': 'sum'}}, 'all the terms of balance come to nothing together', id='added up'),
        pytest.param({'show': 'terms.balance', 'color': 'term', 'mark': 'map'}, 'do not add up over term, so a pie of them is no whole', id='a pie'),
    ],
)  # fmt: skip
def test_what_cannot_be_drawn_of_a_balance_says_why(regional, tile: dict, problem: str):
    channels = {'mark': 'bar', 'x': 'bus', 'at': {'scenario': 'base'}, 'over': {'snapshot': 'sum'}}
    found = dashboards.draw(
        Warehouse(*regional), Tile(title='t', **channels | tile | {'over': channels['over'] | tile.get('over', {})})
    )
    assert problem in found['problem']


def test_a_highest_of_each_term_is_no_balance(sites):
    tile = Tile(
        title='t', show='terms.met', mark='bar', x='site', color='term', at={'scenario': 'base'}, over={'time': 'max'}
    )
    found = dashboards.draw(Warehouse(*sites), tile)
    assert found['notes'] == [
        'Each term is at a highest or a lowest of its own, so what is above zero is not what is below it.'
    ]


def test_an_average_of_a_rule_that_is_not_always_there_says_so(sites):
    tile = Tile(
        title='t', show='terms.met', mark='bar', x='site', color='term', at={'scenario': 'base'}, over={'time': 'mean'}
    )
    found = dashboards.draw(Warehouse(*sites), tile)
    assert found['notes'] == [
        'met has no row at some labels. Those are left out of the average, and do not count as zero.'
    ]


def test_the_terms_of_a_balance_are_an_entry(regional):
    found = {one.table: one for one in entries.read(*regional)['entries']}
    balance, stored = found['terms.balance'], found['terms.stored']
    assert balance.dims == ['bus', 'snapshot', 'term']
    assert balance.unit == 'MW', 'what one of its terms is in'
    assert list(balance.terms) == ['solar', 'wind', 'hydro', 'gas', 'discharge', 'charge', 'shed', 'load']
    tech = {'solar': 'yellow', 'wind': 'blue', 'hydro': 'teal', 'gas': 'orange'}
    rest = {'discharge': 'pink', 'charge': 'green', 'shed': 'purple', 'load': 'field'}
    assert balance.terms == tech | rest, 'a technology has its colour, and what is given is grey'
    assert balance.uses == ['primal.p', 'primal.discharge', 'primal.charge', 'primal.shed', 'source.load']
    assert (balance.usual['snapshot'].aggregation, stored.usual['snapshot'].aggregation) == ('sum', 'mean'), (
        'what is stored is a stock'
    )
    assert 'terms.limit' not in found, 'a limit is no balance'


def test_terms_are_told_apart_in_the_order_of_what_they_are(regional):
    tile = Tile(
        title='t',
        show='terms.balance',
        mark='bar',
        x='bus',
        color='term',
        at={'scenario': 'base'},
        over={'snapshot': 'sum'},
    )
    found = dashboards.draw(Warehouse(*regional), tile)
    assert found['labels']['term'] == ['solar', 'wind', 'hydro', 'gas', 'discharge', 'charge', 'shed', 'load'], (
        'technologies as in their source, and what is given last'
    )
    assert found['colors'][0] == ('solar', 'yellow') and found['colors'][-1] == ('load', 'field')


def test_the_terms_of_a_sweep_are_cut_by_what_it_sweeps(solved, monkeypatch):
    with monkeypatch.context() as context:
        context.setattr(computed, 'read', lambda *_: pytest.fail('the model is only looked at'))
        found = {one.table: one for one in entries.read(*solved)['entries']}
    assert found['terms.balance'].dims == ['year', 'day', 'hour', 'term']
    assert 'terms.accumulate' not in found, 'it reads what each year takes from the one before it'
    off = Warehouse(*solved).query(
        'select max(abs(together)) as off from (select sum(value) as together from terms.balance group by scenario, year, day, hour)'
    )
    assert off['off'][0] == pytest.approx(0, abs=1e-6), 'supply is what the load is, in every hour of every year'


def test_a_balance_that_holds_by_a_switch_alone_has_its_terms(dispatch, tmp_path: Path):
    """The condition is of no dimension, and that of a rule of two was asked for along both."""
    files = added('parameters: {switch: {dims: [], dtype: bool}}')
    files['spec.yaml'] = files['spec.yaml'].replace(
        'expression: sum(p, over=unit) == load', 'where: switch\n    expression: sum(p, over=unit) == load'
    )
    project = dispatch(files | {'sources/switch.sql': 'select true as value'})
    solve(project, only('base'), runs=tmp_path)
    found = Warehouse(project, tmp_path).query(
        'select term, sum(value) as n from terms.balance group by all order by n'
    )
    assert found.rows() == [('load', -130.0), ('gas', pytest.approx(40)), ('coal', pytest.approx(90))]
