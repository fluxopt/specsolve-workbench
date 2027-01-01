"""The projects of this machine: those that were opened here, and new ones, which start as a copy of an example.

A project is a folder anywhere. All that is kept outside of it is a list of
where the ones are that were opened, in the folder that this system has for
what a program remembers.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import threading
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

import yaml

from workbench import git
from workbench.project import Project, ProjectError, whole

#: The environment variable with the folder that the list of projects is in, in place of this system's own.
HOME = 'WORKBENCH_HOME'
#: How many projects are remembered.
MOST = 30
#: The examples as a package has them. In a checkout they are the projects of the repository.
_PACKED = Path(__file__).parent / 'examples'
_CHANGING = threading.Lock()


def known() -> list[Path]:
    """The project folders that were opened on this machine and are still there, the last one first."""
    try:
        written = json.loads(_list().read_text(encoding='utf-8'))
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    return [root for root in map(Path, written) if is_project(root, root / 'runs')]


def is_project(root: Path, runs: Path) -> bool:
    """Whether *root* is a project: it has a model to solve, or *runs* is a folder of what is solved already."""
    return (root / 'spec.yaml').is_file() or runs.is_dir()


def require(root: Path, runs: Path) -> None:
    """Refuse a folder that is no project.

    Raises:
        ProjectError: There is nothing in it to solve or to show.
    """
    if not is_project(root, runs):
        raise ProjectError(f'{root} has no spec.yaml to solve, and {runs} is no folder of runs')


def remember(root: Path) -> None:
    """Put *root* first among the projects that are known.

    Raises:
        ProjectError: The list cannot be written.
    """
    _keep(lambda before: [root, *(one for one in before if one != root)][:MOST])


def forget(root: Path) -> None:
    """Take *root* off the list. The folder stays as it is."""
    _keep(lambda before: [one for one in before if one != root])


def key(root: Path) -> str:
    """What the address of the page calls *root*: its name, and what tells it from another folder of that name."""
    name = re.sub(r'[^\w-]+', '-', root.name).strip('-') or 'project'
    return f'{name}-{hashlib.sha256(str(root).encode()).hexdigest()[:6]}'


def find(name: str) -> Path:
    """The folder of the known project whose :func:`key` is *name*.

    Raises:
        ProjectError: None of them is.
    """
    for root in known():
        if key(root) == name:
            return root
    raise ProjectError(f"No project that was opened here is called '{name}'")


def require_ours(root: Path) -> None:
    """Refuse a folder that somebody else on this machine has made, or has put Python in.

    To open a project is to run it: its sources may be Python, and git does
    what the settings of its repository say. Everybody on a shared machine can
    ask a server on it to open a folder, and none may have it run their own.
    What they put in a folder of ours that they may write to is theirs as well.

    Raises:
        ProjectError: The folder, or what runs in it, belongs to another user.
    """
    sources = root / 'sources'
    for one in (root, sources, *sources.glob('*.py')):
        if one.exists() and not _mine(one):
            raise ProjectError(
                f'{one} belongs to another user of this machine, and to open a project is to run what is in it. '
                f"If you trust it, start with it: workbench serve --project '{root}'"
            )


def _mine(path: Path) -> bool:
    """Whether *path* is of the user that runs this, and where it is a link, what it leads to as well."""
    if sys.platform != 'win32':
        return {path.stat().st_uid, path.lstat().st_uid} == {os.getuid()}
    import ctypes

    system, owner, about, mine = ctypes.WinDLL('advapi32'), ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_int()
    a_file, its_owner, administrators = 1, 1, 26
    asked = (ctypes.c_wchar_p(str(path)), a_file, its_owner, ctypes.byref(owner), None, None, None, ctypes.byref(about))
    if error := system.GetNamedSecurityInfoW(*asked):
        raise ctypes.WinError(error)
    try:
        # What an administrator makes is of all of them, who may do anything here as it is.
        known = system.IsWellKnownSid(owner, administrators)
        return bool(known or (system.CheckTokenMembership(None, owner, ctypes.byref(mine)) and mine.value))
    finally:
        ctypes.WinDLL('kernel32').LocalFree(about)


def examples() -> dict[str, str]:
    """What a new project can start as: the name of each example, and what it is a model of."""
    return {root.name: _about(root) for root in sorted(_examples().iterdir()) if (root / 'spec.yaml').is_file()}


def new(folder: Path, example: str) -> Project:
    """Make a project at *folder*, as a copy of *example* to be changed.

    Where git is installed and the folder is in no repository, it becomes one
    with a first commit, so that a change can be reviewed and tried in a draft.
    Where git refuses that, it is a project all the same.

    Raises:
        ProjectError: No such example, or a folder that has something in it or cannot be written.
    """
    if example not in (offered := examples()):
        raise ProjectError(f"There is no example '{example}'. The examples are: {', '.join(offered)}")
    folder = folder.expanduser().absolute()
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise ProjectError(f'{folder} has something in it already. Choose a new folder')
    try:
        shutil.copytree(
            _examples() / example, folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns('runs', '__pycache__')
        )
        (folder / '.gitignore').write_text(
            '# What `workbench solve` writes.\nruns/\n__pycache__/\n', encoding='utf-8', newline='\n'
        )
    except OSError as error:
        # The folder was empty, so all that is in it is of this copy, and would be in the way of the next.
        shutil.rmtree(folder, ignore_errors=True)
        raise ProjectError(f'{folder} cannot be written: {_why(error)}') from error
    project = Project(folder)
    if git.is_installed() and git.output(project.root, 'rev-parse', '--git-dir') is None:
        with suppress(ProjectError):
            git.run(project.root, 'init', '--quiet', '--initial-branch', 'main')
            git.run(project.root, 'add', '--all')
            git.run(project.root, *git.author(project.root), 'commit', '--quiet', '--message', f'Start from {example}')
    return project


def _why(error: OSError) -> str:
    """What the system says of *error*, or of the first file where a copy failed at several."""
    return error.args[0][0][-1] if isinstance(error, shutil.Error) else error.strerror or str(error)


def _examples() -> Path:
    return _PACKED if _PACKED.is_dir() else Path(__file__).parents[2] / 'projects'


def _about(root: Path) -> str:
    """The first sentence of what the model of *root* says of itself."""
    text = yaml.safe_load((root / 'spec.yaml').read_text(encoding='utf-8')).get('description', '')
    return re.split(r'(?<=\.)\s', ' '.join(text.split()), maxsplit=1)[0]


def _list() -> Path:
    if home := os.environ.get(HOME):
        return Path(home) / 'projects.json'
    if sys.platform == 'win32':
        base = Path(os.environ['LOCALAPPDATA'])
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    else:
        base = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local' / 'state')
    return base / 'workbench' / 'projects.json'


def _keep(change: Callable[[list[Path]], list[Path]]) -> None:
    file = _list()
    try:
        with _CHANGING:
            now = change(known())
            file.parent.mkdir(parents=True, exist_ok=True)
            with whole(file) as part:
                part.write_text(json.dumps([str(one) for one in now], indent=1), encoding='utf-8')
    except OSError as error:
        raise ProjectError(f'The list of projects cannot be written, which is {file}: {_why(error)}') from error
