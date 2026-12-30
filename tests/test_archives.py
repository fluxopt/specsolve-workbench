"""An archive of specsolve from anywhere is a case by the name of its folder, and a folder of them is a project."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import polars as pl
import pytest
import specsolve as sps
from conftest import ask, write
from fastapi.testclient import TestClient

from workbench import Project, ProjectError, aggregate, dashboards, drafts, effects, entries, maths, run, runs
from workbench.check import check
from workbench.project import Tile
from workbench.serve import create_app
from workbench.warehouse import Warehouse

#: What to take along, which is no energy model and has whole numbers in its answer.
SACK: dict[str, Any] = {
    'dimensions': {'item': {'dtype': 'str'}},
    'parameters': {'worth': {'dims': ['item']}, 'size': {'dims': ['item']}, 'room': {'dims': []}},
    'variables': {'take': {'dims': ['item'], 'domain': 'binary'}},
    'constraints': {'fit': {'dims': [], 'expression': 'sum(size * take) <= room'}},
    'objective': {'sense': 'maximize', 'expression': 'sum(worth * take)'},
}
ITEMS = ['book', 'lamp', 'rope', 'tent']
#: What to make in which week, from a stock that a rolling horizon hands on.
LOTS: dict[str, Any] = {
    'dimensions': {'week': {'dtype': 'int', 'ordered': True}},
    'parameters': {'demand': {'dims': ['week']}, 'cost': {'dims': ['week']}, 'opening': {'dims': []}},
    'variables': {
        'make': {'dims': ['week'], 'bounds': {'lower': 0, 'upper': 9}},
        'stock': {'dims': ['week'], 'bounds': {'lower': 0}},
    },
    'constraints': {
        'first': {'dims': ['week'], 'where': 'position(week) == 0', 'expression': 'stock == opening + make - demand'},
        'later': {
            'dims': ['week'],
            'where': 'position(week) > 0',
            'expression': 'stock == shift(stock, along=week, offset=1, edge=0) + make - demand',
        },
    },
    'objective': {'sense': 'minimize', 'expression': 'sum(cost * make) + 0.1 * sum(stock)'},
}


def over(dim: str, labels: list[Any], values: list[float]) -> pl.DataFrame:
    return pl.DataFrame({dim: labels, 'value': values})


def packed(archive: Path, room: float = 5.0, spec: dict[str, Any] = SACK, sweep: dict[str, Any] | None = None) -> Path:
    """The sack with *room*, solved into *archive*, by *sweep* where the room is a table over what that goes along."""
    worth, size = over('item', ITEMS, [3.0, 4.0, 2.0, 9.0]), over('item', ITEMS, [1.0, 2.0, 1.0, 4.0])
    sources = {'item': pl.DataFrame({'item': ITEMS}), 'worth': worth, 'size': size, 'room': room}
    if sweep:
        rooms = over(sweep['dim'], [1, 2], [room, room + 3])
        sps.solve_over(spec, sources | {'room': rooms}, sweep, archive=archive)
    else:
        sps.solve(spec, sources, archive=archive)
    return archive


def rolled(archive: Path) -> Path:
    """Six weeks solved two at a time, each time with a look at the two after them."""
    weeks = [1, 2, 3, 4, 5, 6]
    sources = {
        'week': pl.DataFrame({'week': weeks}),
        'demand': over('week', weeks, [3.0, 4.0, 5.0, 4.0, 3.0, 6.0]),
        'cost': over('week', weeks, [1.0, 2.0, 5.0, 1.0, 3.0, 4.0]),
        'opening': 0.0,
    }
    sweep = {'each': 'window', 'dim': 'week', 'horizon': 2, 'lookahead': 2, 'carry': {'opening': 'stock'}}
    sps.solve_over(LOTS, sources, sweep, archive=archive)
    return archive


def changed(archive: Path, file: str, change: Callable[[pl.DataFrame], pl.DataFrame]) -> None:
    """Have *change* rewrite one table of *archive*."""
    rows = change(pl.read_parquet(archive / file))
    rows.write_parquet(archive / file)


@pytest.fixture(scope='module')
def sacks(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Two archives of one model, which every test here only reads."""
    folder = tmp_path_factory.mktemp('sacks')
    packed(folder / 'runs' / 'small')
    packed(folder / 'runs' / 'large', room=7.0)
    return folder


@pytest.fixture
def bags(sacks, tmp_path: Path) -> Path:
    """The same two in a folder of the test's own."""
    shutil.copytree(sacks, tmp_path / 'bags')
    return tmp_path / 'bags'


def test_a_folder_of_archives_is_a_project(sacks):
    project, folder = Project(sacks), sacks / 'runs'
    assert [(one['scenario'], one['status'], one['state']) for one in runs.status(project, folder)] == [
        ('large', 'optimal', 'given'),
        ('small', 'optimal', 'given'),
    ], 'each by the name of its folder'
    warehouse = Warehouse(project, folder)
    assert warehouse.query('select scenario, sum(value) as n from take join scenarios using (run) group by all order by all').rows() == [
        ('large', 3.0),
        ('small', 2.0),
    ]  # fmt: skip
    assert effects.figures(warehouse).rows() == [('large', 16.0), ('small', 12.0)]
    assert check(project, folder) == {}
    found = {one.table: one for one in entries.read(project, folder)['entries']}
    assert (found['primal.take'].dims, found['source.worth'].file) == (['item'], None)
    assert entries.expression(project, folder, 'sum(size * take)').uses == ['source.size', 'primal.take']


def test_a_server_shows_an_archive_as_soon_as_it_is_there(bags):
    with TestClient(create_app(bags, bags / 'runs'), base_url='http://localhost') as client:
        assert client.get('/api/figures').json()['rows'] == [
            {'scenario': 'large', 'objective': 16.0},
            {'scenario': 'small', 'objective': 12.0},
        ]
        packed(bags / 'runs' / 'tiny', room=1.0)
        assert [one['scenario'] for one in client.get('/api/figures').json()['rows']] == ['large', 'small', 'tiny']
        assert {one['run']: one['given'] for one in client.get('/api/runs').json()} == dict.fromkeys(
            ['large', 'small', 'tiny'], True
        )
        assert 'take' in client.get('/api/model/tiny').json()['yaml'], 'the spec that it was solved with'
        assert client.get('/api/project').json()['scenarios'] == {}
        assert client.get('/api/model').json()['text'] == ''


def test_a_board_is_drawn_over_archives_and_held_to_them(bags):
    tile = '{{title: One, show: {show}, mark: bar, x: item, color: scenario}}'
    board = 'title: Sack\ntiles:\n  - ' + tile.format(show='worth * take')
    project = write(bags, {'dashboards/sack.yaml': board, 'units.yaml': 'worth: EUR\ntake: 1'})
    assert check(project, bags / 'runs') == {}
    (one,) = dashboards.read(project, 'sack', {}, runs=bags / 'runs')['tiles']
    assert (one['measured'], one['rows']['value'].sum()) == ('EUR', 28.0)
    write(bags, {'dashboards/sack.yaml': board.replace('worth *', 'wort *'), 'units.yaml': 'wort: EUR'})
    (problem,) = check(Project(bags), bags / 'runs')
    assert problem.startswith('dashboards/sack.yaml: tiles.0: show: ') and "'wort' not found" in problem
    write(bags, {'dashboards/sack.yaml': board})
    assert [*check(Project(bags), bags / 'runs')] == ["units.yaml: no spec has 'wort'"]


def test_what_one_of_several_models_lacks_is_no_problem(bags):
    rolled(bags / 'runs' / 'lots')
    board = 'title: Both\ntiles:\n  - {title: Made, show: make, mark: bar, x: week}'
    assert check(write(bags, {'dashboards/both.yaml': board}), bags / 'runs') == {}


def test_a_folder_with_no_run_says_how_to_have_one(tmp_path: Path):
    (tmp_path / 'runs').mkdir()
    says = 'has no run yet. Solve one with workbench run, or put an archive of specsolve there'
    (problem,) = check(Project(tmp_path), tmp_path / 'runs')
    assert problem.endswith(says)
    with pytest.raises(ProjectError, match=says):
        entries.read(Project(tmp_path), tmp_path / 'runs')


def test_an_archive_that_cannot_be_read_is_left_out_and_says_why(bags):
    old, torn, named = (bags / 'runs' / name for name in ('old', 'torn', 'named'))
    for archive in (old, torn):
        shutil.copytree(bags / 'runs' / 'small', archive)
    (old / 'answer' / 'format.json').write_text('{"layout": 1}')
    (torn / 'answer' / 'record.parquet').unlink()
    spec = json.loads(json.dumps(SACK).replace('item', 'Scenario'))
    worth, size = (over('Scenario', ['a'], [value]) for value in (3.0, 1.0))
    sources = {'Scenario': pl.DataFrame({'Scenario': ['a']}), 'worth': worth, 'size': size, 'room': 5.0}
    sps.solve(spec, sources, archive=named)
    found = runs.unread(bags / 'runs')
    assert 'in layout 1 and this package reads layout' in found['old']
    assert "holds no 'record.parquet'" in found['torn']
    assert "dimension 'Scenario' has the name of a column that tells the runs apart" in found['named']
    assert {one.run for one in runs.every(bags / 'runs')} == {'large', 'small'}, 'and the others are there'
    refused = [one for one in runs.status(Project(bags), bags / 'runs') if one['state'] == 'refused']
    assert [(one['scenario'], one['problems']) for one in refused] == [*((name, [why]) for name, why in found.items())]


def test_a_model_with_a_dimension_that_tells_runs_apart_cannot_be_asked(dispatch):
    project = dispatch({'patches/run.yaml': 'dimensions: {run: {dtype: int}}'})
    with pytest.raises(ProjectError, match=r"patches/run\.yaml: dimension 'run' has the name of a column"):
        ask(project.root, tried={'patches': ['run']}).case('tried')


def test_an_archive_is_read_where_a_link_leads(sacks, tmp_path: Path):
    (tmp_path / 'runs').mkdir()
    (tmp_path / 'runs' / 'linked').symlink_to(sacks / 'runs' / 'small')
    warehouse = Warehouse(Project(tmp_path), tmp_path / 'runs')
    assert warehouse.query('select sum(value) as n from take')['n'].to_list() == [2.0]
    assert warehouse.query('from maths."sum(size * take)"')['run'].to_list() == ['linked']


def test_a_solve_that_was_stopped_with_a_solution_is_answered(bags):
    """A run counted only where every solve was optimal, so one that hit a limit was in no chart."""
    changed(bags / 'runs' / 'small', 'answer/record.parquet', lambda rows: rows.with_columns(termination_condition=pl.lit('time_limit')))  # fmt: skip
    warehouse = Warehouse(Project(bags), bags / 'runs')
    assert warehouse.query('select status, answered from scenarios order by all').rows() == [
        ('optimal', True),
        ('time_limit', True),
    ]
    assert effects.answered(warehouse) == ['large', 'small']


def test_a_solve_without_a_solution_is_not_answered(bags):
    packed(bags / 'runs' / 'none', room=-1.0)
    warehouse = Warehouse(Project(bags), bags / 'runs')
    assert warehouse.query("select status, answered from scenarios where scenario = 'none'").rows() == [('infeasible', False)]  # fmt: skip
    assert effects.answered(warehouse) == ['large', 'small']


def test_what_the_spec_has_whole_is_whole(bags):
    """A solver leaves a depot at -1e-15 open, and at 0.9999999, and a chart said so."""
    noise = pl.Series([0.9999999, -1.4e-15, 0.0, 0.5])
    changed(bags / 'runs' / 'small', 'answer/primal/take.parquet', lambda rows: rows.with_columns(value=noise))
    found = Warehouse(Project(bags), bags / 'runs').query("select value from take where run = 'small' order by item")
    assert [str(one) for one in found['value']] == ['1.0', '0.0', '0.0', '0.5'], 'and what is not nearly so stays'


def test_solves_that_are_cut_in_other_ways_are_drawn_together(bags):
    packed(bags / 'runs' / 'draws', sweep={'each': 'label', 'dim': 'draw'})
    project, folder = Project(bags), bags / 'runs'
    warehouse = Warehouse(project, folder)
    tile = Tile(title='t', show='worth * take', mark='bar', x='scenario', over={'draw': 'mean', 'item': 'sum'})
    drawn = aggregate.draw(warehouse, tile, {}, None).rows
    assert dict(drawn.select('scenario', 'value').iter_rows()) == {'draws': 15.0, 'large': 16.0, 'small': 12.0}
    found = entries.read(project, folder)
    assert next(one for one in found['entries'] if one.table == 'primal.take').dims == ['draw', 'item']
    assert [(one['name'], one['swept'], one['labels']) for one in found['dimensions']] == [
        ('draw', True, [1, 2]),
        ('item', False, ITEMS),
    ]
    apart = runs.compare(folder, 'small', 'draws')
    assert apart['objective'].height == 3, 'one solve and two, none of which is another'
    assert apart['sources']['room'].height == 3, 'and one room and two'


def test_a_rolling_horizon_has_what_each_window_decides_for_good(tmp_path: Path):
    archive = rolled(tmp_path / 'runs' / 'lots')
    looked = pl.concat([pl.read_parquet(file) for file in (archive / 'answer' / 'primal' / 'make').glob('*.parquet')])
    assert looked.height > 6, 'the windows overlap'
    warehouse = Warehouse(Project(tmp_path), tmp_path / 'runs')
    made = warehouse.query('select * exclude (run) from make order by week')
    assert (made.columns, made['week'].to_list()) == (['week', 'value'], [1, 2, 3, 4, 5, 6])
    decided = sps.scan_archive(archive).primal('make')
    decided = decided.collect() if isinstance(decided, pl.LazyFrame) else decided
    assert made['value'].to_list() == decided.sort('week')['value'].to_list(), 'as specsolve itself has it'
    assert check(Project(tmp_path), tmp_path / 'runs') == {}


def test_two_archives_are_compared_by_their_rows(sacks):
    found = runs.compare(sacks / 'runs', 'small', 'large')
    assert {name: rows.rows() for name, rows in found['sources'].items()} == {'room': [(5.0, 7.0)]}, (
        'and no other input'
    )
    assert (found['levers'], found['spec'], found['answered']) == ({}, [], (True, True))


def test_inputs_with_other_columns_have_no_row_in_common(bags):
    """Two models may use one name for tables that cannot be joined, which ended in an error of polars."""
    folder = bags / 'runs'
    shutil.copytree(folder / 'small', folder / 'numbered')
    changed(folder / 'numbered', 'sources/worth.parquet', lambda rows: rows.with_columns(item=pl.int_range(pl.len())))
    changed(folder / 'numbered', 'sources/item.parquet', lambda rows: rows.with_columns(item=pl.int_range(pl.len())))
    found = runs.compare(folder, 'small', 'numbered')['sources']
    assert {name: rows.height for name, rows in found.items()} == {'item': 8, 'worth': 8}, 'the four of each'


def test_an_archive_beside_the_scenarios_is_one_more_case(dispatch, tmp_path: Path):
    project, folder = dispatch({}), tmp_path / 'mine'
    run(project, 'base', runs=folder)
    (asked,) = runs.every(folder)
    shutil.copytree(folder / asked.run, folder / 'theirs')
    states = {one['scenario']: one['state'] for one in runs.status(project, folder)}
    assert states == {'base': 'current', 'impossible': 'unsolved', 'peak': 'unsolved', 'theirs': 'given'}
    assert Warehouse(project, folder).order == ['base', 'impossible', 'peak', 'theirs']
    against = 'title: Change\ntiles:\n  - {title: t, show: p, mark: bar, x: unit, color: scenario, over: {time: sum}, against: theirs}'
    assert check(write(project.root, {'dashboards/change.yaml': against}), folder) == {}


def test_a_run_that_specsolve_no_longer_reads_is_solved_again(dispatch, tmp_path: Path):
    project = dispatch({})
    first, _ = run(project, 'base', runs=tmp_path)
    (tmp_path / first.run / 'answer' / 'format.json').write_text('{"layout": 1}')
    states = {one['scenario']: one['state'] for one in runs.status(project, tmp_path)}
    assert (states['base'], states[first.run]) == ('unsolved', 'refused')
    again, solved = run(project, 'base', runs=tmp_path)
    assert (again.run, solved) == (first.run, True), 'the question is the same'
    assert runs.unread(tmp_path) == {}


def test_a_draft_has_the_archives_too(home, sacks):
    folder = home.root / 'runs'
    shutil.copytree(sacks / 'runs' / 'small', folder / 'theirs')
    draft = drafts.start(home, folder, 'other')
    assert 'theirs' in [one.run for one in runs.every(draft.runs)]
    drafts.drop(home, draft, lost=True)
    assert (folder / 'theirs' / 'spec.yaml').is_file(), 'and dropping the draft leaves the project its own'


def test_an_archive_that_is_put_in_the_place_of_another_is_worked_out_again(bags):
    folder = bags / 'runs'
    sums = 'select sum(value) as n from maths."worth * take" join scenarios using (run) where scenario = \'small\''
    assert Warehouse(Project(bags), folder).query(sums)['n'].to_list() == [12.0]
    before = runs.state(folder)
    shutil.rmtree(folder / 'small')
    shutil.copytree(folder / 'large', folder / 'small')
    assert runs.state(folder) != before
    assert Warehouse(Project(bags), folder).query(sums)['n'].to_list() == [16.0]


def test_what_is_worked_out_is_kept_beside_the_archives(bags):
    Warehouse(Project(bags), bags / 'runs').query('from maths."worth * take"')
    assert (bags / 'runs' / maths.KEPT / 'small').is_dir()
    assert {one.run for one in runs.every(bags / 'runs')} == {'large', 'small'}, 'and is no archive itself'
