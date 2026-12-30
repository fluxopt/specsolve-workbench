"""A draft is a project like any other, beside the one it was started from, and ends in a pull request."""

import json
import os
import shutil
from pathlib import Path

import pytest
from conftest import git

import workbench.git
from workbench import Project, ProjectError, changes, drafts, run, runs
from workbench.cli import main


def folder(project: Project) -> Path:
    return project.root / 'runs'


def states(root: Path) -> dict[str, str]:
    return {one['scenario']: one['state'] for one in runs.status(Project(root), root / 'runs')}


def test_a_draft_has_the_answers_of_the_project_and_changes_none_of_it(home):
    run(home, 'base', runs=folder(home))
    before = git(home.root, 'rev-parse', 'HEAD')
    draft = drafts.start(home, folder(home), 'dearer', 'coal at twice its cost')
    assert states(draft.root) == {'base': 'current', 'peak': 'unsolved'}, 'what is solved comes along'
    (draft.root / 'data' / 'units.csv').write_text('unit,site,cost,size\ncoal,north,40,50\ngas,south,45.5,80\n')
    assert states(draft.root)['base'] == 'changed'
    now, solved = run(Project(draft.root), 'base', runs=draft.runs)
    assert solved
    assert states(home.root) == {'base': 'current', 'peak': 'unsolved'}
    assert not (folder(home) / now.run).exists()
    assert (git(home.root, 'status', '--porcelain', '.'), git(home.root, 'rev-parse', 'HEAD')) == ('', before)
    (one,) = drafts.every(home, folder(home))
    assert drafts.state(one) == {
        'name': 'dearer', 'path': str(draft.root), 'branch': 'draft/dearer', 'about': 'coal at twice its cost', 'by': None,
        'base': 'main', 'behind': 0, 'landed': False, 'commits': [], 'files': ['data/units.csv'], 'unsent': 0, 'pull': None, 'link': None,
    }  # fmt: skip


def test_what_a_draft_has_solved_the_project_does_not_solve_again(home, monkeypatch: pytest.MonkeyPatch):
    draft = drafts.start(home, folder(home), 'one')
    first, _ = run(Project(draft.root), 'peak', runs=draft.runs)
    other = drafts.start(home, folder(home), 'other')
    monkeypatch.setattr(runs, '_solve', None)
    for project, into in ((home, folder(home)), (Project(other.root), other.runs)):
        found, solved = run(project, 'peak', runs=into)
        assert (found.run, solved, list(found.asked)) == (first.run, False, ['peak'])
        for file in (one for one in (draft.runs / first.run).rglob('*') if one.is_file()):
            assert file.samefile(into / first.run / file.relative_to(draft.runs / first.run)), 'no room taken twice'
    drafts.drop(home, draft, lost=True)
    assert runs.compare(folder(home), 'peak', first.run)['objective'].height == 1, 'the archive outlives the draft'


def test_a_draft_is_reviewed_beside_what_the_project_solves_later(home):
    """A run that the project solved after the draft was started was not there to compare with."""
    draft = drafts.start(home, folder(home), 'one')
    (draft.root / 'scenarios' / 'peak.yaml').write_text('levers: {demand: 1.2}')
    now, _ = run(Project(draft.root), 'peak', runs=draft.runs)
    before, _ = run(home, 'peak', runs=folder(home))
    (one,) = changes.read(Project(draft.root), draft.runs, 'main')['scenarios']
    assert (one['before'], one['now']) == ({'run': before.run, 'solved': True}, {'run': now.run, 'solved': True})
    assert runs.find(draft.runs, 'peak').run == now.run, 'the answer of the draft stays the one of its scenario'
    assert runs.compare(draft.runs, before.run, now.run)['levers'] == {'demand': (1.4, 1.2)}


def test_a_draft_is_compared_with_the_branch_it_was_started_from(home):
    git(home.root, 'checkout', '-b', 'mine')
    (home.root / 'scenarios' / 'mine.yaml').write_text('levers: {demand: 0.9}')
    git(home.root, 'add', '.')
    git(home.root, 'commit', '-m', 'mine')
    draft = drafts.start(home, folder(home), 'one')
    (draft.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.8}')
    assert drafts.commit(draft, 'one more') and not drafts.commit(draft, 'nothing more')
    found = changes.read(Project(draft.root), draft.runs, 'main')
    assert [file['path'] for file in found['files']] == ['scenarios/new.yaml'], 'and not mine.yaml as well'
    assert (drafts.state(draft)['base'], [one['message'] for one in drafts.state(draft)['commits']]) == (
        'mine',
        ['one more'],
    )


def test_what_no_commit_has_comes_along(home):
    """Large tables are often outside git, and without them a draft could not be asked anything."""
    (home.root / 'data' / 'big.secret').write_text('1')
    (home.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.8}')
    (home.root / 'scenarios' / 'peak.yaml').unlink()
    without, along = (drafts.start(home, folder(home), name, along=name == 'b') for name in 'ab')
    for draft, scenarios in ((without, {'base', 'peak'}), (along, {'base', 'new'})):
        assert (draft.root / 'data' / 'big.secret').read_text() == '1'
        assert set(Project(draft.root).scenarios) == scenarios
    assert [len(drafts.state(draft)['commits']) for draft in (without, along)] == [0, 1]
    assert changes.paths(home.root, 'HEAD') == ['scenarios/new.yaml', 'scenarios/peak.yaml'], 'the project keeps them'


def test_a_draft_is_proposed_with_what_it_does(home, gh: Path):
    run(home, 'base', runs=folder(home))
    draft = drafts.start(home, folder(home), 'less')
    (draft.root / 'scenarios' / 'base.yaml').write_text('levers: {demand: 0.5}')
    (draft.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.6}')
    run(Project(draft.root), 'base', runs=draft.runs)
    (draft.root / 'README.md').write_text('mine')
    found = drafts.propose(draft, 'Half the demand', 'Because it fell.')
    assert found == {'pull': 'https://github.com/o/r/pull/7', 'link': None, 'problem': None}
    assert git(home.root, 'show', '--format=%an: %s', '--name-only', 'origin/draft/less').splitlines() == [
        'somebody: Half the demand', '', 'dispatch/README.md', 'dispatch/scenarios/base.yaml',
        'dispatch/scenarios/new.yaml',
    ], 'all that changed is in it, and the runs are not'  # fmt: skip
    said = gh.read_text()
    for part in ('title=Half the demand', 'head=draft/less', 'base=main', 'body=Because it fell.\n\n## What it does'):
        assert part in said
    assert '| before | 3,620 |\n| now | 1,300 |' in said, 'the objective, as the project names no figures'
    assert '- p: 130 -> 65, added up' in said
    assert '### new\n\nIt is not solved yet.' in said
    state = drafts.state(draft)
    assert (state['pull'], state['unsent'], state['files']) == (found['pull'], 0, [])
    (draft.root / 'README.md').write_text('mine, again')
    assert drafts.propose(draft, 'A word')['pull'] == found['pull']
    assert gh.read_text().count('title=') == 1, 'the pull request that is there is the one'
    assert git(home.root, 'log', '-1', '--format=%s', 'origin/draft/less') == 'A word'
    drafts.drop(home, draft)
    assert (drafts.every(home, folder(home)), git(home.root, 'branch', '--list', 'draft/*')) == ([], '')


def test_a_branch_is_pushed_where_nobody_can_open_a_pull_request(home, gh: Path):
    gh.with_name('gh.log.fails').touch()
    hook = home.root.parent / 'origin.git' / 'hooks' / 'post-receive'
    hook.write_text("#!/bin/sh\necho 'Create a pull request by visiting:'\necho '  https://example.com/new/x'\n")
    hook.chmod(0o755)
    draft = drafts.start(home, folder(home), 'one')
    (draft.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.6}')
    found = drafts.propose(draft, 'One more')
    assert (found['pull'], found['link']) == (None, 'https://example.com/new/x'), 'the address is the one git prints'
    assert found['problem'] == 'The pull request was not opened. gh says: gh: Validation Failed (HTTP 422)'
    assert drafts.state(draft)['link'] == 'https://example.com/new/x'
    assert git(home.root, 'log', '-1', '--format=%s', 'origin/draft/one') == 'One more'


@pytest.mark.parametrize(
    ('files', 'title', 'message'),
    [
        pytest.param({}, 'Nothing', "'one' changes nothing yet", id='nothing changed'),
        pytest.param({'scenarios/new.yaml': 'levers: {demand: 1}'}, ' ', 'needs a title', id='no title'),
        pytest.param({'scenarios/new.yaml': 'levers: {wind: 1}'}, 'New', "declares no lever 'wind'", id='a problem'),
    ],
)
def test_what_is_not_worth_a_pull_request_is_not_pushed(home, gh: Path, files, title: str, message: str):
    draft = drafts.start(home, folder(home), 'one')
    for name, text in files.items():
        (draft.root / name).write_text(text)
    with pytest.raises(ProjectError, match=message):
        drafts.propose(draft, title)
    assert not gh.exists()
    assert git(home.root, 'ls-remote', 'origin').count('\n') == 1, 'HEAD and main, and no draft'


def test_a_draft_of_a_repository_without_a_remote_is_no_pull_request(home):
    git(home.root, 'remote', 'remove', 'origin')
    draft = drafts.start(home, folder(home), 'one')
    (draft.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.6}')
    with pytest.raises(ProjectError, match="has no remote 'origin'"):
        drafts.propose(draft, 'New')


def test_a_branch_is_pushed_where_gh_is_not_installed(home, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / 'bin').mkdir()
    (tmp_path / 'bin' / 'git').symlink_to(shutil.which('git'))
    monkeypatch.setenv('PATH', str(tmp_path / 'bin'))
    draft = drafts.start(home, folder(home), 'one')
    (draft.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.6}')
    assert drafts.propose(draft, 'New')['problem'].endswith("GitHub's gh is not installed here")
    assert git(home.root, 'log', '-1', '--format=%s', 'origin/draft/one') == 'New'


@pytest.mark.parametrize(
    ('before', 'name', 'message'),
    [
        pytest.param([], '../up', 'cannot be the name', id='no name'),
        pytest.param([['branch', 'draft/one']], 'one', "'draft/one' already", id='a branch by that name'),
        pytest.param([['checkout', '--detach']], 'one', 'on no branch', id='no branch to propose it to'),
    ],
)
def test_a_draft_that_cannot_be_started(home, before: list[list[str]], name: str, message: str):
    for command in before:
        git(home.root, *command)
    with pytest.raises(ProjectError, match=message):
        drafts.start(home, folder(home), name)
    assert drafts.every(home, folder(home)) == []


def test_a_draft_needs_a_repository(dispatch, tmp_path: Path):
    project = dispatch({})
    with pytest.raises(ProjectError, match='in no git repository'):
        drafts.start(project, folder(project), 'one')
    assert drafts.every(project, folder(project)) == []


def test_a_draft_is_started_from_the_project(home):
    draft = drafts.start(home, folder(home), 'one')
    with pytest.raises(ProjectError, match='This is a draft already'):
        drafts.start(Project(draft.root), draft.runs, 'two')


def test_work_that_is_nowhere_else_is_not_dropped_unasked(home):
    draft = drafts.start(home, folder(home), 'one')
    (draft.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.6}')
    with pytest.raises(ProjectError, match='has 0 commits and 1 changed file that are nowhere else'):
        drafts.drop(home, draft)
    drafts.commit(draft, 'new')
    with pytest.raises(ProjectError, match='has 1 commit and 0 changed files'):
        drafts.drop(home, draft)
    assert draft.root.is_dir()
    drafts.drop(home, draft, lost=True)
    assert not draft.root.exists()
    assert git(home.root, 'branch', '--list') == '* main'


@pytest.mark.parametrize('known', [pytest.param(False, id='new files'), pytest.param(True, id='files that git knows')])
def test_a_commit_has_the_files_it_names_alone(home, known: bool):
    draft = drafts.start(home, folder(home), 'one')
    for demand in (0.5, 0.6) if known else (0.6,):
        drafts.commit(draft, 'both')
        for name in ('n?w', 'new'):
            (draft.root / 'scenarios' / f'{name}.yaml').write_text(f'levers: {{demand: {demand}}}')
    assert drafts.commit(draft, 'one of them', 'scenarios/n?w.yaml')
    assert git(draft.root, 'status', '--porcelain', '.').split() == [
        'M' if known else '??',
        'dispatch/scenarios/new.yaml',
    ], 'a name is no pattern, and nothing else is on its way'


def test_runs_are_no_change_where_git_does_not_ignore_them(home):
    (home.root.parent / '.gitignore').write_text('')
    git(home.root, 'commit', '-am', 'ignore nothing')
    draft = drafts.start(home, folder(home), 'one')
    run(Project(draft.root), 'base', runs=draft.runs)
    (draft.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.6}')
    drafts.commit(draft, 'new')
    assert git(draft.root, 'show', '--format=', '--name-only') == 'dispatch/scenarios/new.yaml'


def test_a_commit_is_made_where_git_does_not_know_who_works_here(home, monkeypatch: pytest.MonkeyPatch):
    for name in ('user.name', 'user.email'):
        git(home.root, 'config', '--unset', name)
    git(home.root, 'config', 'user.useConfigOnly', 'true')
    for name in ('GIT_CONFIG_GLOBAL', 'GIT_CONFIG_SYSTEM'):
        monkeypatch.setenv(name, os.devnull)
    draft = drafts.start(home, folder(home), 'one')
    (draft.root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.6}')
    drafts.commit(draft, 'new')
    assert git(draft.root, 'log', '-1', '--format=%an <%ae>') == 'workbench <workbench@localhost>'


def test_git_has_nobody_to_ask(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A password that git asked for on the terminal of the server held up a page that never saw the question."""
    monkeypatch.setenv('GIT_TERMINAL_PROMPT', '1')
    asking = 'alias.asking=!echo $GIT_TERMINAL_PROMPT $(ps -o sid= $$)'
    prompt, session = workbench.git.told(tmp_path, '-c', asking, 'asking').split()
    assert prompt == '0'
    assert int(session) != os.getsid(0)


def test_the_command_line_does_all_of_it(home, gh: Path, capsys: pytest.CaptureFixture[str]):
    def said(*command: str, project: Path = home.root) -> str:
        main([*command, '--project', str(project)])
        return capsys.readouterr().out

    root = Path(said('draft', 'new', 'one', '--about', 'more of it').strip())
    (root / 'scenarios' / 'new.yaml').write_text('levers: {demand: 0.6}')
    assert said('draft', 'list').splitlines() == [
        'one                  0 commits, 1 file not committed',
        f'    {root}',
    ]
    assert said('draft', 'propose', '--title', 'One more', project=root) == 'https://github.com/o/r/pull/7\n', (
        'in its folder it needs no name'
    )
    (one,) = json.loads(said('draft', 'list', '--json', project=root))
    assert (one['name'], one['about'], len(one['commits'])) == ('one', 'more of it', 1), 'a draft knows of the others'
    assert 'It is not solved yet.' in said('review', '--branch', project=root)
    assert said('review', project=root) == 'Nothing has changed.\n', 'since the last commit'
    for command, message in (
        (['drop', 'one', '--project', str(root)], 'the folder of the draft'),
        (['drop', 'two', '--project', str(home.root)], "no draft 'two'. The drafts are: one"),
        (['propose', '--title', 'x', '--project', str(home.root)], 'This is the project and no draft'),
    ):
        with pytest.raises(SystemExit, match=message):
            main(['draft', *command])
    said('draft', 'drop', 'one')
    assert said('draft', 'list') == ''
