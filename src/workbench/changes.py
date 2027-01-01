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
from workbench.memory import QUESTION
from workbench.project import Project, ProjectError
from workbench.runs import Asked, Case, Select, as_text, cases, every, name_of, own_cases, record, solved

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
        ``dashboards``, those that are written otherwise or draw a view that
        is, which :func:`workbench.redrawn.read` has with their charts.
        ``None`` outside a git repository, or before its first commit.
    """
    root = project.root
    commit = commit_of(root, since)
    if commit is None:
        return None
    files = _files(root, commit)
    changed = [file['path'] for file in files]
    return {
        'commit': commit[:12],
        'branch': fork(root) is not None,
        'files': files,
        'cases': _cases(project, runs, commit) if is_question(changed) else [],
        'dashboards': _dashboards(project, changed),
    }


def commit_of(root: Path, since: str) -> str | None:
    """The commit that *since* stands for, as :func:`read` takes it, or ``None`` where there is none."""
    head = git.output(root, 'rev-parse', 'HEAD')
    return head and ((fork(root) if since == 'main' else None) or head).strip()


def is_question(changed: list[str]) -> bool:
    """Whether a case may ask something else once the files *changed* are other ones."""
    return any(path.split('/')[0] in QUESTION for path in changed)


def _dashboards(project: Project, changed: list[str]) -> list[str]:
    """The dashboards whose file is among those *changed*, or a view that one of their tiles draws."""
    views = {Path(path).stem for path in changed if path.startswith('views/')}
    drawing = [
        name
        for name, one in (project.dashboards if views else {}).items()
        if any(tile.view and views & reads(project, tile.view) for tile in one.tiles)
    ]
    return sorted({*drawing, *(Path(path).stem for path in changed if path.startswith('dashboards/'))})


def reads(project: Project, view: str) -> set[str]:
    """*view*, and every other one that it reads."""
    found, left = set(), [view]
    while left:
        found.add(one := left.pop())
        left += (set(re.findall(r'\w+', project.views.get(one, ''))) & project.views.keys()) - found
    return found


def fork(root: Path) -> str | None:
    """The commit where this branch left the one it is a change of, or ``None`` where it has no commit of its own.

    That is the branch a draft was started from, and the default branch for any other.
    """
    base = git.output(root, 'rev-parse', '--abbrev-ref', '@{upstream}') if _is_draft(root) else None
    default = git.output(root, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD')
    for branch in [base, default, 'origin/main', 'origin/master', 'main', 'master']:
        if branch and (found := git.output(root, 'merge-base', 'HEAD', branch)):
            return None if found == git.output(root, 'rev-parse', 'HEAD') else found
    return None


def _is_draft(root: Path) -> bool:
    return (git.output(root, 'symbolic-ref', '--short', 'HEAD') or '').startswith(DRAFT)


def paths(root: Path, commit: str) -> list[str]:
    """The files of the project folder that differ from *commit*, new ones included and its runs aside."""
    which = ('-z', '--', '.', ':(exclude)runs')
    known = git.files(root, 'diff', '--name-only', '--no-renames', '--relative', commit, *which)
    new = git.files(root, 'ls-files', '--others', '--exclude-standard', *which)
    return sorted({*known, *new})


def _files(root: Path, commit: str) -> list[dict[str, str]]:
    found = []
    for path in paths(root, commit):
        before, after = git.output(root, 'show', f'{commit}:./{path}'), _text(root / path)
        texts = ((text or '').splitlines() for text in (before, after))
        lines = list(difflib.unified_diff(*texts, lineterm='', n=2))[2:]
        found.append({
            'path': path,
            'state': 'added' if before is None else 'removed' if after is None else 'changed',
            'diff': lines[:LINES],
            'more': max(0, len(lines) - LINES),
        })  # fmt: skip
    return found


def _text(file: Path) -> str | None:
    return file.read_bytes().decode(errors='replace').strip('\n') if file.is_file() else None


def _cases(project: Project, runs: Path, commit: str) -> list[dict[str, Any]]:
    """Every case whose question is another than it was at *commit*."""
    solved_cases = {name: one.asked.select for name, one in cases(project, runs).items() if not one.run.is_imported}
    others = {name: select for name, select in solved_cases.items() if name not in own_cases(project)}
    now = {name: _run_name(project, select) for name, select in (own_cases(project) | others).items()}
    before, answers_before = {}, {}
    with committed(project.root, commit) as old:
        if old:
            before = {name: _run_name(old, select) for name, select in (own_cases(old) | others).items()}
            _record_old(project, old, runs, commit)
            answers_before = answers(old, runs)
    answers_now = answers(project, runs)
    return [
        {
            'case': name,
            'state': 'added' if name not in before else 'removed' if name not in now else 'changed',
            'before': _answer(before.get(name), answers_before.get(name)),
            'now': _answer(now.get(name), answers_now.get(name)),
        }
        for name in [*now, *(name for name in before if name not in now)]
        if before.get(name) != now.get(name)
    ]


def answers(project: Project, runs: Path) -> dict[str, Case]:
    """The cases that the runs have an answer to as the files of *project* ask for them now."""
    known, found = {run.run: run for run in every(runs) if not run.is_imported}, []
    for label, select in _selections(project, runs).items():
        with suppress(ProjectError):
            if run := known.get(name_of(project, select)):
                found.append(replace(run, asked={label: run.asked.get(label) or run.last}))
    return cases(project, runs, found)


def _selections(project: Project, runs: Path) -> dict[str, Select]:
    """Every selection that may have been asked of *project*, as it is typed: all of it, each case alone, and what anybody asked."""
    known = {label: asked.select for run in every(runs) if not run.is_imported for label, asked in run.asked.items()}
    return {as_text(select): select for select in [{}, *own_cases(project).values()]} | known


def _record_old(project: Project, old: Project, runs: Path, commit: str) -> None:
    """Have in *runs* what answers *old*, the project as it was at *commit*, where only the project or another draft has solved it."""
    at = datetime.fromtimestamp(int(git.output(project.root, 'show', '-s', '--format=%ct', commit) or 0), UTC)
    for label, select in _selections(old, runs).items():
        with suppress(ProjectError):
            run = solved(project, runs, name_of(old, select))
            if run and label not in run.asked:
                record(runs, run, Asked({**select}, at.isoformat(timespec='milliseconds'), commit[:12]))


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


def _run_name(project: Project, select: Select) -> str | list[str]:
    """The run that would answer *select*, or the problems that keep it from being asked."""
    try:
        return name_of(project, select)
    except ProjectError as error:
        return error.problems


def _answer(run: str | list[str] | None, case: Case | None) -> dict[str, Any] | None:
    if run is None:
        return None
    return {'problems': run} if isinstance(run, list) else {'run': case and case.id}
