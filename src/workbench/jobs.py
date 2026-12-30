"""The queue behind the page: one solve at a time, of the project or a draft, each in a process of its own.

A process, so that a solve that crashes or is cancelled takes nothing with it.
It runs ``workbench run``, the command a person would type, and leaves the same
run behind. The queue remembers what it was asked since it started and nothing
before: what was solved is in ``runs/``. Given a file, it also writes down what
nobody has solved yet, and a server that starts again goes on with it.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from workbench.project import Project, Value, whole
from workbench.runs import scratch_prefix


@dataclass
class Job:
    """One request to solve.

    Attributes:
        id: Its place in the order of requests, from 1.
        root: The project folder it is of, which is the one of a draft or of the project.
        runs: The folder of runs it solves into.
        label: What it solves, as a run names who asked: ``base solar_cost=0.7``.
        state: ``queued``, ``running``, ``done``, ``failed`` or ``cancelled``.
            An infeasible scenario is ``done``: its run says how it ended.
        by: Who asked for it, on a server that several people share.
        run: The run that answers it, once ``done``.
        error: What went wrong, once ``failed``.
    """

    id: int
    root: Path
    runs: Path
    scenario: str
    levers: dict[str, Value]
    label: str
    by: str | None = None
    state: str = 'queued'
    run: str | None = None
    error: str | None = None
    submitted: str = field(default_factory=lambda: _now())
    started: str | None = None
    ended: str | None = None


class Queue:
    """Solves what it is asked in order, whichever folder it is of.

    Args:
        file: Where to write down what waits, and what waited when the last
            queue there ended. One that was solving then waits again if the
            server was closed. If it broke off, that solve may be why, so it
            is not tried again.
    """

    def __init__(self, file: Path | None = None) -> None:
        self._file = file
        self.jobs = self._left()
        self._changed = threading.Condition()
        self._process: subprocess.Popen[str] | None = None
        self._closed = False
        self._worker = threading.Thread(target=self._work, name='workbench-solve', daemon=True)
        self._worker.start()

    def of(self, root: Path) -> list[Job]:
        """The jobs of one project folder, in the order they were asked for."""
        return [job for job in self.jobs if job.root == root]

    def ahead(self, job: Job) -> int:
        """How many solves come before *job*, of whichever folder."""
        return sum(one.state in ('queued', 'running') for one in self.jobs[: job.id - 1])

    def submit(self, root: Path, runs: Path, scenario: str, levers: Mapping[str, Value], by: str | None = None) -> Job:
        """Queue a scenario of *root* with *levers* on top, or return the job that already waits for the same.

        Raises:
            ProjectError: A scenario or a lever the project does not declare.
        """
        label = Project(root).case(scenario, levers).label
        with self._changed:
            waiting = [job for job in self.of(root) if job.label == label and job.state in ('queued', 'running')]
            if waiting:
                return waiting[0]
            job = Job(len(self.jobs) + 1, root, runs, scenario, dict(levers), label, by)
            self.jobs.append(job)
            self._keep()
            self._changed.notify_all()
            return job

    def cancel(self, job: int) -> None:
        """Stop *job*, or take it out of the queue. One that has ended is left as it is."""
        with self._changed:
            found = next((one for one in self.jobs if one.id == job), None)
            if found is None or found.state not in ('queued', 'running'):
                return
            if found.state == 'running' and self._process:
                self._process.terminate()
            found.state, found.ended = 'cancelled', _now()
            self._keep()

    def close(self) -> None:
        """Stop the solve that is running, and start no other."""
        with self._changed:
            self._closed = True
            for job in self.jobs:
                if job.state == 'running':
                    job.state, job.started = 'queued', None
            self._keep()
            if self._process:
                self._process.terminate()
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
                self._keep()
                process = self._process = subprocess.Popen(
                    self._command(job), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
                )
            out, err = process.communicate()
            with self._changed:
                self._process = None
                if process.returncode and process.returncode < 0:
                    self._clear(job.runs, process.pid)
                if job.state != 'running':
                    continue
                if process.returncode == 0:
                    job.state, job.run = 'done', json.loads(out)[0]['run']
                else:
                    job.state, job.error = 'failed', err.strip()[-2000:] or f'exit status {process.returncode}'
                job.ended = _now()
                self._keep()

    def _keep(self) -> None:
        """Write down every job that has not ended."""
        if self._file is None:
            return
        open_ = [asdict(one) for one in self.jobs if one.state in ('queued', 'running')]
        self._file.parent.mkdir(parents=True, exist_ok=True)
        with whole(self._file) as file:
            file.write_text(json.dumps(open_, default=str))

    def _left(self) -> list[Job]:
        """The jobs that the queue before this one had not ended, of the folders that are still there."""
        if self._file is None or not self._file.is_file():
            return []
        found = [
            one | {part: Path(one[part]) for part in ('root', 'runs')} for one in json.loads(self._file.read_text())
        ]
        jobs = [Job(**one | {'id': at}) for at, one in enumerate((one for one in found if one['root'].is_dir()), 1)]
        for job in jobs:
            if job.state == 'running':
                job.state, job.ended = 'failed', _now()
                job.error = 'The server broke off while it solved this. Ask for it again if that was not the reason'
        return jobs

    def _next(self) -> Job | None:
        return next((job for job in self.jobs if job.state == 'queued'), None)

    def _command(self, job: Job) -> list[str]:
        """The command line of *job*, each lever written as JSON, which ``--set`` reads back in its type."""
        moved = [part for name, value in job.levers.items() for part in ('--set', f'{name}={json.dumps(value)}')]
        folders = ['--project', str(job.root), '--runs', str(job.runs)]
        return [sys.executable, '-m', 'workbench.cli', 'run', job.scenario, *folders, '--json', *moved]

    def _clear(self, runs: Path, pid: int) -> None:
        """Remove what a killed solve had written so far, which it could not remove itself."""
        for left in runs.glob(f'{scratch_prefix(pid)}*'):
            shutil.rmtree(left, ignore_errors=True)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec='milliseconds')
