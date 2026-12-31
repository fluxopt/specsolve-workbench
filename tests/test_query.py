"""SQL over the runs reads the runs and nothing else, and writes nothing."""

import json
from pathlib import Path

import pytest
from conftest import only

from workbench import ProjectError, query, solve
from workbench.cli import main


@pytest.mark.parametrize(
    ('sql', 'message'),
    [
        pytest.param("copy (select 1) to '{runs}/x.csv'", 'Write one SELECT', id='a write into the runs'),
        pytest.param('create table x as select 1', 'Write one SELECT', id='a table'),
        pytest.param("set allowed_directories = ['/']", 'Write one SELECT', id='a setting'),
        pytest.param("from read_text('/etc/hostname')", 'Cannot access file', id='a file outside the runs'),
        pytest.param("from glob('/etc/*')", 'Cannot access file', id='a folder outside the runs'),
        pytest.param("from read_parquet('https://example.com/x.parquet')", 'disabled', id='the network'),
        pytest.param('select nope from total', 'Referenced column "nope" not found', id='no such column'),
        pytest.param('from totl', "There is no table 'totl'", id='no such table'),
    ],
)
def test_a_query_that_is_not_a_read_of_the_runs_is_refused(solved, sql: str, message: str):
    project, runs = solved
    before = sorted(runs.rglob('*'))
    with pytest.raises(ProjectError, match=message):
        query(project, sql.format(runs=runs), runs=runs)
    assert sorted(runs.rglob('*')) == before, 'no file appears'


@pytest.mark.parametrize(
    ('text', 'name'),
    [
        pytest.param('from specsolve_run', 'specsolve_run', id='from'),
        pytest.param('from records join specsolve_run using (scenario)', 'specsolve_run', id='joined'),
        pytest.param('from primal.totl', 'primal.totl', id='with its schema'),
        pytest.param('mine', 'totl', id='in a view'),
    ],
)
def test_a_query_of_no_such_table_says_which_there_are(pathway, solved, text: str, name: str):
    """DuckDB's own guess was a table of its own catalogue, or one with ``memory.`` before it."""
    _, runs = solved
    project = pathway({'views/mine.sql': 'from totl'})
    with pytest.raises(ProjectError) as refused:
        query(project, text, runs=runs)
    said = str(refused.value)
    assert said.startswith(f"There is no table '{name}'. The tables are: cases, records, ")
    assert {
        'headline',
        'primal.total',
        'dual.balance',
        'expression.capex',
        'source.load',
        'source.day',
        'terms.balance',
    } <= {*said.partition('are: ')[2].split(', ')}, 'a view, and an entry of each kind'
    assert 'terms.carbon' not in said, 'a limit has no terms'


def test_every_kind_of_table_joins_on_the_scenario(solved):
    project, runs = solved
    rows = query(project, """
        select count(*) as n from cases
        join records using (scenario)
        join primal.p as p using (scenario, year)
        join dual.balance as price using (scenario, year, day, hour)
        join expression.capex as capex using (scenario, year, generator)
        join source.load as load using (scenario, year, day, hour)
        where scenario = 'base'
        """, runs=runs)  # fmt: skip
    assert rows['n'][0] == 4 * 3 * 24 * 3, 'one row per year, day, hour and generator of one scenario'


def test_what_was_given_is_a_table(solved):
    project, runs = solved
    capped = query(project, 'select distinct scenario from source.cap where value < 1e12', runs=runs)
    assert capped['scenario'].to_list() == ['carbon_cap']


def test_a_view_reads_another_view(pathway, solved):
    _, runs = solved
    project = pathway({'views/solar.sql': 'select scenario, max(solar) as solar from fleet group by scenario'})
    assert query(project, 'solar', runs=runs).height == query(project, 'headline', runs=runs).height


def test_a_single_solve_has_no_slice(dispatch, tmp_path: Path):
    project = dispatch({'views/bill.sql': 'select scenario, sum(p.value * cost.value) as bill from p '
                                          'join source.cost as cost using (scenario, unit) group by all'})  # fmt: skip
    for scenario in ('base', 'peak'):
        solve(project, only(scenario), runs=tmp_path / 'runs')
    bill = dict(query(project, 'bill', runs=tmp_path / 'runs').iter_rows())
    objective = dict(query(project, 'select scenario, objective from records', runs=tmp_path / 'runs').iter_rows())
    assert bill == pytest.approx(objective), "the bill a view adds up is the solver's objective"
    assert bill['base'] == pytest.approx(40 * 20 + 50 * 20 + 40 * 45.5)


def test_a_folder_without_a_run_says_how_to_get_one(dispatch, tmp_path: Path):
    with pytest.raises(ProjectError, match='has no run yet'):
        query(dispatch({}), 'select 1', runs=tmp_path / 'none')


def test_a_program_reads_every_command_as_json(dispatch, tmp_path: Path, capsys):
    project = dispatch({})

    def answered(*command: str):
        main([command[0], '--project', str(project.root), '--json', *command[1:]])
        return json.loads(capsys.readouterr().out)

    ended = [(one['select'], one['status'], one['solved']) for one in answered('solve', '--each', 'scenario')]
    assert ended == [
        (only('base'), 'optimal', True), (only('impossible'), 'infeasible', True), (only('peak'), 'optimal', True),
    ]  # fmt: skip
    some = answered('solve', '--each', 'scenario', 'scenario=base,peak')
    assert [one['select'] for one in some] == [only('base'), only('peak')], 'and not the one that is not selected'
    (again,) = answered('solve', 'scenario=base', 'unit=coal,gas')
    assert (again['solved'], again['select']['unit']) == (False, ['coal', 'gas']), 'the two there are, as base has them'
    assert answered('query', 'select count(*) as n from cases') == [{'n': 4}], 'one per label, and that selection'
    assert answered('sources', 'load', 'scenario=peak')[1]['value'] == pytest.approx(126)
    spent = answered('evaluate', 'sum(p * cost, over=[time, unit])')
    assert [one['scenario'] for one in spent] == ['base', 'peak', 'base unit=coal,gas'], 'a row for each case solved'
    found = answered('compare', 'base', 'peak')
    assert list(found['sources']) == ['load'], 'the one table that has a scenario'
    (output,) = found['quantities']
    assert (output['tile']['show'], output['before'], output['after']) == ('primal.p', 130, pytest.approx(182))
    main(['compare', '--project', str(project.root), 'base', 'peak'])
    assert 'p: 130 -> 182, added up' in capsys.readouterr().out, 'a person reads it on one line'


def test_an_expression_that_adds_up_the_cases_says_so(dispatch, capsys):
    """Each of them had the number of all, and nothing told it from one of its own."""
    root = str(dispatch({'dashboards/overview.yaml': 'compare: scenario'}).root)
    main(['solve', '--project', root, 'scenario=base,peak'])
    capsys.readouterr()
    main(['evaluate', '--project', root, '--json', 'sum(p, over=[time, unit])'])
    apart = capsys.readouterr()
    assert ([one['value'] for one in json.loads(apart.out)], apart.err) == ([130, pytest.approx(182)], '')
    main(['evaluate', '--project', root, '--json', 'sum(p)'])
    together = capsys.readouterr()
    assert [one['value'] for one in json.loads(together.out)] == [pytest.approx(312)] * 2
    assert together.err.startswith('sum(p) does not tell one scenario from another.')


def test_each_label_of_several_dimensions_is_solved_with_each_of_the_others(dispatch, capsys):
    project = dispatch({})
    main(
        [
            'solve',
            '--project',
            str(project.root),
            '--json',
            '--each',
            'unit',
            '--each',
            'scenario',
            'scenario=base,peak',
        ]
    )
    found = [(one['select']['unit'], one['select']['scenario']) for one in json.loads(capsys.readouterr().out)]
    assert found == [(['coal'], ['base']), (['coal'], ['peak']), (['gas'], ['base']), (['gas'], ['peak'])]


@pytest.mark.parametrize(
    ('command', 'message'),
    [
        pytest.param(['solve', 'scenario=bas'], "There is no scenario 'bas'. There are: base, impossible, peak", id='no such label'),
        pytest.param(['solve', 'base'], "'base' selects nothing. Write a dimension and its label, as scenario=base", id='no dimension'),
        pytest.param(['solve', '--each', 'region'], "There is no dimension 'region'. There are: scenario, site, time, unit", id='no such dimension to go along'),
        pytest.param(['sources', 'loads'], "spec.yaml declares no 'loads'", id='no such name'),
    ],
)  # fmt: skip
def test_a_command_that_cannot_run_says_why(dispatch, command: list[str], message: str):
    with pytest.raises(SystemExit) as stop:
        main([command[0], '--project', str(dispatch({}).root), *command[1:]])
    assert message in str(stop.value)
