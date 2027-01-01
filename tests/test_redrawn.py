"""A changed dashboard is drawn as it was beside what it is, tile by tile."""

from pathlib import Path
from typing import Any

import pytest
from conftest import ask, git, only, write

from workbench import Project, ProjectError, changes, dashboards, redrawn, solve

DASHBOARD = """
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
    'dashboards/units.yaml': DASHBOARD,
    'views/bill.sql': 'select scenario, sum(objective) as cost from records group by all',
    'views/dear.sql': 'select scenario, cost from bill where cost > 0',
}
PEAK = {'scenario': ['peak']}


@pytest.fixture
def solved(dispatch, tmp_path: Path) -> Project:
    """The dispatch project with a dashboard, solved and committed."""
    project = ask(dispatch(FILES).root, impossible=None)
    git(tmp_path, 'init', '-b', 'main')
    git(tmp_path, 'add', 'dispatch', '.gitignore')
    git(tmp_path, 'commit', '-m', 'start')
    for scenario in ('base', 'peak'):
        solve(project, only(scenario), runs=project.root / 'runs')
    return project


def change(project: Project, files: dict[str, str | None], name: str = 'units', chosen: Any = None) -> dict[str, Any]:
    """What *files* make of the dashboard *name*, which the changes have among theirs."""
    project = write(project.root, files)
    runs = project.root / 'runs'
    assert name in changes.read(project, runs)['dashboards']
    return redrawn.read(project, runs, name, chosen or {}, commit=changes.commit_of(project.root, 'HEAD'))


def told(found: dict[str, Any]) -> list[tuple[str | None, str | None, list[str]]]:
    """The title of each changed tile, then and now, and what makes it so."""
    return [(*(one[side] and one[side]['title'] for side in ('before', 'now')), one['keys']) for one in found['tiles']]


def test_a_tile_that_is_written_otherwise_is_drawn_twice(solved):
    found = change(solved, {'dashboards/units.yaml': DASHBOARD.replace('mark: area', 'mark: bar, lines: [load]')})
    assert told(found) == [('Output', 'Output', ['mark', 'lines'])]
    assert (found['same'], found['moved'], found['keys'], found['other_results']) == (3, 0, [], False)
    before, now = found['tiles'][0]['before'], found['tiles'][0]['now']
    assert (before['mark'], now['mark']) == ('area', 'bar')
    assert before['rows'].equals(now['rows'])
    assert ('drawn_lines' in before, now['drawn_lines'][0]['rows'].height) == (False, 4)
    alone = dashboards.read(solved, 'units', {}, runs=solved.root / 'runs')
    assert found['labels'] == alone['labels'], 'in the colours that the dashboard has'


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
def test_a_tile_is_beside_the_one_it_was(solved, before: str, after: str, said: list):
    assert DASHBOARD.count(before) == 1
    found = change(solved, {'dashboards/units.yaml': DASHBOARD.replace(before, after)})
    assert told(found) == said
    assert found['keys'] == (['filters'] if 'filters' in before else [])


def test_a_tile_in_another_place_draws_what_it_did(solved):
    head, output, price, *rest = DASHBOARD.split('  - ')
    found = change(solved, {'dashboards/units.yaml': '  - '.join([head, price, output, *rest])})
    assert (found['tiles'], found['same'], found['moved']) == ([], 4, 1)
    wide = DASHBOARD.replace('title: Price,', 'title: Price, place: {width: 12},')
    found = change(solved, {'dashboards/units.yaml': wide})
    assert (found['tiles'], found['same'], found['moved']) == ([], 4, 1)
    fewer = DASHBOARD.replace('  - ' + output, '')
    found = change(solved, {'dashboards/units.yaml': fewer})
    assert (told(found), found['same'], found['moved']) == ([('Output', None, [])], 3, 0), 'the rest only follows'


def test_a_tile_changes_with_its_query_and_with_one_that_it_reads(solved):
    twice = 'select scenario, 2 * sum(objective) as cost from records group by all'
    found = change(solved, {'views/bill.sql': twice})
    assert told(found) == [('Bill', 'Bill', ['views/bill.sql'])]
    before, now = (found['tiles'][0][side]['rows'].sort('scenario')['cost'] for side in ('before', 'now'))
    assert now.to_list() == pytest.approx((2 * before).to_list())
    write(
        solved.root,
        {
            'views/bill.sql': FILES['views/bill.sql'],
            'dashboards/units.yaml': DASHBOARD.replace('view: bill', 'view: dear'),
        },
    )
    git(solved.root, 'add', '.')
    git(solved.root, 'commit', '-m', 'another view')
    assert told(change(solved, {'views/bill.sql': twice})) == [('Bill', 'Bill', ['views/bill.sql'])]


def test_each_side_is_over_the_results_of_its_time(solved):
    """And one that names what the model has no longer is still drawn as it was."""
    renamed = {
        'spec.yaml': (solved.root / 'spec.yaml').read_text().replace('p: {dims', 'output: {dims').replace('sum(p', 'sum(output'),
        'dashboards/units.yaml': DASHBOARD.replace('show: p,', 'show: output,'),
    }  # fmt: skip
    write(solved.root, renamed)
    project = ask(solved.root, peak={'demand': 1.2})
    found = change(project, {}, chosen=PEAK)
    before, now = found['tiles'][0]['before'], found['tiles'][0]['now']
    assert before['rows']['value'].sum() == pytest.approx(1.4 * 130)
    assert 'output' in now['problem'], 'it is not solved yet'
    assert found['tiles'][0]['keys'] == ['show'], 'and its filter is what it was'
    solve(project, only('peak'), runs=project.root / 'runs')
    found = change(project, {}, chosen=PEAK)
    before, now = found['tiles'][0]['before'], found['tiles'][0]['now']
    assert [side['rows']['value'].sum() for side in (before, now)] == pytest.approx([1.4 * 130, 1.2 * 130])
    assert (found['tiles'][0]['keys'], found['other_results']) == (['show'], True)


def test_a_dashboard_that_is_new_and_one_that_is_gone(solved):
    more = '{title: More, tiles: [{title: Output, show: p, mark: bar, x: scenario, over: {time: sum, unit: sum}}]}'
    found = change(solved, {'dashboards/more.yaml': more}, 'more')
    assert (told(found), found['title'], found['same']) == ([(None, 'Output', [])], 'More', 0)
    found = change(solved, {'dashboards/units.yaml': None})
    assert [one['now'] for one in found['tiles']] == [None] * 4
    assert (found['title'], found['keys'], found['same']) == ('Units', [], 0)
    with pytest.raises(ProjectError, match=r'dashboards/none\.yaml does not exist, and did not'):
        redrawn.read(Project(solved.root), solved.root / 'runs', 'none', {}, commit='HEAD')


def test_the_overview_was_there_before_its_file(solved):
    found = change(solved, {'dashboards/overview.yaml': f'compare: scenario\n{DASHBOARD}'}, 'overview')
    assert told(found)[-2:] == [('Key figures', None, []), ('What makes the difference', None, [])]
    assert found['keys'] == ['title', 'description']


def test_a_dashboard_that_could_not_be_read_says_so(solved):
    write(solved.root, {'dashboards/units.yaml': DASHBOARD.replace('show: p', 'shows: p')})
    git(solved.root, 'add', '.')
    git(solved.root, 'commit', '-m', 'a mistake')
    found = change(solved, {'dashboards/units.yaml': DASHBOARD})
    assert found['unread'].startswith('dashboards/units.yaml: tiles.0.shows')
    assert [one['before'] for one in found['tiles']] == [None] * 4


def test_what_draws_nothing_reaches_no_dashboard(solved):
    write(solved.root, {'views/other.sql': 'select 1 as one'})
    ask(solved.root, peak={'demand': 1.2})
    assert changes.read(Project(solved.root), solved.root / 'runs')['dashboards'] == []
