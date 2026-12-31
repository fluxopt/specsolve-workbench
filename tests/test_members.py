"""An alias and a dimension with members, from the sources to a tile."""

from pathlib import Path

import pytest
from conftest import only, taken, write

from workbench import Project, dashboards, entries, solve
from workbench.check import check
from workbench.project import Tile
from workbench.runs import compare, every
from workbench.warehouse import Warehouse, query

#: Two sites with a unit each, and one link between them, which carries 3 of the 4 that the south needs.
TRADE = {
    'dashboards/overview.yaml': 'compare: scenario',
    'data/scenario.csv': 'scenario,times\nbase,3.0\nwide,5.0\n',
    'spec.yaml': """
        dimensions:
          scenario: {dtype: str}
          site: {dtype: str}
          to_site: {alias: site}
          unit: {dtype: str}
          link: {over: [site, to_site], missing: absent}
        mappings:
          unit: {place: {dim: site}}
        parameters:
          cost: {dims: [unit]}
          need: {dims: [site]}
          room: {dims: [scenario, link]}
          toll: {dims: [link], missing: 0}
        variables:
          p: {dims: [unit], bounds: {lower: 0}}
          f: {dims: [scenario, link], bounds: {lower: 0, upper: room}}
          carried: {dims: [scenario]}
          visits: {dims: [site, to_site], bounds: {lower: 1}}
          left: {dims: [site]}
        constraints:
          most: {dims: [scenario, link], expression: f <= room}
          supply: {dims: [], expression: sum(p) == sum(need)}
          sent: {dims: [scenario], expression: "sum(f, over=link) >= 1"}
          along: {dims: [scenario], expression: "carried == sum(f, over=link)"}
          leaving: {dims: [site], expression: "left == sum(visits, over=to_site)"}
        objective: {sense: minimize, expression: sum(p * cost) + sum(f) + sum(f * toll) + sum(visits)}
        """,
    'data/units.csv': 'unit,site,cost\na,south,1\nb,north,5\n',
    'data/links.csv': 'site,to_site,room\nsouth,north,1\n',
    'sources/scenario.sql': 'select scenario from raw.scenario order by scenario',
    'sources/site.sql': 'select distinct site from raw.units order by site desc',
    'sources/unit.sql': 'select unit from raw.units order by unit',
    'sources/unit.place.py': "def unit_place(raw): return raw['units'].select('unit', place='site')",
    'sources/link.sql': 'select site, to_site from raw.links order by all',
    'sources/cost.sql': 'select unit, cost as value from raw.units',
    'sources/need.sql': 'select site, 4 as value from raw.units',
    'sources/room.sql': 'select scenario, site, to_site, room * times as value from raw.links cross join raw.scenario',
    'sources/toll.sql': 'select site, to_site, 1 as value from raw.links where false',
    'views/sent.sql': 'select f.site, t.to_site, value from f join source.to_site t using (scenario, to_site)',
    'dashboards/out.yaml': """
        title: out
        tiles:
        - {title: flow, show: f, mark: bar, x: site, color: to_site, at: {scenario: base}}
        """,
}


@pytest.fixture(scope='module')
def trade(tmp_path_factory: pytest.TempPathFactory) -> tuple[Project, Path]:
    root = tmp_path_factory.mktemp('trade')
    project = write(root, TRADE)
    for scenario in ('base', 'wide'):
        solve(project, only(scenario), runs=root / 'runs')
    return project, root / 'runs'


def test_a_project_with_members_and_an_alias_has_no_problem(trade):
    assert check(*trade) == []


def test_a_table_with_members_is_a_source_as_its_archive_has_it(trade, tmp_path: Path):
    (first,) = (one for one in every(trade[1]) if 'scenario=base' in one.asked)
    project = taken(trade[1] / first.run, tmp_path)
    assert check(project, tmp_path / 'runs') == []
    assert solve(project, runs=tmp_path / 'runs')[0].status == 'optimal'


def test_a_label_with_members_is_a_column_per_member(trade):
    project, runs = trade
    for table in ('primal.f', 'dual.most', 'source.room'):
        found = query(project, f'select * exclude (scenario) from {table}', runs=runs)
        assert found.columns == ['site', 'to_site', 'value'], f'{table}: the members in place of the label'
        assert set(found.select('site', 'to_site').rows()) == {('south', 'north')}


def test_an_alias_has_the_labels_of_its_dimension_in_their_order(trade):
    project, runs = trade
    found = query(project, 'select distinct to_site from source.to_site', runs=runs)
    assert sorted(found['to_site']) == ['north', 'south']
    dims = {one['name']: one['labels'] for one in entries.read(project, runs)['dimensions']}
    assert dims == {
        'site': ['south', 'north'],
        'to_site': ['south', 'north'],
        'unit': ['a', 'b'],
    }, 'an alias is in the order of its dimension, and link is no column to choose'


def test_an_entry_names_the_members_as_its_dimensions(trade):
    found = {one.table: one.dims for one in entries.read(*trade)['entries']}
    assert (found['primal.f'], found['source.room'], found['dual.most']) == (['site', 'to_site'],) * 3


def test_a_tile_is_drawn_along_a_member(trade):
    drawn = dashboards.draw(Warehouse(*trade), trade[0].dashboards['out'].tiles[0])
    assert drawn['rows'].select('site', 'to_site').rows() == [('south', 'north')]
    assert drawn['labels']['to_site'] == ['south', 'north'], 'the colours are given in the order of the dimension'


@pytest.mark.parametrize(
    ('name', 'terms'),
    [
        pytest.param('along', ['carried', 'f'], id='links are named by two columns, and are one term'),
        pytest.param('leaving', ['south', 'north', 'left'], id='an alias has the labels of its dimension'),
    ],
)
def test_an_equation_is_taken_apart_along_a_name(trade, name: str, terms: list[str]):
    assert [one.name for one in Warehouse(*trade).parts(name)] == terms


@pytest.mark.parametrize(
    ('show', 'values', 'left_out'),
    [
        pytest.param('room', [3.0, 5.0], False, id='a parameter with a row per link'),
        pytest.param('f', [1.0, 1.0], False, id='a variable'),
        pytest.param('toll', [], True, id='a parameter without a row for the one link there is'),
    ],
)
def test_a_combination_that_is_no_label_counts_for_nothing(trade, show: str, values: list[float], left_out: bool):
    over = {'site': 'mean', 'to_site': 'mean'}
    drawn = dashboards.draw(Warehouse(*trade), Tile(title='t', show=show, mark='bar', x='scenario', over=over))
    assert drawn['rows'].sort('scenario')['value'].to_list() == values
    minds = [said for said in drawn['mind'] if said.startswith(f'{show} has no row at some labels')]
    assert len(minds) == left_out, 'north to south is no link, so nothing is missing there'


@pytest.fixture(scope='module')
def three(tmp_path_factory: pytest.TempPathFactory) -> Warehouse:
    """The south sends to the north alone, and the north to both, which is three links of the four that there could be."""
    model = TRADE['spec.yaml'].replace('variables:', 'variables:\n          used: {dims: [scenario, link]}')
    model = model.replace(
        'constraints:', 'constraints:\n          same: {dims: [scenario, link], expression: used == f}'
    )
    model = model.replace('objective:', 'expressions:\n          share: {expression: f / room}\n        objective:')
    links = 'site,to_site,room\nsouth,north,1\nnorth,north,1\nnorth,south,1\n'
    root = tmp_path_factory.mktemp('three')
    project = write(root, TRADE | {'spec.yaml': model, 'data/links.csv': links})
    solve(project, only('base'), runs=root / 'runs')
    return Warehouse(project, root / 'runs')


@pytest.mark.parametrize(
    'tile',
    [
        pytest.param({'over': {'site': 'mean', 'to_site': 'mean'}}, id='of all links'),
        pytest.param({'over': {'to_site': 'mean'}, 'at': {'site': 'south'}}, id='of the links from one site'),
        pytest.param({'over': {'site': 'sum', 'to_site': 'mean'}}, id='of what each site gets over all its links'),
    ],
)
@pytest.mark.parametrize('show', ['room', 'f', 'share', 'dual.most', 'terms.same'])
def test_no_link_is_missing_where_there_is_none(three, show: str, tile: dict):
    color = {'color': 'term'} if show.startswith('terms') else {}
    drawn = dashboards.draw(three, Tile(title='t', show=show, mark='bar', x='scenario', **color, **tile))
    assert drawn['rows'].height == (2 if color else 1), drawn
    assert not [said for said in drawn['mind'] if 'has no row at some labels' in said]


def test_a_run_from_before_the_members_were_one_dimension_is_read_beside_the_others(tmp_path: Path):
    runs = tmp_path / 'runs'
    before = TRADE['spec.yaml'].replace('dims: [scenario, link]', 'dims: [scenario, site, to_site], missing: absent')
    before = before.replace('dims: [link]', 'dims: [site, to_site], missing: absent').replace(
        'over=link)', 'over=[site, to_site])'
    )
    before = before.replace('missing: absent, missing: 0', 'missing: 0')
    before = before.replace(
        'f: {dims: [scenario, site, to_site], missing: absent,', 'f: {dims: [scenario, site, to_site], where: room,'
    )
    before = before.replace(
        'most: {dims: [scenario, site, to_site], missing: absent,',
        'most: {dims: [scenario, site, to_site], where: room,',
    )
    solve(write(tmp_path, TRADE | {'spec.yaml': before}), only('base'), runs=runs)
    project = write(tmp_path, TRADE)
    solve(project, only('wide'), runs=runs)
    found = query(project, 'select scenario, site, to_site from primal.f order by all', runs=runs)
    assert found.rows() == [('base', 'south', 'north'), ('wide', 'south', 'north')]


def test_two_runs_are_compared_by_the_members(trade):
    moved = compare(*trade, 'base', 'wide')['sources']['room']
    assert moved.rows(named=True) == [{'site': 'south', 'to_site': 'north', 'value': 3.0, 'value_other': 5.0}]


def test_a_mapping_that_is_not_bound_is_named_by_its_file(tmp_path: Path):
    project = write(tmp_path, TRADE | {'sources/unit.place.py': None})
    assert [*check(project, project.root / 'runs')] == ["sources/ has no 'unit.place', and spec.yaml declares it"]
