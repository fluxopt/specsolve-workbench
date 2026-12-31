"""What of a model fits an argument of a solve."""

from pathlib import Path

import pytest
from conftest import DISPATCH, added

from workbench import Project, solve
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
    assert (time['ordered'], time['tied'], time['ahead'], time['count']) == (True, None, 0, 2)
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
