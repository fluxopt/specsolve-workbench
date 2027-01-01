"""The server answers what the command line prints, and survives what it is asked."""

import os
import signal
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path

import pytest
from conftest import only, unix
from fastapi.testclient import TestClient

from workbench import dashboards, solve
from workbench.serve import create_app

#: What asks for one scenario.
ALONE = {name: {'select': only(name)} for name in ('base', 'carbon_cap', 'cheap_solar', 'no_new_gas')}


@pytest.fixture
def client(solved) -> Iterator[TestClient]:
    """A server over the solved pathway. It solves nothing itself, because the runs are every test's."""
    project, runs = solved
    with TestClient(create_app(project.root, runs), base_url='http://localhost') as client:
        yield client


@pytest.fixture
def fresh(pathway, tmp_path: Path) -> Iterator[tuple[TestClient, Path]]:
    """A server over a pathway of its own with nothing solved, and that project's folder."""
    root = pathway({}).root
    with TestClient(create_app(root, tmp_path / 'runs'), base_url='http://localhost') as client:
        yield client, root


def settled(client: TestClient, job: int, *, state: str | None = None) -> dict:
    """The job once it is in *state*, or once it has ended."""
    for _ in range(300):
        found = next(one for one in client.get('/api/jobs').json() if one['id'] == job)
        if found['state'] == state or (state is None and found['ended']):
            return found
        time.sleep(0.1)
    raise AssertionError(f'job {job} is still {found["state"]} after 30 seconds')


def choice(client: TestClient, dim: str) -> dict:
    """What *dim* can be solved as."""
    return next(one for one in client.get('/api/solving').json()['dimensions'] if one['name'] == dim)


def states(client: TestClient) -> dict[str, str]:
    return {one['case']: one['state'] for one in client.get('/api/status').json()}


@pytest.mark.parametrize(
    'path',
    [
        'project', 'check', 'status', 'cases', 'jobs', 'dashboards/pathway', 'dashboards/dispatch?year=2045',
        'compare?one=base&other=no_new_gas', 'model/no_new_gas', 'files', 'files/spec.yaml', 'files/data/scenario.csv', 'solving', 'entries', 'figures', 'changes', 'changes?since=main',
        'dashboards/overview', 'differences', 'differences?case=nope',
    ],
)  # fmt: skip
def test_every_page_is_answered(client, path: str):
    assert client.get(f'/api/{path}').status_code == 200


def test_an_expression_is_answered_as_an_entry_or_with_why_not(client):
    found = client.get('/api/expression', params={'text': 'weight * p'})
    assert (found.status_code, found.json()['table']) == (200, 'evaluate.weight * p')
    refused = client.get('/api/expression', params={'text': 'weight * q'})
    assert refused.status_code == 422 and "'q' not found" in refused.json()['problems'][0]


def test_the_differences_are_those_of_the_cases_asked_for(client):
    found = client.get('/api/differences?case=no_new_gas&case=base').json()
    assert found['reference'] == 'base', 'whichever is asked for first'
    assert list(found['others']) == ['no_new_gas']
    opex = next(one for one in found['others']['no_new_gas']['quantities'] if one['tile']['show'] == 'expression.opex')
    assert (opex['at'], opex['after'] < opex['before']) == ({'generator': 'gas'}, True)
    assert client.get('/api/differences?case=base').json() == {'reference': 'base', 'others': {}}
    assert list(client.get('/api/differences').json()['others']) == [
        'carbon_cap',
        'cheap_solar',
        'high_demand',
        'no_new_gas',
    ]


def test_a_project_that_names_no_figures_has_the_objective(dispatch, tmp_path: Path):
    root = dispatch({}).root
    with TestClient(create_app(root, tmp_path / 'runs'), base_url='http://localhost') as client:
        settled(client, client.post('/api/jobs', json=ALONE['base']).json()['id'])
        found = client.get('/api/figures').json()
    assert (found['rows'], found['note']) == (
        [{'scenario': 'base', 'objective': 3620}],
        'The objective of each scenario.',
    )


def test_a_tile_is_drawn_and_kept_on_a_dashboard(fresh):
    client, _ = fresh
    settled(client, client.post('/api/jobs', json=ALONE['base']).json()['id'])
    tile = {'title': 'CO2', 'show': 'emissions', 'mark': 'line', 'x': 'year', 'at': {'scenario': 'base'}}
    drawn = client.post('/api/tile', json={'tile': tile}).json()
    assert (len(drawn['rows']), drawn['columns']) == (4, {'year': 'number', 'value': 'number'}), 'a row a year'
    run = client.get('/api/cases').json()[0]['run']
    again = client.post(
        '/api/tile', json={'tile': tile | {'at': {}, 'color': 'scenario'}, 'cases': {'now': run}}
    ).json()
    assert {row['scenario'] for row in again['rows']} == {'now'}
    dashboard = {'digest': None, 'title': 'Mine', 'tiles': [{'tile': tile}]}
    saved = client.put('/api/dashboards/mine', json=dashboard).json()
    kept = client.get('/api/dashboards/mine').json()
    assert kept['tiles'][0]['rows'] == drawn['rows']
    refused = client.put('/api/dashboards/mine', json=dashboard)
    assert refused.status_code == 422 and 'exists already' in refused.json()['problems'][0]
    assert saved == {'digest': kept['digest']}, 'what the next change of the file is saved over'
    assert client.put('/api/dashboards/mine', json=dashboard | saved | {'title': 'My own'}).is_success
    assert client.get('/api/project').json()['dashboards']['mine'] == 'My own'
    now = {'digest': client.get('/api/dashboards/mine').json()['digest']}
    text = client.post('/api/dashboards/mine/text', json=dashboard | now).json()
    assert (text['tiles'][0]['line'], text['there'], text['saved']) == (3, True, False), 'the title is another one'
    assert text['tiles'][0]['text'].startswith('  - title: CO2\n    show: emissions\n')


def test_the_model_is_read_changed_and_saved(fresh):
    client, _ = fresh
    settled(client, client.post('/api/jobs', json=ALONE['base']).json()['id'])
    read = client.get('/api/files/spec.yaml').json()
    text = read['text'].replace('p <= total * avail', 'p <= 0.9 * total * avail')
    saved = client.put('/api/files/spec.yaml', json=read | {'text': text}).json()
    assert client.get('/api/files/spec.yaml').json() == {'digest': saved['digest'], 'text': text}
    assert '0.9 * avail' in client.get('/api/model').json()['yaml'], 'and it is what is solved next'
    assert '0.9 * avail' not in client.get('/api/model/base').json()['yaml'], 'which this case was not'
    assert states(client)['base'] == 'changed', 'it was solved with the model before'
    refused = client.put('/api/files/spec.yaml', json=read)
    assert refused.status_code == 422 and 'has changed' in refused.json()['problems'][0], 'the first text is no more'


def test_a_row_added_to_a_table_is_one_more_scenario(fresh):
    client, _ = fresh
    assert client.get('/api/files').json()[:2] == ['spec.yaml', 'solve.yaml']
    read = client.get('/api/files/data/scenario.csv').json()
    saved = client.put('/api/files/data/scenario.csv', json=read | {'text': read['text'] + '6,mine,high,0.6,none'})
    assert saved.is_success
    assert states(client)['mine'] == 'unsolved'
    assert choice(client, 'scenario')['labels'][-1] == 'mine', 'and can be chosen to solve'


def test_what_can_be_chosen_to_solve_is_every_dimension_with_labels_enough_to_read(client):
    found = client.get('/api/solving').json()
    assert found['arguments'] == {
        'over': {'each': 'label', 'dim': 'year', 'carry': {'existing': 'total'}},
        'solver_name': 'highs', 'solver_options': None, 'start': 'previous',
    }, "the file's own axis, and what specsolve does by default"  # fmt: skip
    assert {one['name']: one['labels'] for one in found['dimensions']} == {
        'scenario': ['base', 'carbon_cap', 'cheap_solar', 'high_demand', 'no_new_gas'],
        'generator': ['solar', 'wind', 'gas'],
        'day': ['winter', 'shoulder', 'summer'],
        'hour': [str(hour) for hour in range(24)],
        'year': ['2030', '2035', '2040', '2045'],
    }
    assert {one['name']: one['carries'] for one in found['dimensions'] if one['carries']} == {
        'year': {'existing': ['build', 'total']}
    }, 'only what has an order hands on, and all that fits is offered'


def test_how_the_model_is_solved_is_changed_and_saved(fresh):
    client, _ = fresh
    settled(client, client.post('/api/jobs', json=ALONE['base']).json()['id'])
    read = client.get('/api/solving').json()
    asked = {'digest': read['digest'], 'arguments': read['arguments'] | {'solver_options': {'time_limit': 60}}}
    saved = client.put('/api/solving', json=asked).json()
    now = client.get('/api/solving').json()
    assert (now['digest'], now['arguments']) == (saved['digest'], asked['arguments'])
    assert states(client)['base'] == 'changed', 'it was solved without the limit'
    refused = client.put('/api/solving', json=asked)
    assert refused.status_code == 422 and 'has changed' in refused.json()['problems'][0], 'the first text is no more'


def settled_digits(found: object) -> object:
    """*found* without row order and without the last digits, which DuckDB's threads leave open in a sum."""
    if isinstance(found, dict):
        return {key: settled_digits(value) for key, value in found.items()}
    if isinstance(found, list):
        return sorted(map(settled_digits, found), key=str)
    return float(f'{found:.9g}') if isinstance(found, float) else found


def test_requests_at_the_same_time_do_not_read_each_others_answers(client):
    """They shared DuckDB's own connection, and one read the tables of another's query."""
    paths = ['dashboards/pathway', 'dashboards/dispatch?year=2045', 'compare?one=base&other=high_demand', 'check'] * 4
    alone = {path: client.get(f'/api/{path}').json() for path in set(paths)}
    with ThreadPoolExecutor(8) as pool:
        together = list(pool.map(lambda path: client.get(f'/api/{path}'), paths))
    assert [answer.status_code for answer in together] == [200] * len(paths)
    for path, answer in zip(paths, together, strict=True):
        assert settled_digits(answer.json()) == settled_digits(alone[path]), f'{path} answers as it does alone'


def test_a_scenario_is_solved_and_then_changed(fresh):
    client, root = fresh
    assert set(states(client).values()) == {'unsolved'}
    job = client.post('/api/jobs', json=ALONE['base']).json()
    ended = settled(client, job['id'])
    assert (ended['state'], len(ended['run'])) == ('done', 12), 'a solve ends in a run, named by 12 digits'
    assert states(client)['base'] == 'current'
    weather = root / 'data' / 'typical_day.csv'
    weather.write_text(weather.read_text().replace('winter,120.0', 'winter,121.0'))
    assert states(client)['base'] == 'changed'


def test_the_page_and_the_command_line_ask_for_one_run(solved, tmp_path: Path):
    project, _ = solved
    with TestClient(create_app(project.root, tmp_path)) as client:
        job = client.post('/api/jobs', json=ALONE['cheap_solar']).json()
        assert job['label'] == 'scenario=cheap_solar'
        found = settled(client, job['id'])['run']
    known, solved_now = solve(project, only('cheap_solar'), runs=tmp_path)
    assert (found, solved_now) == (known.run, False)


def test_a_solve_that_fails_says_why_and_the_next_one_runs(fresh):
    client, root = fresh
    broken = root / 'sources' / 'cost.sql'
    text = broken.read_text()
    broken.write_text('select nope from raw.technology')
    failed = settled(client, client.post('/api/jobs', json=ALONE['base']).json()['id'])
    assert failed['state'] == 'failed' and 'sources/cost.sql' in failed['error']
    broken.write_text(text)
    assert settled(client, client.post('/api/jobs', json=ALONE['base']).json()['id'])['state'] == 'done'


def test_a_cancelled_solve_leaves_nothing_and_the_next_one_runs(fresh, tmp_path: Path):
    """The source of the first never returns, so only the cancel can end it."""
    client, root = fresh
    sql = root / 'sources' / 'cost.sql'
    text = sql.read_text()
    sql.unlink()
    slow = root / 'sources' / 'cost.py'
    slow.write_text('import time\n\ndef cost(raw):\n    time.sleep(600)\n')
    running = client.post('/api/jobs', json=ALONE['base']).json()['id']
    again = client.post('/api/jobs', json=ALONE['base']).json()['id']
    assert again == running, 'the same question waits once'
    waiting = client.post('/api/jobs', json=ALONE['cheap_solar']).json()['id']
    settled(client, running, state='running')
    client.delete(f'/api/jobs/{waiting}')
    client.delete(f'/api/jobs/{running}')
    slow.unlink()
    sql.write_text(text)
    assert settled(client, client.post('/api/jobs', json=ALONE['carbon_cap']).json()['id'])['state'] == 'done'
    assert {settled(client, job)['state'] for job in (running, waiting)} == {'cancelled'}
    assert [one['case'] for one in client.get('/api/cases').json() if one['run']] == ['carbon_cap']


def test_what_a_killed_solve_wrote_is_cleared(fresh, tmp_path: Path):
    client, root = fresh
    (root / 'sources' / 'existing.sql').unlink()
    (root / 'sources' / 'existing.py').write_text(
        'import os, pathlib, time\n\ndef existing(raw):\n'
        f'    pathlib.Path({str(tmp_path / "runs")!r}, f".solving-{{os.environ["WORKBENCH_SOLVE"]}}-x").mkdir(parents=True)\n'
        '    time.sleep(600)\n'
    )
    job = client.post('/api/jobs', json=ALONE['base']).json()['id']
    until(lambda: any((tmp_path / 'runs').glob('.solving-*')))
    client.delete(f'/api/jobs/{job}')
    until(lambda: not any((tmp_path / 'runs').glob('.solving-*')))


def until(true) -> None:
    for _ in range(200):
        if true():
            return
        time.sleep(0.05)
    raise AssertionError('it did not happen within 10 seconds')


@pytest.mark.parametrize(
    ('asked', 'problem'),
    [
        pytest.param({'select': only('nope')}, "There is no scenario 'nope'", id='no such label'),
        pytest.param({'select': {'region': ['north']}}, "There is no dimension 'region'", id='no such dimension'),
    ],
)
def test_what_cannot_run_is_refused_before_it_waits(client, asked: dict, problem: str):
    refused = client.post('/api/jobs', json=asked)
    assert refused.status_code == 422 and problem in refused.json()['problems'][0]
    assert client.get('/api/jobs').json() == [], 'nothing is queued'


def test_a_query_gets_its_first_rows_and_a_tile_its_problem(client):
    answer = client.post('/api/query', json={'sql': 'from p'}).json()
    assert (len(answer['rows']), answer['more']) == (1000, True), 'the page gets a thousand rows and is told of more'
    tile = {'title': 't', 'view': 'v', 'mark': 'bar', 'x': 'year', 'y': 'value'}
    answer = client.post('/api/query', json={'sql': 'from total', 'tile': tile}).json()
    assert 'several rows for year 2030' in answer['problem']


def test_a_number_json_has_no_word_for_is_text_and_every_other_is_a_number(client):
    """A decimal, which is what DuckDB makes of ``1.5``, came as text and could not be drawn."""
    rows = client.post('/api/query', json={'sql': "select 'inf'::double as a, -0.0::double as b, 1.5 as c"}).json()[
        'rows'
    ]
    assert str(rows) == "[{'a': 'inf', 'b': 0.0, 'c': 1.5}]", 'infinity is text, and a zero has no minus'


def test_a_query_that_takes_too_long_is_stopped(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr('workbench.serve.SECONDS', 0.5)
    refused = client.post('/api/query', json={'sql': 'select count(*) from range(100000000000) a, range(1000) b'})
    assert refused.json() == {'problems': ['The query was stopped after 0.5 seconds']}


def test_a_page_elsewhere_cannot_reach_a_server_on_this_machine(solved):
    """A name an attacker points at this machine is refused, and so is a form, which needs no permission to be sent."""
    project, runs = solved
    with TestClient(create_app(project.root, runs, ['localhost']), base_url='http://localhost') as client:
        assert client.get('/api/project').status_code == 200
        assert client.get('/api/project', headers={'host': 'evil.example'}).status_code == 400
        form = {'content-type': 'text/plain'}
        assert client.post('/api/jobs', content='{"scenario": "base"}', headers=form).status_code == 422


def test_the_solve_ends_with_the_server(fresh):
    client, root = fresh
    (root / 'sources' / 'cost.sql').unlink()
    (root / 'sources' / 'cost.py').write_text('import time\n\ndef cost(raw):\n    time.sleep(600)\n')
    settled(client, client.post('/api/jobs', json=ALONE['base']).json()['id'], state='running')
    client.__exit__(None, None, None)
    assert not [one for one in threading.enumerate() if one.name == 'workbench-solve'], 'no worker is left waiting'
    client.__enter__()


@unix
def test_a_solve_ends_with_all_that_it_has_started(fresh, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The Python of an environment on Windows starts another, which went on alone where the first was ended early."""
    client, root = fresh
    (root / 'sources' / 'cost.sql').unlink()
    (root / 'sources' / 'cost.py').write_text('import time\n\ndef cost(raw):\n    time.sleep(600)\n')
    launcher = tmp_path / 'python'
    launcher.write_text(f'#!/bin/sh\n"{sys.executable}" "$@" &\necho $! > "{tmp_path}/started"\nwait\n')
    launcher.chmod(0o755)
    monkeypatch.setattr(sys, 'executable', str(launcher))
    first = client.post('/api/jobs', json=ALONE['base']).json()['id']
    until = time.monotonic() + 30
    while not (tmp_path / 'started').is_file() or not (started := (tmp_path / 'started').read_text().strip()):
        assert time.monotonic() < until, 'the solve does not start'
        time.sleep(0.05)
    try:
        client.delete(f'/api/jobs/{first}')
        after = client.post('/api/jobs', json=ALONE['no_new_gas']).json()['id']
        assert settled(client, after, state='running'), 'the next one has its turn'
    finally:
        with suppress(ProcessLookupError):
            os.kill(int(started), signal.SIGKILL)


def test_a_dashboard_is_drawn_again_only_once_its_files_or_the_runs_change(fresh, monkeypatch):
    client, root = fresh
    drawn, read = [], dashboards.read
    monkeypatch.setattr(dashboards, 'read', lambda *a, **k: drawn.append(a[1]) or read(*a, **k))

    def cost(query: str = '') -> tuple[list[dict], int]:
        before = len(drawn)
        tiles = client.get(f'/api/dashboards/pathway{query}').json()['tiles']
        return tiles[0]['rows'], len(drawn) - before

    settled(client, client.post('/api/jobs', json=ALONE['base']).json()['id'])
    (first, times), again = cost(), cost()
    assert (len(first), times, again) == (1, 1, (first, 0)), 'the second visit has the same rows, and draws nothing'
    rows, times = cost('?scenario=base')
    assert times == 1, 'another selection is another drawing'
    assert rows == [pytest.approx(first[0])], 'of the same numbers, though DuckDB may add them up in another order'
    settled(client, client.post('/api/jobs', json=ALONE['no_new_gas']).json()['id'])
    assert (len(cost()[0]), cost()[1]) == (2, 0), 'the new run is on the dashboard at once'
    view = root / 'views' / 'headline.sql'
    view.write_text(view.read_text().replace('sum(', '2 * sum('))
    rows, times = cost()
    assert (times, rows[0]['cost'] / first[0]['cost']) == (1, pytest.approx(2)), 'and so is the edited view'
    (root / 'places').mkdir()
    (root / 'places' / 'generator.sql').write_text('select 1')
    assert cost()[1] == 1, 'and a place that is written, for the maps'
