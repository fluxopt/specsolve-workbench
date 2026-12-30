"""What has changed in the project folder since a commit, and which scenarios ask something else because of it."""

from __future__ import annotations

import difflib
import io
import re
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from workbench import git
from workbench.memory import ASKING
from workbench.project import Project, ProjectError, Value
from workbench.runs import Asked, Run, every, held, named, note

#: What the branch of a draft starts with, before the draft's name.
DRAFT = 'draft/'
#: How many lines of one file's difference the page gets.
LINES = 400


def read(project: Project, runs: Path, since: str = 'HEAD') -> dict[str, Any] | None:
    """What has changed since a commit, saved files that git does not know yet included.

    Args:
        project: The project folder.
        runs: The folder of runs.
        since: ``HEAD``, or ``main`` for the commit where this branch left the
            repository's default branch, or a draft the branch it was started from.

    Returns:
        ``commit``, the one compared with; ``branch``, whether ``main`` would be
        another; ``files``, each with its ``path``, ``state`` and ``diff``;
        ``scenarios``, each that asks another question now, with the run that
        would answer it ``before`` and ``now`` and whether each is there; and
        ``boards``, the dashboards that are written otherwise or draw a view
        that is, which :func:`workbench.redrawn.read` has with their charts.
        ``None`` outside a git repository, or before its first commit.
    """
    root = project.root
    commit = compared(root, since)
    if commit is None:
        return None
    files = _files(root, commit)
    changed = [file['path'] for file in files]
    return {
        'commit': commit[:12],
        'branch': left(root) is not None,
        'files': files,
        'scenarios': _scenarios(project, runs, commit) if asks(changed) else [],
        'boards': _boards(project, changed),
    }


def compared(root: Path, since: str) -> str | None:
    """The commit that *since* stands for, as :func:`read` takes it, or ``None`` where there is none."""
    head = git.asked(root, 'rev-parse', 'HEAD')
    return head and ((left(root) if since == 'main' else None) or head).strip()


def asks(changed: list[str]) -> bool:
    """Whether a scenario may ask something else once the files *changed* are other ones."""
    return any(path.split('/')[0] in ASKING for path in changed)


def _boards(project: Project, changed: list[str]) -> list[str]:
    """The dashboards whose file is among those *changed*, or a view that one of their tiles draws."""
    views = {Path(path).stem for path in changed if path.startswith('views/')}
    drawing = [
        name
        for name, board in (project.dashboards if views else {}).items()
        if any(tile.view and views & reads(project, tile.view) for tile in board.tiles)
    ]
    return sorted({*drawing, *(Path(path).stem for path in changed if path.startswith('dashboards/'))})


def reads(project: Project, view: str) -> set[str]:
    """*view*, and every other one that it reads."""
    found, left = set(), [view]
    while left:
        found.add(one := left.pop())
        left += (set(re.findall(r'\w+', project.views.get(one, ''))) & project.views.keys()) - found
    return found


def left(root: Path) -> str | None:
    """The commit where this branch left the one it is a change of, or ``None`` where it has no commit of its own.

    That is the branch a draft was started from, and the default branch for any other.
    """
    base = git.asked(root, 'rev-parse', '--abbrev-ref', '@{upstream}') if _drafted(root) else None
    default = git.asked(root, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD')
    for branch in [base, default, 'origin/main', 'origin/master', 'main', 'master']:
        if branch and (found := git.asked(root, 'merge-base', 'HEAD', branch)):
            return None if found == git.asked(root, 'rev-parse', 'HEAD') else found
    return None


def _drafted(root: Path) -> bool:
    return (git.asked(root, 'symbolic-ref', '--short', 'HEAD') or '').startswith(DRAFT)


def paths(root: Path, commit: str) -> list[str]:
    """The files of the project folder that differ from *commit*, new ones included and its runs aside."""
    which = ('-z', '--', '.', ':(exclude)runs')
    known = git.names(root, 'diff', '--name-only', '--no-renames', '--relative', commit, *which)
    new = git.names(root, 'ls-files', '--others', '--exclude-standard', *which)
    return sorted({*known, *new})


def _files(root: Path, commit: str) -> list[dict[str, str]]:
    found = []
    for path in paths(root, commit):
        before, after = git.asked(root, 'show', f'{commit}:./{path}'), _text(root / path)
        lines = list(difflib.unified_diff((before or '').splitlines(), (after or '').splitlines(), lineterm='', n=2))[
            2:
        ]
        found.append({
            'path': path,
            'state': 'added' if before is None else 'removed' if after is None else 'changed',
            'diff': lines[:LINES],
            'left': max(0, len(lines) - LINES),
        })  # fmt: skip
    return found


def _text(file: Path) -> str | None:
    return file.read_bytes().decode(errors='replace').strip('\n') if file.is_file() else None


def _scenarios(project: Project, runs: Path, commit: str) -> list[dict[str, Any]]:
    """Every scenario whose question is another than it was at *commit*."""
    now = {name: _asked(project, name) for name in project.scenarios}
    with committed(project.root, commit) as old:
        before = {name: _asked(old, name) for name in old.scenarios} if old else {}
        for name, asked in before.items():
            if isinstance(asked, str) and asked != now.get(name) and (one := held(project, runs, asked)):
                note(runs, one, name, one.asked.get(name) or _then(old.case(name).levers, project.root, commit))
    solved = {one.run for one in every(runs)}
    return [
        {
            'scenario': name,
            'state': 'added' if name not in before else 'removed' if name not in now else 'changed',
            'before': _known(before.get(name), solved),
            'now': _known(now.get(name), solved),
        }
        for name in [*now, *(name for name in before if name not in now)]
        if before.get(name) != now.get(name)
    ]


def _then(levers: Mapping[str, Value], root: Path, commit: str) -> Asked:
    """Who asked a run that was solved elsewhere: the project as it was at *commit*, which is before anybody here did."""
    at = datetime.fromtimestamp(int(git.asked(root, 'show', '-s', '--format=%ct', commit) or 0), UTC)
    return Asked(dict(levers), at.isoformat(timespec='milliseconds'), commit[:12])


def answers(old: Project, runs: Path) -> dict[str, Run]:
    """The run that each scenario of *old* asks for, where it was solved."""
    known = {one.run: one for one in every(runs)}
    asked = {name: _asked(old, name) for name in old.scenarios}
    return {name: known[run] for name, run in asked.items() if isinstance(run, str) and run in known}


@contextmanager
def committed(root: Path, commit: str) -> Iterator[Project | None]:
    """The project folder as it was at *commit*, for as long as it is asked, or ``None`` where it was no project yet."""
    packed = subprocess.run(['git', 'archive', '--format=tar', commit, '.'], cwd=root, capture_output=True)
    with tempfile.TemporaryDirectory(prefix='workbench-') as folder:
        old = None
        if not packed.returncode:
            with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as tar:
                tar.extractall(folder, filter='data')
            with suppress(ProjectError):
                found = Project(folder)
                old = found if found.scenarios else None
        yield old


def _asked(project: Project, scenario: str) -> str | list[str]:
    """The run that would answer *scenario*, or the problems that keep it from being asked."""
    try:
        return named(project, scenario)
    except ProjectError as error:
        return error.problems


def _known(asked: str | list[str] | None, solved: set[str]) -> dict[str, Any] | None:
    if asked is None:
        return None
    return {'problems': asked} if isinstance(asked, list) else {'run': asked, 'solved': asked in solved}
