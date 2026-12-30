"""Agents: a command that takes a task in words and works on it in the folder of a draft.

Any will do that reads the task from its input, works in the folder it is
started in, and prints what it has to say, such as ``claude -p``. What it
changes is committed when it ends, with the task and its last words, so the
history of the draft says what was asked and what came of it.

An agent may do whatever its command lets it do on this machine. Whoever
starts the server chooses that command, and the page only sends it words.
"""

from __future__ import annotations

import codecs
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from workbench import drafts
from workbench.drafts import Draft
from workbench.project import ProjectError

#: How much of what an agent prints is kept, from the end.
SAID = 20_000
#: How much of it goes into a commit, and to the agent that is asked next.
LAST = 2_000
#: How long an agent that is stopped may take to end, in seconds.
PATIENCE = 5

BRIEF = """{task}

You are in the folder of a draft: a copy of a workbench project on a git branch of its own, \
where nothing you change reaches the project. Run `workbench guide` first. It says what each \
file is for, and how to check, solve and compare a change. When you are done, say in a few \
sentences what you changed and what it does to the results. All that you changed is then \
committed for you, and a person decides whether it is proposed.
"""


@dataclass
class Task:
    """What an agent was asked in a draft.

    Attributes:
        asked: The task, as it was typed.
        state: ``running``, ``done``, ``failed`` or ``stopped``.
        said: What the agent has printed, or the end of it.
    """

    asked: str
    state: str = 'running'
    said: str = ''
    started: str = field(default_factory=lambda: _now())
    ended: str | None = None


class Agents:
    """At most one agent at work in each draft.

    Args:
        command: The command line, or ``None`` where there is none.
    """

    def __init__(self, command: Sequence[str] | None = None) -> None:
        self.command = command
        self._tasks: dict[Path, list[Task]] = {}
        self._processes: dict[Path, subprocess.Popen[bytes]] = {}
        self._threads: dict[Path, threading.Thread] = {}
        self._changing = threading.Lock()

    def tasks(self, draft: Draft) -> list[Task]:
        """What was asked in *draft* since the server started, the last one last."""
        return self._tasks.get(draft.root, [])

    def busy(self, draft: Draft) -> bool:
        """Whether an agent is at work in *draft*."""
        return draft.root in self._processes

    def ask(self, draft: Draft, asked: str) -> Task:
        """Start an agent on a task in *draft*, and return at once.

        Raises:
            ProjectError: There is no agent, no task, or one at work there already.
        """
        if not self.command:
            raise ProjectError("This server has no agent. Start it with workbench serve --agent 'claude -p'")
        if not asked.strip():
            raise ProjectError('Say what the agent should do')
        with self._changing:
            if self.busy(draft):
                raise ProjectError(f"An agent is at work in '{draft.name}' already. Stop it, or wait until it is done")
            brief = self._brief(draft, asked)
            here = os.pathsep.join([str(Path(sys.executable).parent), os.environ.get('PATH', '')])
            try:
                process = subprocess.Popen(
                    self.command, cwd=draft.root, env=os.environ | {'PATH': here}, start_new_session=True,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                )  # fmt: skip
            except OSError as error:
                raise ProjectError(f'The agent does not start: {error}') from error
            task = Task(asked.strip())
            self._tasks.setdefault(draft.root, []).append(task)
            self._processes[draft.root] = process
            following = threading.Thread(target=self._follow, args=(draft, task, process, brief), daemon=True)
            self._threads[draft.root] = following
            following.start()
        return task

    def stop(self, root: Path) -> None:
        """Stop the agent in the draft at *root* with all it has started, and commit what it has done so far."""
        with self._changing:
            process = self._processes.get(root)
            if process is None:
                return
            self._tasks[root][-1].state = 'stopped'
        _end(process, signal.SIGTERM)
        try:
            process.wait(PATIENCE)
        except subprocess.TimeoutExpired:
            _end(process, signal.SIGKILL)
        self._threads[root].join()

    def forget(self, root: Path) -> None:
        """Stop the agent in the draft at *root*, and forget what was asked there."""
        self.stop(root)
        self._tasks.pop(root, None)

    def close(self) -> None:
        """Stop every agent."""
        for root in list(self._processes):
            self.stop(root)

    def _brief(self, draft: Draft, asked: str) -> str:
        """What the agent is told, with what the one before it was asked and said."""
        brief = BRIEF.format(task=asked.strip())
        before = self.tasks(draft)
        if not before:
            return brief
        return f'{brief}\nBefore this, the task was:\n\n{before[-1].asked}\n\nand the answer:\n\n{before[-1].said[-LAST:]}\n'

    def _follow(self, draft: Draft, task: Task, process: subprocess.Popen[bytes], brief: str) -> None:
        listening = threading.Thread(target=_listen, args=(task, process), daemon=True)
        listening.start()
        with suppress(BrokenPipeError):
            process.stdin.write(brief.encode())
            process.stdin.close()
        ended = process.wait()
        # Whatever it has left running would hold the pipe open, and work on unseen.
        _end(process, signal.SIGKILL)
        listening.join()
        try:
            drafts.commit(draft, _message(task))
        except ProjectError as error:
            task.said += f'\n{error}'
        with self._changing:
            if task.state == 'running':
                task.state = 'failed' if ended else 'done'
            task.ended = _now()
            del self._processes[draft.root]


def _listen(task: Task, process: subprocess.Popen[bytes]) -> None:
    decoder = codecs.getincrementaldecoder('utf-8')('replace')
    while chunk := os.read(process.stdout.fileno(), 65_536):
        task.said = (task.said + decoder.decode(chunk))[-SAID:]


def _end(process: subprocess.Popen[bytes], how: signal.Signals) -> None:
    """Send *how* to the agent and all it has started, which are a group of processes of their own."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, how)


def _message(task: Task) -> str:
    """The commit of a task: its first line, the rest of it, and the last words of the agent.

    Each is cut to what a commit takes, as Linux has a limit for the arguments of a command.
    """
    first, _, rest = task.asked.partition('\n')
    said = task.said.strip()[-LAST:]
    return '\n\n'.join(
        part for part in (first.strip()[:LAST], rest.strip()[:LAST], said and f'The agent said:\n\n{said}') if part
    )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec='milliseconds')
