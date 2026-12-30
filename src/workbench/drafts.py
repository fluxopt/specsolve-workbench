"""Drafts: a change that is made beside the project, and ends in a pull request.

    runs/.drafts/<name>/    the repository at the branch draft/<name>, a git worktree

In it is the project folder as it was at the last commit. It is a project
like any other, so everything that works on one works on a draft: a person or
an agent edits its files, checks, solves and compares, and the project stays
as it is. It starts with the project's runs, so that only what a change asks
anew is solved.

git keeps all there is to know of a draft. The branch it was started from is
its upstream, what it is for is its description, and its commits are its
history.
"""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from workbench import changes, effects, git, runs
from workbench.changes import DRAFT
from workbench.check import check
from workbench.memory import DRAWING
from workbench.project import Project, ProjectError

#: Who a commit is by, where git does not know who works here.
SOMEBODY = ('-c', 'user.name=workbench', '-c', 'user.email=workbench@localhost')
#: A file is meant by its name. Without this, git 2.56 takes ``n?w.yaml`` for ``new.yaml`` as well.
NAMED = '--literal-pathspecs'
#: How many entries that move a pull request names for each scenario.
MOST = 6


@dataclass(frozen=True)
class Draft:
    """A change beside the project.

    Attributes:
        name: What it is called, and its branch after ``draft/``.
        root: Its project folder.
    """

    name: str
    root: Path

    @property
    def runs(self) -> Path:
        """Its folder of runs."""
        return self.root / 'runs'

    @property
    def branch(self) -> str:
        """Its branch."""
        return f'{DRAFT}{self.name}'


def every(project: Project, folder: Path) -> list[Draft]:
    """The drafts of the project whose runs are in *folder*, or of the one that *folder* is a draft of, by name."""
    below = git.asked(project.root, 'rev-parse', '--show-prefix') or ''
    places = sorted((runs.home_of(folder) / runs.DRAFTS).glob('*'))
    return [Draft(place.name, place / below) for place in places if (place / '.git').exists()]


def find(project: Project, folder: Path, name: str | None) -> Draft:
    """The draft *name*, or the one that the project folder is in where that is ``None``.

    Raises:
        ProjectError: There is none by that name.
    """
    known = {draft.name: draft for draft in every(project, folder)}
    if name is None:
        name = next((one.name for one in known.values() if one.root == project.root), None)
        if name is None:
            raise ProjectError('This is the project and no draft. Name one, or run this in the folder of one')
    if name not in known:
        raise ProjectError(f"There is no draft '{name}'. The drafts are: {', '.join(known) or 'none'}")
    return known[name]


def start(project: Project, folder: Path, name: str, about: str = '', *, along: bool = False) -> Draft:
    """Start a draft from the last commit of the branch that the project is on.

    Files that git ignores, such as large tables under ``data/``, are copied,
    since the change may read them and no commit has them.

    Args:
        project: The project folder.
        folder: Its runs. What answers a scenario now does so in the draft.
        name: What to call it.
        about: What it is for.
        along: Whether it starts with what has changed in the project folder
            since the last commit, as a commit of its own. The project keeps
            its changes.

    Raises:
        ProjectError: A name that is taken or no name, a project that is in no
            repository or on no branch, or what git refuses.
    """
    root = project.root
    if not re.fullmatch(r'\w[\w-]*', name):
        raise ProjectError(f"'{name}' cannot be the name of a draft. Use letters, digits, - and _")
    if runs.home_of(folder) != folder:
        raise ProjectError('This is a draft already. Start another one from the project')
    if git.asked(root, 'rev-parse', 'HEAD') is None:
        raise ProjectError('A draft is a branch, and the project folder is in no git repository with a commit')
    base = git.asked(root, 'symbolic-ref', '--short', 'HEAD')
    if base is None:
        raise ProjectError('The project is on no branch, so there is none to propose a change to. Check one out first')
    below = git.asked(root, 'rev-parse', '--show-prefix') or ''
    place = folder.resolve() / runs.DRAFTS / name
    draft = Draft(name, place / below)
    git.told(root, 'worktree', 'add', '--track', '-b', draft.branch, str(place), base)
    if about:
        git.told(draft.root, 'config', f'branch.{draft.branch}.description', about)
    _bring(
        root,
        draft.root,
        git.names(root, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z', '--', *DRAWING),
    )
    if along:
        _bring(root, draft.root, changes.paths(root, 'HEAD'))
        commit(draft, 'What had changed in the project')
    for one in {one.run: one for one in runs.latest(runs.every(folder)).values()}.values():
        if one.given:
            draft.runs.mkdir(parents=True, exist_ok=True)
            (draft.runs / one.run).symlink_to((folder / one.run).resolve())
        else:
            runs.link(folder / one.run, draft.runs / one.run)
            shutil.copy2(folder / f'{one.run}.json', draft.runs)
    return draft


def _bring(root: Path, to: Path, names: list[str]) -> None:
    """Have the files *names* of *root* in *to*, and the ones that are gone there gone here."""
    for name in names:
        if (root / name).is_file():
            (to / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / name, to / name)
        else:
            (to / name).unlink(missing_ok=True)


def state(draft: Draft) -> dict[str, Any]:
    """How a draft stands.

    Returns:
        ``name``, ``path``, ``branch`` and ``about``; ``base``, the branch it
        is a change of; ``commits``, those it has, the last one first, each
        with who wrote it, when, and its message; ``files``, what has changed
        since the last of them; ``unsent``, how many are on no remote;
        ``pull``, the address of its pull request; and ``link``, where one can
        be opened by hand.
    """
    root, start = draft.root, changes.left(draft.root)
    config = f'branch.{draft.branch}'
    return {
        'name': draft.name,
        'path': str(root),
        'branch': draft.branch,
        'about': git.asked(root, 'config', f'{config}.description') or '',
        'base': _base(draft),
        'commits': _commits(root, start) if start else [],
        'files': changes.paths(root, 'HEAD'),
        'unsent': int(git.asked(root, 'rev-list', '--count', f'{start}..HEAD', '--not', '--remotes') or 0)
        if start
        else 0,
        'pull': git.asked(root, 'config', f'{config}.pull'),
        'link': git.asked(root, 'config', f'{config}.link'),
    }


def _commits(root: Path, start: str) -> list[dict[str, str]]:
    keys = {'commit': '%h', 'by': '%an', 'at': '%aI', 'message': '%B'}
    found = git.asked(root, 'log', '-z', f'--format={"%x1f".join(keys.values())}', f'{start}..HEAD') or ''
    return [dict(zip(keys, map(str.strip, one.split('\x1f')), strict=True)) for one in found.split('\0') if one]


def _base(draft: Draft) -> str:
    return (git.asked(draft.root, 'config', f'branch.{draft.branch}.merge') or '').removeprefix('refs/heads/')


def commit(draft: Draft, message: str, *files: str) -> bool:
    """Commit *files* of the draft, or all that has changed in it, and return whether anything had.

    Raises:
        ProjectError: What git refuses, or a hook of the repository.
    """
    changed = [file for file in changes.paths(draft.root, 'HEAD') if not files or file in files]
    if not changed:
        return False
    who = () if git.asked(draft.root, 'var', 'GIT_COMMITTER_IDENT') else SOMEBODY
    git.told(draft.root, NAMED, 'add', '--all', '--', *changed)
    git.told(draft.root, NAMED, *who, 'commit', '--quiet', '--message', message, '--', *changed)
    return True


def saved(draft: Draft, file: str) -> None:
    """Commit *file*, which the page has just written.

    Where git refuses, the file is saved all the same, and stays among those
    that are not committed, where committing it by hand says why.
    """
    known = git.asked(draft.root, 'ls-files', '--error-unmatch', '--', file) is not None
    with contextlib.suppress(ProjectError):
        commit(draft, f'{"Change" if known else "Add"} {file}', file)


def drop(project: Project, draft: Draft, *, lost: bool = False) -> None:
    """Remove a draft, with its branch and its runs.

    Args:
        project: The project it is a draft of.
        draft: The draft.
        lost: Whether to remove it even where it has work that is nowhere else.

    Raises:
        ProjectError: It has such work, or *project* is the draft itself.
    """
    if project.root == draft.root:
        raise ProjectError('This is the folder of the draft. Drop it from the one of the project')
    if not lost:
        spare(draft)
    place = git.told(draft.root, 'rev-parse', '--show-toplevel')
    git.told(project.root, 'worktree', 'remove', '--force', place)
    git.told(project.root, 'branch', '--delete', '--force', draft.branch)


def spare(draft: Draft) -> None:
    """Hold on to a draft that has work which is nowhere else.

    Raises:
        ProjectError: It has.
    """
    now = state(draft)
    if now['unsent'] or now['files']:
        raise ProjectError(
            f"'{draft.name}' has {counted(now['unsent'], 'commit')} and {counted(len(now['files']), 'changed file')} "
            'that are nowhere else. Propose it first, or say that they can go'
        )


def counted(count: int, what: str) -> str:
    return f'{count} {what}{"" if count == 1 else "s"}'


def propose(draft: Draft, title: str, text: str = '') -> dict[str, Any]:
    """Commit what is left, push the branch to ``origin``, and open a pull request where there is none yet.

    The pull request says what the change does to the results, below *text*.
    It is opened with GitHub's own ``gh``. Without that, or where that fails,
    the branch is pushed all the same, and somebody opens it by hand.

    Args:
        draft: The draft.
        title: The title of the pull request, and of the commit that has what was left.
        text: What the change is for, in Markdown.

    Returns:
        ``pull``, the address of the pull request, or ``None``; ``link``,
        where it can be opened by hand, if the remote says so; and
        ``problem``, why it was not opened.

    Raises:
        ProjectError: A draft that ``check`` finds a problem in or that
            changes nothing, or what git refuses.
    """
    project = Project(draft.root)
    if problems := check(project, draft.runs):
        raise ProjectError(*problems)
    if not title.strip():
        raise ProjectError('A pull request needs a title. Say what the change does')
    commit(draft, title)
    if changes.left(draft.root) is None:
        raise ProjectError(f"'{draft.name}' changes nothing yet, so there is nothing to propose")
    if git.asked(draft.root, 'remote', 'get-url', 'origin') is None:
        raise ProjectError("The repository has no remote 'origin' to propose it to")
    pushed = git.told(draft.root, 'push', 'origin', f'HEAD:refs/heads/{draft.branch}')
    found: dict[str, Any] = {'pull': None, 'link': None, 'problem': None}
    if link := re.search(r'https?://\S+', pushed):
        _keep(draft, 'link', link[0])
    try:
        found['pull'] = _pull(draft, title, f'{text.strip()}\n\n{report(project, draft.runs)}'.strip())
        _keep(draft, 'pull', found['pull'])
    except ProjectError as error:
        found['problem'] = str(error)
    return found | {'link': git.asked(draft.root, 'config', f'branch.{draft.branch}.link')}


def _keep(draft: Draft, key: str, value: str) -> None:
    git.told(draft.root, 'config', f'branch.{draft.branch}.{key}', value)


def _pull(draft: Draft, title: str, body: str) -> str:
    """The address of the pull request of the branch, opened now where it had none."""
    where = 'repos/{owner}/{repo}/pulls'
    there = _gh(draft.root, f'{where}?state=open&head={{owner}}:{draft.branch}')
    if there:
        return there[0]['html_url']
    fields = {'title': title, 'head': draft.branch, 'base': _base(draft), 'body': body}
    return _gh(
        draft.root, where, *(part for key, value in fields.items() for part in ('--raw-field', f'{key}={value}'))
    )['html_url']


def _gh(root: Path, *command: str) -> Any:
    """What GitHub answers, asked with the ``gh`` of whoever runs this, who is signed in there."""
    if shutil.which('gh') is None:
        raise ProjectError("The pull request was not opened, because GitHub's gh is not installed here")
    done = subprocess.run(['gh', 'api', *command], cwd=root, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise ProjectError(f'The pull request was not opened. gh says: {done.stderr.strip() or done.stdout.strip()}')
    return json.loads(done.stdout)


def report(project: Project, folder: Path, since: str = 'main') -> str:
    """What a change does to the results, in Markdown: for each scenario that asks another question, before and now.

    *since* is what :func:`workbench.changes.read` takes. The text is empty where nothing has changed.
    """
    found = changes.read(project, folder, since)
    if found is None or not found['files']:
        return ''
    parts = [
        '## What it does to the results',
        f'Worked out from the runs. Before is commit {found["commit"]}, and now is this change.',
    ]
    if not found['scenarios']:
        parts = [parts[0], 'It changes no question that a scenario asks, so every result stays as it is.']
    return '\n\n'.join([*parts, *(part for one in found['scenarios'] for part in _told(project, folder, one))])


def _told(project: Project, folder: Path, one: dict[str, Any]) -> list[str]:
    """What one scenario comes to: beside what it was or, for one that has no before, beside the first of the project."""
    name, before, now = one['scenario'], one['before'], one['now']
    head = f'### {name}'
    if now is None:
        return [head, 'It is removed.']
    if not now.get('solved'):
        return [head, 'It is not solved yet.' if 'run' in now else 'It cannot be solved.']
    was = before and before.get('solved') and before['run']
    beside = 'before' if was else project.ordered(project.scenarios)[0]
    if not was and beside == name:
        return [head, 'It was not solved before.']
    try:
        effect = effects.read(project, folder, was or beside, now['run'])
    except ProjectError as error:
        return [head, str(error)]
    if effect['figures'] is None and not any(effect[of] for of in effects.OF):
        return [head, 'One of the two has no answer to compare.']
    called = {'one': beside, 'other': 'now' if was else name}
    moves = [f'- {effects.said(move)}' for of in effects.OF for move in effect[of][:MOST]]
    return [head, *_table(effect['figures'], called), '\n'.join(moves) or 'No number of the answer moves.']


def _table(figures: Any, called: dict[str, str]) -> list[str]:
    """The key figures of both as a table, or nothing where the project has none."""
    if figures is None:
        return []
    rows = sorted(figures.to_dicts(), key=lambda row: list(called).index(row['scenario']))
    names = [name for name in figures.columns if name != 'scenario']
    lines = [['', *names], ['---', *('--:' for _ in names)]]
    lines += [[called[row['scenario']], *(_cell(row[name]) for name in names)] for row in rows]
    return ['\n'.join(f'| {" | ".join(line)} |' for line in lines)]


def _cell(value: Any) -> str:
    return (
        '' if value is None else effects.number(value) if isinstance(value, float) else str(value).replace('|', '\\|')
    )
