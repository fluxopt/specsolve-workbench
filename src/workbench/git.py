"""git and GitHub, as every part that needs them calls them: in a folder, without a terminal to ask anything on."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from workbench.project import ProjectError

#: How long GitHub may take to answer, in seconds. Somebody waits for it, and others may wait for them.
PATIENCE = 20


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


def github(root: Path, *command: str) -> Any:
    """What GitHub answers, asked with the ``gh`` of whoever runs this, who is signed in there.

    Raises:
        ProjectError: There is no ``gh`` here, what it says where it fails, or that nothing came for too long.
    """
    if shutil.which('gh') is None:
        raise ProjectError("GitHub's gh is not installed here")
    try:
        done = subprocess.run(
            ['gh', 'api', *command],
            cwd=root,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=PATIENCE,
        )
    except subprocess.TimeoutExpired:
        raise ProjectError(f'GitHub has not answered for {PATIENCE} seconds') from None
    if done.returncode:
        raise ProjectError(f'gh says: {done.stderr.strip() or done.stdout.strip()}')
    return json.loads(done.stdout)


def _run(root: Path, command: tuple[str, ...]) -> subprocess.CompletedProcess[bytes]:
    """In a session of its own, so that a password it wants is a refusal and no question that nobody sees."""
    quiet = os.environ | {'GIT_TERMINAL_PROMPT': '0'}
    return subprocess.run(
        ['git', *command], cwd=root, env=quiet, stdin=subprocess.DEVNULL, capture_output=True, start_new_session=True
    )
