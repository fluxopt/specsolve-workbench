"""What a server needs that several people share: who is asking, and the project as its repository has it.

They sign in at a proxy in front of the server. It sends every request on with
the name of the person, and with a secret that nobody else knows. So a request
that comes another way has no name here, whatever it says.
"""

from __future__ import annotations

import base64
import contextlib
import secrets
import threading
import time
from functools import lru_cache
from pathlib import Path

from workbench import git, runs
from workbench.project import Project, ProjectError

#: The variable of the environment that has the secret, so that no list of processes shows it.
SECRET = 'WORKBENCH_SECRET'
#: How long the secret is at least.
LONG = 16
#: How often the project is brought to what its repository has, in seconds.
OFTEN = 60


def who(header: str | None, secret: str) -> str | None:
    """The person whom an ``Authorization: Basic`` header names, if its password is *secret*."""
    kind, _, coded = (header or '').partition(' ')
    try:
        name, _, password = base64.b64decode(coded, validate=True).decode().partition(':')
    except ValueError:
        return None
    fits = secrets.compare_digest(password.encode(), secret.encode())
    return name if fits and kind == 'Basic' and name else None


@lru_cache
def _number(person: str, hour: int) -> int | None:
    """The number that GitHub knows *person* by, asked once in an *hour*, so that a GitHub that is away holds up one save and not each."""
    with contextlib.suppress(ProjectError):
        return git.github(Path.cwd(), f'users/{person}').get('id')
    return None


def author(person: str) -> tuple[str, ...]:
    """What tells git that a commit is by *person*.

    Its address is the one that GitHub gives everybody for commits, so that
    GitHub shows whose it is and the commit gives away no other address.
    """
    number = _number(person, int(time.time() // 3600))
    address = f'{f"{number}+" if number else ""}{person}@users.noreply.github.com'
    return ('-c', f'author.name={person}', '-c', f'author.email={address}')


def catch_up(root: Path, folder: Path, still: threading.RLock) -> None:
    """Bring the project to what its branch is on ``origin``, and give each scenario the answer that is there already.

    Args:
        root: The project folder. It may be broken now, and what comes may mend it.
        folder: Its runs.
        still: Held while files change, so that nobody starts a draft meanwhile.

    Raises:
        ProjectError: What git refuses, such as where the project has a commit that ``origin`` has not.
    """
    branch = git.asked(root, 'symbolic-ref', '--short', 'HEAD')
    if branch is None:
        raise ProjectError('The project is on no branch, so there is none to follow')
    git.told(root, 'fetch', '--quiet', 'origin', branch)
    if git.asked(root, 'rev-parse', 'FETCH_HEAD') == git.asked(root, 'rev-parse', 'HEAD'):
        return
    with still:
        git.told(root, 'merge', '--quiet', '--ff-only', 'FETCH_HEAD')
    runs.recall(Project(root), folder)


class Following:
    """Brings the project to what its repository has, again and again until it is closed.

    Attributes:
        problem: Why it is not there now, if it is not.
    """

    def __init__(self, root: Path, folder: Path, still: threading.RLock, often: float = OFTEN) -> None:
        self.problem: str | None = None
        self._root, self._folder, self._still, self._often = root, folder, still, often
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._follow, name='workbench-follow', daemon=True)
        self._thread.start()

    def close(self) -> None:
        """Follow no longer."""
        self._over.set()
        self._thread.join(timeout=10)

    def _follow(self) -> None:
        while True:
            try:
                catch_up(self._root, self._folder, self._still)
                self.problem = None
            except Exception as error:  # Whatever it is, it may be over the next time, and nobody else would try again.
                self.problem = str(error)
            if self._over.wait(self._often):
                return
