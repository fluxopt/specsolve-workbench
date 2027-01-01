"""An archive of specsolve from anywhere is a case by the name of its folder, and a folder of them is a project."""

import json
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest
import specsolve as sps
from conftest import added, only, serving, taken, write
from polars.testing import assert_frame_equal

from workbench import Project, ProjectError, aggregate, computed, dashboards, differences, drafts, entries, runs, solve
from workbench.check import check
from workbench.project import Tile
from workbench.warehouse import Warehouse

#: What to take along, which is no energy model and has whole numbers in its answer.
SACK: dict[str, Any] = {
    'dimensions': {'item': {'dtype': 'str'}},
    'parameters': {'worth': {'dims': ['item']}, 'size': {'dims': ['item']}, 'room': {'dims': []}},
    'variables': {'take': {'dims': ['item'], 'domain': 'binary'}},
    'constraints': {'fit': {'dims': [], 'expression': 'sum(size * take) <= room'}},
    'objective': {'sense': 'maximize', 'expression': 'sum(worth * take)'},
}
#: The same for a sack at each draw of its room.
DRAWN: dict[str, Any] = SACK | {
    'dimensions': {'item': {'dtype': 'str'}, 'draw': {'dtype': 'int'}},
    'parameters': SACK['parameters'] | {'room': {'dims': ['draw']}},
    'variables': {'take': {'dims': ['draw', 'item'], 'domain': 'binary'}},
    'constraints': {'fit': {'dims': ['draw'], 'expression': 'sum(size * take, over=item) <= room'}},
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


def packed(archive: Path, room: float = 5.0, spec: dict[str, Any] = SACK) -> Path:
    """The sack with *room*, solved into *archive*."""
    sps.solve(spec, sack(room), archive=archive)
    return archive


def sack(room: Any) -> dict[str, Any]:
    worth, size = over('item', ITEMS, [3.0, 4.0, 2.0, 9.0]), over('item', ITEMS, [1.0, 2.0, 1.0, 4.0])
    return {'item': pl.DataFrame({'item': ITEMS}), 'worth': worth, 'size': size, 'room': room}


def drawn(archive: Path, *, together: bool) -> None:
    """The sack at two draws of its room, solved into *archive* as one, or each on its own."""
    sources = sack(over('draw', [1, 2], [5.0, 8.0])) | {'draw': pl.DataFrame({'draw': [1, 2]})}
    if together:
        sps.solve(DRAWN, sources, archive=archive)
    else:
        sps.solve_over(DRAWN, sources, {'each': 'label', 'dim': 'draw'}, archive=archive)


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
    assert [(one['case'], one['status'], one['state']) for one in runs.states(project, folder)] == [
        ('large', 'optimal', 'imported'),
        ('small', 'optimal', 'imported'),
    ], 'each by the name of its folder'
    warehouse = Warehouse(project, folder)
    assert warehouse.query('select run, sum(value) as n from take group by all order by all').rows() == [
        ('large', 3.0),
        ('small', 2.0),
    ]  # fmt: skip
    assert differences.figures(warehouse).rows() == [('large', 16.0), ('small', 12.0)]
    assert check(project, folder) == []
    found = {one.table: one for one in entries.read(project, folder)['entries']}
    assert (found['primal.take'].dims, found['source.worth'].file) == (['item'], None)
    assert entries.expression(project, folder, 'sum(size * take)').uses == ['source.size', 'primal.take']


def test_a_server_shows_an_archive_as_soon_as_it_is_there(bags):
    with serving(bags, bags / 'runs') as client:
        assert client.get('/api/figures').json()['rows'] == [
            {'run': 'large', 'objective': 16.0},
            {'run': 'small', 'objective': 12.0},
        ]
        packed(bags / 'runs' / 'tiny', room=1.0)
        assert [one['run'] for one in client.get('/api/figures').json()['rows']] == ['large', 'small', 'tiny']
        assert {one['run']: one['imported'] for one in client.get('/api/cases').json()} == dict.fromkeys(
            ['large', 'small', 'tiny'], True
        )
        assert 'take' in client.get('/api/model/tiny').json()['yaml'], 'the spec that it was solved with'
        about = client.get('/api/project').json()
        assert (about['compared'], about['solves']) == ('run', False), (
            'the runs are what is beside each other, and nothing can be solved'
        )


def test_a_dashboard_is_drawn_over_archives_and_held_to_them(bags):
    tile = '{{title: One, show: {show}, mark: bar, x: item, color: run}}'
    dashboard = 'title: Sack\ntiles:\n  - ' + tile.format(show='worth * take')
    project = write(bags, {'dashboards/sack.yaml': dashboard, 'units.yaml': 'worth: EUR\ntake: 1'})
    assert check(project, bags / 'runs') == []
    (one,) = dashboards.read(project, 'sack', {}, runs=bags / 'runs')['tiles']
    assert (one['derived_unit'], one['rows']['value'].sum()) == ('EUR', 28.0)
    write(bags, {'dashboards/sack.yaml': dashboard.replace('worth *', 'wort *'), 'units.yaml': 'wort: EUR'})
    (problem,) = check(Project(bags), bags / 'runs')
    assert problem.startswith('dashboards/sack.yaml: tiles.0: show: ') and "'wort' not found" in problem
    write(bags, {'dashboards/sack.yaml': dashboard})
    assert check(Project(bags), bags / 'runs') == ["units.yaml: no spec has 'wort'"]


def test_what_one_of_several_models_lacks_is_no_problem(bags):
    rolled(bags / 'runs' / 'lots')
    dashboard = 'title: Both\ntiles:\n  - {title: Made, show: make, mark: bar, x: week, color: run}'
    assert check(write(bags, {'dashboards/both.yaml': dashboard}), bags / 'runs') == []


def test_the_labels_that_have_a_colour_are_those_of_any_archive(bags):
    drawn(bags / 'runs' / 'drawn', together=False)
    project = write(bags, {'colors.yaml': 'run: {small: blue}\nitem: {rope: teal}\ndraw: {1: red}'})
    assert check(project, bags / 'runs') == [], 'one alone has draws'
    wrong = write(bags, {'colors.yaml': 'run: {tiny: blue}\nitem: {rpe: teal}\ndrw: {1: red}'})
    *labels, dims = check(wrong, bags / 'runs')
    assert dims.startswith("colors.yaml: there is no dimension 'drw'")
    assert labels == [
        "colors.yaml: run: there is no 'tiny'. There are: drawn, large, small",
        "colors.yaml: item: there is no 'rpe'. There are: book, lamp, rope, tent",
    ]


@pytest.mark.parametrize('kinds', [('datetime', 'str'), ('str', 'datetime')], ids=['before text', 'after text'])
def test_a_part_of_a_time_in_one_of_several_archives_can_have_a_colour(tmp_path: Path, kinds: tuple[str, str]):
    days = pl.Series('day', [datetime(2030, 1, 1), datetime(2030, 2, 1)])
    for name, kind in zip(('a', 'b'), kinds, strict=True):
        spec = {
            'dimensions': {'day': {'dtype': kind}},
            'parameters': {'load': {'dims': ['day']}},
            'variables': {'made': {'dims': ['day'], 'bounds': {'lower': 'load'}}},
            'objective': {'sense': 'minimize', 'expression': 'sum(made)'},
        }
        own = days if kind == 'datetime' else days.cast(pl.String)
        sources = {'day': own.to_frame(), 'load': over('day', own.to_list(), [1.0, 2.0])}
        sps.solve(spec, sources, archive=tmp_path / 'runs' / name)
    assert check(write(tmp_path, {'colors.yaml': 'day.month: {Jan: blue}'}), tmp_path / 'runs') == []


def test_a_folder_with_no_run_says_how_to_have_one(tmp_path: Path):
    (tmp_path / 'runs').mkdir()
    says = 'has no run yet. Solve one with workbench solve, or put an archive of specsolve there'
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
    spec = json.loads(json.dumps(SACK).replace('item', 'Run'))
    worth, size = (over('Run', ['a'], [value]) for value in (3.0, 1.0))
    sources = {'Run': pl.DataFrame({'Run': ['a']}), 'worth': worth, 'size': size, 'room': 5.0}
    sps.solve(spec, sources, archive=named)
    found = runs.unread(bags / 'runs')
    assert 'in layout 1 and this package reads layout' in found['old']
    assert "holds no 'record.parquet'" in found['torn']
    assert "dimension 'Run' has the name of the column that tells one run from another" in found['named']
    assert {one.run for one in runs.every(bags / 'runs')} == {'large', 'small'}, 'and the others are there'
    refused = [one for one in runs.states(Project(bags), bags / 'runs') if one['state'] == 'refused']
    assert [(one['case'], one['problems']) for one in refused] == [*((name, [why]) for name, why in found.items())]


def test_a_model_with_a_dimension_that_tells_runs_apart_cannot_be_asked(dispatch):
    project = dispatch(added('dimensions: {run: {dtype: int}}'))
    with pytest.raises(ProjectError, match=r"spec\.yaml: dimension 'run' has the name of the column"):
        runs.ask(project)


def test_an_archive_is_read_where_a_link_leads(sacks, tmp_path: Path):
    (tmp_path / 'runs').mkdir()
    (tmp_path / 'runs' / 'linked').symlink_to(sacks / 'runs' / 'small')
    warehouse = Warehouse(Project(tmp_path), tmp_path / 'runs')
    assert warehouse.query('select sum(value) as n from take')['n'].to_list() == [2.0]
    assert warehouse.query('from evaluate."sum(size * take)"')['run'].to_list() == ['linked']


def test_a_solve_that_was_stopped_with_a_solution_is_answered(bags):
    """A run counted only where every solve was optimal, so one that hit a limit was in no chart."""
    changed(bags / 'runs' / 'small', 'answer/record.parquet', lambda rows: rows.with_columns(termination_condition=pl.lit('time_limit')))  # fmt: skip
    warehouse = Warehouse(Project(bags), bags / 'runs')
    assert warehouse.query('select status, answered from cases order by all').rows() == [
        ('optimal', True),
        ('time_limit', True),
    ]
    assert differences.answered(warehouse) == ['large', 'small']


def test_a_solve_without_a_solution_is_not_answered(bags):
    packed(bags / 'runs' / 'none', room=-1.0)
    warehouse = Warehouse(Project(bags), bags / 'runs')
    assert warehouse.query("select status, answered from cases where run = 'none'").rows() == [('infeasible', False)]  # fmt: skip
    assert differences.answered(warehouse) == ['large', 'small']


def test_what_the_spec_has_whole_is_whole(bags):
    """A solver leaves a depot at -1e-15 open, and at 0.9999999, and a chart said so."""
    noise = pl.Series([0.9999999, -1.4e-15, 0.0, 0.5])
    changed(bags / 'runs' / 'small', 'answer/primal/take.parquet', lambda rows: rows.with_columns(value=noise))
    found = Warehouse(Project(bags), bags / 'runs').query("select value from take where run = 'small' order by item")
    assert [str(one) for one in found['value']] == ['1.0', '0.0', '0.0', '0.5'], 'and what is not nearly so stays'


def test_solves_that_are_cut_in_other_ways_are_drawn_together(bags):
    drawn(bags / 'runs' / 'draws', together=False)
    project, folder = Project(bags), bags / 'runs'
    warehouse = Warehouse(project, folder)
    tile = Tile(title='t', show='worth * take', mark='bar', x='run', over={'draw': 'mean', 'item': 'sum'})
    rows = aggregate.draw(warehouse, tile, {}, None).rows
    assert dict(rows.select('run', 'value').iter_rows()) == {'draws': 15.0, 'large': 16.0, 'small': 12.0}
    found = entries.read(project, folder)
    assert next(one for one in found['entries'] if one.table == 'primal.take').dims == ['draw', 'item']
    assert [(one['name'], one['is_axis'], one['labels']) for one in found['dimensions']] == [
        ('item', False, ITEMS),
        ('draw', True, [1, 2]),
    ]
    apart = differences.compare(project, folder, 'small', 'draws')
    assert apart['records'].height == 3, 'one solve and two, none of which is another'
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
    assert check(Project(tmp_path), tmp_path / 'runs') == []


def test_two_archives_are_compared_by_their_rows(sacks):
    found = differences.compare(Project(sacks), sacks / 'runs', 'small', 'large')
    assert {name: rows.rows() for name, rows in found['sources'].items()} == {'room': [(5.0, 7.0)]}, (
        'and no other input'
    )
    assert (found['spec'], found['answered']) == ([], (True, True))


def test_inputs_with_other_columns_have_no_row_in_common(bags):
    """Two models may use one name for tables that cannot be joined, which ended in an error of polars."""
    folder = bags / 'runs'
    shutil.copytree(folder / 'small', folder / 'numbered')
    changed(folder / 'numbered', 'sources/worth.parquet', lambda rows: rows.with_columns(item=pl.int_range(pl.len())))
    changed(folder / 'numbered', 'sources/item.parquet', lambda rows: rows.with_columns(item=pl.int_range(pl.len())))
    found = differences.compare(Project(bags), folder, 'small', 'numbered')['sources']
    assert {name: rows.height for name, rows in found.items()} == {'item': 8, 'worth': 8}, 'the four of each'


def test_an_archive_beside_the_scenarios_is_more_cases(dispatch, tmp_path: Path):
    project, folder = dispatch({}), tmp_path / 'mine'
    asked, _ = solve(project, only('base'), runs=folder)
    packed(folder / 'sack')
    shutil.copytree(folder / asked.run, folder / 'theirs')
    states = {one['case']: one['state'] for one in runs.states(project, folder)}
    assert states == {
        'base': 'current', 'impossible': 'unsolved', 'peak': 'unsolved', 'sack': 'imported', 'theirs base': 'imported',
    }  # fmt: skip
    assert Warehouse(project, folder).order == ['base', 'impossible', 'peak', 'sack', 'theirs base']
    against = 'title: Change\ntiles:\n  - {title: t, show: p, mark: bar, x: unit, color: scenario, over: {time: sum}, against: theirs base}'
    assert check(write(project.root, {'dashboards/change.yaml': against}), folder) == []


@pytest.fixture(scope='module')
def draws(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The sack for two rooms, by a sweep in one archive, and with the room among the labels of its model in another."""
    folder = tmp_path_factory.mktemp('draws')
    drawn(folder / 'runs' / 'swept', together=False)
    drawn(folder / 'runs' / 'whole', together=True)
    return folder


def test_an_archive_has_a_case_per_label_of_what_is_compared(draws, tmp_path: Path):
    """An archive swept over scenarios was one case, and a model with a dimension of that name was refused."""
    shutil.copytree(draws, tmp_path / 'draws')
    project = write(tmp_path / 'draws', {'dashboards/overview.yaml': 'compare: draw'})
    folder = project.root / 'runs'
    found = runs.cases(project, folder)
    assert {name: (case.id, case.together) for name, case in found.items()} == {
        'swept 1': ('swept/1', 1), 'swept 2': ('swept/2', 1), 'whole 1': ('whole/1', 2), 'whole 2': ('whole/2', 2),
    }  # fmt: skip
    warehouse = Warehouse(project, folder)
    worth = warehouse.query(
        'select draw, sum(value) as n from evaluate."worth * take" group by all order by all'
    ).rows()
    assert worth == [('swept 1', 12.0), ('swept 2', 18.0), ('whole 1', 12.0), ('whole 2', 18.0)]
    solves = warehouse.query('select draw, objective from records order by all').rows()
    assert solves == [('swept 1', 12.0), ('swept 2', 18.0), ('whole 1', None), ('whole 2', None)], (
        'two that are solved as one have no objective each'
    )
    rooms = warehouse.query('select draw, value from source.room order by all').rows()
    assert rooms == [('swept 1', 5.0), ('swept 2', 8.0), ('whole 1', 5.0), ('whole 2', 8.0)]
    tile = Tile(title='t', show='take', mark='bar', x='item', color='draw', against='swept 1')
    moved = aggregate.draw(warehouse, tile, {}, None).rows
    assert moved.filter(pl.col('draw') == 'whole 1')['value'].to_list() == [0.0] * 4, (
        'solved in either way, it is the same'
    )
    assert check(project, folder) == []


def test_an_archive_with_a_label_of_its_own_has_a_case_by_that(draws, tmp_path: Path):
    shutil.copytree(draws / 'runs' / 'swept', tmp_path / 'runs' / 'swept')
    project = write(tmp_path, {'dashboards/overview.yaml': '{compare: draw, reference: "2"}'})
    assert Warehouse(project, tmp_path / 'runs').order == ['2', '1'], (
        'nothing else is called that, and the reference is first'
    )


def test_a_run_that_specsolve_no_longer_reads_is_solved_again(dispatch, tmp_path: Path):
    project, folder = dispatch({}), tmp_path / 'runs'
    first, _ = solve(project, only('base'), runs=folder)
    (folder / first.run / 'answer' / 'format.json').write_text('{"layout": 1}')
    states = {one['case']: one['state'] for one in runs.states(project, folder)}
    assert (states['base'], states[first.run]) == ('unsolved', 'refused')
    again, solved = solve(project, only('base'), runs=folder)
    assert (again.run, solved) == (first.run, True), 'the question is the same'
    assert runs.unread(folder) == {}


@pytest.mark.parametrize(
    ('make', 'variable'), [pytest.param(packed, 'take', id='one solve'), pytest.param(rolled, 'stock', id='windows')]
)
def test_the_spec_and_the_sources_of_an_archive_are_a_project(tmp_path: Path, make: Callable[[Path], Path], variable):
    """So whoever gets an archive can change its model and solve that."""
    project, folder = taken(make(tmp_path / 'theirs'), tmp_path / 'mine'), tmp_path / 'runs'
    assert check(project, folder) == []
    again, _ = solve(project, runs=folder)
    theirs, mine = (sps.read_archive(one).primal(variable) for one in (tmp_path / 'theirs', folder / again.run))
    assert_frame_equal(theirs, mine, check_row_order=False)
    assert again.made == {}, 'no query made them'


def test_a_draft_has_the_archives_too(home, sacks):
    folder = home.root / 'runs'
    shutil.copytree(sacks / 'runs' / 'small', folder / 'theirs')
    draft = drafts.start(home, folder, 'other')
    assert 'theirs' in [one.run for one in runs.every(draft.runs)]
    drafts.drop(home, draft, lost=True)
    assert (folder / 'theirs' / 'spec.yaml').is_file(), 'and dropping the draft leaves the project its own'


def test_an_archive_that_is_put_in_the_place_of_another_is_evaluated_again(bags):
    folder = bags / 'runs'
    sums = 'select sum(value) as n from evaluate."worth * take" where run = \'small\''
    assert Warehouse(Project(bags), folder).query(sums)['n'].to_list() == [12.0]
    before = runs.fingerprint(folder)
    shutil.rmtree(folder / 'small')
    shutil.copytree(folder / 'large', folder / 'small')
    assert runs.fingerprint(folder) != before
    assert Warehouse(Project(bags), folder).query(sums)['n'].to_list() == [16.0]


def test_what_is_evaluated_is_kept_beside_the_archives(bags):
    Warehouse(Project(bags), bags / 'runs').query('from evaluate."worth * take"')
    assert (bags / 'runs' / computed.FOLDER / 'small').is_dir()
    assert {one.run for one in runs.every(bags / 'runs')} == {'large', 'small'}, 'and is no archive itself'
