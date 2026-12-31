"""What has changed in the project folder since a commit, and which cases ask something else because of it."""

from __future__ import annotations

import difflib
import io
import re
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from workbench import git
from workbench.memory import ASKING
from workbench.project import Project, ProjectError
from workbench.runs import Asked, Case, Select, asks, cases, every, held, last, named, note, said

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
        ``cases``, each that asks another question now, with what kept it
        from being asked ``before`` and ``now``, or the ``run`` that answers it,
        as :func:`workbench.runs.find` takes it, or ``None`` where it is not solved; and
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
        'cases': _cases(project, runs, commit) if asking(changed) else [],
        'boards': _boards(project, changed),
    }


def compared(root: Path, since: str) -> str | None:
    """The commit that *since* stands for, as :func:`read` takes it, or ``None`` where there is none."""
    head = git.asked(root, 'rev-parse', 'HEAD')
    return head and ((left(root) if since == 'main' else None) or head).strip()


def asking(changed: list[str]) -> bool:
    """Whether a case may ask something else once the files *changed* are other ones."""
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


def _cases(project: Project, runs: Path, commit: str) -> list[dict[str, Any]]:
    """Every case whose question is another than it was at *commit*."""
    beside = {name: one.asked.select for name, one in cases(project, runs).items() if not one.run.given}
    beside = {name: select for name, select in beside.items() if name not in asks(project)}
    now = {name: _asked(project, select) for name, select in (asks(project) | beside).items()}
    with committed(project.root, commit) as old:
        before = {name: _asked(old, select) for name, select in (asks(old) | beside).items()} if old else {}
        if old:
            _remember(project, old, runs, commit)
        then = answers(old, runs) if old else {}
    solved = answers(project, runs)
    return [
        {
            'case': name,
            'state': 'added' if name not in before else 'removed' if name not in now else 'changed',
            'before': _known(before.get(name), then.get(name)),
            'now': _known(now.get(name), solved.get(name)),
        }
        for name in [*now, *(name for name in before if name not in now)]
        if before.get(name) != now.get(name)
    ]


def answers(project: Project, runs: Path) -> dict[str, Case]:
    """The cases that the runs have an answer to as the files of *project* ask for them now."""
    known, found = {one.run: one for one in every(runs) if not one.given}, []
    for label, select in _asking(project, runs).items():
        with suppress(ProjectError):
            if one := known.get(named(project, select)):
                found.append(replace(one, asked={label: one.asked.get(label) or last(one)}))
    return cases(project, runs, found)


def _asking(project: Project, runs: Path) -> dict[str, Select]:
    """Every selection that may have been asked of *project*, as it is typed: all of it, each case alone, and what anybody asked."""
    known = {label: asked.select for one in every(runs) if not one.given for label, asked in one.asked.items()}
    return {said(select): select for select in [{}, *asks(project).values()]} | known


def _remember(project: Project, old: Project, runs: Path, commit: str) -> None:
    """Have in *runs* what answers *old*, the project as it was at *commit*, where only the project or another draft has solved it."""
    at = datetime.fromtimestamp(int(git.asked(project.root, 'show', '-s', '--format=%ct', commit) or 0), UTC)
    for label, select in _asking(old, runs).items():
        with suppress(ProjectError):
            one = held(project, runs, named(old, select))
            if one and label not in one.asked:
                note(runs, one, label, Asked({**select}, at.isoformat(timespec='milliseconds'), commit[:12]))


@contextmanager
def committed(root: Path, commit: str) -> Iterator[Project | None]:
    """The project folder as it was at *commit*, for as long as it is asked, or ``None`` where it was no project yet."""
    packed = subprocess.run(
        ['git', 'archive', '--format=tar', commit, '.'], cwd=root, stdin=subprocess.DEVNULL, capture_output=True
    )
    with tempfile.TemporaryDirectory(prefix='workbench-') as folder:
        old = None
        if not packed.returncode:
            with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as tar:
                tar.extractall(folder, filter='data')
            with suppress(ProjectError):
                found = Project(folder)
                old = found if found.solves else None
        yield old


def _asked(project: Project, select: Select) -> str | list[str]:
    """The run that would answer *select*, or the problems that keep it from being asked."""
    try:
        return named(project, select)
    except ProjectError as error:
        return error.problems


def _known(asked: str | list[str] | None, one: Case | None) -> dict[str, Any] | None:
    if asked is None:
        return None
    return {'problems': asked} if isinstance(asked, list) else {'run': one and one.id}
