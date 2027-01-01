"""The server has each draft beside the project, and an agent that works in one."""

import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from conftest import git, only, unix
from fastapi.testclient import TestClient

from workbench import Project, solve
from workbench.cli import main
from workbench.runs import own_cases
from workbench.serve import create_app

#: An agent that writes down what it is told, does what the first word of it says, and speaks.
AGENT = """
import pathlib, subprocess, sys, time
told = sys.stdin.read()
print('I read', len(told.splitlines()), 'lines', flush=True)
pathlib.Path('told.txt').write_text(told)
if told.startswith('Add'):
    with open('data/scenario.csv', 'a') as file:
        file.write('added,0.7\\n')
if told.startswith('Leave'):
    subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
if told.startswith('Fail'):
    sys.exit('I cannot')
if told.startswith('Wait'):
    time.sleep(60)
print('Done: ä')
"""


@pytest.fixture
def server(home, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., TestClient]]:
    """What starts a server over the project, with an agent or without."""
    monkeypatch.setenv('PYTHONUTF8', '1')  # an agent speaks UTF-8, and Python on Windows does not by itself
    started = []

    def start(agent: str | None = AGENT) -> TestClient:
        command = agent and [sys.executable, '-c', agent]
        app = create_app(home.root, home.root / 'runs', ['localhost'], command)
        started.append(TestClient(app, base_url='http://localhost'))
        return started[-1].__enter__()

    yield start
    for client in started:
        client.__exit__(None, None, None)


def until(ask: Callable[[], object]) -> object:
    """What *ask* returns, once that is something."""
    for _ in range(200):
        if found := ask():
            return found
        time.sleep(0.05)
    raise AssertionError('nothing after 10 seconds')


def scenario(client: TestClient, api: str, name: str, demand: float) -> None:
    """Add a row to the table of scenarios, as the page does."""
    file = f'{api}/files/data/scenario.csv'
    read = client.get(file).json()
    assert client.put(file, json=read | {'text': f'{read["text"]}{name},{demand}'}).is_success


def rested(client: TestClient, name: str = 'one') -> dict:
    """The draft, once no agent is at work in it."""
    return until(lambda: (now := client.get(f'/api/drafts/{name}').json()) and not now['busy'] and now)


def test_a_draft_is_served_like_the_project(server, home):
    solve(home, only('base'), runs=home.root / 'runs')
    client = server()
    assert client.get('/api/project').json()['name'] == home.root.name
    made = client.post('/api/drafts', json={'name': 'one', 'about': 'a try'})
    assert (made.status_code, made.json()['about'], made.json()['commits']) == (201, 'a try', [])
    draft = '/drafts/one/api'
    assert client.get(f'{draft}/figures').json() == client.get('/api/figures').json(), 'the same runs answer both'
    scenario(client, draft, 'new', 0.5)
    job = client.post(f'{draft}/jobs', json={'select': only('new')}).json()
    assert 'root' not in job and client.get('/api/jobs').json() == [], 'the project does not see the solves of a draft'
    until(lambda: client.get(f'{draft}/jobs').json()[0]['state'] == 'done')
    assert [one['scenario'] for one in client.get(f'{draft}/figures').json()['rows']] == ['base', 'new']
    (chosen,) = (one for one in client.get('/api/solving').json()['dimensions'] if one['name'] == 'scenario')
    assert 'new' not in chosen['labels'], 'the project stays as it is'
    (one,) = client.get('/api/drafts').json()['drafts']
    assert (len(one['commits']), one['files'], one['base']) == (1, [], 'main'), 'a save is a commit'


def test_a_draft_has_the_name_of_its_project(server, home, tmp_path: Path):
    """The folder of a draft is called as the draft is, and the project was too where it is a whole repository."""
    whole = tmp_path / 'whole'
    git(tmp_path, 'clone', '-q', str(tmp_path / 'origin.git'), 'whole')
    git(
        whole,
        'mv',
        *(f'dispatch/{one}' for one in ('spec.yaml', 'data', 'sources', 'dashboards')),
        '.',
    )
    git(whole, '-c', 'user.name=a', '-c', 'user.email=a@b', 'commit', '-qm', 'the project alone')
    with TestClient(create_app(whole, whole / 'runs', ['localhost']), base_url='http://localhost') as client:
        assert client.post('/api/drafts', json={'name': 'one'}).status_code == 201
        assert client.get('/drafts/one/api/project').json()['name'] == 'whole'


def test_every_save_in_a_draft_is_a_commit_that_says_what_it_is_of(server, home):
    solve(home, only('base'), runs=home.root / 'runs')
    client = server()
    root = Path(client.post('/api/drafts', json={'name': 'one'}).json()['path'])
    draft = '/drafts/one/api'
    dashboard = {'digest': None, 'title': 'Mine', 'tiles': [{'tile': {'text': 'Hello'}}]}
    saved = client.put(f'{draft}/dashboards/mine', json=dashboard).json()
    client.put(f'{draft}/dashboards/mine', json=dashboard | saved | {'title': 'Ours'})
    model = client.get(f'{draft}/files/spec.yaml').json()
    client.put(f'{draft}/files/spec.yaml', json=model | {'text': model['text'] + '\n# mine\n'})
    assert git(root, 'log', '--format=%s', 'main..').splitlines() == [
        'Change spec.yaml',
        'Change dashboards/mine.yaml',
        'Add dashboards/mine.yaml',
    ], 'the last one first'
    assert git(home.root, 'status', '--porcelain', '.') == ''


def test_a_save_that_git_refuses_is_a_save_all_the_same(server, home):
    client = server()
    root = Path(client.post('/api/drafts', json={'name': 'one'}).json()['path'])
    hook = home.root.parent / '.git' / 'hooks' / 'pre-commit'
    hook.write_text('#!/bin/sh\necho "the hook says no" >&2\nexit 1\n')
    hook.chmod(0o755)
    scenario(client, '/drafts/one/api', 'new', 0.5)
    assert 'new' in own_cases(Project(root))
    assert client.get('/api/drafts/one').json()['files'] == ['data/scenario.csv'], 'the page says that it is open'
    refused = client.post('/api/drafts/one/commit', json={'text': 'mine'})
    assert (refused.status_code, refused.json()) == (422, {'problems': ['git says: the hook says no']})
    hook.unlink()
    assert client.post('/api/drafts/one/commit', json={'text': 'mine'}).json()['files'] == []


def test_a_draft_ends_in_a_pull_request_or_nowhere(server, home, gh: Path):
    client = server()
    for name, demand in (('one', 0.5), ('two', 0.6)):
        client.post('/api/drafts', json={'name': name})
        scenario(client, f'/drafts/{name}/api', 'new', demand)
    found = client.post('/api/drafts/one/propose', json={'title': 'New', 'text': 'It is.'}).json()
    assert found['pull'] == client.get('/api/drafts/one').json()['pull'] == 'https://github.com/o/r/pull/7'
    kept = client.delete('/api/drafts/two')
    assert kept.status_code == 422 and 'nowhere else' in kept.json()['problems'][0]
    assert client.delete('/api/drafts/two?lost=true').status_code == client.delete('/api/drafts/one').status_code == 204
    assert client.get('/api/drafts').json()['drafts'] == []


def test_a_draft_and_the_project_solve_the_same_name_each(server):
    client = server()
    client.post('/api/drafts', json={'name': 'one'})
    jobs = [client.post(f'{at}/api/jobs', json={'select': only('peak')}).json()['id'] for at in ('', '/drafts/one', '')]
    assert jobs == [1, 2, 1], 'the project waits for the solve that it has asked for, and not for that of a draft'


def test_a_draft_that_is_dropped_takes_its_solves_along(server, home):
    client = server()
    client.post('/api/drafts', json={'name': 'one'})
    for name in ('base', 'peak'):
        client.post('/drafts/one/api/jobs', json={'select': only(name)})
    client.delete('/api/drafts/one')
    job = client.post('/api/jobs', json={'select': only('base')}).json()['id']
    until(lambda: next(one for one in client.get('/api/jobs').json() if one['id'] == job)['state'] == 'done')
    client.post('/api/drafts', json={'name': 'one'})
    assert {one['state'] for one in client.get('/drafts/one/api/jobs').json()} == {'cancelled'}


def test_the_drafts_are_listed_while_one_comes_and_goes(server):
    """git makes and removes a folder file by file, and a list that was asked for meanwhile was an error."""
    client = server()
    client.post('/api/drafts', json={'name': 'other'})
    over = threading.Event()

    def look() -> set[tuple]:
        found = set()
        while not over.is_set():
            listed = client.get('/api/drafts').json()['drafts']
            found.add(tuple((one['name'], one['branch']) for one in listed))
        return found

    with ThreadPoolExecutor() as pool:
        looking = [pool.submit(look) for _ in range(3)]
        for _ in range(8):
            client.post('/api/drafts', json={'name': 'one'})
            client.delete('/api/drafts/one')
        over.set()
    found = set.union(*(one.result() for one in looking))
    other = ('other', 'draft/other')
    assert found == {(other,), (('one', 'draft/one'), other)}, 'a draft is there whole or not at all'


def test_a_draft_there_is_none_of(server):
    client = server()
    assert client.get('/drafts/nope/api/project').json() == {
        'problems': ["There is no draft 'nope'. The drafts are: none"]
    }
    page = client.get('/drafts/nope/')
    assert page.status_code == 404 and '<a href="../../">To the project</a>' in page.text
    assert '<script>' not in client.get('/drafts/<script>/').text


def test_the_page_of_a_draft_is_the_one_of_the_project(server):
    client = server()
    client.post('/api/drafts', json={'name': 'one'})
    assert client.get('/drafts/one/').text == client.get('/').text
    assert client.get('/drafts/one', follow_redirects=False).headers['location'] == 'one/', 'so its files are found'
    assert str(client.get('/drafts/one').url) == 'http://localhost/drafts/one/'


@pytest.mark.parametrize('site', ['cross-site', 'same-site'])
def test_a_page_of_another_site_changes_nothing(server, site: str):
    client = server()
    for method, path in (('POST', '/api/drafts'), ('PUT', '/api/files/spec.yaml'), ('DELETE', '/api/jobs/1')):
        sent = client.request(method, path, json={'name': 'one'}, headers={'sec-fetch-site': site})
        assert sent.status_code == 403
    assert client.get('/api/drafts', headers={'sec-fetch-site': site}).json()['drafts'] == [], 'to read is no change'
    for ours in ({'sec-fetch-site': 'same-origin'}, {}):
        name = f'a{len(ours)}'
        assert client.post('/api/drafts', json={'name': name}, headers=ours).status_code == 201


def test_an_agent_works_in_a_draft_and_what_it_does_is_a_commit(server, home):
    client = server()
    made = client.post('/api/drafts', json={'name': 'one', 'task': 'Add a scenario\nwith less demand'}).json()
    assert made['busy'] and made['tasks'][0]['state'] == 'running'
    now = rested(client)
    (task,) = now['tasks']
    assert (task['text'], task['state']) == ('Add a scenario\nwith less demand', 'done')
    assert task['output'].splitlines()[-1] == 'Done: ä' and task['ended']
    root = Path(made['path'])
    told = (root / 'told.txt').read_text()
    assert told.startswith('Add a scenario\nwith less demand\n') and 'workbench guide' in told
    message = git(root, 'log', '-1', '--format=%B')
    assert message.startswith('Add a scenario\n\nwith less demand\n\nThe agent said:\n\nI read')
    assert (len(now['commits']), now['files']) == (1, [])
    assert (now['commits'][0]['message'], now['commits'][0]['by']) == (message, 'somebody'), 'the page has it to read'
    client.post('/api/drafts/one/agent', json={'text': 'And another'})
    rested(client)
    assert (
        'the task was:\n\nAdd a scenario\nwith less demand\n\nand the answer:\n\nI read'
        in (root / 'told.txt').read_text()
    )
    assert [one['text'] for one in client.get('/api/drafts/one').json()['tasks']][-1] == 'And another'


def test_an_agent_is_stopped_and_what_it_has_done_is_kept(server):
    client = server()
    root = Path(client.post('/api/drafts', json={'name': 'one', 'task': 'Wait'}).json()['path'])
    until(lambda: (root / 'told.txt').is_file() and client.get('/api/drafts/one').json()['tasks'][0]['output'])
    for path in ('agent', 'propose'):
        refused = client.post(f'/api/drafts/one/{path}', json={'text': 'more', 'title': 'x'})
        assert refused.status_code == 422 and "at work in 'one'" in refused.json()['problems'][0]
    client.delete('/api/drafts/one/agent')
    now = client.get('/api/drafts/one').json()
    assert (now['busy'], now['tasks'][0]['state'], len(now['commits'])) == (False, 'stopped', 1)


def test_an_agent_that_does_not_end_when_told_is_ended(server, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr('workbench.agents.PATIENCE', 0.2)
    client = server(
        'import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint("deaf", flush=True)\ntime.sleep(60)'
    )
    client.post('/api/drafts', json={'name': 'one', 'task': 'x'})
    until(lambda: client.get('/api/drafts/one').json()['tasks'][0]['output'])
    since = time.monotonic()
    client.delete('/api/drafts/one/agent')
    assert client.get('/api/drafts/one').json()['tasks'][0]['state'] == 'stopped'
    assert time.monotonic() - since < 30, 'it would have slept for a minute'


@pytest.mark.parametrize(('task', 'state'), [('Fail', 'failed'), ('Leave something running', 'done')])
def test_an_agent_ends_with_all_it_has_started(server, task: str, state: str):
    """A process that it left running held its output open, so it never seemed to end."""
    client = server()
    client.post('/api/drafts', json={'name': 'one', 'task': task})
    assert rested(client)['tasks'][0]['state'] == state


def test_what_goes_wrong_for_an_agent_is_among_what_it_says(server, home):
    hook = home.root.parent / '.git' / 'hooks' / 'pre-commit'
    hook.write_text('#!/bin/sh\necho "the hook says no" >&2\nexit 1\n')
    hook.chmod(0o755)
    client = server()
    client.post('/api/drafts', json={'name': 'one', 'task': 'Fail'})
    now = rested(client)
    assert now['tasks'][0]['output'].splitlines()[1:] == ['I cannot', '', 'git says: the hook says no']
    assert now['files'] == ['told.txt'], 'what it did is there to commit'


@pytest.mark.parametrize('task', ['long ' * 40_000, 'In short\n' + 'long ' * 40_000], ids=['a line', 'a page'])
def test_an_agent_that_does_not_read_a_long_task_is_done_with_it(server, task: str):
    """No commit takes a message of any length, and the agent then seemed to be at work for good."""
    client = server('open("done.txt", "w").close()')
    client.post('/api/drafts', json={'name': 'one', 'task': task})
    now = rested(client)
    assert (now['tasks'][0]['state'], now['files'], len(now['commits'])) == ('done', [], 1)


@unix
def test_an_agent_ends_with_the_server(server):
    client = server('import os, time; print(os.getpid(), flush=True); time.sleep(60)')
    client.post('/api/drafts', json={'name': 'one', 'task': 'x'})
    process = until(lambda: client.get('/api/drafts/one').json()['tasks'][0]['output'])
    client.__exit__(None, None, None)
    with pytest.raises(ProcessLookupError):
        os.kill(int(process), 0)
    client.__enter__()


def test_a_draft_that_is_kept_keeps_what_was_asked_in_it(server):
    client = server()
    client.post('/api/drafts', json={'name': 'one', 'task': 'Wait'})
    until(lambda: client.get('/api/drafts/one').json()['files'])
    assert client.delete('/api/drafts/one').status_code == 422
    assert client.get('/api/drafts/one').json()['busy'], 'it was not dropped, so nobody stops its agent'


def test_a_draft_is_dropped_while_an_agent_works_in_it(server):
    client = server()
    client.post('/api/drafts', json={'name': 'one', 'task': 'Wait'})
    assert client.delete('/api/drafts/one?lost=true').status_code == 204
    assert client.get('/api/drafts').json()['drafts'] == []
    client.post('/api/drafts', json={'name': 'one'})
    assert client.get('/api/drafts/one').json()['tasks'] == [], 'it is another draft'


@pytest.mark.parametrize(
    ('agent', 'task', 'message'),
    [
        pytest.param(None, 'Add', 'This server has no agent', id='no agent'),
        pytest.param(AGENT, ' ', 'Say what', id='no task'),
    ],
)
def test_an_agent_that_is_not_asked(server, agent: str | None, task: str, message: str):
    client = server(agent)
    assert client.get('/api/drafts').json()['agent'] is bool(agent)
    client.post('/api/drafts', json={'name': 'one'})
    refused = client.post('/api/drafts/one/agent', json={'text': task})
    assert refused.status_code == 422 and message in refused.json()['problems'][0]


def test_what_an_agent_says_is_kept_from_the_end(server, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr('workbench.agents.MOST', 10)
    client = server('print("x" * 200_000 + "the last")')
    client.post('/api/drafts', json={'name': 'one', 'task': 'x'})
    assert rested(client)['tasks'][0]['output'] == f'xthe last{os.linesep}'[-10:]


def test_an_agent_that_does_not_start_says_so(home):
    with TestClient(create_app(home.root, home.root / 'runs', ['localhost'], ['no-such-agent'])) as client:
        client.base_url = 'http://localhost'
        client.post('/api/drafts', json={'name': 'one'})
        refused = client.post('/api/drafts/one/agent', json={'text': 'Add'})
        assert refused.status_code == 422 and "'no-such-agent'" in refused.json()['problems'][0]
        assert client.get('/api/drafts/one').json()['tasks'] == [], 'nobody was asked'


def test_an_agent_finds_the_command_that_the_guide_is_about(server, monkeypatch: pytest.MonkeyPatch):
    """The page was started by its full path, so the agent had no workbench to run."""
    paths = [one for one in os.environ['PATH'].split(os.pathsep) if not (Path(one) / 'workbench').exists()]
    monkeypatch.setenv('PATH', os.pathsep.join(paths))
    client = server('import shutil; print(shutil.which("workbench"))')
    client.post('/api/drafts', json={'name': 'one', 'task': 'x'})
    said = Path(rested(client)['tasks'][0]['output'].strip())
    assert said.with_suffix('') == Path(sys.executable).parent / 'workbench'


def test_an_agent_is_for_this_machine_alone(home, monkeypatch: pytest.MonkeyPatch):
    with pytest.raises(SystemExit, match='--agent goes with --host localhost alone'):
        main(['serve', '--project', str(home.root), '--host', '0.0.0.0', '--agent', 'true'])


def test_the_guide_names_every_command_and_every_folder(capsys: pytest.CaptureFixture[str], home):
    from workbench.cli import _parser
    from workbench.memory import DRAWING
    from workbench.project import Tile

    main(['guide', '--project', str(home.root)])
    guide = capsys.readouterr().out
    (commands,) = (one.choices for one in _parser()._actions if one.choices)
    assert {name for name in commands if f'workbench {name}' not in guide} == {'new', 'serve', 'guide'}, (
        'none of them is for it'
    )
    assert [name for name in DRAWING if f'`{name}' not in guide] == []
    assert [key for key in Tile.model_fields if f'``{key}' not in guide] == [], 'what a tile is, from its class'
