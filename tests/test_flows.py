"""What runs from one label to another: a map with arrows, and a Sankey."""

from pathlib import Path

import pytest
from conftest import write
from fastapi.testclient import TestClient
from test_members import TRADE

from workbench import Project, dashboards, entries, run
from workbench.check import check
from workbench.project import Tile
from workbench.serve import create_app
from workbench.warehouse import Warehouse

#: What is made in a site, runs through it, and is used there or sent on: a chain of names.
CHAIN = """
    select scenario, unit as source, 'south' as target, p.value as mwh from p join scenarios using (run)
    union all select scenario, 'south', 'load', 4 from scenarios
    union all select scenario, 'south', 'spare', 1 from scenarios
    """
PLACED = TRADE | {
    'places/site.sql': "select 'south' as site, 11.0 as lon, 47.5 as lat",
    'views/chain.sql': CHAIN,
}
FLOWS = {'show': 'f', 'x': 'site', 'to': 'to_site'}


@pytest.fixture(scope='module')
def placed(tmp_path_factory: pytest.TempPathFactory) -> tuple[Project, Path]:
    root = tmp_path_factory.mktemp('placed')
    project = write(root, PLACED)
    for scenario in project.scenarios:
        run(project, scenario, runs=root / 'runs')
    return project, root / 'runs'


def drawn(solved: tuple[Project, Path], **tile: object) -> dict:
    return dashboards.draw(Warehouse(*solved), Tile(title='t', **tile))


def test_a_map_of_flows_has_a_row_each_and_the_places_of_both_ends(placed):
    found = drawn(placed, **FLOWS, mark='map', facet='scenario')
    assert found['rows'].select('scenario', 'site', 'to_site', 'value').sort('scenario').rows() == [
        ('base', 'south', 'north', 1.0),
        ('wide', 'south', 'north', 1.0),
    ]
    south = {'file': 'places/site.sql', 'at': {'south': (11.0, 47.5)}}
    assert found['places'] == {'site': south, 'to_site': south}, 'an alias is where its dimension is'
    assert found['labels']['to_site'] == ['south', 'north'], 'and has all its labels, in the order of the binding'
    assert found['rate'] is False


def test_an_alias_in_a_query_is_where_its_dimension_is(placed):
    project, runs = placed
    tile = {'title': 't', 'view': 'v', 'mark': 'map', 'x': 'site', 'to': 'to_site', 'y': 'mw'}
    with TestClient(create_app(project.root, runs), base_url='http://localhost') as client:
        asked = {'sql': "select 'south' as site, 'north' as to_site, 1 as mw", 'tile': tile}
        found = client.post('/api/query', json=asked).json()
    assert found['problem'] is None, found
    assert found['places']['to_site'] == {'file': 'places/site.sql', 'at': {'south': [11.0, 47.5]}}


def test_an_alias_with_places_of_its_own_has_those(placed, tmp_path: Path):
    own = "select 'north' as to_site, 10.0 as lon, 54.0 as lat"
    project = write(tmp_path, PLACED | {'places/to_site.sql': own})
    found = drawn((project, placed[1]), **FLOWS, mark='map', at={'scenario': 'base'})
    assert found['places']['to_site'] == {'file': 'places/to_site.sql', 'at': {'north': (10.0, 54.0)}}


def test_the_page_knows_that_an_alias_can_be_on_a_map(placed):
    found = {one['name']: one['placed'] for one in entries.read(*placed)['dimensions']}
    assert found == {'site': True, 'to_site': True, 'unit': False}


def test_a_price_runs_on_a_map_and_is_no_sankey(placed):
    price = {**FLOWS, 'show': 'dual.most', 'at': {'scenario': 'base'}}
    assert drawn(placed, **price, mark='map')['rate'] is True
    assert drawn(placed, **price, mark='sankey')['problem'] == (
        'The numbers of most do not add up over site, so they are no amounts that run from one to another. '
        'Draw them on a map, as cells or as bars'
    )


def test_what_goes_from_name_to_name_is_a_row_each(placed):
    found = drawn(placed, **FLOWS, mark='sankey', at={'scenario': 'wide'})
    assert found['rows'].select('site', 'to_site', 'value').rows() == [('south', 'north', 1.0)]
    assert 'places' not in found, 'a sankey needs none'


def test_a_chain_of_names_is_a_view(placed):
    found = drawn(placed, view='chain', mark='sankey', x='source', to='target', y='mwh', facet='scenario')
    assert 'problem' not in found, found
    assert found['rows'].height == 8, 'two units, the load and what is spare, in two scenarios'


@pytest.mark.parametrize(
    ('row', 'circle'),
    [
        pytest.param("'load', 'south', 1", 'from south to load to south', id='from the end to the middle'),
        pytest.param("'load', 'load', 1", 'from load to load', id='from a name to itself'),
        pytest.param("'load', 'south', 0", None, id='nothing runs back'),
        pytest.param("'load', 'south', -1", None, id='less than nothing is not drawn'),
        pytest.param("'load', 'south', 'nan'::double", None, id='and neither is what is no number'),
    ],
)
def test_a_chain_has_a_first_and_a_last_name(placed, tmp_path: Path, row: str, circle: str | None):
    back = f"{CHAIN} union all select scenario, {row} from scenarios where scenario = 'wide'"
    project = write(tmp_path, PLACED | {'views/chain.sql': back})
    chain = {'view': 'chain', 'mark': 'sankey', 'x': 'source', 'to': 'target', 'y': 'mwh'}
    found = drawn((project, placed[1]), **chain, facet='scenario')
    if circle is None:
        assert 'problem' not in found, found
    else:
        assert found['problem'].startswith('The rows run in a circle'), found
        assert set(circle.split()) <= set(found['problem'].partition('.')[0].split()), found['problem']


def test_what_runs_both_ways_is_no_circle_where_each_end_is_a_name_of_its_own(placed):
    found = drawn(placed, **FLOWS | {'show': 'visits'}, mark='sankey', at={'scenario': 'base'})
    assert 'problem' not in found, found
    assert found['rows'].height == 4, 'from each of the two sites to each'


def test_what_runs_both_ways_on_a_map_is_no_circle(placed, tmp_path: Path):
    both = "select 'south' as site, 'north' as to_site, 1 as mw union all select 'north', 'south', 2"
    project = write(tmp_path, PLACED | {'views/both.sql': both})
    found = drawn((project, placed[1]), view='both', mark='map', x='site', to='to_site', y='mw')
    assert 'problem' not in found, found


@pytest.mark.parametrize(('facet', 'circle'), [('scenario', False), (None, True)], ids=['one each', 'together'])
def test_each_panel_is_a_chain_of_its_own(placed, tmp_path: Path, facet: str | None, circle: bool):
    halves = "select 'base' as scenario, 'a' as source, 'b' as target, 1 as mwh union all select 'wide', 'b', 'a', 1"
    project = write(tmp_path, PLACED | {'views/chain.sql': halves})
    chain = {'view': 'chain', 'mark': 'sankey', 'x': 'source', 'to': 'target', 'y': 'mwh'}
    found = drawn((project, placed[1]), **chain, facet=facet)
    assert found.get('problem', '').startswith('The rows run in a circle') is circle


@pytest.mark.parametrize(
    ('tile', 'message'),
    [
        pytest.param('show: f, mark: bar, x: site, to: to_site', "a bar has no 'to'", id='a bar'),
        pytest.param('show: f, mark: sankey, x: site, over: {to_site: sum}', "a tile with mark 'sankey' names a column as to", id='one end'),
        pytest.param('show: f, mark: map, x: site, to: site, over: {to_site: sum}', "'site' is where the flows come from", id='the same twice'),
        pytest.param('show: f, mark: map, x: site, to: to_site, color: scenario', 'a flow has one colour', id='a colour'),
        pytest.param('show: f, mark: sankey, x: scenario, to: to_site, over: {site: sum}', 'scenarios are alternatives, so nothing runs', id='from a scenario'),
        pytest.param('show: f, mark: sankey, x: site, to: scenario, over: {to_site: sum}', 'scenarios are alternatives, so nothing runs', id='to a scenario'),
        pytest.param('show: f, mark: sankey, x: site, to: to_site, against: base, facet: scenario', "a sankey has the parts of a whole, and a change can be below zero", id='a change'),
        pytest.param('show: f, mark: sankey, x: site, to: to_site, axis: [0, 5]', "a sankey has no 'axis'", id='an axis'),
        pytest.param('show: f, mark: sankey, x: site, to: port, over: {to_site: sum}', "port", id='no such column'),
        pytest.param('show: p, mark: map, x: unit, over: {unit: sum}', 'unit', id='nothing to run to'),
        pytest.param('view: chain, mark: map, x: source, to: target, y: mwh, facet: scenario', 'x: places/source.sql does not exist, so nothing says where each source is', id='no places'),
        pytest.param('view: port, mark: map, x: site, to: port, y: mw, facet: scenario', 'to: places/port.sql does not exist, so nothing says where each port is', id='no places at the end'),
    ],
)  # fmt: skip
def test_what_is_no_flow_is_said_before_a_run(tmp_path: Path, tile: str, message: str):
    board = f'title: M\nfilters: {{scenario: one}}\ntiles: [{{title: T, {tile}}}]'
    port = "select scenario, 'south' as site, 'quay' as port, 1 as mw from scenarios"
    (problem, *more) = check(
        write(tmp_path, PLACED | {'views/port.sql': port, 'dashboards/mine.yaml': board}), tmp_path / 'runs'
    )
    assert message in problem
    assert more == [], 'one problem is said once'
