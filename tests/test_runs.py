"""A run is named by its question, so the same question is one run however it was asked."""

import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import polars as pl
import pytest
from conftest import DISPATCH, ask, only
from polars.testing import assert_frame_equal
from specsolve.errors import SpecsolveError

from workbench import ProjectError, compare, entries, query, runs, solve
from workbench.check import check
from workbench.project import whole


def test_a_question_asked_again_is_read_back(dispatch, tmp_path: Path):
    project = dispatch({})
    first, solved = solve(project, only('base'), runs=tmp_path / 'runs')
    archive = tmp_path / 'runs' / first.run / 'answer' / 'record.parquet'
    written = archive.stat().st_mtime_ns
    again, solved_again = solve(project, only('base'), runs=tmp_path / 'runs')
    assert (solved, solved_again, again.run) == (True, False, first.run)
    assert archive.stat().st_mtime_ns == written, 'the archive is left as it was'


def test_two_selections_with_one_question_are_one_run(dispatch, tmp_path: Path):
    """Both units are all there are, so leaving none out and naming both ask the same."""
    project, folder = dispatch({}), tmp_path / 'runs'
    first, _ = solve(project, only('base'), runs=folder)
    named, solved_now = solve(project, only('base') | {'unit': ['coal', 'gas']}, runs=folder)
    assert (named.run, solved_now) == (first.run, False)
    assert set(named.asked) == {'scenario=base', 'scenario=base unit=coal,gas'}, 'the run lists everyone who asked'


def test_a_model_is_solved_in_windows_as_specsolve_cuts_them(dispatch, tmp_path: Path):
    """No hour is tied to another here, so windows of one hour have the numbers of one solve."""
    windows = {'solve.yaml': 'over: {each: window, dim: time, horizon: 1, lookahead: 0}'}
    found = []
    for name, files in {'whole': {}, 'windows': windows}.items():
        project = dispatch(files)
        solve(project, only('base', 'peak'), runs=tmp_path / name)
        found.append(query(project, 'from p order by scenario, time, unit', runs=tmp_path / name))
        assert query(project, "from records where scenario = 'base'", runs=tmp_path / name).height == len(found)
    assert_frame_equal(*found, abs_tol=1e-6)


def test_a_source_is_a_table_as_well_as_a_query(dispatch, tmp_path: Path):
    """A label that looks like a number is still the text that the spec has it as."""
    spec = DISPATCH['spec.yaml']
    tables = {
        'sources/unit.sql': None,
        'sources/unit.csv': 'unit\n10\n020\n',
        'sources/unit.located.sql': None,
        'sources/unit.located.csv': 'unit,located\n10,north\n020,south\n',
        'sources/cost.sql': "select unit, 1.0 as value from (values ('10'), ('020')) as t(unit)",
        'sources/size.sql': None,
        'sources/size.csv': 'unit,value\n020,80\n10,50\n',
    }
    project = dispatch({'spec.yaml': spec} | tables)
    assert check(project, tmp_path / 'runs') == []
    sources = runs.ask(project).sources
    assert sources['unit']['unit'].to_list() == ['10', '020'], 'in the order of the file'
    assert solve(project, only('base'), runs=tmp_path / 'runs')[0].status == 'optimal'
    entry = next(one for one in entries.read(project, tmp_path / 'runs')['entries'] if one.table == 'source.size')
    assert (entry.file, entry.text) == ('sources/size.csv', None), 'a table can be large, so the page only names it'


def test_a_selection_has_one_name_however_it_was_typed(dispatch, tmp_path: Path):
    """One run was two cases, by the order that its dimensions and their labels were typed in."""
    project, folder = dispatch({}), tmp_path / 'runs'
    for words in (['scenario=base', 'time=2030-01-01 00:00:00', 'unit=coal,gas'], ['unit=gas,coal', 'time=2030-01-01 00:00:00', 'scenario=base']):  # fmt: skip
        solve(project, runs.parse(words), runs=folder)
    assert list(runs.cases(project, folder)) == ['base time=2030-01-01 00:00:00 unit=coal,gas']


@pytest.mark.parametrize(
    'select',
    [
        pytest.param({}, id='nothing'),
        pytest.param({'scenario': ['base', 'dear gas'], 'bus': ['north']}, id='several'),
        pytest.param({'bus': ['Rhine, lower', 'the "Elbe"']}, id='a label with a comma'),
    ],
)
def test_a_selection_is_read_as_it_is_typed(select: dict):
    assert runs.parse(runs.as_args(select)) == select


@pytest.mark.parametrize(
    ('select', 'message'),
    [
        pytest.param(only('bas'), "There is no scenario 'bas'. There are: base, impossible, peak", id='no such label'),
        pytest.param({'region': ['north']}, "There is no dimension 'region' to select from. There are: scenario, site, time, unit", id='no such dimension'),
    ],
)  # fmt: skip
def test_a_selection_of_nothing_is_refused(dispatch, tmp_path: Path, select: dict, message: str):
    with pytest.raises(ProjectError, match=re.escape(message)):
        solve(dispatch({}), select, runs=tmp_path / 'runs')


def test_scenarios_solved_as_one_are_cases_each(pathway, solved, tmp_path: Path):
    """No rule ties one scenario to another here, so solving them together changes no number."""
    project, apart = solved
    together, _ = solve(project, runs=tmp_path / 'runs')
    found = runs.cases(project, tmp_path / 'runs')
    assert list(found) == list(runs.cases(project, apart)), 'the same cases, in the same order'
    assert {(case.run.run, case.together) for case in found.values()} == {(together.run, 5)}
    one, other = (
        query(project, 'from total order by scenario, year, generator', runs=at) for at in (tmp_path / 'runs', apart)
    )
    assert_frame_equal(one, other, abs_tol=1e-6)


def test_a_selection_of_another_dimension_is_a_case_beside_the_whole(dispatch, tmp_path: Path):
    project, folder = dispatch({}), tmp_path / 'runs'
    solve(project, only('base', 'peak'), runs=folder)
    solve(project, only('base') | {'time': ['2030-01-01 00:00:00']}, runs=folder)
    assert list(runs.cases(project, folder)) == ['base', 'peak', 'base time=2030-01-01 00:00:00']


def test_a_project_that_compares_nothing_has_a_case_per_selection(dispatch, tmp_path: Path):
    project, folder = dispatch({'dashboards/overview.yaml': None}), tmp_path / 'runs'
    solve(project, only('base', 'peak'), runs=folder)
    assert [one['case'] for one in runs.states(project, folder)] == ['all', 'scenario=base,peak']
    rows = query(project, 'select run, scenario, value from load order by all', runs=folder)
    assert rows.columns == ['run', 'scenario', 'value'], 'run is the only name of its own'
    assert set(rows['run']) == {'scenario=base,peak'}


def test_any_dimension_can_be_compared(dispatch, tmp_path: Path):
    files = {
        name.replace('scenario', 'weather'): text.replace('scenario', 'weather') for name, text in DISPATCH.items()
    }
    project, folder = dispatch(dict.fromkeys(DISPATCH) | files), tmp_path / 'runs'
    solve(project, {'weather': ['base']}, runs=folder)
    solve(project, {'weather': ['peak']}, runs=folder)
    assert list(runs.cases(project, folder)) == ['base', 'peak']
    assert query(project, 'from load', runs=folder).columns == ['weather', 'time', 'value']


def test_requests_that_note_one_run_at_once_leave_it_whole(tmp_path: Path):
    """Two threads of a server wrote one file beside it, and the second had none left to rename."""
    one = runs.Run('abc', 'optimal', None, {}, {})
    asked = [runs.Asked({'case': [str(at)]}, '2030-01-01T00:00:00.000+00:00', None) for at in range(3)]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda at: runs.record(tmp_path, one, asked[at % 3]), range(400)))
    assert [file.name for file in tmp_path.iterdir()] == ['abc.json'], 'nothing is left beside it'
    assert json.loads((tmp_path / 'abc.json').read_text())['run'] == 'abc'


def test_a_file_that_is_not_written_to_the_end_leaves_the_one_before(tmp_path: Path):
    file = tmp_path / 'one.json'
    file.write_text('before')
    with pytest.raises(OSError, match='full'), whole(file) as part:
        part.write_text('hal')
        raise OSError('the disk is full')
    assert {one.name: one.read_text() for one in tmp_path.iterdir()} == {'one.json': 'before'}, 'and no half of it'


@pytest.mark.parametrize(
    ('files', 'same'),
    [
        pytest.param({'data/demand.csv': 'time,mw\n2030-01-01 00:00:00,40\n2030-01-01 01:00:00,90\n'}, True, id='rows in another order'),
        pytest.param({'sources/load.sql': 'select scenario, mw * demand as value, time, 1 as spare from raw.demand cross join raw.scenario'}, False, id='refused: another column'),
        pytest.param({'sources/load.sql': 'select mw * demand as value, time, scenario from raw.scenario cross join raw.demand order by mw'}, True, id='a query written differently'),
        pytest.param({'spec.yaml': None}, False, id='refused: no spec'),
        pytest.param({'data/demand.csv': 'time,mw\n2030-01-01 00:00:00,40\n2030-01-01 01:00:00,91\n'}, False, id='another value'),
        pytest.param({'sources/unit.sql': 'select unit from raw.units order by unit desc'}, False, id='labels in another order'),
        pytest.param({'solve.yaml': 'solver_options: {time_limit: 60.0}'}, False, id='another solver option'),
    ],
)  # fmt: skip
def test_the_name_follows_the_question(dispatch, tmp_path: Path, files: dict, same: bool):
    first, _ = solve(dispatch({}), only('base'), runs=tmp_path / 'runs')
    try:
        second, _ = solve(dispatch(files), only('base'), runs=tmp_path / 'runs')
    except ProjectError:
        assert not same
        return
    assert (second.run == first.run) is same


def test_an_infeasible_scenario_is_a_run_that_says_what_conflicts(dispatch, tmp_path: Path):
    project = dispatch({})
    found, _ = solve(project, only('impossible'), runs=tmp_path / 'runs')
    assert found.status == 'infeasible'
    assert 'balance[scenario=impossible, time=2030-01-01 01:00:00] == 180' in found.conflict, found.conflict
    _, solved_again = solve(project, only('impossible'), runs=tmp_path / 'runs')
    assert not solved_again, 'having no solution is an answer, and is not asked for twice'


def test_a_sweep_that_stops_is_a_run_and_the_others_stay_readable(pathway, tmp_path: Path):
    """Each period starts from the last one's fleet, so the sweep ends at the period without a solution."""
    project = pathway({'data/co2_cap.csv': 'policy,year,tonnes\ntightening,2040,-1\n'})
    solve(project, only('base'), runs=tmp_path / 'runs')
    stopped, _ = solve(project, only('carbon_cap'), runs=tmp_path / 'runs')
    assert stopped.status == 'infeasible'
    assert stopped.conflict.startswith('year 2040:\ncarbon'), stopped.conflict
    ended = query(project, 'select year, termination_condition from records '
                           "where scenario = 'carbon_cap' order by year", runs=tmp_path / 'runs')  # fmt: skip
    assert ended.rows() == [(2030, 'optimal'), (2035, 'optimal'), (2040, 'infeasible')], 'and 2045 was never solved'
    fleet = query(project, 'fleet', runs=tmp_path / 'runs')
    assert fleet.filter(pl.col('scenario') == 'base').height == 4, 'one row per year of the run that finished'


@pytest.mark.parametrize(
    ('cost', 'message'),
    [
        pytest.param("select unit, cost as value from raw.units where unit = 'gas'", "parameter 'cost' has no row at unit=coal", id='a missing row'),
        pytest.param("select unit, if(unit = 'gas', 1.0, null) as value from raw.units", "parameter 'cost'", id='an empty value'),
        pytest.param('select unit, cost as value from raw.units union all select unit, 1 from raw.units', "'cost' has more than one row", id='a repeated row'),
        pytest.param("select unit || '1' as unit, cost as value from raw.units", "'cost' has value\\(s\\) in 'unit' that are not 'unit' labels: 'coal1'", id='an unknown label'),
        pytest.param('select unit, site::double as value from raw.units', 'sources/cost.sql: Conversion Error', id='a query that fails on its rows'),
    ],
)  # fmt: skip
def test_data_the_spec_refuses_leaves_no_run(dispatch, tmp_path: Path, cost: str, message: str):
    """What only the rows can show passes the check, and stops the run instead."""
    project, folder = dispatch({'sources/cost.sql': cost}), tmp_path / 'runs'
    with pytest.raises((ProjectError, SpecsolveError), match=message):
        solve(project, only('base'), runs=folder)
    assert not folder.exists() or list(folder.iterdir()) == [], 'neither a run nor a half-written one is left'


def test_a_sweep_with_bad_data_in_a_later_slice_leaves_no_run(pathway, tmp_path: Path):
    """The periods before it solved, and a run of those alone would read as an optimal pathway."""
    without_late_gas = """
        select year, generator, 0.0 as value
        from raw.build_cost
        where year < 2040 or generator <> 'gas'
        """
    project, folder = pathway({'sources/cost.sql': without_late_gas}), tmp_path / 'runs'
    with pytest.raises(SpecsolveError, match='generator=gas'):
        solve(project, only('base'), runs=folder)
    assert list(folder.iterdir()) == [], 'neither a run nor a half-written one is left'


def test_a_run_that_stopped_before_it_was_listed_is_solved_again(dispatch, tmp_path: Path):
    project = dispatch({})
    first, _ = solve(project, only('base'), runs=tmp_path / 'runs')
    (tmp_path / 'runs' / f'{first.run}.json').unlink()
    again, solved = solve(project, only('base'), runs=tmp_path / 'runs')
    assert (again.run, solved) == (first.run, True)


def test_a_run_keeps_the_queries_that_made_its_sources(dispatch, tmp_path: Path):
    found, _ = solve(dispatch({}), only('base'), runs=tmp_path / 'runs')
    assert found.made['load'] == DISPATCH['sources/load.sql']
    assert found.asked['scenario=base'].select == only('base')


def test_a_scenario_names_the_run_that_answered_it_last(dispatch, tmp_path: Path):
    """After the data changes and changes back, the scenario is the first run again."""
    folder, high = tmp_path / 'runs', {'data/demand.csv': 'time,mw\n2030-01-01 00:00:00,41\n2030-01-01 01:00:00,91\n'}
    first, _ = solve(dispatch({}), only('base'), runs=folder)
    second, _ = solve(dispatch(high), only('base'), runs=folder)
    project = dispatch({})
    for last in (second, first):
        listed = query(project, 'select archive from cases', runs=folder)['archive'].to_list()
        assert (runs.find(project, folder, 'base').run.run, listed) == (last.run, [last.run])
        solve(project, only('base'), runs=folder)


def test_compare_names_the_rows_that_moved(solved):
    project, folder = solved
    found = compare(project, folder, 'base', 'cheap_solar')
    assert found['spec'] == [], 'only data differs'
    assert list(found['sources']) == ['invest'], 'one input moved'
    assert found['sources']['invest']['generator'].unique().to_list() == ['solar'], 'and only its rows for solar'
    assert found['records'].height == 4, 'one row per period'


def test_compare_shows_what_a_changed_model_says(dispatch, tmp_path: Path):
    folder = tmp_path / 'runs'
    first, _ = solve(dispatch({}), only('base'), runs=folder)
    project = dispatch({'spec.yaml': DISPATCH['spec.yaml'].replace('sum(p * cost)', 'sum(2 * p * cost)')})
    solve(project, only('base'), runs=folder)
    found = compare(project, folder, first.run, 'base')
    assert found['sources'] == {}, 'only the spec differs'
    assert [line for line in found['spec'] if line.startswith(('+  ', '-  '))] == [
        '-  expression: sum(cost * p)',
        '+  expression: sum((2 * cost) * p)',
    ]


def test_a_name_that_no_run_or_several_answer_to_is_refused(solved):
    project, folder = solved
    with pytest.raises(ProjectError, match="0 runs are named 'nope'"):
        runs.find(project, folder, 'nope')
    with pytest.raises(ProjectError, match=r"\d+ runs are named ''"):
        runs.find(project, folder, '')


def test_a_run_outlives_the_project_that_asked_it(dispatch, tmp_path: Path):
    """The archive holds the spec and every input, so specsolve alone solves it again."""
    import specsolve as sps

    project = dispatch({})
    found, _ = solve(project, only('peak'), runs=tmp_path / 'runs')
    shutil.rmtree(project.root)
    archived = sps.read_archive(tmp_path / 'runs' / found.run)
    assert sps.solve(archived.spec, archived.sources).objective == pytest.approx(archived.objective)


def test_a_scenario_is_unsolved_current_changed_or_refused(dispatch, tmp_path: Path):
    folder = tmp_path / 'runs'
    solve(dispatch({}), only('base'), runs=folder)
    solve(dispatch({}), only('peak'), runs=folder)
    project = ask(dispatch({}).root, peak={'demand': 1.3})
    found = {one['case']: (one['state'], one['status']) for one in runs.states(project, folder)}
    assert found == {'base': ('current', 'optimal'), 'impossible': ('unsolved', None), 'peak': ('changed', 'optimal')}
    (one, *_) = runs.states(dispatch({'sources/cost.sql': 'select nope from raw.units'}), folder)
    assert (one['state'], one['status']) == ('refused', 'optimal'), 'the run it had stays readable'
    assert 'sources/cost.sql' in one['problems'][0]


def test_a_question_put_back_is_current_again_without_a_solve(dispatch, tmp_path: Path):
    """The run is still there, though another one answered the scenario last."""
    folder = tmp_path / 'runs'
    first, _ = solve(dispatch({}), only('base'), runs=folder)
    solve(dispatch({'data/scenario.csv': 'scenario,demand\nbase,1.1\n'}), only('base'), runs=folder)
    again, solved = solve(dispatch({}), only('base'), runs=folder)
    assert (again.run, solved) == (first.run, False)
    assert runs.states(dispatch({}), folder)[0]['state'] == 'current'
