"""What of a model fits an argument of a solve."""

from pathlib import Path

import pytest
from conftest import DISPATCH, added

from workbench import Project, ProjectError, runs, solve, source
from workbench.check import check
from workbench.solving import choices

#: What each unit makes in an hour is no more than the ramp above what it made in the hour before, and so the last hour is handed on.
RAMP = added("""
    parameters: {made: {dims: [scenario, unit]}, ramp: {dims: []}}
    constraints:
      first: {dims: [scenario, time, unit], where: "position(time) == 0", expression: "p <= made + ramp"}
      later: {dims: [scenario, time, unit], expression: "p <= shift(p, along=time, offset=1) + ramp"}
""") | {
    'sources/made.sql': 'select scenario, unit, 40 as value from raw.scenario cross join raw.units',
    'sources/ramp.sql': 'select 40 as value',
}
WINDOWS = 'over: {each: window, dim: time, horizon: 1, lookahead: 0, carry: {made: p}}'


def chosen(project: Project, dim: str) -> dict:
    return next(one for one in choices(project) if one['name'] == dim)


def changed(before: str, after: str) -> dict[str, str]:
    assert before in DISPATCH['spec.yaml'], 'the text that is changed is there'
    return {'spec.yaml': DISPATCH['spec.yaml'].replace(before, after)}


def test_a_dimension_is_solved_in_windows_where_nothing_ties_it_together(dispatch):
    time = chosen(dispatch({}), 'time')
    assert (time['ordered'], time['tied'], time['ahead'], len(time['labels'])) == (True, None, 0, 2)
    tied = changed('dims: [scenario, time], expression: "sum(p, over=unit) == load"', 'dims: [scenario], expression: "sum(p, over=[time, unit]) == sum(load, over=time)"')  # fmt: skip
    assert "constraint 'balance' sums over time" in chosen(dispatch(tied), 'time')['tied']


def test_a_window_looks_as_far_ahead_as_the_model_does(dispatch):
    rows = added('constraints: {next: {dims: [scenario, time, unit], expression: "p <= shift(p, along=time, offset=-1) + 9"}}')  # fmt: skip
    project = dispatch(rows | {'solve.yaml': 'over: {each: window, dim: time, horizon: 1, lookahead: 0}'})
    assert chosen(project, 'time')['ahead'] == 1
    assert check(project, project.root / 'runs') == [
        "solve.yaml: over: lookahead: the model reads 1 ahead along 'time', so it is 1 or more"
    ]


def test_what_a_window_carries_has_the_dimensions_of_the_parameter(dispatch, tmp_path: Path):
    project = dispatch(RAMP | {'solve.yaml': WINDOWS})
    assert chosen(project, 'time')['carries'] == {'made': ['p']}
    assert chosen(project, 'scenario')['carries'] == {}, 'there the last hour would be left to choose'
    assert check(project, tmp_path / 'runs') == []
    assert solve(project, runs=tmp_path / 'runs')[0].status == 'infeasible', 'one scenario asks for too much'
    assert solve(project, {'scenario': ['base']}, runs=tmp_path / 'runs')[0].status == 'optimal'


@pytest.mark.parametrize('start', ['previous', None])
def test_a_slice_starts_from_the_one_before_or_from_nothing(dispatch, tmp_path: Path, start: str | None, monkeypatch):
    import specsolve

    asked = []
    solve_over = specsolve.solve_over
    monkeypatch.setattr(specsolve, 'solve_over', lambda *a, **how: asked.append(how['start']) or solve_over(*a, **how))
    project = dispatch({'solve.yaml': f'{WINDOWS.replace(", carry: {made: p}", "")}\nstart: {start or "null"}'})
    solve(project, {'scenario': ['base']}, runs=tmp_path / 'runs')
    assert asked == [start], 'as solve.yaml says'


@pytest.mark.parametrize(
    ('added_to', 'first'),
    [
        pytest.param({}, ['scenario'], id='nothing ties two scenarios'),
        pytest.param(added('constraints: {all: {dims: [time], expression: "sum(p, over=[scenario, unit]) <= 900"}}'), [], id='a rule adds them up'),
        pytest.param(added('variables: {built: {dims: [unit]}}'), [], id='a decision is shared by all of them'),
    ],
)  # fmt: skip
def test_a_dimension_stands_apart_where_the_model_ties_no_two_of_its_labels(dispatch, added_to: dict, first: list[str]):
    assert [one['name'] for one in choices(dispatch(added_to)) if one['apart']] == first


def test_those_that_stand_apart_come_first_and_then_those_with_an_order():
    projects = Path(__file__).parent.parent / 'projects'
    found = {name: [(one['name'], one['apart']) for one in choices(Project(projects / name))] for name in ('pathway', 'regions')}  # fmt: skip
    assert found == {
        'pathway': [('scenario', True), ('year', False), ('day', False), ('hour', False), ('generator', False)],
        'regions': [('scenario', True), ('bus', True), ('snapshot', False), ('tech', False)],
    }, 'no line joins two buses, the year is what a solve goes along, and the rest is as the spec has it'


#: Three days with a time every eight hours.
DAYS = {
    'sources/time.sql': "select unnest(range(timestamp '2030-01-01', timestamp '2030-01-04', interval 8 hour)) as time order by time",
    'sources/load.sql': """
        select scenario, time, 10 as value from raw.scenario
        cross join (select unnest(range(timestamp '2030-01-01', timestamp '2030-01-04', interval 8 hour)) as time)
    """,
}
FIRST, NOON, LAST = '2030-01-01 00:00:00', '2030-01-02 08:00:00', '2030-01-03 16:00:00'


@pytest.mark.parametrize(
    ('typed', 'written', 'many'),
    [
        pytest.param(f'{FIRST}..{NOON}', [f'{FIRST}..{NOON}'], 5, id='both ends are in it'),
        pytest.param('2030-01-02..2030-01-03', ['2030-01-02..2030-01-03'], 6, id='a day is all of its times'),
        pytest.param('2030-01-02', ['2030-01-02'], 3, id='a day alone'),
        pytest.param(f'{NOON}..{NOON}', [NOON], 1, id='one label'),
        pytest.param(f'{FIRST},{NOON},2030-01-02 00:00:00', [FIRST, '2030-01-02 00:00:00', NOON], 3, id='two neighbours are two labels'),
        pytest.param(f'{LAST},2030-01-01', ['2030-01-01', LAST], 4, id='a day and a label'),
    ],
)  # fmt: skip
def test_a_part_of_an_ordered_dimension_is_from_one_label_to_another(
    dispatch, typed: str, written: list[str], many: int
):
    project = dispatch(DAYS)
    question = runs.ask(project, runs.selected([f'time={typed}']))
    assert (question.select, question.sources['time'].height) == ({'time': written}, many)
    assert runs.ask(project, question.select).name == question.name, 'and what is written down asks the same'


@pytest.mark.parametrize(
    ('typed', 'told'),
    [
        pytest.param('2030-01-02..2030-01-01', 'time=2030-01-02..2030-01-01 ends before it begins', id='the wrong way round'),
        pytest.param('2030-01-01..2030-02-01', "There is no time '2030-02-01'", id='a day without a time'),
        pytest.param('2030-01-0..2030-01-02', "There is no time '2030-01-0'", id='half a day'),
    ],
)  # fmt: skip
def test_a_stretch_has_two_ends_that_there_are(dispatch, typed: str, told: str):
    with pytest.raises(ProjectError, match=told):
        runs.ask(dispatch(DAYS), runs.selected([f'time={typed}']))


def test_labels_without_an_order_are_written_one_by_one(dispatch):
    project = dispatch({})
    spec, sources = project.spec, runs.sources_of(project)
    assert source.shortened(spec, sources, 'scenario', ['base..peak']) == ['base', 'impossible', 'peak'], 'every one, by its name'  # fmt: skip


def test_what_is_compared_is_named_label_by_label(dispatch, tmp_path: Path):
    project = dispatch(DAYS | {'dashboards/overview.yaml': 'compare: time\n'})
    solve(project, {'time': ['2030-01-02'], 'scenario': ['base']}, runs=tmp_path / 'runs')
    day = [f'2030-01-02 {hour}:00:00' for hour in ('00', '08', '16')]
    assert [*runs.cases(project, tmp_path / 'runs')] == [f'{hour} scenario=base' for hour in day], 'a case for each'
    assert runs.checked(project, {'time': ['2030-01-02']}) == {'time': day}, (
        'so a page can tell which of them is solved'
    )


def test_what_a_solve_goes_along_is_there_with_one_label_too(dispatch):
    project = dispatch(
        {
            'sources/time.sql': "select timestamp '2030-01-01' as time order by time",
            'solve.yaml': 'over: {each: window, dim: time, horizon: 1, lookahead: 0}',
        }
    )
    assert chosen(project, 'time')['labels'] == ['2030-01-01 00:00:00'], (
        'as its line in the page is the place to take it back'
    )
