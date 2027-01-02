"""Runs: a question, its answer as a specsolve archive, and who asked it.

    runs/<run>/        the archive, as specsolve writes it
    runs/<run>.json    the question's parts by digest, and each selection that asked it

A question is the model with its data, or with a selection of it. A run is
named by a digest of its question, so the same question asked again is the
same run, read back rather than solved. A run is never changed once it is
written; only the list of who asked it grows.

An archive from anywhere else is an imported run, by the name of its folder. It
has no file beside it.

A case is what is put beside another: a run, or what a run has at one label of
the dimension that is compared.

A draft has a folder of runs of its own. What one folder has solved the others
link to, so no question is solved twice.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import shutil
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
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

from workbench import git, source
from workbench.memory import QUESTION, Memory
from workbench.model import Model
from workbench.project import RUN, Project, ProjectError, Solving, parsed, whole

#: Where the drafts of a project are, below its folder of runs.
DRAFTS = '.drafts'
#: The environment variable by which whoever starts a solve names it.
SOLVE = 'WORKBENCH_SOLVE'
#: What the one record of an archive that is no sweep would lose, which is the time zone.
AT = {'solved_at': pl.Datetime('us', 'UTC')}
#: What a selection of nothing is called, which is the whole model.
ALL = 'all'
#: The run that answers a selection, by the files that ask it.
_NAMES = Memory(500)
#: The sources of a project, of which there are two at once where a change is compared with what was before.
_SOURCES = Memory(2)

#: The labels to solve of each dimension that is not solved whole, as :func:`workbench.source.selected` reads them.
type Select = Mapping[str, Sequence[str]]


def as_text(select: Select) -> str:
    """*select* as a person types it: ``scenario=base region=north,south``, or ``all`` where it leaves nothing out."""
    return ' '.join(as_args(select)) or ALL


def as_args(select: Select) -> list[str]:
    """*select* as the arguments of ``workbench solve``, one per dimension. A label with a comma in it is quoted."""
    found = []
    for dim, labels in select.items():
        text = io.StringIO()
        csv.writer(text, lineterminator='').writerow(labels)
        found.append(f'{dim}={text.getvalue()}')
    return found


def parse(args: Iterable[str]) -> dict[str, list[str]]:
    """The selection that *args* are, each ``<dimension>=<label>,<label>`` or ``<dimension>=<first>..<last>``.

    Raises:
        ProjectError: One that is written otherwise.
    """
    found: dict[str, list[str]] = {}
    for arg in args:
        dim, _, labels = arg.partition('=')
        if not dim or not labels:
            raise ProjectError(f"'{arg}' selects nothing. Write a dimension and its label, as scenario=base")
        found.setdefault(dim, []).extend(next(csv.reader([labels])))
    return found


@dataclass(frozen=True)
class Asked:
    """One selection that asked a run's question.

    Attributes:
        select: The labels it is of, by dimension, and nothing for the whole model.
        at: When it was last asked, UTC, as ISO 8601.
        commit: The project's commit, ending in ``+`` where files had changed
            since; ``None`` outside a git repository.
    """

    select: dict[str, list[str]]
    at: str
    commit: str | None


@dataclass(frozen=True)
class Run:
    """One question and how it ended. The answer is the archive of the same name.

    Attributes:
        run: The digest that names it, or the name of its folder where it is imported.
        status: ``optimal`` where every solve was, else how the first other one ended.
        answered: Whether every solve has a solution, as one that was stopped early may have too.
        conflict: For an infeasible run, the constraints and bounds that exclude each other.
        sources: A digest of each source's rows, by name, and nothing for an imported run.
        made: The query or the function that made each, by name, where it was no table.
        asked: Who asked, by the selection as it is typed.
    """

    run: str
    status: str
    answered: bool
    conflict: str | None = None
    sources: dict[str, str] = field(default_factory=dict)
    made: dict[str, str] = field(default_factory=dict)
    asked: dict[str, Asked] = field(default_factory=dict)

    @property
    def is_imported(self) -> bool:
        """Whether it is an archive from anywhere else, that was not solved here."""
        return not self.sources

    @property
    def last(self) -> Asked:
        """Who asked for it last."""
        return max(self.asked.values(), key=lambda asked: asked.at)


@dataclass(frozen=True)
class Case:
    """What is put beside another: a run, or what a run has at one label of the dimension that is compared.

    Attributes:
        run: The run it is from.
        label: The label, or ``None`` where all of the run is the case.
        asked: Who asked for the run last under this name.
        status: How it ended, as :class:`Run` has it.
        answered: Whether it has a solution.
        together: How many labels were solved as one with it, itself included.
    """

    run: Run
    label: str | None
    asked: Asked
    status: str
    answered: bool
    together: int = 1

    @property
    def id(self) -> str:
        """What tells it from every other one, solved before or after, as :func:`find` takes it."""
        return self.run.run if self.label is None else f'{self.run.run}/{self.label}'


def solve(project: Project, select: Select | None = None, *, runs: Path) -> tuple[Run, bool]:
    """Answer the model, or a selection of it: solve it into ``runs/``, or read back the run that answered it before, here or in a draft.

    Args:
        project: The project folder.
        select: The labels to solve of a dimension. All of any other is solved.
        runs: The folder of runs, created where it is missing.

    Returns:
        The run, and whether it was solved now. A run without a solution is a
        run too: its ``status`` says how it ended.

    Raises:
        ProjectError: Every problem in the spec, its sources or the selection.
        SpecsolveError: Data the spec refuses, such as a missing row.
    """
    question = ask(project, select or {})
    run = solved(project, runs, question.name)
    is_new = run is None
    if run is None:
        conflict = _solve(question, project.solving, runs)
        files = {name: file for name, file in source.files(project).items() if file.suffix in source.MADE}
        made = {name: files[name].read_text(encoding='utf-8') for name in question.sources if name in files}
        solves = _solves(runs / question.name)
        run = Run(question.name, solves.status, solves.answered, conflict, question.digests, made)
    asked = Asked(question.select, now(), commit(project.root))
    return record(runs, run, asked), is_new


def solved(project: Project, runs: Path, name: str) -> Run | None:
    """The run *name* with its archive in *runs*, or ``None`` where nobody has solved it.

    One that only the project or another of its drafts has is linked in, and
    nobody has asked it here yet, so it stays only once :func:`record` says who did.
    """
    home, below = home_of(runs), git.output(project.root, 'rev-parse', '--show-prefix') or ''
    for folder in [runs, home, *(draft / below / 'runs' for draft in sorted((home / DRAFTS).glob('*')))]:
        if not (folder / f'{name}.json').is_file():
            continue
        with suppress(ProjectError):
            run = _read(folder / name)
            if folder == runs:
                return run
            link(folder / name, runs / name)
            return replace(run, asked={})
    return None


def record(runs: Path, run: Run, asked: Asked) -> Run:
    """*run* with *asked* among those who asked it, which its file says from then on."""
    run = replace(run, asked=run.asked | {as_text(asked.select): asked})
    kept = {name: value for name, value in asdict(run).items() if name not in ('status', 'answered')}
    with whole(runs / f'{run.run}.json') as file:
        file.write_text(json.dumps(kept, indent=1), encoding='utf-8')
    return run


def link(archive: Path, to: Path) -> None:
    """The files of *archive* at *to* as well, there whole or not at all. An archive is never changed, so both are one."""
    to.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=to.parent, prefix='.linking-') as scratch:
        shutil.copytree(archive, Path(scratch) / to.name, copy_function=os.link)
        shutil.rmtree(to, ignore_errors=True)
        (Path(scratch) / to.name).rename(to)


def home_of(folder: Path) -> Path:
    """The project's own folder of runs, for *folder* in a draft, and *folder* itself for any other."""
    parts = folder.parts
    return Path(*parts[: parts.index(DRAFTS)]) if DRAFTS in parts else folder


@dataclass(frozen=True)
class Question:
    """A model with its data: everything a solve needs, and the name of the run that answers it."""

    name: str
    spec: Spec
    select: dict[str, list[str]]
    sources: dict[str, pl.DataFrame]
    digests: dict[str, str]


def ask(project: Project, select: Select | None = None) -> Question:
    """What the project asks now, from the files as they are, all of it or at the labels of *select*. Nothing is solved."""
    spec, tables, columns = project.spec, sources(project), source.columns(project.spec)
    cut = source.cut(spec, tables, select or {})
    digests = {name: digest(table, columns[name]) for name, table in cut.items()}
    asked = [spec.to_yaml(canonical=True), digests, project.solving.model_dump()]
    name = hashlib.sha256(json.dumps(asked, sort_keys=True).encode()).hexdigest()[:12]
    return Question(name, spec, _ordered(project, tables, select or {}), cut, digests)


def normalized(project: Project, select: Select) -> dict[str, list[str]]:
    """*select* as :func:`ask` has it, once every label is one that there is. No other table is made for that.

    Raises:
        ProjectError: A dimension or a label that there is none of.
    """
    return _ordered(project, source.Sources(project).resolve([*select]), select)


def _ordered(project: Project, tables: Mapping[str, pl.DataFrame], select: Select) -> dict[str, list[str]]:
    """*select* with its dimensions as the spec lists them and its labels in order, so that one selection has one name, however it was typed.

    Each label of what is compared is a case, and so those are written one by one.
    """
    spec = project.spec
    dims = sorted(select, key=lambda dim: [*spec.dimensions, dim].index(dim))
    written = {dim: source.selected if dim == project.compared else source.shortened for dim in dims}
    return {dim: write(spec, tables, dim, select[dim]) for dim, write in written.items()}


def sources(project: Project) -> dict[str, pl.DataFrame]:
    """Every source, remembered.

    Raises:
        ProjectError: As :meth:`workbench.source.Sources.resolve`.
    """
    return _SOURCES.recall(project.root, QUESTION, None, lambda: source.Sources(project).resolve())


def name_of(project: Project, select: Select | None = None) -> str:
    """The run that would answer *select*, as :func:`ask` names it, without its data and remembered.

    Raises:
        ProjectError: As :func:`ask`.
    """

    def work() -> str | list[str]:
        try:
            return ask(project, select).name
        except ProjectError as error:
            return error.problems

    name = _NAMES.recall(project.root, QUESTION, ('run', *as_args(select or {})), work)
    if isinstance(name, list):
        raise ProjectError(*name)
    return name


def compared_labels(project: Project) -> list[str] | None:
    """The labels of the dimension that is compared, as :func:`labels_of` has them, or ``None`` where runs are compared."""
    return None if project.compared == RUN else labels_of(project, project.compared)


def labels_of(project: Project, dim: str) -> list[str] | None:
    """The labels of *dim*, as the data has them now.

    ``None`` where the files do not say, as those of a folder of runs alone or
    of a model that does not load, and where *dim* is no dimension of it.
    """
    if not project.solves:
        return None

    def work() -> list[str] | None:
        try:
            one = project.spec.dimensions.get(dim)
            own = (one and one.alias) or dim
            return source.labels(project.spec, source.Sources(project).resolve([own]), dim)
        except ProjectError:
            return None

    return _NAMES.recall(project.root, QUESTION, ('labels', dim), work)


def known_labels(project: Project, dim: str, imported: Iterable[Path]) -> list[str]:
    """The labels of *dim* that a file of the project can name: those of the data, and those of the *imported* archives."""
    found = [labels_of(project, dim), *(solved_labels(archive, dim) for archive in imported)]
    return list(dict.fromkeys(label for labels in found for label in labels or []))


def own_cases(project: Project) -> dict[str, dict[str, list[str]]]:
    """The cases that the project itself has, solved or not, each with what it selects: a label of what is compared, or else the whole model."""
    if not project.solves:
        return {}
    labels = compared_labels(project)
    return {ALL: {}} if labels is None else {label: {project.compared: [label]} for label in labels}


def cases(project: Project, runs: Path, known: Sequence[Run] | None = None) -> dict[str, Case]:
    """Every case that has a run, by its name, each with the run that answered it last, in the order that every page has them.

    A run has a case for each label of what is compared that it was solved for.
    One with a selection on another dimension too has that in its name, as
    ``base region=north``. A label that the data does not have any more is left
    out. An imported run has the name of its folder before the label where
    another has a case by that name, and that name alone where it has no such
    labels.

    Args:
        project: The project folder.
        runs: The folder of runs.
        known: Which of them to look at; all by default.
    """
    known, current, dim = every(runs) if known is None else known, compared_labels(project), project.compared
    found: dict[str, Case] = {}
    for run in (run for run in known if not run.is_imported):
        for text, asked in run.asked.items():
            rest = as_text({name: labels for name, labels in asked.select.items() if name != dim})
            for label in solved_labels(runs / run.run, dim) or [None]:
                if current is not None and label not in current:
                    continue
                name = text if label is None else label if rest == ALL else f'{label} {rest}'
                if name not in found or found[name].asked.at <= asked.at:
                    found[name] = _case(runs / run.run, run, dim, label, asked)
    found = dict(sorted(found.items()))
    imported = {run.run: run for run in sorted(known, key=lambda run: run.run) if run.is_imported}
    labels = {folder: solved_labels(runs / folder, dim) or [None] for folder in imported}
    taken = Counter([*found, *(current or []), *(label for some in labels.values() for label in some)])
    for folder, run in imported.items():
        for label in labels[folder]:
            name = folder if label is None else label if taken[label] == 1 else f'{folder} {label}'
            found[name] = _case(runs / folder, run, dim, label, run.last)
    return {name: found[name] for name in ordered(project, found) if name in found}


def ordered(project: Project, names: Iterable[str]) -> list[str]:
    """The cases *names* and the project's own, as every page has them: the reference, those of the project as its data has them, and the others."""
    reference = project.overview.reference
    return sorted(dict.fromkeys([*(compared_labels(project) or []), *names]), key=lambda name: name != reference)


def solved_labels(archive: Path, dim: str) -> list[str] | None:
    """The labels of *dim* that *archive* was solved for, in order, or ``None`` where its model has no such dimension."""
    if key(archive) == dim:
        return source.as_text(_solves(archive).records[dim]).to_list()
    return _labels_in(archive, dim, stamp(archive)) if dim != RUN else None


@lru_cache(maxsize=2_000)
def _labels_in(archive: Path, dim: str, _stamp: int) -> list[str] | None:
    spec = Model.of_archive(archive).spec
    if dim not in spec.dimensions:
        return None
    own = spec.dimensions[dim].alias or dim
    table = pl.read_parquet(archive / 'sources' / f'{own}.parquet').unnest(cs.struct())
    return source.labels(spec, {own: table}, dim)


def _case(archive: Path, run: Run, dim: str, label: str | None, asked: Asked) -> Case:
    """What *run*, whose archive this is, has at *label* of *dim*: a solve of its own in a sweep along that, and else a part of the one there is."""
    if label is None:
        return Case(run, None, asked, run.status, run.answered)
    labels = solved_labels(archive, dim)
    if key(archive) != dim:
        return Case(run, label, asked, run.status, run.answered, len(labels))
    own = _solves(archive).records.row(labels.index(label), named=True)
    return Case(run, label, asked, own['termination_condition'], own['has_primal'])


def fingerprint(runs: Path) -> tuple[tuple[str, int], ...]:
    """What tells ``runs/`` now from what it was before a run was added or asked again: each of its files, and when it was written."""
    asked = {file.name: file.stat().st_mtime_ns for file in runs.glob('*.json')}
    return tuple(sorted((asked | {archive.name: stamp(archive) for archive in _archives(runs)}).items()))


def listed(project: Project, runs: Path) -> list[dict[str, Any]]:
    """Every case, solved or not, as every page has them, without a look at whether its run is still the answer.

    Returns:
        A row per case: ``case``, its name; ``run``, what :func:`find` takes
        for it; ``status``, ``answered``, ``conflict``, ``together`` and
        ``label``, as :class:`Case` and :class:`Run` have them; ``at``, when it
        was last asked; ``select``, what was asked, or what would have to be;
        and ``imported``.
    """
    known, own, labels = cases(project, runs), own_cases(project), compared_labels(project)
    found = []
    for name in ordered(project, [*own, *known]):
        one = known.get(name)
        found.append({
            'case': name,
            'run': one and one.id,
            'label': one.label if one else name if labels else None,
            'select': one.asked.select if one else own[name],
            'status': one and one.status,
            'answered': bool(one and one.answered),
            'conflict': one and one.run.conflict,
            'together': one.together if one else 1,
            'at': one and one.asked.at,
            'imported': bool(one and one.run.is_imported),
        })  # fmt: skip
    return found


def states(project: Project, runs: Path) -> list[dict[str, Any]]:
    """Every case as :func:`listed` has it, with whether its run is still the answer.

    Returns:
        The same rows, each with its ``state``: ``current``; ``changed`` where
        a file has changed the question since; ``unsolved`` where it never ran;
        ``imported``, where no question is known; or ``refused``, with the
        ``problems``, where a question cannot be asked or an archive cannot be
        read, which has a row of its own.
    """
    found = listed(project, runs)
    for one in found:
        if one['imported']:
            one['state'] = 'imported'
            continue
        try:
            now, before = name_of(project, one['select']), one['run'] and one['run'].partition('/')[0]
            one['state'] = 'unsolved' if before is None else 'current' if now == before else 'changed'
        except ProjectError as error:
            one |= {'state': 'refused', 'problems': error.problems}
    blank = dict.fromkeys(('run', 'label', 'status', 'conflict', 'at'))
    blank |= {'select': {}, 'answered': False, 'together': 1, 'imported': True, 'state': 'refused'}
    return [*found, *({'case': name} | blank | {'problems': [why]} for name, why in unread(runs).items())]


def digest(table: pl.DataFrame, needed: Mapping[str, str]) -> str:
    """A digest of the rows, the same for the same rows in the same order and types."""
    text = json.dumps([table.columns, dict(needed)]) + table.write_csv()
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def every(runs: Path) -> list[Run]:
    """Every run in the folder that can be read, the one asked last coming last."""
    found = []
    for archive in _archives(runs):
        with suppress(ProjectError):
            found.append(_read(archive))
    return sorted(found, key=lambda run: run.last.at)


def unread(runs: Path) -> dict[str, str]:
    """Why each other archive in the folder cannot be read, by its name."""
    found = {}
    for archive in _archives(runs):
        try:
            _read(archive)
        except ProjectError as error:
            found[archive.name] = str(error)
    return found


def no_run(runs: Path) -> ProjectError:
    """What to say where the folder has no run that can be read."""
    first = f'{runs} has no run yet. Solve one with workbench solve, or put an archive of specsolve there'
    return ProjectError(*(unread(runs).values() or [first]))


def _archives(runs: Path) -> list[Path]:
    """The folders in *runs* that have a spec, the hidden ones aside, in which this process keeps what it works on."""
    return sorted(spec.parent for spec in runs.glob('[!.]*/spec.yaml'))


def _read(archive: Path) -> Run:
    """The run of *archive*, with what the file beside it says of who asked, or as an imported one without it.

    Raises:
        ProjectError: As :func:`_solves`, or the file beside it says something else.
    """
    solves, file = _solves(archive), archive.with_name(f'{archive.name}.json')
    if not file.is_file():
        at = solves.at.isoformat(timespec='milliseconds')
        return Run(archive.name, solves.status, solves.answered, asked={archive.name: Asked({}, at, None)})
    try:
        kept = json.loads(file.read_text(encoding='utf-8'))
        asked = {text: Asked(**one) for text, one in kept['asked'].items()}
        return Run(**kept | {'status': solves.status, 'answered': solves.answered, 'asked': asked})
    except (TypeError, KeyError, ValueError) as error:
        raise ProjectError(
            f'{archive.parent.name}/{file.name} does not say who asked for the run beside it ({error}). '
            'Solve it again, or remove both'
        ) from error


@dataclass(frozen=True)
class _Solves:
    """The solves of an archive: a row for each, what they come to as :class:`Run` has it, and when the last ended."""

    records: pl.DataFrame
    status: str
    answered: bool
    at: datetime


def _solves(archive: Path) -> _Solves:
    """The solves of *archive*.

    Raises:
        ProjectError: It is no archive, one that a specsolve of another layout wrote, or one of a model that cannot be shown.
    """
    where = f'{archive.parent.name}/{archive.name}'
    try:
        return _scanned(archive, where, stamp(archive))
    except (SpecsolveError, OSError, pl.exceptions.PolarsError) as error:
        raise ProjectError(f'{where}: {error}') from error


@lru_cache(maxsize=2_000)
def _scanned(archive: Path, where: str, _stamp: int) -> _Solves:
    answer = sps.scan_archive(archive)
    parsed(where, lambda: answer.spec)
    record = answer.records if hasattr(answer, 'records') else pl.DataFrame([answer.record], schema_overrides=AT)
    slices = [answer.key_name] if hasattr(answer, 'key_name') else []
    records = record.select(*slices, 'termination_condition', 'objective', 'has_primal')
    others = [one for one in record['termination_condition'] if one != 'optimal']
    at = record['solved_at'].max() or datetime.fromtimestamp(archive.stat().st_mtime, UTC)
    return _Solves(records, next(iter(others), 'optimal'), record['has_primal'].all(), at)


def records(runs: Path, case: Case) -> pl.DataFrame:
    """How each solve of the run of *case* ended, with its objective."""
    return _solves(runs / case.run.run).records.drop('has_primal')


def stamp(archive: Path) -> int:
    """When something was last put into *archive*, as it is while somebody copies it in."""
    parts = [archive, *archive.glob('*'), *archive.glob('answer/*')]
    return max(one.stat().st_mtime_ns for one in parts)


def key(archive: Path) -> str | None:
    """The column that tells the slices of *archive* apart, where it is a sweep."""
    sweep = archive / 'answer' / 'sweep.json'
    return json.loads(sweep.read_text(encoding='utf-8'))['key_name'] if sweep.is_file() else None


def find(project: Project, runs: Path, name: str) -> Case:
    """The case *name*, or the one that a run has, by the first letters of its name and, where it has several, a label after a slash.

    Raises:
        ProjectError: No case, or more than one, by that name.
    """
    if case := cases(project, runs).get(name):
        return case
    start, _, label = name.partition('/')
    known = [run for run in every(runs) if run.run.startswith(start)]
    known = [run for run in known if run.run == start] or known
    if len(known) != 1:
        raise ProjectError(f"{len(known)} runs are named '{name}'. Name a case that has run, or a run")
    run, archive = known[0], runs / known[0].run
    labels = solved_labels(archive, project.compared) or []
    if label not in labels and (label or len(labels) > 1):
        raise ProjectError(
            f"Run '{run.run}' has several cases, and '{label}' is none. Name one of: "
            + ', '.join(f'{run.run}/{one}' for one in labels)
        )
    return _case(archive, run, project.compared, label or next(iter(labels), None), run.last)


def _solve(question: Question, solving: Solving, runs: Path) -> str | None:
    """Solve into ``runs/<name>/`` and return what conflicts where it is infeasible.

    Solved in a folder beside it and renamed once whole, so a run that was
    interrupted leaves nothing a reader could take for an answer. One already
    there has no ``<name>.json`` beside it, so it is the rest of a run that
    stopped in between, and is replaced. The folder beside it has the name that
    ``SOLVE`` gives this solve, so that whoever kills it can tell what to clear.
    """
    runs.mkdir(parents=True, exist_ok=True)
    spec, tables, axis = question.spec, question.sources, solving.over
    solver = {'solver_name': solving.solver_name, 'solver_options': solving.solver_options}
    with tempfile.TemporaryDirectory(dir=runs, prefix=scratch_prefix(os.environ.get(SOLVE, ''))) as scratch:
        archive = Path(scratch) / question.name
        try:
            if axis:
                sps.solve_over(spec, tables, axis, start=solving.start, archive=archive, **solver)
            else:
                sps.solve(spec, tables, archive=archive, **solver)
        except SpecsolveError:
            # A sweep that carries stops at a slice without a solution, and archives how that slice ended.
            if not axis or not any(archive.glob('answer/record/*.parquet')) or _solves(archive).status == 'optimal':
                raise
        is_infeasible = _solves(archive).status == 'infeasible'
        conflict = _conflict(spec, tables, axis, archive, solver) if is_infeasible else None
        shutil.rmtree(runs / question.name, ignore_errors=True)
        archive.rename(runs / question.name)
    return conflict


def now() -> str:
    """The time, UTC, as ISO 8601."""
    return datetime.now(UTC).isoformat(timespec='milliseconds')


def scratch_prefix(name: str) -> str:
    """How the folder that the solve *name* writes in starts."""
    return f'.solving-{name}-'


def _conflict(
    spec: Spec, tables: dict[str, pl.DataFrame], axis: dict[str, Any] | None, archive: Path, solver: dict[str, Any]
) -> str:
    """The constraints and bounds that exclude each other, in the first slice that has no solution."""
    where = ''
    if axis:
        sweep = sps.scan_archive(archive)
        label = sweep.records.filter(pl.col('termination_condition') == 'infeasible')[sweep.key_name][0]
        where, model = f'{axis["dim"]} {label}:\n', sps.build_slice(spec, tables, axis, label, sweep=sweep)
    else:
        model = sps.build(spec, tables)
    model.solve(**solver)
    try:
        return f'{where}{model.infeasible_subsystem()}'
    except SpecsolveError as error:
        return f'{where}{error}'


def commit(root: Path) -> str | None:
    """The commit the project folder is at, ending in ``+`` where a file in it has changed since."""
    head = git.output(root, 'rev-parse', '--short=12', 'HEAD')
    return head and head + ('+' if git.output(root, 'status', '--porcelain', '.') else '')
