"""A server that a team shares: everybody has a name there, only drafts change the project, and the project follows origin."""

import base64
import json
import os
import shlex
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import uvicorn
from conftest import git
from fastapi.testclient import TestClient
from test_beside import until

from workbench import Project, ProjectError, changes, drafts, run, runs, team
from workbench.cli import main
from workbench.jobs import Queue
from workbench.serve import create_app

SECRET = 'as only the proxy knows'


def signed(person: str, secret: str = SECRET) -> dict[str, str]:
    """What the proxy sends along with a request of *person*."""
    return {'authorization': f'Basic {base64.b64encode(f"{person}:{secret}".encode()).decode()}'}


@pytest.fixture
def shared(home, gh: Path) -> Iterator[Callable[[str], TestClient]]:
    """The page of the project as each person of a team has it."""
    team._number.cache_clear()
    app = create_app(home.root, home.root / 'runs', secret=SECRET, often=0.1)
    with TestClient(app):
        yield lambda person: TestClient(app, headers=signed(person))
    team._number.cache_clear()


@pytest.fixture
def elsewhere(home, tmp_path: Path) -> Callable[[dict[str, str | None]], str]:
    """What changes files of the project on ``origin``, as a pull request does that is merged there. It returns the commit."""

    def merged(files: dict[str, str | None]) -> str:
        other = tmp_path / 'other'
        if not other.exists():
            git(tmp_path, 'clone', '-q', str(tmp_path / 'origin.git'), 'other')
        git(other, 'pull', '-q')
        for name, text in files.items():
            file = other / 'dispatch' / name
            file.unlink() if text is None else file.write_text(text)
        git(other, 'add', '--all')
        git(other, 'commit', '-qm', 'Merged')
        git(other, 'push', '-q')
        return git(other, 'rev-parse', 'HEAD')

    return merged


@pytest.mark.parametrize(
    'header',
    [
        pytest.param(None, id='none'),
        pytest.param('', id='an empty one'),
        pytest.param(signed('ada', 'a guess')['authorization'], id='another secret'),
        pytest.param(signed('ada', '')['authorization'], id='no secret'),
        pytest.param(signed('')['authorization'], id='no name'),
        pytest.param(signed('ada')['authorization'].replace('Basic', 'Bearer'), id='another kind'),
        pytest.param('Basic ada', id='no base64'),
        pytest.param(f'Basic {base64.b64encode(bytes([255, 58])).decode()}', id='no text'),
    ],
)
def test_nobody_is_let_in_without_the_secret(shared, header: str | None):
    assert team.who(header, SECRET) is None
    client = shared('ada')
    client.post('/api/drafts', json={'name': 'one'})
    client.headers.pop('authorization')
    headers = {} if header is None else {'authorization': header}
    named = headers | {'x-forwarded-user': 'ada', 'x-forwarded-email': 'ada@example.com'}
    for path in ('/', '/api/project', '/api/drafts', '/drafts/one/', '/drafts/one/api/project', '/docs'):
        found = client.get(path, headers=named)
        assert (found.status_code, found.json()) == (401, {'problems': ['Sign in first']}), path
    assert client.post('/drafts/one/api/jobs', json={'scenario': 'base'}, headers=named).status_code == 401


def test_who_did_what_is_kept(shared, home, gh: Path):
    ada, ben = shared('ada'), shared('ben')
    assert (ada.get('/api/project').json()['person'], ben.get('/api/project').json()['person']) == ('ada', 'ben')
    root = Path(ada.post('/api/drafts', json={'name': 'one', 'about': 'a try'}).json()['path'])
    for client, name in ((ada, 'mine'), (ben, 'ours')):
        assert client.put(f'/drafts/one/api/scenarios/{name}', json={'levers': {'demand': 0.5}}).status_code == 204
    assert git(root, 'log', '--format=%s, %an <%ae>, %cn', 'main..').splitlines() == [
        'Add scenarios/ours.yaml, ben <ben@users.noreply.github.com>, somebody',
        'Add scenarios/mine.yaml, ada <7+ada@users.noreply.github.com>, somebody',
    ], 'each with the address that GitHub knows them by, if it does'
    assert ben.get('/api/drafts').json()['drafts'] == [{'name': 'one', 'about': 'a try', 'by': 'ada', 'busy': False}]
    assert ben.post('/drafts/one/api/jobs', json={'scenario': 'mine'}).json()['by'] == 'ben'
    ben.post('/api/drafts/one/propose', json={'title': 'New', 'text': 'It is.'})
    assert 'It is.\n\nProposed by @ben in the workbench.\n\n## What it does' in gh.read_text(), (
        'the server opened it, and GitHub would not say who asked'
    )


@pytest.mark.parametrize('person', [pytest.param('cy', id='refuses'), pytest.param('dan', id='does not answer')])
def test_a_github_that_is_away_holds_up_one_save_and_not_each(shared, gh: Path, monkeypatch, person: str):
    monkeypatch.setattr('workbench.git.PATIENCE', 0.5)
    client = shared(person)
    root = Path(client.post('/api/drafts', json={'name': 'one'}).json()['path'])
    for name in ('first', 'second'):
        assert client.put(f'/drafts/one/api/scenarios/{name}', json={}).status_code == 204
    assert (
        git(root, 'log', '--format=%an <%ae>', 'main..').splitlines()
        == [f'{person} <{person}@users.noreply.github.com>'] * 2
    ), 'one for each save'
    assert gh.read_text().count(f'users/{person}') == 1


def test_only_a_draft_changes_the_project(shared, home):
    ada = shared('ada')
    ada.post('/api/drafts', json={'name': 'one'})
    model = ada.get('/api/model').json()
    board = {'digest': None, 'title': 'Mine', 'tiles': [{'tile': {'text': 'Hello'}}]}
    changes = {
        'dashboards/mine': board,
        'scenarios/mine': {'levers': {'demand': 0.5}},
        'model': model | {'text': f'{model["text"]}\n# mine\n'},
    }
    assert ada.get('/api/project').json()['fixed']
    assert not ada.get('/drafts/one/api/project').json()['fixed']
    for path, change in changes.items():
        refused = ada.put(f'/api/{path}', json=change)
        assert refused.status_code == 422 and 'only a draft changes it' in refused.json()['problems'][0], path
        assert git(home.root, 'status', '--porcelain', '.') == '', path
        assert ada.put(f'/drafts/one/api/{path}', json=change).is_success, path
    job = ada.post('/api/jobs', json={'scenario': 'base', 'levers': {'demand': 0.7}})
    assert job.status_code == 202, 'what is tried changes no file'


def test_a_draft_is_discarded_by_who_started_it(shared, home):
    ada, ben = shared('ada'), shared('ben')
    ada.post('/api/drafts', json={'name': 'one'})
    refused = ben.delete('/api/drafts/one?lost=true')
    assert (refused.status_code, refused.json()) == (
        422,
        {'problems': ["'one' is a draft of ada, who alone can discard it"]},
    )
    assert ada.delete('/api/drafts/one').status_code == 204
    drafts.start(home, home.root / 'runs', 'nobodys')
    assert ben.delete('/api/drafts/nobodys').status_code == 204, 'one that was started on the machine is for anybody'


@pytest.mark.parametrize('is_gone', [True, False])
def test_a_draft_that_is_discarded_while_somebody_looks_at_it_is_not_there(
    shared, home, monkeypatch: pytest.MonkeyPatch, is_gone: bool
):
    """git found its folder gone, and the server said nothing but *Internal Server Error*."""
    ben = shared('ben')
    ben.post('/api/drafts', json={'name': 'one'})
    look = changes._files

    def meanwhile(root: Path, commit: str) -> list[dict[str, object]]:
        if not is_gone:
            raise FileNotFoundError('something else')
        drafts.drop(home, drafts.find(home, home.root / 'runs', 'one'), lost=True)
        return look(root, commit)

    monkeypatch.setattr(changes, '_files', meanwhile)
    if not is_gone:
        with pytest.raises(FileNotFoundError, match='something else'):
            ben.get('/drafts/one/api/changes')
        return
    found = ben.get('/drafts/one/api/changes')
    assert (found.status_code, found.json()) == (422, {'problems': ["The draft 'one' is not there any more"]})


def test_the_project_follows_what_is_merged(shared, home, elsewhere, monkeypatch: pytest.MonkeyPatch):
    """The answer that a draft has worked out is the one of the project once the change is merged."""
    ada = shared('ada')
    ada.post('/api/drafts', json={'name': 'one'})
    before = ada.get('/api/drafts').json()['commit']
    ada.put('/drafts/one/api/scenarios/new', json={'levers': {'demand': 0.5}})
    ada.post('/drafts/one/api/jobs', json={'scenario': 'new'})
    until(lambda: ada.get('/drafts/one/api/jobs').json()[0]['state'] == 'done')
    ada.delete('/api/drafts/one?lost=true')
    monkeypatch.setattr(runs, '_solve', None)
    merged = elsewhere({'scenarios/new.yaml': 'levers: {demand: 0.5}\n'})
    until(lambda: ada.get('/api/drafts').json()['commit'] == merged != before)
    states = until(lambda: (now := _states(ada)) and now.get('new') == 'current' and now)
    assert states == {'base': 'unsolved', 'new': 'current', 'peak': 'unsolved'}
    assert ada.get('/api/figures').json()['rows'][0]['scenario'] == 'new'


def _states(client: TestClient) -> dict[str, str]:
    return {one['scenario']: one['state'] for one in client.get('/api/status').json()}


def test_a_project_that_broke_is_mended_by_what_comes_next(shared, home, elsewhere):
    ada = shared('ada')
    text = (home.root / 'project.yaml').read_text()
    elsewhere({'project.yaml': 'nothing: here\n'})
    until(lambda: ada.get('/api/project').status_code == 422)
    elsewhere({'project.yaml': text})
    until(lambda: ada.get('/api/project').status_code == 200)


def test_a_project_that_cannot_follow_says_so_until_it_can(shared, home, elsewhere):
    ada = shared('ada')
    until(lambda: ada.get('/api/drafts').json()['problem'] is None)
    before = git(home.root, 'rev-parse', 'HEAD')
    git(home.root, 'commit', '--allow-empty', '-qm', 'made on the machine')
    elsewhere({'scenarios/new.yaml': ''})
    problem = until(lambda: ada.get('/api/drafts').json()['problem'])
    assert 'fast-forward' in problem
    git(home.root, 'reset', '-q', '--hard', before)
    until(lambda: ada.get('/api/drafts').json()['problem'] is None)
    assert 'new' in ada.get('/api/project').json()['scenarios']


def test_a_draft_is_brought_up_to_date(shared, home, elsewhere):
    ada = shared('ada')
    root = Path(ada.post('/api/drafts', json={'name': 'one'}).json()['path'])
    ada.put('/drafts/one/api/scenarios/mine', json={'levers': {'demand': 0.5}})
    elsewhere({'scenarios/theirs.yaml': 'levers: {demand: 0.6}\n', 'scenarios/peak.yaml': None})
    until(lambda: ada.get('/api/drafts/one').json()['behind'] == 1)
    found = ada.post('/api/drafts/one/update', json={}).json()
    assert (found['both'], found['behind'], found['landed']) == ({}, 0, False)
    assert list(ada.get('/drafts/one/api/project').json()['scenarios']) == ['base', 'mine', 'theirs']
    assert git(root, 'log', '-1', '--format=%s, %an') == 'Take in what main has got, ada'
    assert [one['path'] for one in ada.get('/drafts/one/api/changes?since=main').json()['files']] == [
        'scenarios/mine.yaml'
    ], 'what the others did is no change of this draft'


def test_a_draft_whose_change_is_merged_has_landed(shared, elsewhere):
    """A pull request is often merged as one new commit, so that git alone does not say so."""
    ada = shared('ada')
    ada.post('/api/drafts', json={'name': 'one'})
    ada.put('/drafts/one/api/scenarios/mine', json={'levers': {'demand': 0.5}})
    assert not ada.get('/api/drafts/one').json()['landed']
    text = (Path(ada.get('/api/drafts/one').json()['path']) / 'scenarios' / 'mine.yaml').read_text()
    elsewhere({'scenarios/mine.yaml': text})
    until(lambda: ada.get('/api/drafts/one').json()['landed'])
    assert ada.post('/api/drafts/one/update', json={}).json()['landed'], 'and it has once it is up to date'
    ada.put('/drafts/one/api/scenarios/more', json={'levers': {'demand': 0.4}})
    assert not ada.get('/api/drafts/one').json()['landed'], 'until it changes something again'


#: The same line changed on both sides, and another one on each.
LEVERS = 'levers:\n  demand: {{default: {}}}\n  {}\nunits:\n  load: MW\n  size: MW\n  cost: EUR\n  p: {}\n'


@pytest.fixture
def crossed(home, tmp_path: Path) -> drafts.Draft:
    """A draft that has changed a line of ``project.yaml`` that the project has changed as well."""

    def write(root: Path, *parts: object) -> None:
        (root / 'project.yaml').write_text(LEVERS.format(*parts))

    write(home.root, 1.0, '# a lever', 'MW')
    git(home.root, 'commit', '-qam', 'units')
    draft = drafts.start(home, home.root / 'runs', 'one')
    write(draft.root, 2.0, '# a lever', 'GW')
    drafts.commit(draft, 'mine')
    write(home.root, 3.0, '# a lever of theirs', 'MW')
    git(home.root, 'commit', '-qam', 'theirs')
    return draft


@pytest.mark.parametrize(('keep', 'demand'), [('draft', 2.0), ('base', 3.0)])
def test_somebody_says_whose_lines_stay_where_both_changed_them(crossed, keep: str, demand: float):
    before = git(crossed.root, 'rev-parse', 'HEAD')
    assert drafts.update(crossed) == {
        'project.yaml': [
            '@@',
            '-  demand: {default: 3.0}',
            '-  # a lever of theirs',
            '+  demand: {default: 2.0}',
            '+  # a lever',
        ]
    }, 'the lines of the project, and then those of the draft'
    assert (git(crossed.root, 'rev-parse', 'HEAD'), git(crossed.root, 'status', '--porcelain', '.')) == (before, '')
    assert drafts.update(crossed, keep) == {}
    settings = Project(crossed.root).settings
    assert (settings.levers['demand'].default, settings.units['p']) == (demand, 'GW'), (
        'what only one of the two has changed is there either way'
    )
    assert drafts.state(crossed)['behind'] == 0


def test_the_command_line_brings_a_draft_up_to_date(crossed, capsys: pytest.CaptureFixture[str]):
    command = ['draft', 'update', '--project', str(crossed.root)]
    with pytest.raises(SystemExit, match=r'the same lines of project\.yaml(.|\n)*\n-  demand: {default: 3.0}\n'):
        main(command)
    main([*command, '--keep', 'draft', '--json'])
    assert json.loads(capsys.readouterr().out)['behind'] == 0


def test_two_changes_that_do_not_go_together_leave_the_draft_as_it_was(home):
    """Each adds the same parameter in a place of its own, which are no lines that both have changed."""
    model = home.root / 'model.yaml'
    text = model.read_text()
    draft = drafts.start(home, home.root / 'runs', 'one')
    (draft.root / 'model.yaml').write_text(text.replace('parameters:\n', 'parameters:\n          extra: {dims: []}\n'))
    drafts.commit(draft, 'mine')
    model.write_text(
        text.replace('load: {dims: [time]}\n', 'load: {dims: [time]}\n          extra: {dims: [], dtype: int}\n')
    )
    git(home.root, 'commit', '-qam', 'theirs')
    before = git(draft.root, 'rev-parse', 'HEAD')
    with pytest.raises(ProjectError, match=r'do not go together, so nothing is changed.*extra'):
        drafts.update(draft)
    assert (git(draft.root, 'rev-parse', 'HEAD'), git(draft.root, 'status', '--porcelain', '.')) == (before, '')


def test_what_one_removed_and_the_other_changed_is_joined_by_hand(home):
    draft = drafts.start(home, home.root / 'runs', 'one')
    (draft.root / 'scenarios' / 'peak.yaml').unlink()
    drafts.commit(draft, 'mine')
    (home.root / 'scenarios' / 'peak.yaml').write_text('levers: {demand: 1.5}\n')
    git(home.root, 'commit', '-qam', 'theirs')
    assert drafts.update(draft) == {'scenarios/peak.yaml': []}
    with pytest.raises(
        ProjectError, match=r'One of the two has removed .* scenarios/peak.yaml. Join draft/one and main'
    ):
        drafts.update(draft, 'draft')
    assert drafts.state(draft)['behind'] == 1 and not drafts.state(draft)['files']


def test_what_is_in_no_commit_is_not_joined(crossed):
    (crossed.root / 'scenarios' / 'new.yaml').write_text('')
    with pytest.raises(ProjectError, match='Commit them first'):
        drafts.update(crossed)


def test_a_joined_draft_has_the_answers_that_are_there(home, monkeypatch: pytest.MonkeyPatch):
    draft = drafts.start(home, home.root / 'runs', 'one')
    (home.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.5}\n')
    git(home.root, 'add', '.')
    git(home.root, 'commit', '-qm', 'theirs')
    run(home, 'new', runs=home.root / 'runs')
    monkeypatch.setattr(runs, '_solve', None)
    drafts.update(draft)
    states = {one['scenario']: one['state'] for one in runs.status(Project(draft.root), draft.runs)}
    assert states == {'base': 'unsolved', 'new': 'current', 'peak': 'unsolved'}


def test_what_a_discarded_draft_has_solved_is_not_solved_again(home, monkeypatch: pytest.MonkeyPatch):
    folder = home.root / 'runs'
    run(home, 'base', runs=folder)
    draft = drafts.start(home, folder, 'one')
    solved, _ = run(Project(draft.root), 'peak', runs=draft.runs)
    drafts.drop(home, draft)
    assert [one.run for one in runs.every(folder)] == [runs.find(folder, 'base').run], 'the project never asked it'
    assert [one.name for one in (folder / runs.KEPT).glob('*.json')] == [f'{solved.run}.json'], 'what it had is there'
    monkeypatch.setattr(runs, '_solve', None)
    other = drafts.start(home, folder, 'two')
    for project, into in ((Project(other.root), other.runs), (home, folder)):
        found, again = run(project, 'peak', runs=into)
        assert (found.run, again) == (solved.run, False)
    drafts.drop(home, other)


SLOW = 'import time\n\ndef cost(raw, levers):\n    time.sleep(600)\n'


@pytest.fixture
def slow(home) -> Project:
    """The project with solves that do not end."""
    (home.root / 'bindings' / 'cost.sql').unlink()
    (home.root / 'bindings' / 'cost.py').write_text(SLOW)
    return home


def states(queue: Queue) -> dict[str, str]:
    return {job.label: job.state for job in queue.jobs}


def test_a_queue_goes_on_where_the_last_one_ended(slow, tmp_path: Path):
    folder, file = slow.root / 'runs', tmp_path / 'queue'
    draft = drafts.start(slow, folder, 'gone')
    first = Queue(file)
    for scenario, by in (('base', 'ada'), ('peak', 'ben')):
        first.submit(slow.root, folder, scenario, {}, by)
    first.submit(draft.root, draft.runs, 'base', {'demand': 0.5})
    cancelled = first.submit(slow.root, folder, 'base', {'demand': 0.7})
    first.cancel(cancelled.id)
    until(lambda: states(first)['base'] == 'running')
    assert [first.ahead(job) for job in first.jobs[:3]] == [0, 1, 2]
    first.close()
    drafts.drop(slow, draft)
    again = Queue(file)
    until(lambda: states(again)['base'] == 'running')
    assert [(job.id, job.label, job.by, job.state) for job in again.jobs] == [
        (1, 'base', 'ada', 'running'),
        (2, 'peak', 'ben', 'queued'),
    ], 'without what was cancelled, and what was of a draft that is gone'
    broken = until(lambda: (text := file.read_text()) and 'running' in text and text)
    again.close()
    file.write_text(broken)
    last = Queue(file)
    until(lambda: states(last)['peak'] == 'running')
    assert last.jobs[0].state == 'failed' and 'broke off' in last.jobs[0].error, 'it may be why the server did'
    last.close()


def test_a_queue_that_has_done_everything_leaves_nothing(home, tmp_path: Path):
    queue = Queue(tmp_path / 'queue')
    job = queue.submit(home.root, home.root / 'runs', 'base', {})
    until(lambda: job.state == 'done')
    until(lambda: (tmp_path / 'queue').read_text() == '[]')
    queue.close()


def test_a_team_has_its_queue_written_down_and_nobody_else(slow, gh):
    for secret in (None, SECRET):
        with TestClient(create_app(slow.root, slow.root / 'runs', secret=secret), headers=signed('ada')) as client:
            client.post('/api/jobs', json={'scenario': 'base'})
            assert client.get('/api/jobs').json()[0]['ahead'] == 0
        assert (slow.root / 'runs' / '.queue').exists() == bool(secret)


def test_the_server_stops_following_when_it_ends(home, gh):
    with TestClient(create_app(home.root, home.root / 'runs', secret=SECRET), headers=signed('ada')):
        assert [one for one in threading.enumerate() if one.name == 'workbench-follow']
    assert not [one for one in threading.enumerate() if one.name == 'workbench-follow'], 'at once, and not in a minute'


@pytest.mark.parametrize(
    ('secret', 'more', 'message'),
    [
        pytest.param(None, [], 'needs a secret of 16 characters', id='no secret'),
        pytest.param('too short', [], 'needs a secret of 16 characters', id='a short secret'),
        pytest.param(SECRET, ['--agent', 'true'], 'Leave out --agent', id='an agent'),
    ],
)
def test_a_server_that_is_not_for_a_team(home, monkeypatch: pytest.MonkeyPatch, secret, more: list[str], message: str):
    monkeypatch.delenv(team.SECRET, raising=False)
    if secret:
        monkeypatch.setenv(team.SECRET, secret)
    with pytest.raises(SystemExit, match=message):
        main(['serve', '--team', '--project', str(home.root), *more])


def test_what_the_server_starts_does_not_have_the_secret(home, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(team.SECRET, SECRET)
    served = []
    monkeypatch.setattr(uvicorn, 'run', lambda app, **_: served.append((app, dict(os.environ))))
    main(shlex.split(f'serve --team --host 0.0.0.0 --project {home.root}'))
    ((app, environment),) = served
    assert team.SECRET not in environment
    with TestClient(app) as client:
        assert client.get('/api/project').status_code == 401
        assert client.get('/api/project', headers=signed('ada')).status_code == 200
