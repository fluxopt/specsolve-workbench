"""What makes cases differ: the figures side by side, the inputs that are others than in the reference, and what comes of them."""

from __future__ import annotations

import difflib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any, Literal

import polars as pl
import polars.selectors as cs

from workbench import aggregate, sql
from workbench.model import Model
from workbench.project import Project, Tile, is_scale
from workbench.runs import Case, find, records
from workbench.warehouse import SECONDS, Warehouse

#: Of all that an entry comes to, the share that has to differ before it counts as moved. Solvers differ by less.
NOISE = 1e-6
#: The entries that a case decides or that follow from it, and the ones that say what a limit is worth.
KINDS = {'quantities': ('primal', 'expression'), 'prices': ('dual',)}


@dataclass(frozen=True)
class EntryDifference:
    """How far one entry is from what it is in the reference, whole or at the label that its change is in.

    Attributes:
        tile: The entry as a chart by case and, where it is at a label, by the dimension of that. Its title is the
            table of the entry, and what it shows may be an expression over it.
        at: The label by its dimension, or nothing where the entry is whole.
        before: What it comes to in the reference, or ``None`` where that has none.
        after: The same in the other.
        aggregation: How its labels were aggregated, in a sentence, as under a chart.
        words: The same in a word or two.
        unit: What both are in, or ``''`` where units.yaml does not say.
        share: How far apart they are, of the most that any entry comes to in the same unit.
    """

    tile: Tile
    at: dict[str, Any]
    before: float | None
    after: float | None
    aggregation: str
    words: str
    unit: str
    share: float

    def __str__(self) -> str:
        """One line for a person, as ``p, tech gas: 6,766,870 -> 6,382,005 MWh, added up``."""
        at = ''.join(f', {dim} {label}' for dim, label in self.at.items())
        before, after = ('none' if one is None else number(one) for one in (self.before, self.after))
        name = self.tile.show.removeprefix('primal.').removeprefix('expression.')
        return f'{name}{at}: {before} -> {after}{self.unit and f" {self.unit}"}{self.words and f", {self.words}"}'


@dataclass(frozen=True)
class InputDifference:
    """How one input of a case is another than in the reference.

    Attributes:
        name: The input.
        rows: How many of its rows are other ones.
        of: How many it has, in the case that has more.
        at: The label by its dimension, where all of those rows are at one and the others are not.
        before: What it is in the reference, where that is one number.
        after: The same in the other.
        times: What each number is multiplied by, where that is the same for all of them.
    """

    name: str
    rows: int
    of: int
    at: dict[str, Any]
    before: float | None = None
    after: float | None = None
    times: float | None = None


def number(one: float) -> str:
    """*one* with four digits or, from a thousand on, all of them before the point."""
    return f'{one:,.0f}' if abs(one) >= 1_000 else f'{one:.4g}'


def compare(project: Project, runs: Path, one: str, other: str) -> dict[str, Any]:
    """What differs between two cases: the spec, the rows of each source, how each ended, and the results.

    Args:
        project: The project folder.
        runs: The folder of runs.
        one: A case or a run, as :func:`workbench.runs.find` takes it.
        other: The same, for the second.

    Returns:
        ``runs``, both as :func:`workbench.runs.find` takes them;
        ``answered``, whether each has a solution; ``spec`` as the lines of a
        diff; ``sources`` as one table of differing rows by name, ``None`` for
        one that only one of them has; ``records``, how each ended, with the
        objective where it is that of the case alone; and what
        :func:`results` has.

    Raises:
        ProjectError: No run by one of the names, or a view of figures that fails.
    """
    both = [find(project, runs, name) for name in (one, other)]
    archives = [runs / case.run.run for case in both]
    specs = [Model.of_archive(archive).spec.to_yaml(canonical=True).splitlines() for archive in archives]
    names = {file.stem for archive in archives for file in (archive / 'sources').glob('*.parquet')}
    sources = {name: _differing_rows(archives, both, name, project.compared) for name in sorted(names)}
    return {
        'runs': tuple(case.id for case in both),
        'answered': tuple(case.answered for case in both),
        'spec': list(difflib.unified_diff(*specs, one, other, lineterm='', n=1)),
        'sources': {name: rows for name, rows in sources.items() if rows is None or rows.height},
        'records': _side_by_side(
            *(_records(runs, case, project.compared) for case in both), ['objective', 'termination_condition']
        ),
    } | results(project, runs, one, other)


def _records(runs: Path, case: Case, compared: str) -> pl.DataFrame:
    """How the solves of a case ended. The objective of several labels that were solved as one is none of theirs."""
    rows = _of_case(records(runs, case), case, compared)
    return rows if case.together == 1 else rows.with_columns(objective=pl.lit(None, pl.Float64))


def _of_case(rows: pl.DataFrame, case: Case, compared: str) -> pl.DataFrame:
    """The *rows* of a case, where they are told apart by what is compared, without that column."""
    if case.label is None or compared not in rows.columns:
        return rows
    return rows.filter(pl.col(compared).cast(pl.String) == case.label).drop(compared)


def _differing_rows(archives: Sequence[Path], cases: Sequence[Case], name: str, compared: str) -> pl.DataFrame | None:
    """The rows of source *name* that differ, or ``None`` where only one of the two cases has it."""
    files = [archive / 'sources' / f'{name}.parquet' for archive in archives]
    if not all(file.is_file() for file in files):
        return None
    one, other = (
        _of_case(pl.read_parquet(file).unnest(cs.struct()), case, compared)
        for file, case in zip(files, cases, strict=True)
    )
    if not one.columns:
        return one.clear()
    if 'value' in one.columns and 'value' in other.columns:
        return _side_by_side(one, other, ['value']).filter(pl.col('value').ne_missing(pl.col('value_other')))
    if one.schema != other.schema:
        return pl.concat([one, other], how='diagonal_relaxed')
    return _in_one_alone(one, other)


def _in_one_alone(one: pl.DataFrame, other: pl.DataFrame) -> pl.DataFrame:
    """The rows that only one of two tables with the same columns has."""
    return pl.concat([one.join(other, on=one.columns, how='anti'), other.join(one, on=one.columns, how='anti')])


def _side_by_side(one: pl.DataFrame, other: pl.DataFrame, values: list[str]) -> pl.DataFrame:
    """The two joined on every column but *values*, the second's values ending in ``_other``.

    Where they differ in those columns, as the solves of two sweeps can, no row of one is a row of the other.
    """
    keys, others = ([column for column in table.columns if column not in values] for table in (one, other))
    beside = other.rename({value: f'{value}_other' for value in values}, strict=False)
    if dict(one.select(keys).schema) != dict(other.select(others).schema):
        return pl.concat([one, beside], how='diagonal_relaxed')
    if not keys:
        return pl.concat([one, beside], how='horizontal')
    return one.join(other, on=keys, how='full', coalesce=True, suffix='_other').sort(keys)


def results(project: Project, runs: Path, one: str, other: str) -> dict[str, Any]:
    """What differs between the answers of two cases, each as :func:`compare` takes it.

    Returns:
        ``figures``, the two rows of :func:`figures`, the cases in it named
        ``one`` and ``other``, or ``None``; and ``quantities`` and ``prices``,
        what :func:`entries` finds of each.

    Raises:
        ProjectError: As :func:`compare`.
    """
    warehouse = Warehouse(project, runs, {'one': find(project, runs, one), 'other': find(project, runs, other)})
    cases = answered(warehouse)
    if len(cases) < 2:
        return {'figures': None} | {kind: [] for kind in KINDS}
    return {'figures': figures(warehouse)} | {kind: entries(warehouse, cases, kind)['other'] for kind in KINDS}


def answered(warehouse: Warehouse, some: Sequence[str] | None = None) -> list[str]:
    """The cases that have an answer, of *some* or of all, in the project's own order."""
    return [name for name, one in warehouse.cases.items() if one.answered and (some is None or name in some)]


def figures(warehouse: Warehouse) -> pl.DataFrame | None:
    """A row per case with what the project judges it by.

    That is the view ``figures`` in the overview names or, without one, the
    objective. A sweep has an objective per slice and nothing that says what
    they come to together, and cases that were solved as one have one for all
    of them, so there it is ``None``.
    """
    if name := warehouse.project.overview.figures:
        return warehouse.query(name, seconds=SECONDS)
    cases = answered(warehouse)
    if warehouse.slices or all(warehouse.cases[case].together > 1 for case in cases):
        return None
    compared = sql.name(warehouse.compared)
    return warehouse.query(f'select {compared}, objective from cases join records using ({compared}) where answered')


def inputs(warehouse: Warehouse, cases: Sequence[str]) -> dict[str, list[InputDifference]]:
    """Which inputs of each of *cases* are others than those of the first, by each case but that.

    An input is a parameter or the labels of a dimension. One that a case has and
    the other does not has all of its rows as other ones.
    """
    if len(cases) < 2:
        return {}
    first, *others = cases
    folders = {case: warehouse.runs / warehouse.cases[case].run.run / 'sources' for case in cases}
    names = {case: {file.stem for file in folder.glob('*.parquet')} for case, folder in folders.items()}
    found: dict[str, list[InputDifference]] = {case: [] for case in others}
    for name in sorted(set().union(*names.values()) - {warehouse.compared}):
        if _is_shared(warehouse, name, cases):
            continue
        rows = warehouse.query(f'from {sql.table(f"source.{name}")}', seconds=SECONDS)
        tables = {case: rows.filter(pl.col(warehouse.compared) == case).drop(warehouse.compared) for case in cases}
        for case in others:
            if one := _input_difference(name, tables[first], tables[case]):
                found[case].append(one)
    return found


def _is_shared(warehouse: Warehouse, name: str, cases: Sequence[str]) -> bool:
    """Whether all of *cases* have the input *name* from one table that does not tell them apart, which nobody has to read."""
    runs = [warehouse.cases[case].run for case in cases]
    file = warehouse.runs / runs[0].run / 'sources' / f'{name}.parquet'
    if len({run.sources.get(name, run.run) for run in runs}) > 1 or not file.is_file():
        return False
    return warehouse.compared not in pl.read_parquet_schema(file)


def _input_difference(name: str, before: pl.DataFrame, after: pl.DataFrame) -> InputDifference | None:
    """How the input *name* is another *after* than *before*, or ``None`` where it is the same."""
    labels = [column for column in before.columns if column != 'value']
    most = max(before.height, after.height)
    if 'value' not in before.columns:
        apart = _in_one_alone(before, after)
        return InputDifference(name, apart.height, most, {}) if apart.height else None
    both = (
        before.join(after, on=labels, how='full', coalesce=True, suffix=' after', nulls_equal=True)
        if labels
        else pl.concat([before, after.rename({'value': 'value after'})], how='horizontal')
    )
    old, new = pl.col('value'), pl.col('value after')
    apart = both.filter(old.ne_missing(new))
    if apart.is_empty():
        return None
    at = {one: apart[one][0] for one in labels if apart[one].n_unique() == 1 < both[one].n_unique()}
    if both.height == 1 or not both.schema['value'].is_numeric():
        ends = apart.row(0, named=True) if both.height == 1 else {}
        return InputDifference(name, apart.height, most, at, ends.get('value'), ends.get('value after'))
    times = apart.filter(old != 0).select(one=(new / old).round_sig_figs(9))['one']
    same = times.n_unique() == 1 and times.null_count() == 0 and apart.filter(old == 0).is_empty()
    return InputDifference(name, apart.height, most, at, times=times[0] if same else None)


def entries(
    warehouse: Warehouse, cases: Sequence[str], kind: Literal['quantities', 'prices']
) -> dict[str, list[EntryDifference]]:
    """What makes each of *cases* differ from the first, the entry that is furthest apart first.

    An entry is aggregated over its dimensions as its math says: output adds
    up, and a price is averaged. Slices of a sweep are averaged, as nothing
    says how many years each stands for. Where one label of a dimension of
    names has nine tenths of the change or more, or where changes cancel out,
    the entry is shown at that label, and whole otherwise. Labels that the
    model counts by a parameter, such as typical days, are aggregated by it,
    and the entry is never shown at one of them.

    Args:
        warehouse: The runs.
        cases: The cases to put side by side, all of them answered.
        kind: What a case decides, or what its limits are worth.

    Returns:
        The entries that differ, by each case but the first, and nothing where there is one case or none.

    Raises:
        ProjectError: What :func:`workbench.aggregate.draw` refuses.
    """
    if len(cases) < 2:
        return {}
    first, *others = cases
    found: dict[str, list[EntryDifference]] = {case: [] for case in others}
    most: dict[tuple[str, str], float] = {}
    for table, model in _tables(warehouse, cases, kind):
        drawings = list(_drawings(warehouse, table, model, cases))
        for case in others:
            unit = case, drawings[0].drawn.derived_unit or table
            most[unit] = max(most.get(unit, 0), *(one.whole(first, case) for one in drawings))
            if main := _main([one for drawing in drawings if (one := drawing.difference(first, case))]):
                found[case].append(main)
    ranked = {
        case: [replace(one, share=one.share / most[case, one.unit or one.tile.title]) for one in some]
        for case, some in found.items()
    }
    return {case: sorted(some, key=lambda one: -one.share) for case, some in ranked.items()}


def _tables(warehouse: Warehouse, cases: Sequence[str], kind: str) -> Iterator[tuple[str, Model]]:
    """The table of every entry that one of *cases* has, with the model of the first such case."""
    runs, seen = {warehouse.cases[case].run.run: case for case in reversed(cases)}, set()
    for run, case in reversed(runs.items()):
        for schema in KINDS[kind]:
            for file in sorted((warehouse.runs / run / 'answer' / schema).glob('*')):
                if (table := f'{schema}.{file.stem}') not in seen:
                    seen.add(table)
                    yield table, warehouse.model(case)


@dataclass(frozen=True)
class _Drawing:
    """An entry in every case, whole or by the labels of *dim*, whose average it is where *mean*."""

    tile: Tile
    compared: str
    dim: str | None
    mean: bool
    drawn: aggregate.Drawn

    @cached_property
    def values(self) -> dict[Any, dict[str, float]]:
        """The number of each label that has one, by case."""
        found: dict[Any, dict[str, float]] = {}
        for row in self.drawn.rows.to_dicts():
            if row['value'] is not None:
                found.setdefault(row[self.dim] if self.dim else None, {})[row[self.compared]] = row['value']
        return found

    def whole(self, first: str, case: str) -> float:
        """What all labels come to in the one of two cases that has more, a mean being the mean of its labels."""
        most = max(sum(abs(at.get(one, 0)) for at in self.values.values()) for one in (first, case))
        return most / (len(self.values) or 1 if self.mean else 1)

    def difference(self, first: str, case: str) -> EntryDifference | None:
        """The label that is furthest apart, by how far that moves the whole; or ``None`` where nothing moves.

        A label that a case does not have counts as a zero there.
        """
        if not self.values:
            return None
        whole = self.whole(first, case)
        apart = {label: abs(at.get(case, 0) - at.get(first, 0)) for label, at in self.values.items()}
        label = max(apart, key=apart.__getitem__)
        share = apart[label] / (len(apart) if self.mean else 1)
        if share <= NOISE * whole:
            return None
        at, over = self.values[label], self.tile.over.values()
        return EntryDifference(
            tile=self.tile,
            at={self.dim: label} if self.dim else {},
            before=at.get(first),
            after=at.get(case),
            aggregation=self.drawn.aggregation,
            words=', then '.join(words for one, words in aggregate.AGGREGATIONS.items() if one in over),
            unit=self.drawn.derived_unit,
            share=share,
        )


def _drawings(warehouse: Warehouse, table: str, model: Model, cases: Sequence[str]) -> Iterator[_Drawing]:
    """*table* whole, and by each of its dimensions of names, aggregated as the math of *model* has it."""
    compared, keys, nature = warehouse.compared, {*warehouse.slices.values()}, model.nature
    schema = {dim: dtype for dim, dtype in warehouse.columns(table).items() if dim not in (compared, 'value')}
    usual = {dim: one.aggregation for dim in schema if (one := model.usual(table, dim))}
    usual |= {dim: 'mean' for dim in usual if dim in keys}
    uses = nature.uses.get(table, ())
    counted = {dim: one for dim, one in nature.counted.items() if dim in usual and one not in uses}
    sums, means = ({dim: one for dim, one in counted.items() if usual[dim] == how} for how in ('sum', 'mean'))
    show = aggregate.counting(table, sums, means) if counted else table
    show = aggregate.summed(show, sums) if sums else show
    usual = {dim: one for dim, one in usual.items() if dim not in counted}
    for dim in [None, *(dim for dim in usual if not is_scale(schema[dim]))]:
        over = {one: how for one, how in usual.items() if one != dim}
        tile = Tile(title=table, show=show, mark='bar', x=dim or compared, color=dim and compared, over=over)
        drawn = aggregate.draw(warehouse, tile, {compared: cases}, None)
        yield _Drawing(tile, compared, dim, usual.get(dim) == 'mean', drawn)


def _main(some: Sequence[EntryDifference]) -> EntryDifference | None:
    """Of one entry, whole and at a label of each dimension, the one that has most of its change."""
    whole = max((one.share for one in some if not one.at), default=0)
    at_label = [one for one in some if one.at and one.share >= 0.9 * whole]
    return max(at_label or some, key=lambda one: one.share, default=None)
