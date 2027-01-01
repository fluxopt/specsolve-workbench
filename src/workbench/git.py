"""git, as every part that needs it calls it: in a folder, without a terminal to ask anything on."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from workbench.project import ProjectError

#: Who a commit is by, where git does not know who works here.
SOMEBODY = ('-c', 'user.name=workbench', '-c', 'user.email=workbench@localhost')


def is_installed() -> bool:
    """Whether git is installed. Without it, all but the drafts and the review of a change works."""
    return shutil.which('git') is not None


def output(root: Path, *command: str) -> str | None:
    """What git prints in *root*, or ``None`` where it refuses, such as outside a repository, or is not installed."""
    done = _call(root, command) if is_installed() else None
    return None if done is None or done.returncode else done.stdout.decode(errors='replace').strip('\n')


def run(root: Path, *command: str) -> str:
    """What git says to somebody at a terminal while it does *command* in *root*.

    Raises:
        ProjectError: What git says where it refuses, or that it is not installed.
    """
    if not is_installed():
        raise ProjectError('git is not installed here. Install it from https://git-scm.com, and start this again')
    done = _call(root, command)
    text = (done.stderr + done.stdout).decode(errors='replace').strip()
    if done.returncode:
        raise ProjectError(f'git says: {text or f"exit status {done.returncode}"}')
    return text


def author(root: Path) -> tuple[str, ...]:
    """What a commit in *root* has to say of who made it: nothing, unless git does not know who works there."""
    return () if output(root, 'var', 'GIT_COMMITTER_IDENT') else SOMEBODY


def files(root: Path, *command: str) -> list[str]:
    """The files that *command*, which has ``-z``, lists, whatever is in their names."""
    return [name for name in (output(root, *command) or '').split('\0') if name]


def _call(root: Path, command: tuple[str, ...]) -> subprocess.CompletedProcess[bytes]:
    """In a session of its own, so that a password it wants is a refusal and no question that nobody sees.

    What git warns of the ends of lines on Windows would stand in front of why it refuses.
    """
    quiet = os.environ | {'GIT_TERMINAL_PROMPT': '0'}
    return subprocess.run(
        ['git', '-c', 'core.safecrlf=false', *command],
        cwd=root,
        env=quiet,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        start_new_session=True,
    )
