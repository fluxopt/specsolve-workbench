"""A change is each number less the one that the reference has at the same labels, whatever the tile does before that."""

from pathlib import Path

import pytest
from conftest import DISPATCH, write

from workbench import Project, dashboards, run
from workbench.project import Tile
from workbench.warehouse import Warehouse

#: Gas may run only where the demand is high, and has a rule of its own there.
SOMETIMES = {
    'patches/sometimes.yaml': """
        parameters:
          open: {dims: [unit], dtype: bool}
        variables:
          p: {where: open}
        constraints:
          least: {dims: [time, unit], where: open, expression: p >= 0.1 * size}
        """,
    'bindings/open.sql': "select unit, unit = 'coal' or $demand > 0.4 as value from raw.units",
    'scenarios.yaml': """
        levers: {demand: {default: 1.0}}
        scenarios:
          base: {levers: {demand: 0.4}, patches: [sometimes]}
          close: {levers: {demand: 0.4000000000000001}, patches: [sometimes]}
          impossible: {levers: {demand: 2}}
          peak: {levers: {demand: 1.4}, patches: [sometimes]}
          same: {levers: {demand: 0.4}, patches: [sometimes]}
        """,
    'units.yaml': '{p: MW, time: h}',
}


@pytest.fixture(scope='module')
def sometimes(tmp_path_factory: pytest.TempPathFactory) -> tuple[Project, Path]:
    root = tmp_path_factory.mktemp('sometimes')
    project = write(root / 'project', DISPATCH | SOMETIMES)
    for scenario in ('base', 'peak', 'same', 'close'):
        assert run(project, scenario, runs=root / 'runs')[0].status == 'optimal'
    return project, root / 'runs'


def drawn(solved: tuple[Project, Path], **tile: object) -> dict:
    return dashboards.draw(Warehouse(*solved), Tile(title='t', against='base', **tile))


def test_what_only_one_scenario_has_changed_from_zero(sometimes):
    """In ``base`` gas has no row at all, which is no output rather than no number."""
    found = drawn(sometimes, show='p', mark='bar', x='unit', at={'scenario': 'peak'}, over={'time': 'sum'})
    have = {row['unit']: row['value'] for row in found['rows'].to_dicts()}
    p = Warehouse(*sometimes).query(
        'select scenario, unit, sum(value) as value from p join scenarios using (run) group by all'
    )
    numbers = {(row['scenario'], row['unit']): row['value'] for row in p.to_dicts()}
    assert ('base', 'gas') not in numbers
    assert have == pytest.approx({
        'coal': numbers['peak', 'coal'] - numbers['base', 'coal'], 'gas': numbers['peak', 'gas'],
    })  # fmt: skip
    assert found['mind'] == ['p has no row at some labels in one of two scenarios. That counts as zero.']
    assert found['said'] == 'Added up over time (2). So MW become MWh. Shown is the change from base.'


def test_a_price_that_only_one_scenario_has_is_no_change(sometimes):
    found = drawn(sometimes, show='dual.least', mark='bar', x='unit', color='time', at={'scenario': 'peak'})
    assert found['rows']['unit'].unique().to_list() == ['coal'], 'gas has no price in base, and none is not zero'
    assert found['mind'] == [
        'least has no row at some labels in one of two scenarios. Those are left out.',
        'Nothing here differs from base.',
    ]


@pytest.mark.parametrize(
    ('at', 'shown', 'said'),
    [
        pytest.param(
            None,
            ['close', 'peak', 'same'],
            ['close and same do not differ from base here.'],
            id='every scenario but itself',
        ),
        pytest.param(['peak'], ['peak'], [], id='one that is chosen, though itself is not'),
        pytest.param(['base', 'same'], ['same'], ['same does not differ from base here.'], id='itself is not drawn'),
    ],
)
def test_the_reference_is_read_and_not_drawn(sometimes, at: list[str] | None, shown: list[str], said: list[str]):
    at = {'at': {'scenario': at}} if at else {}
    found = drawn(sometimes, show='load', mark='line', x='time', color='scenario', **at)
    assert found['rows']['scenario'].unique().sort().to_list() == shown
    assert found['mind'] == said


@pytest.mark.parametrize('scenario', ['same', pytest.param('close', id='but for the last digit')])
def test_one_scenario_that_changes_nothing_says_so(sometimes, scenario: str):
    found = drawn(sometimes, show='load', mark='line', x='time', at={'scenario': scenario})
    assert found['mind'] == ['Nothing here differs from base.']


def test_a_board_without_a_choice_left_says_what_to_choose(sometimes, tmp_path: Path):
    project, runs = sometimes
    board = {
        'dashboards/b.yaml': """
            title: B
            filters: {scenario: many}
            tiles: [{title: T, show: load, mark: line, x: time, color: scenario, against: base}]
            """
    }
    project = write(project.root, board)
    (tile,) = dashboards.read(project, 'b', {'scenario': ['base']}, runs=runs)['tiles']
    assert tile['problem'] == "'base' is what the others are held against, and no other is chosen. Choose one"
    (tile,) = dashboards.read(project, 'b', {'scenario': ['peak']}, runs=runs)['tiles']
    assert tile['rows']['scenario'].unique().to_list() == ['peak'], (
        'a filter that leaves the reference out keeps it as one'
    )


def test_a_reference_without_a_number_or_a_run_is_a_problem(sometimes, dispatch, tmp_path: Path):
    tile = {'show': 'p', 'mark': 'line', 'x': 'time', 'at': {'scenario': 'peak', 'unit': 'gas'}}
    assert drawn(sometimes, **tile)['problem'].startswith("'base' has no such number")
    project = dispatch({})
    run(project, 'peak', runs=tmp_path)
    assert drawn((project, tmp_path), **tile)['problem'].startswith("'base' has no run yet")


@pytest.mark.parametrize(
    ('tile', 'message'),
    [
        pytest.param({'over': {'scenario': 'max'}}, "'over' cannot put them together first", id='scenarios put together'),
        pytest.param({'at': {'scenario': 'base'}}, "'base' is held 'against' itself", id='against itself'),
        pytest.param({'at': {'scenario': ['base']}}, "'base' is held 'against' itself", id='against itself, as a list'),
        pytest.param({'mark': 'map', 'color': 'unit'}, 'a pie has the parts of a whole', id='a pie'),
    ],
)  # fmt: skip
def test_a_change_that_is_none_is_refused(tile: dict, message: str):
    with pytest.raises(ValueError, match=message):
        Tile(title='t', against='base', **{'show': 'p', 'mark': 'line', 'x': 'time'} | tile)
