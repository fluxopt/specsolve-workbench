"""Runs: a question, its answer as a specsolve archive, and who asked it.

    runs/<run>/        the archive, as specsolve writes it
    runs/<run>.json    the question's parts by digest, and each selection that asked it

A question is the model with its data, all of it or a selection: the labels of
some dimensions. A run that is solved here is named by a digest of its
question: the spec, every row of data, the sweep and the solver. The same
question asked again is therefore the same run, and is read back rather than
solved. A run is never changed once it is written; only the list of who asked
it grows.

An archive from anywhere else is a run too, by the name of its folder. It has
no file beside it, and nobody asked it.

A case is what is put beside another: a run, or what a run has at one label of
the dimension that the overview compares.

A draft of the project has a folder of runs of its own, because the same
selection is another question there. What one of them has solved the others
link to, so no question is solved twice.
"""

from __future__ import annotations

import csv
import difflib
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
from workbench.memory import ASKING, Memory
from workbench.nature import loaded
from workbench.project import RUN, Project, ProjectError, Solving, parsed, whole

#: Where the drafts of a project are, below its folder of runs.
DRAFTS = '.drafts'
#: What the one record of an archive that is no sweep would lose, which is the time zone.
AT = {'solved_at': pl.Datetime('us', 'UTC')}
#: How many labels a person can choose from.
FEW = 100
#: What a selection of nothing is called, which is the whole model.
ALL = 'all'
#: The run that answers a selection, by the files that ask it.
_NAMES = Memory(500)
#: The tables of a project, of which there are two at once where a change is compared with what was before.
_SOURCES = Memory(2)

#: The labels to solve of each dimension that is not solved whole.
type Select = Mapping[str, Sequence[str]]


def said(select: Select) -> str:
    """*select* as a person types it: ``scenario=base region=north,south``, or ``all`` where it leaves nothing out."""
    return ' '.join(typed(select)) or ALL


def typed(select: Select) -> list[str]:
    """*select* as the arguments of ``workbench solve``, one per dimension. A label with a comma in it is quoted."""
    found = []
    for dim, labels in select.items():
        text = io.StringIO()
        csv.writer(text, lineterminator='').writerow(labels)
        found.append(f'{dim}={text.getvalue()}')
    return found


def selected(words: Iterable[str]) -> dict[str, list[str]]:
    """What *words* select, each ``<dimension>=<label>`` or, for several labels, ``<dimension>=<label>,<label>``.

    Raises:
        ProjectError: A word that is written otherwise.
    """
    found: dict[str, list[str]] = {}
    for word in words:
        dim, _, labels = word.partition('=')
        if not dim or not labels:
            raise ProjectError(f"'{word}' selects nothing. Write a dimension and its label, as scenario=base")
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
        run: The digest that names it, or the name of its folder where it was not solved here.
        status: ``optimal`` where every solve was, else how the first other one ended.
        answered: Whether every solve has a solution, as one that was stopped early may have too.
        conflict: For an infeasible run, the constraints and bounds that exclude each other.
        sources: A digest of each source's rows, by name, and nothing for one that was not solved here.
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
    def given(self) -> bool:
        """Whether it is an archive from anywhere else, that was not solved here."""
        return not self.sources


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
    asking = ask(project, select or {})
    known = held(project, runs, asking.name)
    solved = known is None
    if known is None:
        conflict = _archived(asking, project.solving, runs)
        files = source.files(project)
        texts = {name: files[name].read_text() for name in asking.sources if files[name].suffix in source.MADE}
        ended = _opened(runs / asking.name)
        known = Run(asking.name, ended.status, ended.answered, conflict, asking.digests, texts)
    asked = Asked(asking.select, datetime.now(UTC).isoformat(timespec='milliseconds'), commit(project.root))
    return note(runs, known, said(asking.select), asked), solved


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
    """A model with its data: everything a solve needs, and the name of the run that answers it."""

    name: str
    spec: Spec
    select: dict[str, list[str]]
    sources: dict[str, pl.DataFrame]
    digests: dict[str, str]


def ask(project: Project, select: Select | None = None) -> Question:
    """What the project asks now, from the files as they are, all of it or at the labels of *select*. Nothing is solved."""
    spec, tables = project.spec, sources_of(project)
    sources = source.cut(spec, tables, select or {})
    select = _in_order(spec, tables, select or {})
    digests = {name: digest(table, source.columns(spec)[name]) for name, table in sources.items()}
    name = question(spec, digests, project.solving)
    return Question(name, spec, select, sources, digests)


def checked(project: Project, select: Select) -> dict[str, list[str]]:
    """*select* as `ask` has it, once every label is one that there is. No other table is made for that where the model declares each dimension.

    Raises:
        ProjectError: A dimension or a label that there is none of.
    """
    spec = project.spec
    declared = select.keys() <= spec.dimensions.keys()
    sources = source.Sources(project).resolve([*select]) if declared else sources_of(project)
    source.cut(spec, sources, select)
    return _in_order(spec, sources, select)


def _in_order(spec: Spec, sources: Mapping[str, pl.DataFrame], select: Select) -> dict[str, list[str]]:
    """*select* with its dimensions as the spec lists them and its labels as they come, so that one selection has one name, however it was typed."""
    dims = sorted(select, key=lambda dim: [*spec.dimensions, dim].index(dim))
    return {dim: [one for one in source.order(spec, sources, dim) or [] if one in select[dim]] for dim in dims}


def sources_of(project: Project) -> dict[str, pl.DataFrame]:
    """Every source, remembered.

    Raises:
        ProjectError: As :meth:`workbench.source.Sources.resolve`.
    """
    return _SOURCES.recall(project.root, ASKING, None, lambda: source.Sources(project).resolve())


def named(project: Project, select: Select | None = None) -> str:
    """The run that would answer *select*, as `ask` names it, without its data and remembered.

    Raises:
        ProjectError: As `ask`.
    """

    def work() -> str | list[str]:
        try:
            return ask(project, select).name
        except ProjectError as error:
            return error.problems

    name = _NAMES.recall(project.root, ASKING, ('run', *typed(select or {})), work)
    if isinstance(name, list):
        raise ProjectError(*name)
    return name


def labels(project: Project) -> dict[str, list[str]]:
    """The labels of each dimension that has few enough to choose from, as `ask` takes them, and nothing for a project that solves nothing.

    Raises:
        ProjectError: As `ask`.
    """
    if not project.solves:
        return {}
    spec, sources, over = project.spec, sources_of(project), project.solving.over
    named = [name for name, one in spec.dimensions.items() if not one.alias and not one.over]
    found = {dim: source.order(spec, sources, dim) or [] for dim in [*named, *([over['dim']] if over else [])]}
    return {dim: some for dim, some in found.items() if 1 < len(some) <= FEW}


def compared(project: Project) -> list[str] | None:
    """The labels of what the overview compares, as the data has them now.

    ``None`` where it compares runs, and where the files do not say, as those
    of a folder of runs alone or of a model that does not load.
    """
    dim = project.by
    if dim == RUN or not project.solves:
        return None

    def work() -> list[str] | None:
        try:
            declared = dim in project.spec.dimensions
            tables = source.Sources(project).resolve([dim]) if declared else {}
            return source.order(project.spec, tables or sources_of(project), dim)
        except ProjectError:
            return None

    return _NAMES.recall(project.root, ASKING, ('labels', dim), work)


def asks(project: Project) -> dict[str, dict[str, list[str]]]:
    """What the project can be asked by itself, by the name of the case that comes of it, whether it was or not.

    That is each label of what is compared, or else the whole model.
    """
    if not project.solves:
        return {}
    labels = compared(project)
    return {ALL: {}} if labels is None else {label: {project.by: [label]} for label in labels}


def cases(project: Project, runs: Path, known: Sequence[Run] | None = None) -> dict[str, Case]:
    """Every case that has a run, by its name, each with the run that answered it last, in the order that every page has them.

    Where the overview compares a dimension, a run has a case for each label of
    it that it was solved for. One with a selection on another dimension too
    has that in its name, as ``base region=north``. What was solved here for a
    label that the data does not have any more is left out. An archive from
    anywhere else has the name of its folder before the label where another
    has a case by that name, and that name alone where it has no such labels.

    Args:
        project: The project folder.
        runs: The folder of runs.
        known: Which of them to look at; all by default.
    """
    known, here, by = every(runs) if known is None else known, compared(project), project.by
    found: dict[str, Case] = {}
    for one in (one for one in known if not one.given):
        for name, asked in one.asked.items():
            labels = _along(runs / one.run, by)
            beside = said({dim: some for dim, some in asked.select.items() if dim != by})
            for label in labels or [None]:
                if here is not None and label not in here:
                    continue
                called = name if label is None else label if beside == ALL else f'{label} {beside}'
                if called not in found or found[called].asked.at <= asked.at:
                    found[called] = _case(runs / one.run, one, by, label, asked)
    found = dict(sorted(found.items()))
    given = {one.run: one for one in sorted(known, key=lambda one: one.run) if one.given}
    there = {name: _along(runs / name, by) for name in given}
    taken = Counter([*found, *(here or []), *(label for labels in there.values() for label in labels or [])])
    for folder, one in given.items():
        for label in there[folder] or [None]:
            called = folder if label is None else label if taken[label] == 1 else f'{folder} {label}'
            found[called] = _case(runs / folder, one, by, label, last(one))
    return {name: found[name] for name in ordered(project, found) if name in found}


def ordered(project: Project, names: Iterable[str]) -> list[str]:
    """The cases *names* and those the project can be asked for, as every page has them: the reference, the project's own as its data has them, and the others."""
    first = project.overview.reference
    return sorted(dict.fromkeys([*(compared(project) or []), *names]), key=lambda name: name != first)


def _along(archive: Path, dim: str) -> list[str] | None:
    """The labels of *dim* that *archive* was solved for, in order, or ``None`` where its model has no such dimension."""
    if key(archive) == dim:
        return source.told(_opened(archive).records[dim]).to_list()
    return _labelled(archive, dim, stamp(archive)) if dim != RUN else None


@lru_cache(maxsize=2_000)
def _labelled(archive: Path, dim: str, _: int) -> list[str] | None:
    spec = Model.of(archive).spec
    if dim not in spec.dimensions:
        return None
    own = archive / 'sources' / f'{spec.dimensions[dim].alias or dim}.parquet'
    files = [own] if own.is_file() else sorted((archive / 'sources').glob('*.parquet'))
    return source.order(spec, {file.stem: pl.read_parquet(file).unnest(cs.struct()) for file in files}, dim)


def _case(archive: Path, one: Run, dim: str, label: str | None, asked: Asked) -> Case:
    """What *one*, which *archive* is of, has at *label* of *dim*: a solve of its own in a sweep along that, and else a part of the one there is."""
    if label is None:
        return Case(one, None, asked, one.status, one.answered)
    if key(archive) != dim:
        return Case(one, label, asked, one.status, one.answered, len(_along(archive, dim)))
    own = _opened(archive).records.row(_along(archive, dim).index(label), named=True)
    return Case(one, label, asked, own['termination_condition'], own['has_primal'])


def state(runs: Path) -> tuple[tuple[str, int], ...]:
    """What tells ``runs/`` now from what it was before a run was added or asked again: each of its files, and when it was written."""
    asked = {file.name: file.stat().st_mtime_ns for file in runs.glob('*.json')}
    return tuple(sorted((asked | {archive.name: stamp(archive) for archive in _archives(runs)}).items()))


def listed(project: Project, runs: Path) -> list[dict[str, Any]]:
    """Every case, solved or not, as every page has them, without a look at whether its run is still the answer.

    Returns:
        A row per case: ``case``, its name; ``run``, what :func:`find` takes
        for it, with its ``status``, whether it has a solution as
        ``answered``, what excludes one as ``conflict``, how many labels were
        solved ``together`` with it, and when it was last asked, as ``at``;
        ``label``, the one of what is compared that it is; ``select``, what was
        asked, or what would have to be; and ``given``, whether it was not
        solved here.
    """
    solved, asked, labels = cases(project, runs), asks(project), compared(project)
    found = []
    for name in ordered(project, [*asked, *solved]):
        one = solved.get(name)
        found.append({
            'case': name,
            'run': one and one.id,
            'label': one.label if one else name if labels else None,
            'select': one.asked.select if one else asked[name],
            'status': one and one.status,
            'answered': bool(one and one.answered),
            'conflict': one and one.run.conflict,
            'together': one.together if one else 1,
            'at': one and one.asked.at,
            'given': bool(one and one.run.given),
        })  # fmt: skip
    return found


def status(project: Project, runs: Path) -> list[dict[str, Any]]:
    """Every case as :func:`listed` has it, with whether its run is still the answer.

    Returns:
        The same rows, each with its ``state``. That is ``current``;
        ``changed`` where a file or a table has changed the question since;
        ``unsolved`` where it never ran; ``given`` for an archive that was not
        solved here, so that no question is known; or ``refused``, with the
        ``problems``, where a question cannot be asked or an archive cannot be
        read, which has a row of its own.
    """
    found = listed(project, runs)
    for one in found:
        if one['given']:
            one['state'] = 'given'
            continue
        try:
            now, solved = named(project, one['select']), one['run'] and one['run'].partition('/')[0]
            one['state'] = 'unsolved' if solved is None else 'current' if now == solved else 'changed'
        except ProjectError as error:
            one |= {'state': 'refused', 'problems': error.problems}
    blank = dict.fromkeys(('run', 'label', 'status', 'conflict', 'at'))
    other = {'select': {}, 'answered': False, 'together': 1, 'given': True, 'state': 'refused'}
    return [*found, *({'case': name} | blank | other | {'problems': [why]} for name, why in unread(runs).items())]


def digest(table: pl.DataFrame, needed: Mapping[str, str]) -> str:
    """A digest of the rows, the same for the same rows in the same order and types."""
    text = json.dumps([table.columns, dict(needed)]) + table.write_csv()
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def question(spec: Spec, digests: Mapping[str, str], solving: Solving) -> str:
    """The digest a run is named by. How an archive is laid out is no part of it, so a new layout keeps the name."""
    asked = [spec.to_yaml(canonical=True), dict(digests), solving.model_dump()]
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
    first = f'{runs} has no run yet. Solve one with workbench solve, or put an archive of specsolve there'
    return ProjectError(*(unread(runs).values() or [first]))


def _archives(runs: Path) -> list[Path]:
    """The folders in *runs* that have a spec, the hidden ones aside, in which this process keeps what it works on."""
    return sorted(spec.parent for spec in runs.glob('[!.]*/spec.yaml'))


def _read(archive: Path) -> Run:
    """The run of *archive*, with what the file beside it says of who asked, or as one from anywhere else without it.

    Raises:
        ProjectError: As :func:`_opened`, or the file beside it says something else.
    """
    found, record = _opened(archive), archive.with_name(f'{archive.name}.json')
    if not record.is_file():
        at = found.at.isoformat(timespec='milliseconds')
        return Run(archive.name, found.status, found.answered, asked={archive.name: Asked({}, at, None)})
    try:
        known = json.loads(record.read_text())
        asked = {label: Asked(**one) for label, one in known['asked'].items()}
        return Run(**known | {'status': found.status, 'answered': found.answered, 'asked': asked})
    except (TypeError, KeyError, ValueError) as error:
        raise ProjectError(
            f'{archive.parent.name}/{record.name} does not say who asked for the run beside it ({error}). '
            'Solve it again, or remove both'
        ) from error


@dataclass(frozen=True)
class _Opened:
    """What an archive says of its solves: a row for each, what they come to as :class:`Run` has it, and when the last ended."""

    records: pl.DataFrame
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
    slices = [answer.key_name] if hasattr(answer, 'key_name') else []
    records = record.select(*slices, 'termination_condition', 'objective', 'has_primal')
    ended = [one for one in record['termination_condition'] if one != 'optimal']
    at = record['solved_at'].max() or datetime.fromtimestamp(archive.stat().st_mtime, UTC)
    return _Opened(records, next(iter(ended), 'optimal'), record['has_primal'].all(), at)


def stamp(archive: Path) -> int:
    """When something was last put into *archive*, as it is while somebody copies it in."""
    parts = [archive, *archive.glob('*'), *archive.glob('answer/*')]
    return max(one.stat().st_mtime_ns for one in parts)


@dataclass(frozen=True)
class Model:
    """What a run is solved by.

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


def key(archive: Path) -> str | None:
    """The column that tells the solves of *archive* apart, where it is a sweep."""
    sweep = archive / 'answer' / 'sweep.json'
    return json.loads(sweep.read_text())['key_name'] if sweep.is_file() else None


def last(one: Run) -> Asked:
    """Who asked for *one* last."""
    return max(one.asked.values(), key=lambda asked: asked.at)


def find(project: Project, runs: Path, called: str) -> Case:
    """The case *called* that, or the one that a run has, by the first letters of its name and, where it has several, a label after a slash.

    Raises:
        ProjectError: No case, or more than one, by that name.
    """
    if one := cases(project, runs).get(called):
        return one
    start, _, label = called.partition('/')
    known = [one for one in every(runs) if one.run.startswith(start)]
    if len(exact := [one for one in known if one.run == start]) == 1:
        known = exact
    if len(known) != 1:
        raise ProjectError(f"{len(known)} runs are named '{called}'. Name a case that has run, or a run")
    archive = runs / known[0].run
    labels = _along(archive, project.by) or []
    if label not in labels and (label or len(labels) > 1):
        raise ProjectError(
            f"Run '{known[0].run}' has several cases, and '{label}' is none. Name one of: "
            + ', '.join(f'{known[0].run}/{one}' for one in labels)
        )
    return _case(archive, known[0], project.by, label or next(iter(labels), None), last(known[0]))


def compare(project: Project, runs: Path, one: str, other: str) -> dict[str, Any]:
    """What differs between two cases: the spec, the rows of each source, and the objectives.

    Args:
        project: The project folder.
        runs: The folder of runs.
        one: A case or a run, as :func:`find` takes it.
        other: The same, for the second.

    Returns:
        ``runs``, both as :func:`find` takes them; ``answered``, whether each
        has a solution; ``spec`` as the lines of a diff; ``sources`` as one
        table of differing rows by name, ``None`` for one that only one of them
        has; and ``records``, how each ended, with the objective where it is
        that of the case alone.
    """
    a, b = find(project, runs, one), find(project, runs, other)
    texts = [Model.of(runs / found.run.run).spec.to_yaml(canonical=True).splitlines() for found in (a, b)]
    held = {file.stem for found in (a, b) for file in (runs / found.run.run / 'sources').glob('*.parquet')}
    moved = {name: _moved(runs, a, b, name, project.by) for name in sorted(held)}
    return {
        'runs': (a.id, b.id),
        'answered': (a.answered, b.answered),
        'spec': list(difflib.unified_diff(*texts, one, other, lineterm='', n=1)),
        'sources': {name: rows for name, rows in moved.items() if rows is None or rows.height},
        'records': _side_by_side(
            *(_records(runs, found, project.by) for found in (a, b)), ['objective', 'termination_condition']
        ),
    }


def _records(runs: Path, one: Case, dim: str) -> pl.DataFrame:
    """How the solves of a case ended. The objective of several labels that were solved as one is none of theirs."""
    records = _at(_opened(runs / one.run.run).records.drop('has_primal'), one, dim)
    return records if one.together == 1 else records.with_columns(objective=pl.lit(None, pl.Float64))


def _at(rows: pl.DataFrame, one: Case, dim: str) -> pl.DataFrame:
    """The *rows* of a case, where they are told apart by what is compared, without that column."""
    if one.label is None or dim not in rows.columns:
        return rows
    return rows.filter(pl.col(dim).cast(pl.String) == one.label).drop(dim)


def _moved(runs: Path, a: Case, b: Case, name: str, dim: str) -> pl.DataFrame | None:
    """The rows of source *name* that differ, or ``None`` where only one of the cases has it."""
    files = [runs / found.run.run / 'sources' / f'{name}.parquet' for found in (a, b)]
    if not all(file.is_file() for file in files):
        return None
    tables = [_at(pl.read_parquet(file).unnest(cs.struct()), one, dim) for file, one in zip(files, (a, b), strict=True)]
    if not tables[0].columns:
        return tables[0].clear()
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


def _archived(asking: Question, solving: Solving, runs: Path) -> str | None:
    """Solve into ``runs/<name>/`` and return what conflicts where it is infeasible.

    Solved in a folder beside it and renamed once whole, so a run that was
    interrupted leaves nothing a reader could take for an answer. One already
    there has no ``<name>.json`` beside it, so it is the rest of a run that
    stopped in between, and is replaced. The folder beside it names this
    process, so that whoever kills the process can tell what to clear.
    """
    runs.mkdir(parents=True, exist_ok=True)
    spec, sources, over = asking.spec, asking.sources, solving.over
    how = {'solver_name': solving.solver_name, 'solver_options': solving.solver_options}
    with tempfile.TemporaryDirectory(dir=runs, prefix=scratch_prefix(os.getpid())) as scratch:
        archive = Path(scratch) / asking.name
        try:
            if over:
                sps.solve_over(spec, sources, over, archive=archive, **how)
            else:
                sps.solve(spec, sources, archive=archive, **how)
        except SpecsolveError:
            # A sweep that carries stops at a slice without a solution, and archives how that slice ended.
            if not over or not any(archive.glob('answer/record/*.parquet')) or _opened(archive).status == 'optimal':
                raise
        conflict = _conflict(spec, sources, over, archive, how) if _opened(archive).status == 'infeasible' else None
        shutil.rmtree(runs / asking.name, ignore_errors=True)
        archive.rename(runs / asking.name)
    return conflict


def scratch_prefix(pid: int) -> str:
    """How the folder that process *pid* solves in starts."""
    return f'.solving-{pid}-'


def _conflict(
    spec: Spec, sources: dict[str, pl.DataFrame], over: dict[str, Any] | None, archive: Path, how: dict[str, Any]
) -> str:
    """The constraints and bounds that exclude each other, in the first slice that has no solution."""
    if over:
        solved = sps.scan_archive(archive)
        key = solved.records.filter(pl.col('termination_condition') == 'infeasible')[solved.key_name][0]
        model = sps.build_slice(spec, sources, over, key, sweep=solved)
    else:
        model = sps.build(spec, sources)
    model.solve(**how)
    where = f'{over["dim"]} {key}:\n' if over else ''
    try:
        return f'{where}{model.infeasible_subsystem()}'
    except SpecsolveError as error:
        return f'{where}{error}'


def commit(root: Path) -> str | None:
    """The commit the project folder is at, ending in ``+`` where a file in it has changed since."""
    head = git.asked(root, 'rev-parse', '--short=12', 'HEAD')
    return head and head + ('+' if git.asked(root, 'status', '--porcelain', '.') else '')
