"""What tells cases apart: the project's figures side by side, what each is given otherwise than the first, and what comes of it."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any, Literal

import polars as pl

from workbench import aggregate, maths, nature, sql
from workbench.project import Project, Tile
from workbench.runs import find
from workbench.warehouse import SECONDS, Warehouse

#: Of all that an entry comes to, the share that has to differ before it counts as moved. Solvers differ by less.
NOISE = 1e-6
#: The entries that a case decides or that follow from it, and the ones that say what a limit is worth.
OF = {'quantities': ('primal', 'expression'), 'prices': ('dual',)}


@dataclass(frozen=True)
class Move:
    """How far one entry is from what it is in the first case, whole or at the label that its change is in.

    Attributes:
        tile: The entry as a chart by case and, where it is at a label, by the dimension of that. Its title is the
            table of the entry, and what it shows may be an expression over it.
        at: The label by its dimension, or nothing where the entry is whole.
        before: What it comes to in the first case, or ``None`` where that has none.
        after: The same in the other.
        how: How its labels were put together, in a word or two.
        said: The same in a sentence, as under a chart.
        unit: What both are in, or ``''`` where units.yaml does not say.
        share: How far apart they are, of the most that any entry comes to in the same unit.
    """

    tile: Tile
    at: dict[str, Any]
    before: float | None
    after: float | None
    how: str
    said: str
    unit: str
    share: float


@dataclass(frozen=True)
class Given:
    """How one input of a case is another than in the first.

    Attributes:
        name: The input.
        rows: How many of its rows are other ones.
        of: How many it has, in the case that has more.
        at: The label by its dimension, where all of those rows are at one and the others are not.
        before: What it is in the first case, where that is one number.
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


def told(given: Given) -> str:
    """One line for a person, as ``invest, generator solar: x 0.6`` or ``load: 216 of 288 rows``."""
    at = ''.join(f', {dim} {label}' for dim, label in given.at.items())
    if given.before is not None and given.after is not None:
        return f'{given.name}{at}: {number(given.before)} -> {number(given.after)}'
    return f'{given.name}{at}: ' + (
        f'{given.rows} of {given.of} rows' if given.times is None else f'x {given.times:.4g}'
    )


def said(move: Move) -> str:
    """One line for a person, as ``p, tech gas: 6,766,870 -> 6,382,005 MWh, added up``."""
    at = ''.join(f', {dim} {label}' for dim, label in move.at.items())
    before, after = ('none' if one is None else number(one) for one in (move.before, move.after))
    name = move.tile.show.removeprefix('primal.').removeprefix('expression.')
    return f'{name}{at}: {before} -> {after}{move.unit and f" {move.unit}"}{move.how and f", {move.how}"}'


def number(one: float) -> str:
    """*one* with four digits or, from a thousand on, all of them before the point."""
    return f'{one:,.0f}' if abs(one) >= 1_000 else f'{one:.4g}'


def read(project: Project, runs: Path, one: str, other: str) -> dict[str, Any]:
    """What differs between the answers of two cases.

    Args:
        project: The project folder, for its figures.
        runs: The folder of runs.
        one: A case or a run, as :func:`workbench.runs.find` takes it.
        other: The same, for the second.

    Returns:
        ``figures``, the two rows of the project's own view, the cases in
        it named ``one`` and ``other``, or ``None``; and ``quantities`` and
        ``prices``, what :func:`moved` finds of each.

    Raises:
        ProjectError: No run by one of the names, or a view of figures that fails.
    """
    warehouse = Warehouse(project, runs, {'one': find(project, runs, one), 'other': find(project, runs, other)})
    cases = answered(warehouse)
    if len(cases) < 2:
        return {'figures': None} | {of: [] for of in OF}
    return {'figures': figures(warehouse)} | {of: moved(warehouse, cases, of)['other'] for of in OF}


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
    by = sql.name(warehouse.by)
    return warehouse.query(f'select {by}, objective from cases join records using ({by}) where answered')


def given(warehouse: Warehouse, cases: Sequence[str]) -> dict[str, list[Given]]:
    """Which inputs of each of *cases* are others than those of the first, by each case but that.

    An input is a parameter or the labels of a dimension. One that a case has and
    the other does not has all of its rows as other ones.
    """
    if len(cases) < 2:
        return {}
    first, *others = cases
    folders = {case: warehouse.runs / warehouse.cases[case].run.run / 'sources' for case in cases}
    names = {case: {file.stem for file in folder.glob('*.parquet')} for case, folder in folders.items()}
    found: dict[str, list[Given]] = {case: [] for case in others}
    for name in sorted(set().union(*names.values()) - {warehouse.by}):
        if _is_shared(warehouse, name, cases):
            continue
        rows = warehouse.query(f'from {sql.table(f"source.{name}")}', seconds=SECONDS)
        tables = {case: rows.filter(pl.col(warehouse.by) == case).drop(warehouse.by) for case in cases}
        found |= {
            case: [*found[case], one] for case in others if (one := _otherwise(name, tables[first], tables[case]))
        }
    return found


def _is_shared(warehouse: Warehouse, name: str, cases: Sequence[str]) -> bool:
    """Whether all of *cases* have the input *name* from one table that does not tell them apart, which nobody has to read."""
    runs = [warehouse.cases[case].run for case in cases]
    file = warehouse.runs / runs[0].run / 'sources' / f'{name}.parquet'
    if len({run.sources.get(name, run.run) for run in runs}) > 1 or not file.is_file():
        return False
    return warehouse.by not in pl.read_parquet_schema(file)


def _otherwise(name: str, before: pl.DataFrame, after: pl.DataFrame) -> Given | None:
    """How the input *name* is another *after* than *before*, or ``None`` where it is the same."""
    labels = [column for column in before.columns if column != 'value']
    most = max(before.height, after.height)
    if 'value' not in before.columns:
        apart = pl.concat([before.join(after, on=labels, how='anti'), after.join(before, on=labels, how='anti')])
        return Given(name, apart.height, most, {}) if apart.height else None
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
        return Given(name, apart.height, most, at, ends.get('value'), ends.get('value after'))
    times = apart.filter(old != 0).select(one=(new / old).round_sig_figs(9))['one']
    same = times.n_unique() == 1 and times.null_count() == 0 and apart.filter(old == 0).is_empty()
    return Given(name, apart.height, most, at, times=times[0] if same else None)


def moved(warehouse: Warehouse, cases: Sequence[str], of: Literal['quantities', 'prices']) -> dict[str, list[Move]]:
    """What makes each of *cases* differ from the first, the entry that is furthest apart first.

    An entry is put together over its dimensions as its maths says: output adds
    up, and a price is averaged. Slices of a sweep are averaged, as nothing
    says how many years each stands for. Where one label of a dimension of
    names has nine tenths of the change or more, or where changes cancel out,
    the entry is shown at that label, and whole otherwise. Labels that the
    model counts by a parameter, such as typical days, are put together by it,
    and the entry is never shown at one of them.

    Args:
        warehouse: The runs.
        cases: The cases to put side by side, all of them answered.
        of: What a case decides, or what its limits are worth.

    Returns:
        The entries that differ, by each case but the first, and nothing where there is one case or none.

    Raises:
        ProjectError: What :func:`workbench.aggregate.draw` refuses.
    """
    if len(cases) < 2:
        return {}
    first, *others = cases
    found: dict[str, list[Move]] = {case: [] for case in others}
    most: dict[tuple[str, str], float] = {}
    for table, says in _entries(warehouse, cases, of):
        drawings = list(_drawings(warehouse, table, says, cases))
        for case in others:
            unit = case, drawings[0].drawn.unit or table
            most[unit] = max(most.get(unit, 0), *(one.whole(first, case) for one in drawings))
            if telling := _telling([move for one in drawings if (move := one.move(first, case))]):
                found[case].append(telling)
    ranked = {
        case: [replace(one, share=one.share / most[case, one.unit or one.tile.title]) for one in moves]
        for case, moves in found.items()
    }
    return {case: sorted(moves, key=lambda one: -one.share) for case, moves in ranked.items()}


def _entries(warehouse: Warehouse, cases: Sequence[str], of: str) -> Iterator[tuple[str, nature.Nature]]:
    """Every entry that one of *cases* has, by its table, with what the spec of the first such case says of it."""
    runs, seen = {warehouse.cases[case].run.run: case for case in reversed(cases)}, set()
    for run, case in reversed(runs.items()):
        for schema in OF[of]:
            for file in sorted((warehouse.runs / run / 'answer' / schema).glob('*')):
                if (table := f'{schema}.{file.stem}') not in seen:
                    seen.add(table)
                    yield table, warehouse.nature(case)


@dataclass(frozen=True)
class _Drawing:
    """An entry in every case, whole or by the labels of *dim*, whose average it is where *mean*."""

    tile: Tile
    by: str
    dim: str | None
    mean: bool
    drawn: aggregate.Drawn

    @cached_property
    def values(self) -> dict[Any, dict[str, float]]:
        """The number of each label that has one, by case."""
        found: dict[Any, dict[str, float]] = {}
        for row in self.drawn.rows.to_dicts():
            if row['value'] is not None:
                found.setdefault(row[self.dim] if self.dim else None, {})[row[self.by]] = row['value']
        return found

    def whole(self, first: str, case: str) -> float:
        """What all labels come to in the one of two cases that has more, a mean being the mean of its labels."""
        most = max(sum(abs(at.get(one, 0)) for at in self.values.values()) for one in (first, case))
        return most / (len(self.values) or 1 if self.mean else 1)

    def move(self, first: str, case: str) -> Move | None:
        """The label that is furthest apart, by how far that moves the whole; or ``None`` where nothing moves.

        A label that a case does not have counts as a zero there.
        """
        if not self.values:
            return None
        whole = self.whole(first, case)
        apart = {label: abs(at.get(case, 0) - at.get(first, 0)) for label, at in self.values.items()}
        label = max(apart, key=apart.__getitem__)
        by = apart[label] / (len(apart) if self.mean else 1)
        if by <= NOISE * whole:
            return None
        at = self.values[label]
        how = ', then '.join(words for one, words in aggregate.HOWS.items() if one in self.tile.over.values())
        return Move(
            self.tile, {self.dim: label} if self.dim else {}, at.get(first), at.get(case), how,
            self.drawn.said, self.drawn.unit, by,
        )  # fmt: skip


def _drawings(warehouse: Warehouse, table: str, says: nature.Nature, cases: Sequence[str]) -> Iterator[_Drawing]:
    """*table* whole, and by each of its dimensions of names, put together as *says* has it."""
    sweep, by = next((one for case in cases if (one := warehouse.model(case).sweep)), None), warehouse.by
    handed, keys = nature.handed(sweep), {*warehouse.slices.values()}
    schema = {dim: dtype for dim, dtype in warehouse.columns(table).items() if dim not in (by, 'value')}
    usual = {dim: says.usual(table, dim, handed) for dim in schema}
    hows = {dim: 'mean' if dim in keys else one.how for dim, one in usual.items() if one}
    counted = {dim: one for dim, one in says.counted.items() if dim in hows and one not in says.uses.get(table, ())}
    sums, means = ({dim: one for dim, one in counted.items() if hows[dim] == how} for how in ('sum', 'mean'))
    show = maths.counting(table, sums, means) if counted else table
    show = maths.summed(show, sums) if sums else show
    hows = {dim: how for dim, how in hows.items() if dim not in counted}
    names = [dim for dim in hows if not (schema[dim].is_numeric() or schema[dim].is_temporal())]
    for dim in [None, *names]:
        over = {one: how for one, how in hows.items() if one != dim}
        tile = Tile(title=table, show=show, mark='bar', x=dim or by, color=dim and by, over=over)
        drawn = aggregate.draw(warehouse, tile, {by: cases}, None)
        yield _Drawing(tile, by, dim, hows.get(dim) == 'mean', drawn)


def _telling(moves: Sequence[Move]) -> Move | None:
    """Of one entry, whole and at a label of each dimension, the one that has most of its change."""
    whole = max((move.share for move in moves if not move.at), default=0)
    named = [move for move in moves if move.at and move.share >= 0.9 * whole]
    return max(named or moves, key=lambda move: move.share, default=None)
