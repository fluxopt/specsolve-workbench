"""Runs: a question, its answer as a specsolve archive, and who asked it.

    runs/<run>/        the archive, as specsolve writes it
    runs/<run>.json    the question's parts by digest, and each scenario that asked it

A run that is solved here is named by a digest of its question: the spec, every
row of data, the sweep and the solver. The same question asked again is
therefore the same run, and is read back rather than solved. A run is never
changed once it is written; only the list of who asked it grows.

An archive from anywhere else is a run too, by the name of its folder. It has
no file beside it, and nobody asked it: it is a case of its own by that name.

A draft of the project has a folder of runs of its own, because `base` is
another question there. What one of them has solved the others link to, so no
question is solved twice.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import polars as pl
import polars.selectors as cs
import specsolve as sps
from mathspec.spec import Spec
from specsolve.errors import SpecsolveError

from workbench import bindings, git
from workbench.memory import ASKING, Memory
from workbench.nature import loaded
from workbench.project import Case, Plan, Project, ProjectError, Solver, Value, parsed, whole

#: Where the drafts of a project are, below its folder of runs.
DRAFTS = '.drafts'
#: What the one record of an archive that is no sweep would lose, which is the time zone.
AT = {'solved_at': pl.Datetime('us', 'UTC')}
#: The run that answers a scenario, by the files that ask it.
_NAMES = Memory(500)


@dataclass(frozen=True)
class Asked:
    """One scenario that asked a run's question.

    Attributes:
        levers: Every lever, with the value it had.
        at: When it was last asked, UTC, as ISO 8601.
        commit: The project's commit, ending in ``+`` where files had changed
            since; ``None`` outside a git repository.
    """

    levers: dict[str, Value]
    at: str
    commit: str | None


@dataclass(frozen=True)
class Run:
    """One question and how it ended. The answer is the archive of the same name.

    Attributes:
        run: The digest that names it, or the name of its folder where it was not solved here.
        status: ``optimal`` where every solve was, else how the first other one ended.
        answered: Whether every solve has a solution, as one that was stopped early may have too.
        conflict: For an infeasible run, the constraints and bounds that exclude each other.
        sources: A digest of each source's rows, by name, and nothing for one that was not solved here.
        bindings: The text of each binding that made them, by name.
        asked: Who asked, by scenario label.
    """

    run: str
    status: str
    answered: bool
    conflict: str | None = None
    sources: dict[str, str] = field(default_factory=dict)
    bindings: dict[str, str] = field(default_factory=dict)
    asked: dict[str, Asked] = field(default_factory=dict)

    @property
    def given(self) -> bool:
        """Whether it is an archive from anywhere else, that was not solved here."""
        return not self.sources


def run(project: Project, scenario: str, changes: Mapping[str, Value] | None = None, *, runs: Path) -> tuple[Run, bool]:
    """Answer a scenario: solve it into ``runs/``, or read back the run that answered it before, here or in a draft.

    Args:
        project: The project folder.
        scenario: One of ``scenarios.yaml``, by name.
        changes: Levers set on top of the scenario's own.
        runs: The folder of runs, created where it is missing.

    Returns:
        The run, and whether it was solved now. A run without a solution is a
        run too: its ``status`` says how it ended.

    Raises:
        ProjectError: Every problem in the scenario, its spec or its bindings.
        SpecsolveError: Data the spec refuses, such as a missing row.
    """
    asking = ask(project, scenario, changes)
    known = held(project, runs, asking.name)
    solved = known is None
    if known is None:
        conflict = _solve(asking, project.plan, runs)
        files = bindings.files(project)
        texts = {source: files[source].read_text() for source in asking.sources}
        ended = _opened(runs / asking.name)
        known = Run(asking.name, ended.status, ended.answered, conflict, asking.digests, texts)
    asked = Asked(dict(asking.case.levers), datetime.now(UTC).isoformat(timespec='milliseconds'), commit(project.root))
    return note(runs, known, asking.case.label, asked), solved


def held(project: Project, runs: Path, name: str) -> Run | None:
    """The run *name* with its archive in *runs*, or ``None`` where nobody has solved it.

    One that only the project or another of its drafts has is linked in, and
    nobody has asked it here yet, so it stays only once :func:`note` says who did.
    """
    if here := _solved(runs, name):
        return here
    for other in _beside(project, runs):
        if found := _solved(other, name):
            link(other / name, runs / name)
            return replace(found, asked={})
    return None


def _solved(runs: Path, name: str) -> Run | None:
    """The run *name* that was solved into *runs*, or ``None`` where it was not, or a specsolve that writes other archives did."""
    if not (runs / f'{name}.json').is_file():
        return None
    with suppress(ProjectError):
        return _read(runs / name)
    return None


def note(runs: Path, one: Run, label: str, asked: Asked) -> Run:
    """*one* with *asked* among those who asked it, which its file says from then on."""
    one = replace(one, asked=one.asked | {label: asked})
    said = {name: value for name, value in asdict(one).items() if name not in ('status', 'answered')}
    with whole(runs / f'{one.run}.json') as file:
        file.write_text(json.dumps(said, indent=1))
    return one


def link(archive: Path, to: Path) -> None:
    """The files of *archive* at *to* as well, there whole or not at all. An archive is never changed, so both are one."""
    to.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=to.parent, prefix='.linking-') as scratch:
        shutil.copytree(archive, Path(scratch) / to.name, copy_function=os.link)
        shutil.rmtree(to, ignore_errors=True)
        (Path(scratch) / to.name).rename(to)


def _beside(project: Project, runs: Path) -> list[Path]:
    """The folders of runs of the project and its drafts. Each draft has its own in its copy of the project folder."""
    home, below = home_of(runs), git.asked(project.root, 'rev-parse', '--show-prefix') or ''
    return [home, *(draft / below / 'runs' for draft in sorted((home / DRAFTS).glob('*')))]


def home_of(folder: Path) -> Path:
    """The project's own folder of runs, for *folder* in a draft, and *folder* itself for any other."""
    parts = folder.parts
    return Path(*parts[: parts.index(DRAFTS)]) if DRAFTS in parts else folder


@dataclass(frozen=True)
class Question:
    """A case with its data: everything a solve needs, and the name of the run that answers it."""

    name: str
    case: Case
    sources: dict[str, pl.DataFrame]
    digests: dict[str, str]


def ask(project: Project, scenario: str, changes: Mapping[str, Value] | None = None) -> Question:
    """The question a scenario asks now, from the files as they are. Nothing is solved."""
    case = project.case(scenario, changes)
    sources = bindings.Bindings(project, case).resolve()
    digests = {name: digest(table, bindings.columns(case.spec)[name]) for name, table in sources.items()}
    return Question(question(case.spec, digests, project.plan.sweep, project.plan.solver), case, sources, digests)


def named(project: Project, scenario: str) -> str:
    """The run that would answer *scenario*, as `ask` names it, without its data and remembered.

    Raises:
        ProjectError: As `ask`.
    """

    def work() -> str | list[str]:
        try:
            return ask(project, scenario).name
        except ProjectError as error:
            return error.problems

    shared = tuple(part for part in ASKING if part != 'scenarios.yaml')
    about = (
        scenario,
        project.scenarios[scenario].model_dump_json(),
        project.plan.model_dump_json(exclude={'scenarios'}),
    )
    name = _NAMES.recall(project.root, shared, about, work)
    if isinstance(name, list):
        raise ProjectError(*name)
    return name


def state(runs: Path) -> tuple[tuple[str, int], ...]:
    """What tells ``runs/`` now from what it was before a run was added or asked again: each of its files, and when it was written."""
    asked = {file.name: file.stat().st_mtime_ns for file in runs.glob('*.json')}
    return tuple(sorted((asked | {archive.name: stamp(archive) for archive in _archives(runs)}).items()))


def status(project: Project, runs: Path) -> list[dict[str, Any]]:
    """Every scenario, with the run that answered it last and whether that is still its question, and every other archive.

    ``state`` is ``current``; ``changed`` where a file or a table has changed
    the question since; ``unsolved`` where it never ran; ``given`` for an
    archive that was not solved here, so that no question is known; or
    ``refused``, with the problems, where a question cannot be asked or an
    archive cannot be read.
    """
    known, found = every(runs), []
    for scenario in project.scenarios:
        last = max(
            (one for one in known if scenario in one.asked), key=lambda one: one.asked[scenario].at, default=None
        )
        row = {'scenario': scenario, 'run': last and last.run, 'status': last and last.status}
        try:
            name = named(project, scenario)
            row['state'] = 'unsolved' if last is None else 'current' if name == last.run else 'changed'
        except ProjectError as error:
            row |= {'state': 'refused', 'problems': error.problems}
        found.append(row)
    given = {one.run: one.status for one in known if one.given and one.run not in project.scenarios}
    return [
        *found,
        *({'scenario': name, 'run': name, 'status': given[name], 'state': 'given'} for name in project.ordered(given)),
        *(
            {'scenario': name, 'run': None, 'status': None, 'state': 'refused', 'problems': [problem]}
            for name, problem in unread(runs).items()
        ),
    ]


def digest(table: pl.DataFrame, needed: Mapping[str, str]) -> str:
    """A digest of the rows, the same for the same rows in the same order and types."""
    text = json.dumps([table.columns, dict(needed)]) + table.write_csv()
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def question(spec: Spec, digests: Mapping[str, str], sweep: Mapping[str, Any] | None, solver: Solver) -> str:
    """The digest a run is named by. How an archive is laid out is no part of it, so a new layout keeps the name."""
    asked = [spec.to_yaml(canonical=True), dict(digests), sweep, solver.model_dump()]
    return hashlib.sha256(json.dumps(asked, sort_keys=True).encode()).hexdigest()[:12]


def every(runs: Path) -> list[Run]:
    """Every run in the folder that can be read, the one asked last coming last."""
    found = []
    for archive in _archives(runs):
        with suppress(ProjectError):
            found.append(_read(archive))
    return sorted(found, key=lambda one: last(one).at)


def unread(runs: Path) -> dict[str, str]:
    """Why each other archive in the folder cannot be read, by its name."""
    found = {}
    for archive in _archives(runs):
        try:
            _read(archive)
        except ProjectError as error:
            found[archive.name] = str(error)
    return found


def nothing(runs: Path) -> ProjectError:
    """What to say where the folder has no run that can be read."""
    first = f'{runs} has no run yet. Solve one with workbench run, or put an archive of specsolve there'
    return ProjectError(*(unread(runs).values() or [first]))


def _archives(runs: Path) -> list[Path]:
    """The folders in *runs* that have a spec, the hidden ones aside, in which this process keeps what it works on."""
    return sorted(spec.parent for spec in runs.glob('[!.]*/spec.yaml'))


def _read(archive: Path) -> Run:
    """The run of *archive*, with what the file beside it says of who asked, or as a case by its own name without one.

    Raises:
        ProjectError: As :func:`_opened`.
    """
    found, record = _opened(archive), archive.with_name(f'{archive.name}.json')
    if not record.is_file():
        at = found.at.isoformat(timespec='milliseconds')
        return Run(archive.name, found.status, found.answered, asked={archive.name: Asked({}, at, None)})
    said = json.loads(record.read_text())
    asked = {label: Asked(**one) for label, one in said['asked'].items()}
    return Run(**said | {'status': found.status, 'answered': found.answered, 'asked': asked})


@dataclass(frozen=True)
class _Opened:
    """What an archive says of its solves: a row for each, what they come to as :class:`Run` has it, and when the last ended."""

    solves: pl.DataFrame
    status: str
    answered: bool
    at: datetime


def _opened(archive: Path) -> _Opened:
    """What *archive* says of its solves.

    Raises:
        ProjectError: It is no archive, one that a specsolve of another layout wrote, or one of a model that cannot be shown.
    """
    where = f'{archive.parent.name}/{archive.name}'
    try:
        return _open(archive, where, stamp(archive))
    except (SpecsolveError, OSError, pl.exceptions.PolarsError) as error:
        raise ProjectError(f'{where}: {error}') from error


@lru_cache(maxsize=2_000)
def _open(archive: Path, where: str, _: int) -> _Opened:
    answer = sps.scan_archive(archive)
    parsed(where, lambda: answer.spec)
    record = answer.records if hasattr(answer, 'records') else pl.DataFrame([answer.record], schema_overrides=AT)
    solves = record.select(*filter(None, [getattr(answer, 'key_name', None)]), 'termination_condition', 'objective')
    ended = [one for one in record['termination_condition'] if one != 'optimal']
    at = record['solved_at'].max() or datetime.fromtimestamp(archive.stat().st_mtime, UTC)
    return _Opened(solves, next(iter(ended), 'optimal'), record['has_primal'].all(), at)


def stamp(archive: Path) -> int:
    """When something was last put into *archive*, as it is while somebody copies it in."""
    parts = [archive, *archive.glob('*'), *archive.glob('answer/*')]
    return max(one.stat().st_mtime_ns for one in parts)


@dataclass(frozen=True)
class Model:
    """What a case is solved by.

    Attributes:
        written: Its spec, as YAML.
        sweep: How it is solved slice by slice, as specsolve's own axis, or ``None`` for one solve.
    """

    written: str
    sweep: Mapping[str, Any] | None = None

    @property
    def spec(self) -> Spec:
        """The spec that is written."""
        return loaded(self.written)

    @classmethod
    def of(cls, archive: Path) -> Model:
        """What *archive* was solved by."""
        axis = archive / 'axis.json'
        return cls((archive / 'spec.yaml').read_text(), json.loads(axis.read_text()) if axis.is_file() else None)


def latest(known: list[Run]) -> dict[str, Run]:
    """Every scenario label, with the run that answered it last."""
    every_ask = [(asked.at, label, one) for one in known for label, asked in one.asked.items()]
    return {label: one for _, label, one in sorted(every_ask, key=lambda ask: ask[0])}


def last(one: Run) -> Asked:
    """Who asked for *one* last."""
    return max(one.asked.values(), key=lambda asked: asked.at)


def find(runs: Path, named: str) -> Run:
    """The run a scenario label asked for last, or the run whose digest starts with *named*.

    Raises:
        ProjectError: No run, or more than one, by that name.
    """
    known = every(runs)
    if asked := [one for one in known if named in one.asked]:
        return max(asked, key=lambda one: one.asked[named].at)
    matching = [one for one in known if one.run.startswith(named)]
    if len(matching) != 1:
        raise ProjectError(f"{len(matching)} runs are named '{named}'. Name a scenario that has run, or a run")
    return matching[0]


def compare(runs: Path, one: str, other: str) -> dict[str, Any]:
    """What differs between two runs: the levers, the spec, the rows of each source, and the objectives.

    Args:
        runs: The folder of runs.
        one: A scenario label or a run, as :func:`find` takes it.
        other: The same, for the second run.

    Returns:
        ``answered``, whether each has a solution, ``levers`` as pairs by name,
        ``spec`` as the lines of a diff, ``sources`` as one table of differing
        rows by name, ``None`` for one that only one of them has, and
        ``objective`` as one row per solve.
    """
    a, b = find(runs, one), find(runs, other)
    asked = [found.asked.get(named) or last(found) for found, named in ((a, one), (b, other))]
    levers = {name: tuple(one_.levers.get(name) for one_ in asked) for name in asked[0].levers | asked[1].levers}
    texts = [Model.of(runs / found.run).spec.to_yaml(canonical=True).splitlines() for found in (a, b)]
    solves = [_opened(runs / found.run).solves for found in (a, b)]
    held = {file.stem for found in (a, b) for file in (runs / found.run / 'sources').glob('*.parquet')}
    same = {name for name, digest in a.sources.items() if digest == b.sources.get(name)}
    moved = {name: _moved(runs, a, b, name) for name in sorted(held - same)}
    return {
        'runs': (a.run, b.run),
        'answered': (a.answered, b.answered),
        'levers': {name: pair for name, pair in levers.items() if pair[0] != pair[1]},
        'spec': list(difflib.unified_diff(*texts, one, other, lineterm='', n=1)),
        'sources': {name: rows for name, rows in moved.items() if rows is None or rows.height},
        'objective': _side_by_side(*solves, ['objective', 'termination_condition']),
    }


def _moved(runs: Path, a: Run, b: Run, name: str) -> pl.DataFrame | None:
    """The rows of source *name* that differ, or ``None`` where only one of the runs has it."""
    files = [runs / found.run / 'sources' / f'{name}.parquet' for found in (a, b)]
    if not all(file.is_file() for file in files):
        return None
    tables = [pl.read_parquet(file).unnest(cs.struct()) for file in files]
    if not all('value' in table.columns for table in tables):
        if tables[0].schema != tables[1].schema:
            return pl.concat(tables, how='diagonal_relaxed')
        return pl.concat([tables[0].join(tables[1], on=tables[0].columns, how='anti'),
                          tables[1].join(tables[0], on=tables[0].columns, how='anti')])  # fmt: skip
    both = _side_by_side(*tables, ['value'])
    return both.filter(pl.col('value').ne_missing(pl.col('value_other')))


def _side_by_side(a: pl.DataFrame, b: pl.DataFrame, values: list[str]) -> pl.DataFrame:
    """*a* and *b* joined on every column but *values*, the second's values ending in ``_other``.

    Where they differ in those columns, as the solves of two sweeps can, no row of one is a row of the other.
    """
    keys, others = ([column for column in one.columns if column not in values] for one in (a, b))
    beside = b.rename({value: f'{value}_other' for value in values}, strict=False)
    if dict(a.select(keys).schema) != dict(b.select(others).schema):
        return pl.concat([a, beside], how='diagonal_relaxed')
    if not keys:
        return pl.concat([a, beside], how='horizontal')
    return a.join(b, on=keys, how='full', coalesce=True, suffix='_other').sort(keys)


def _solve(asking: Question, plan: Plan, runs: Path) -> str | None:
    """Solve into ``runs/<name>/`` and return what conflicts where it is infeasible.

    Solved in a folder beside it and renamed once whole, so a run that was
    interrupted leaves nothing a reader could take for an answer. One already
    there has no ``<name>.json`` beside it, so it is the rest of a run that
    stopped in between, and is replaced. The folder beside it names this
    process, so that whoever kills the process can tell what to clear.
    """
    runs.mkdir(parents=True, exist_ok=True)
    spec, sources, sweep, solver = asking.case.spec, asking.sources, plan.sweep, plan.solver
    how = {'solver_name': solver.name, 'solver_options': solver.options or None}
    with tempfile.TemporaryDirectory(dir=runs, prefix=scratch_prefix(os.getpid())) as scratch:
        archive = Path(scratch) / asking.name
        try:
            if sweep:
                sps.solve_over(spec, sources, sweep, archive=archive, **how)
            else:
                sps.solve(spec, sources, archive=archive, **how)
        except SpecsolveError:
            # A sweep that carries stops at a slice without a solution, and archives how that slice ended.
            if not sweep or not any(archive.glob('answer/record/*.parquet')) or _opened(archive).status == 'optimal':
                raise
        conflict = _conflict(spec, sources, sweep, archive, how) if _opened(archive).status == 'infeasible' else None
        shutil.rmtree(runs / asking.name, ignore_errors=True)
        archive.rename(runs / asking.name)
    return conflict


def scratch_prefix(pid: int) -> str:
    """How the folder that process *pid* solves in starts."""
    return f'.solving-{pid}-'


def _conflict(
    spec: Spec, sources: dict[str, pl.DataFrame], sweep: dict[str, Any] | None, archive: Path, how: dict[str, Any]
) -> str:
    """The constraints and bounds that exclude each other, in the first slice that has no solution."""
    if sweep:
        solved = sps.scan_archive(archive)
        key = solved.records.filter(pl.col('termination_condition') == 'infeasible')[solved.key_name][0]
        model = sps.build_slice(spec, sources, sweep, key, sweep=solved)
    else:
        model = sps.build(spec, sources)
    model.solve(**how)
    where = f'{sweep["dim"]} {key}:\n' if sweep else ''
    try:
        return f'{where}{model.infeasible_subsystem()}'
    except SpecsolveError as error:
        return f'{where}{error}'


def commit(root: Path) -> str | None:
    """The commit the project folder is at, ending in ``+`` where a file in it has changed since."""
    head = git.asked(root, 'rev-parse', '--short=12', 'HEAD')
    return head and head + ('+' if git.asked(root, 'status', '--porcelain', '.') else '')
