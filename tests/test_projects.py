"""One server has all the projects of a machine: it opens those that are there, and makes new ones."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from conftest import PATHWAY, ask, git, unix
from fastapi.testclient import TestClient

from workbench import Project, ProjectError, drafts, projects
from workbench.check import check
from workbench.cli import _listening, _words, main
from workbench.serve import PAGE, create_app


@pytest.fixture
def server() -> Iterator[TestClient]:
    """A server that was started in no project."""
    with TestClient(create_app(None, None, ['localhost'], others=True), base_url='http://localhost') as client:
        yield client


@pytest.fixture
def no_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A machine on which git is not installed."""
    (tmp_path / 'nothing').mkdir()
    monkeypatch.setenv('PATH', str(tmp_path / 'nothing'))


def test_a_new_project_is_opened_and_solved(server, tmp_path: Path):
    made = server.post('/api/projects', json={'path': str(tmp_path / 'my study'), 'example': 'pathway'}).json()
    assert (made['name'], made['path']) == ('my study', str(tmp_path / 'my study'))
    assert made['at'] == f'projects/{made["key"]}/' and made['key'].startswith('my-study-')
    there = f'/{made["at"]}api'
    assert server.get(f'{there}/project').json()['name'] == 'my study'
    assert server.get(f'{there}/check').json() == [], 'nothing is wrong with it'
    assert server.post(f'{there}/jobs', json={'select': {'scenario': ['base']}}).json()['state'] == 'queued'
    assert server.post(f'{there}/drafts', json={'name': 'one'}).status_code == 201, 'it is in git, with a commit'
    assert server.get(f'{there[:-4]}/drafts/one/api/project').json()['name'] == 'my study'
    refused = server.post(f'{there}/jobs', json={'select': {'scenario': ['nope']}})
    assert refused.status_code == 422 and "There is no scenario 'nope'" in refused.json()['problems'][0]


@pytest.mark.parametrize('example', projects.examples())
def test_every_example_is_a_project_without_a_problem(example: str, tmp_path: Path):
    made = projects.new(tmp_path / 'made', example)
    assert check(made, made.root / 'runs') == []
    assert not (made.root / 'runs').exists(), 'what was solved in the example is not of this project'
    assert git(made.root, 'status', '--porcelain') == '', 'all of it is committed'
    assert (made.root / '.gitignore').read_text().splitlines()[1:] == ['runs/', '__pycache__/']


def test_what_is_opened_is_remembered_and_forgotten(server, dispatch, home, tmp_path: Path):
    """Two servers, one after the other, have the same list, because it is the machine's."""
    other = projects.new(tmp_path / 'other', 'pathway').root
    for root in (home.root, other, home.root):
        assert server.post('/api/projects', json={'path': f' {root} '}).status_code == 201
    with TestClient(create_app(other, other / 'runs', others=True), base_url='http://localhost') as again:
        listed = again.get('/api/projects').json()
        assert [(one['name'], one['at'] == './') for one in listed['projects']] == [
            ('other', True), ('dispatch', False),
        ], 'the one opened last is first, and the one that the server was started with is where the server is'  # fmt: skip
        assert again.get('/api/drafts').json()['others'] is True
        assert again.delete(f'/api/projects/{listed["projects"][1]["key"]}').status_code == 204
        assert [one['name'] for one in again.get('/api/projects').json()['projects']] == ['other']
        gone = again.get(f'/{listed["projects"][1]["at"]}api/project')
        assert gone.status_code == 422 and 'No project that was opened here' in gone.json()['problems'][0]
        page = again.get(f'/{listed["projects"][1]["at"]}')
        assert page.status_code == 404 and '<a href="../">To the projects</a>' in page.text
    assert (home.root / 'spec.yaml').is_file(), 'the folder is as it was'


def test_a_folder_of_archives_is_opened_as_a_project_is(server, solved, tmp_path: Path):
    shutil.copytree(solved[1], tmp_path / 'sack' / 'runs')
    made = server.post('/api/projects', json={'path': str(tmp_path / 'sack')}).json()
    assert [one['name'] for one in server.get('/api/projects').json()['projects']] == ['sack']
    assert len(server.get(f'/{made["at"]}api/cases').json()) == 5, 'each of its runs is there'


@pytest.mark.parametrize(
    ('path', 'example', 'problem'),
    [
        pytest.param('{here}', None, 'has no spec.yaml to solve', id='no project'),
        pytest.param('{here}/none', None, 'has no spec.yaml to solve', id='no folder'),
        pytest.param('some/where', None, "'some/where' is no whole path", id='a path from nowhere'),
        pytest.param('', None, "'' is no whole path", id='nothing'),
        pytest.param('{here}', 'pathway', 'has something in it already', id='a folder in use'),
        pytest.param('{here}/file', 'pathway', 'has something in it already', id='a file'),
        pytest.param('{here}/file/below', 'pathway', 'cannot be written', id='below a file'),
        pytest.param('{here}/new', 'nope', 'The examples are: pathway, regions, trade', id='no such example'),
    ],
)
def test_what_cannot_be_opened_or_made_says_why(server, tmp_path: Path, path: str, example: str | None, problem: str):
    (tmp_path / 'file').write_text('something')
    refused = server.post('/api/projects', json={'path': path.format(here=tmp_path), 'example': example})
    assert refused.status_code == 422 and problem in refused.json()['problems'][0]
    assert server.get('/api/projects').json()['projects'] == [], 'nothing was opened'


@unix
def test_nobody_has_it_run_a_project_of_theirs(server, home, monkeypatch: pytest.MonkeyPatch):
    """On a shared machine everybody reaches this server, and the sources of a project may be any Python."""
    monkeypatch.setattr(os, 'getuid', lambda: home.root.stat().st_uid + 1)
    refused = server.post('/api/projects', json={'path': str(home.root)})
    assert refused.status_code == 422 and 'belongs to another user' in refused.json()['problems'][0]
    assert server.get('/api/projects').json()['projects'] == []


@unix
def test_nobody_puts_a_project_of_theirs_in_the_place_of_one_that_was_opened(
    server, home, monkeypatch: pytest.MonkeyPatch
):
    """Whether a folder is somebody else's was asked once, when it was opened."""
    there = server.post('/api/projects', json={'path': str(home.root)}).json()['at']
    assert server.get(f'/{there}api/project').status_code == 200
    monkeypatch.setattr(os, 'getuid', lambda: home.root.stat().st_uid + 1)
    refused = server.get(f'/{there}api/project')
    assert refused.status_code == 422 and 'belongs to another user' in refused.json()['problems'][0]


@pytest.mark.parametrize('theirs', ['sources', 'sources/planted.py'])
def test_nobody_puts_python_of_theirs_in_a_project_of_ours(server, home, monkeypatch: pytest.MonkeyPatch, theirs: str):
    """The folder alone was asked for its owner, and one that others may write to, such as a drop box, ran what they put in."""
    (home.root / 'sources' / 'planted.py').write_text('')
    there = server.post('/api/projects', json={'path': str(home.root)}).json()['at']
    monkeypatch.setattr(projects, '_mine', lambda path: path != home.root / theirs)
    for refused in (
        server.post('/api/projects', json={'path': str(home.root)}),
        server.get(f'/{there}api/check'),
    ):
        assert refused.status_code == 422
        assert f'{home.root / theirs} belongs to another user' in refused.json()['problems'][0]


@pytest.mark.skipif(sys.platform != 'win32', reason='another system tells the owner by a number')
def test_windows_tells_a_folder_of_ours_from_one_of_the_system(tmp_path: Path):
    projects.require_ours(tmp_path)
    subprocess.run(['icacls', tmp_path, '/setowner', os.environ['USERNAME']], check=True, capture_output=True)
    projects.require_ours(tmp_path)
    with pytest.raises(ProjectError, match='belongs to another user'):
        projects.require_ours(Path(os.environ['SYSTEMROOT']))


def test_a_server_that_others_reach_opens_nothing_else(home, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    with TestClient(create_app(home.root, home.root / 'runs')) as client:
        assert client.get('/api/drafts').json()['others'] is False
        for answer in (client.get('/api/projects'), client.post('/api/projects', json={'path': str(tmp_path)})):
            assert answer.status_code in (404, 405), 'there is no such thing to ask'
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match='Name one with --project'):
        main(['serve', '--host', '0.0.0.0'])


def test_a_page_of_another_site_opens_nothing(server, home):
    refused = server.post('/api/projects', json={'path': str(home.root)}, headers={'sec-fetch-site': 'cross-site'})
    assert refused.status_code == 403


def test_a_server_without_a_project_starts_on_the_list(server):
    assert server.get('/', follow_redirects=False).headers['location'] == 'projects/'


@pytest.mark.skipif(not (PAGE / 'index.html').is_file(), reason='the page is not built')
def test_the_page_is_there_for_the_list_and_for_each_project(server, tmp_path: Path):
    made = server.post('/api/projects', json={'path': str(tmp_path / 'one'), 'example': 'pathway'}).json()
    for at in ('/projects/', f'/{made["at"]}'):
        page = server.get(at)
        script = page.text.partition('src="./')[2].partition('"')[0]
        assert page.status_code == 200 and server.get(f'{at}{script}').status_code == 200


def test_a_home_that_cannot_be_written_keeps_no_project_from_being_served(home, machine: Path):
    (machine / 'projects.json').mkdir()
    with TestClient(create_app(home.root, home.root / 'runs', others=True), base_url='http://localhost') as client:
        assert client.get('/api/project').json()['name'] == 'dispatch'


def test_the_project_that_was_visited_last_is_the_first_on_the_list(server, tmp_path: Path):
    """It stayed where it was, as only the form to open a folder moved one up."""
    one = server.post('/api/projects', json={'path': str(tmp_path / 'one'), 'example': 'trade'}).json()
    server.post('/api/projects', json={'path': str(tmp_path / 'two'), 'example': 'trade'})
    listed = lambda: [known['name'] for known in server.get('/api/projects').json()['projects']]  # noqa: E731
    server.get(f'/{one["at"]}api/project')
    assert listed() == ['two', 'one'], 'what a page asks for is no visit'
    server.get(f'/{one["at"]}')
    assert listed() == ['one', 'two'], 'the page of one was opened after that of two'


def test_a_copy_that_fails_says_why_and_is_not_in_the_way(server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """It said "cannot be written: None", and left what it had copied, so that the next was refused."""

    def full(example: Path, folder: Path, **_: object) -> None:
        folder.mkdir()
        (folder / 'solve.yaml').write_text('')
        raise shutil.Error([(str(example / 'spec.yaml'), str(folder / 'spec.yaml'), 'No space left on device')])

    monkeypatch.setattr(shutil, 'copytree', full)
    refused = server.post('/api/projects', json={'path': str(tmp_path / 'one'), 'example': 'trade'})
    assert refused.status_code == 422 and 'No space left on device' in refused.json()['problems'][0]
    assert not (tmp_path / 'one').exists(), 'nothing is left of it'


def test_a_list_that_cannot_be_written_says_so(server, home, machine: Path):
    """It was an error of the server without a word."""
    (machine / 'projects.json').mkdir()
    refused = server.post('/api/projects', json={'path': str(home.root)})
    assert refused.status_code == 422
    assert refused.json()['problems'][0].startswith('The list of projects cannot be written, which is')


def test_a_new_project_in_a_repository_is_part_of_it(home):
    made = projects.new(home.root.parent / 'second', 'pathway').root
    assert not (made / '.git').exists()
    assert Path(git(made, 'rev-parse', '--show-toplevel')) == home.root.parent


def test_a_new_project_is_there_where_git_refuses_its_commit(server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """It was left half made: not on the list, and in the way of another of its name."""
    wrong = {'commit.gpgsign': 'true', 'gpg.format': 'openpgp', 'gpg.program': 'no-such-program'}
    monkeypatch.setenv('GIT_CONFIG_COUNT', str(len(wrong)))
    for at, (name, value) in enumerate(wrong.items()):
        monkeypatch.setenv(f'GIT_CONFIG_KEY_{at}', name)
        monkeypatch.setenv(f'GIT_CONFIG_VALUE_{at}', value)
    made = server.post('/api/projects', json={'path': str(tmp_path / 'one'), 'example': 'pathway'})
    assert made.status_code == 201
    there = f'/{made.json()["at"]}api'
    assert server.get(f'{there}/changes').json() is None, 'there is no commit to tell a change from'
    refused = server.post(f'{there}/drafts', json={'name': 'two'})
    assert refused.status_code == 422, 'a draft starts from a commit'


def test_a_machine_without_git_has_all_but_drafts(server, tmp_path: Path, no_git):
    """The menu of the page and the review were an error of the server where git was not installed."""
    made = server.post('/api/projects', json={'path': str(tmp_path / 'one'), 'example': 'pathway'}).json()
    there = f'/{made["at"]}api'
    besides = server.get(f'{there}/drafts')
    assert besides.status_code == 200
    assert (besides.json()['git'], besides.json()['base'], besides.json()['drafts']) == (False, None, [])
    assert server.get(f'{there}/changes').json() is None, 'nothing says what has changed'
    refused = server.post(f'{there}/drafts', json={'name': 'two'})
    assert refused.status_code == 422 and 'git is not installed here' in refused.json()['problems'][0]
    with pytest.raises(ProjectError, match='git is not installed here'):
        drafts.start(Project(made['path']), Path(made['path']) / 'runs', 'three')


def test_the_command_line_makes_one(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    main(['new', str(tmp_path / 'study'), '--example', 'trade'])
    assert capsys.readouterr().out.strip() == str(tmp_path / 'study')
    assert (tmp_path / 'study' / 'spec.yaml').read_bytes() == (PATHWAY.parent / 'trade' / 'spec.yaml').read_bytes()
    main(['new', str(tmp_path / 'other'), '--json'])
    assert json.loads(capsys.readouterr().out) == {'path': str(tmp_path / 'other')}


def test_a_program_that_starts_it_is_told_where_it_is_and_stops_it(tmp_path: Path):
    """`--port 0` said port 0, and said it to a pipe only once the server had ended."""
    process = subprocess.Popen(
        [sys.executable, '-m', 'workbench.cli', 'serve', '--port', '0', '--stop-with-stdin'],
        cwd=tmp_path, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    try:
        address = process.stdout.readline().strip()
        assert address.startswith('http://localhost:') and not address.endswith(':0')
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'{address}/api/projects') as answer:
            assert json.load(answer)['projects'] == []
        process.stdin.close()
        assert process.wait(timeout=20) == 0
    finally:
        process.kill()


def test_a_server_that_waits_for_its_input_to_close_solves_and_reviews(home):
    """On Windows, what it started waited for that input too, so the app never solved anything."""
    ask(home.root, peak={'demand': 1.2})
    process = subprocess.Popen(
        [sys.executable, '-m', 'workbench.cli', 'serve', '--project', home.root, '--port', '0', '--stop-with-stdin'],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    try:
        with httpx.Client(base_url=process.stdout.readline().strip(), timeout=60, trust_env=False) as client:
            assert client.post('/api/jobs', json={'select': {}}).json()['state'] == 'queued'
            until = time.monotonic() + 60
            while (state := client.get('/api/jobs').json()[0]['state']) in ('queued', 'running'):
                assert time.monotonic() < until, 'the solve does not end'
                time.sleep(0.1)
            assert state == 'done'
            assert [one['path'] for one in client.get('/api/changes').json()['files']] == ['data/scenario.csv']
    finally:
        process.kill()


def test_a_name_that_has_an_address_twice_is_served_there_once(monkeypatch: pytest.MonkeyPatch):
    address = (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 0))
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *_, **__: [address, address])
    (one,) = _listening('localhost', 0)
    one.close()


@pytest.mark.parametrize(
    ('command', 'windows', 'words'),
    [
        pytest.param('claude -p "a b"', False, ['claude', '-p', 'a b'], id='quotes'),
        pytest.param(r'my\ agent -p #1', False, ['my agent', '-p', '#1'], id='an escape'),
        pytest.param(r'C:\Users\me\agent.exe -p', True, [r'C:\Users\me\agent.exe', '-p'], id='a path of Windows'),
        pytest.param(
            r'"C:\My Files\a.exe" --may="x y"', True, [r'C:\My Files\a.exe', '--may=x y'], id='one with a space'
        ),
    ],
)
def test_the_command_of_an_agent_is_read_as_its_system_writes_it(command: str, windows: bool, words: list[str]):
    """A path of Windows lost its backslashes, so the agent was not found."""
    assert _words(command, windows=windows) == words


def test_the_address_of_an_ipv6_host_is_one_a_browser_takes(
    home, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """It never served, so the queue of its app was never closed, and a test of what is left waiting found it."""
    monkeypatch.setattr('workbench.cli.create_app', lambda *_, **__: None)
    monkeypatch.setattr('workbench.cli._listening', lambda *_: [socket.create_server(('127.0.0.1', 0))])
    monkeypatch.setattr('uvicorn.Server.run', lambda _, sockets: [one.close() for one in sockets])
    main(['serve', '--project', str(home.root), '--host', '::1', '--port', '0'])
    assert capsys.readouterr().out.startswith('http://[::1]:')


def test_a_port_that_is_taken_says_so(home):
    with socket.create_server(('127.0.0.1', 0)) as taken:
        port = str(taken.getsockname()[1])
        with pytest.raises(SystemExit, match='Choose another port with --port'):
            main(['serve', '--project', str(home.root), '--port', port, '--host', '127.0.0.1'])
