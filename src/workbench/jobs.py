"""The queue behind the page: one solve at a time, of the project or a draft, each in a process of its own.

A process, so that a solve that crashes or is cancelled takes nothing with it.
It runs ``workbench solve``, the command a person would type, and leaves the same
run behind. The queue remembers what it was asked since it started and nothing
before: what was solved is in ``runs/``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from workbench.processes import Group
from workbench.project import Project
from workbench.runs import SOLVE, Select, checked, said, scratch_prefix, typed


@dataclass
class Job:
    """One request to solve.

    Attributes:
        id: Its place in the order of requests, from 1.
        root: The project folder it is of, which is the one of a draft or of the project.
        runs: The folder of runs it solves into.
        select: The labels it solves, by dimension, and nothing for the whole model.
        label: The same as a person types it, as ``scenario=base``.
        state: ``queued``, ``running``, ``done``, ``failed`` or ``cancelled``.
            One without a solution is ``done``: its run says how it ended.
        run: The run that answers it, once ``done``.
        error: What went wrong, once ``failed``.
    """

    id: int
    root: Path
    runs: Path
    select: dict[str, list[str]]
    label: str
    state: str = 'queued'
    run: str | None = None
    error: str | None = None
    submitted: str = field(default_factory=lambda: _now())
    started: str | None = None
    ended: str | None = None


class Queue:
    """Solves what it is asked in order, whichever folder it is of."""

    def __init__(self) -> None:
        self.jobs: list[Job] = []
        self._changed = threading.Condition()
        self._solving: Group | None = None
        self._closed = False
        self._worker = threading.Thread(target=self._work, name='workbench-solve', daemon=True)
        self._worker.start()

    def of(self, root: Path) -> list[Job]:
        """The jobs of one project folder, in the order they were asked for."""
        return [job for job in self.jobs if job.root == root]

    def submit(self, root: Path, runs: Path, select: Select) -> Job:
        """Queue the model of *root*, or the labels of it that *select* names, or return the job that already waits for the same.

        Raises:
            ProjectError: What keeps it from being asked, such as a label that the data does not have.
        """
        select = checked(Project(root), select)
        label = said(select)
        with self._changed:
            waiting = [job for job in self.of(root) if job.label == label and job.state in ('queued', 'running')]
            if waiting:
                return waiting[0]
            job = Job(len(self.jobs) + 1, root, runs, select, label)
            self.jobs.append(job)
            self._changed.notify_all()
            return job

    def cancel(self, job: int) -> None:
        """Stop *job*, or take it out of the queue. One that has ended is left as it is."""
        with self._changed:
            found = next((one for one in self.jobs if one.id == job), None)
            if found is None or found.state not in ('queued', 'running'):
                return
            if found.state == 'running' and self._solving:
                self._solving.ask()
            found.state, found.ended = 'cancelled', _now()

    def close(self) -> None:
        """Stop the solve that is running, and start no other."""
        with self._changed:
            self._closed = True
            if self._solving:
                self._solving.ask()
            self._changed.notify_all()
        self._worker.join(timeout=10)

    def _work(self) -> None:
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._closed or self._next())
                if self._closed:
                    return
                job = self._next()
                job.state, job.started = 'running', _now()
                name = uuid4().hex
                self._solving = Group(
                    self._command(job), env=os.environ | {SOLVE: name},
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                )  # fmt: skip
                process = self._solving.process
            out, err = process.communicate()
            with self._changed:
                self._solving = None
                if process.returncode:
                    self._clear(job.runs, name)
                if job.state == 'cancelled':
                    continue
                if process.returncode == 0:
                    job.state, job.run = 'done', json.loads(out)['run']
                else:
                    job.state, job.error = 'failed', err.strip()[-2000:] or f'exit status {process.returncode}'
                job.ended = _now()

    def _next(self) -> Job | None:
        return next((job for job in self.jobs if job.state == 'queued'), None)

    def _command(self, job: Job) -> list[str]:
        """The command line of *job*.

        It gets no input. On Windows it would not even start with that of a
        server that waits for its own to close.
        """
        folders = ['--project', str(job.root), '--runs', str(job.runs)]
        return [sys.executable, '-m', 'workbench.cli', 'solve', *folders, '--json', '--', *typed(job.select)]

    def _clear(self, runs: Path, name: str) -> None:
        """Remove what the solve *name* had written before it was killed, which it could not remove itself."""
        for left in runs.glob(f'{scratch_prefix(name)}*'):
            shutil.rmtree(left, ignore_errors=True)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec='milliseconds')
