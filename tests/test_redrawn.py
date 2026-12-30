"""A changed dashboard is drawn as it was beside what it is, tile by tile."""

from pathlib import Path
from typing import Any

import pytest
from conftest import git, write

from workbench import Project, ProjectError, changes, dashboards, redrawn, run

BOARD = """
title: Units
filters: {scenario: many}
tiles:
  - {title: Output, show: p, mark: area, x: time, color: unit, facet: scenario}
  - {title: Price, show: dual.balance, mark: line, x: time, color: scenario}
  - {title: Bill, view: bill, mark: bar, x: cost, y: scenario}
  - {text: Why it is so.}
"""
FILES = {
    '../.gitignore': 'runs/\n',
    'dashboards/units.yaml': BOARD,
    'views/bill.sql': 'select scenario, sum(objective) as cost from scenarios join solves using (run) group by all',
    'views/dear.sql': 'select scenario, cost from bill where cost > 0',
    'scenarios/impossible.yaml': None,
}
PEAK = {'scenario': ['peak']}


@pytest.fixture
def boards(dispatch, tmp_path: Path) -> Project:
    """The dispatch project with a dashboard, solved and committed."""
    project = dispatch(FILES)
    git(tmp_path, 'init', '-b', 'main')
    git(tmp_path, 'add', 'dispatch', '.gitignore')
    git(tmp_path, 'commit', '-m', 'start')
    for scenario in project.scenarios:
        run(project, scenario, runs=project.root / 'runs')
    return project


def change(project: Project, files: dict[str, str | None], name: str = 'units', chosen: Any = None) -> dict[str, Any]:
    """What *files* make of the dashboard *name*, which the changes have among theirs."""
    project = write(project.root, files)
    runs = project.root / 'runs'
    assert name in changes.read(project, runs)['boards']
    return redrawn.read(project, runs, name, chosen or {}, commit=changes.compared(project.root, 'HEAD'))


def told(found: dict[str, Any]) -> list[tuple[str | None, str | None, list[str]]]:
    """The title of each changed tile, then and now, and what makes it so."""
    return [(*(one[side] and one[side]['title'] for side in ('was', 'now')), one['by']) for one in found['tiles']]


def test_a_tile_that_is_written_otherwise_is_drawn_twice(boards):
    found = change(boards, {'dashboards/units.yaml': BOARD.replace('mark: area', 'mark: bar, lines: [load]')})
    assert told(found) == [('Output', 'Output', ['mark', 'lines'])]
    assert (found['same'], found['moved'], found['by'], found['apart']) == (3, 0, [], False)
    was, now = found['tiles'][0]['was'], found['tiles'][0]['now']
    assert (was['mark'], now['mark']) == ('area', 'bar')
    assert was['rows'].equals(now['rows'])
    assert ('crossed' in was, now['crossed'][0]['rows'].height) == (False, 4)
    alone = dashboards.read(boards, 'units', {}, runs=boards.root / 'runs')
    assert found['labels'] == alone['labels'], 'in the colours that the board has'


@pytest.mark.parametrize(
    ('before', 'after', 'said'),
    [
        pytest.param('title: Output', 'title: What runs', [('Output', 'What runs', ['title'])], id='another title'),
        pytest.param('title: Output, show: p, mark: area', 'title: Runs, show: p, mark: bar', [('Output', 'Runs', ['title', 'mark'])], id='another title and mark'),
        pytest.param('title: Output, show: p, mark: area, x: time, color: unit', 'title: Output, show: size, mark: bar, x: unit', [('Output', 'Output', ['show', 'mark', 'x', 'color'])], id='another entry of the same title'),
        pytest.param('  - {text: Why it is so.}\n', '', [('', None, [])], id='a text is removed'),
        pytest.param('Why it is so.', 'Because.', [('', '', ['text'])], id='a text is another one'),
        pytest.param('  - {text', '  - {title: Load, show: load, mark: line, x: time, color: scenario}\n  - {text', [(None, 'Load', [])], id='one more'),
        pytest.param('filters: {scenario: many}', 'filters: {scenario: many, unit: many}', [('Output', 'Output', ['filters'])], id='a filter of one tile'),
    ],
)  # fmt: skip
def test_a_tile_is_beside_the_one_it_was(boards, before: str, after: str, said: list):
    assert BOARD.count(before) == 1
    found = change(boards, {'dashboards/units.yaml': BOARD.replace(before, after)})
    assert told(found) == said
    assert found['by'] == (['filters'] if 'filters' in before else [])


def test_a_tile_in_another_place_draws_what_it_did(boards):
    head, output, price, *rest = BOARD.split('  - ')
    found = change(boards, {'dashboards/units.yaml': '  - '.join([head, price, output, *rest])})
    assert (found['tiles'], found['same'], found['moved']) == ([], 4, 1)
    wide = BOARD.replace('title: Price,', 'title: Price, place: {width: 12},')
    found = change(boards, {'dashboards/units.yaml': wide})
    assert (found['tiles'], found['same'], found['moved']) == ([], 4, 1)
    fewer = BOARD.replace('  - ' + output, '')
    found = change(boards, {'dashboards/units.yaml': fewer})
    assert (told(found), found['same'], found['moved']) == ([('Output', None, [])], 3, 0), 'the rest only follows'


def test_a_tile_changes_with_its_query_and_with_one_that_it_reads(boards):
    twice = 'select scenario, 2 * sum(objective) as cost from scenarios join solves using (run) group by all'
    found = change(boards, {'views/bill.sql': twice})
    assert told(found) == [('Bill', 'Bill', ['views/bill.sql'])]
    was, now = (found['tiles'][0][side]['rows'].sort('scenario')['cost'] for side in ('was', 'now'))
    assert now.to_list() == pytest.approx((2 * was).to_list())
    write(
        boards.root,
        {'views/bill.sql': FILES['views/bill.sql'], 'dashboards/units.yaml': BOARD.replace('view: bill', 'view: dear')},
    )
    git(boards.root, 'add', '.')
    git(boards.root, 'commit', '-m', 'another view')
    assert told(change(boards, {'views/bill.sql': twice})) == [('Bill', 'Bill', ['views/bill.sql'])]


def test_each_side_is_over_the_results_of_its_time(boards):
    """And one that names what the model has no longer is still drawn as it was."""
    renamed = {
        'model.yaml': (boards.root / 'model.yaml').read_text().replace('p: {dims', 'output: {dims').replace('sum(p', 'sum(output'),
        'dashboards/units.yaml': BOARD.replace('show: p,', 'show: output,'),
        'scenarios/peak.yaml': 'levers: {demand: 1.2}',
    }  # fmt: skip
    project = write(boards.root, renamed)
    found = change(project, {}, chosen=PEAK)
    was, now = found['tiles'][0]['was'], found['tiles'][0]['now']
    assert was['rows']['value'].sum() == pytest.approx(1.4 * 130)
    assert 'output' in now['problem'], 'it is not solved yet'
    assert found['tiles'][0]['by'] == ['show'], 'and its filter is what it was'
    run(project, 'peak', runs=project.root / 'runs')
    found = change(project, {}, chosen=PEAK)
    was, now = found['tiles'][0]['was'], found['tiles'][0]['now']
    assert [side['rows']['value'].sum() for side in (was, now)] == pytest.approx([1.4 * 130, 1.2 * 130])
    assert (found['tiles'][0]['by'], found['apart']) == (['show'], True)


def test_a_board_that_is_new_and_one_that_is_gone(boards):
    more = '{title: More, tiles: [{title: Output, show: p, mark: bar, x: scenario, over: {time: sum, unit: sum}}]}'
    found = change(boards, {'dashboards/more.yaml': more}, 'more')
    assert (told(found), found['title'], found['same']) == ([(None, 'Output', [])], 'More', 0)
    found = change(boards, {'dashboards/units.yaml': None})
    assert [one['now'] for one in found['tiles']] == [None] * 4
    assert (found['title'], found['by'], found['same']) == ('Units', [], 0)
    with pytest.raises(ProjectError, match=r'dashboards/none\.yaml does not exist, and did not'):
        redrawn.read(Project(boards.root), boards.root / 'runs', 'none', {}, commit='HEAD')


def test_the_overview_was_there_before_its_file(boards):
    found = change(boards, {'dashboards/overview.yaml': BOARD}, 'overview')
    assert told(found)[-2:] == [('Key figures', None, []), ('What makes the difference', None, [])]
    assert found['by'] == ['title', 'description']


def test_a_board_that_could_not_be_read_says_so(boards):
    write(boards.root, {'dashboards/units.yaml': BOARD.replace('show: p', 'shows: p')})
    git(boards.root, 'add', '.')
    git(boards.root, 'commit', '-m', 'a mistake')
    found = change(boards, {'dashboards/units.yaml': BOARD})
    assert found['unread'].startswith('dashboards/units.yaml: tiles.0.shows')
    assert [one['was'] for one in found['tiles']] == [None] * 4


def test_what_draws_nothing_reaches_no_board(boards):
    write(boards.root, {'scenarios/peak.yaml': 'levers: {demand: 1.2}', 'views/other.sql': 'select 1 as one'})
    assert changes.read(Project(boards.root), boards.root / 'runs')['boards'] == []
