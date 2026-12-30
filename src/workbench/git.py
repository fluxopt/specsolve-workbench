"""git, as every part that needs it calls it: in a folder, without a terminal to ask anything on."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from workbench.project import ProjectError


def asked(root: Path, *command: str) -> str | None:
    """What git prints in *root*, or ``None`` where it refuses, such as outside a repository."""
    done = _run(root, command)
    return None if done.returncode else done.stdout.decode(errors='replace').strip('\n')


def told(root: Path, *command: str) -> str:
    """What git says to somebody at a terminal while it does *command* in *root*.

    Raises:
        ProjectError: What git says where it refuses.
    """
    done = _run(root, command)
    said = (done.stderr + done.stdout).decode(errors='replace').strip()
    if done.returncode:
        raise ProjectError(f'git says: {said or f"exit status {done.returncode}"}')
    return said


def names(root: Path, *command: str) -> list[str]:
    """The files that *command*, which is given ``-z``, lists, whatever is in their names."""
    return [name for name in (asked(root, *command) or '').split('\0') if name]


def _run(root: Path, command: tuple[str, ...]) -> subprocess.CompletedProcess[bytes]:
    """In a session of its own, so that a password it wants is a refusal and no question that nobody sees."""
    quiet = os.environ | {'GIT_TERMINAL_PROMPT': '0'}
    return subprocess.run(
        ['git', *command], cwd=root, env=quiet, stdin=subprocess.DEVNULL, capture_output=True, start_new_session=True
    )
