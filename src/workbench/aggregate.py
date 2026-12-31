"""The numbers of an entry or of an expression as a tile asks for them, and in words what was done.

They are put together as the tile says, each label counting once. The model
may count one for several, as it does a typical day that stands for a season
of them. That is the model's to say and the tile's to ask for, as with
``weight * p`` in place of ``p``, so a tile that does not is told so. What is
done here is that a row that the data of a parameter leaves out is the number
that the model takes for it.

What is added up is added up first, then a mean is taken, then the highest and
the lowest: the peak of a sum, and not the sum of the peaks. The change from
another case is that of what this comes to, and a duration curve sorts it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import cached_property
from math import prod
from typing import Any, NamedTuple

import polars as pl

from workbench import maths, nature, sql, terms
from workbench.project import ProjectError, Tile, called
from workbench.units import times
from workbench.warehouse import SECONDS, Warehouse

#: Every way to put labels together, in the order they are done, and the words for each.
HOWS = {'sum': 'added up', 'mean': 'the average', 'max': 'the highest', 'min': 'the lowest'}


class Part(NamedTuple):
    """What a time has in common with others: in words, as SQL of the time, and every label there is, in order."""

    words: str
    of: str
    dtype: pl.DataType
    labels: Sequence[int | str]


#: The parts of a time that a channel may name, as ``snapshot.hour``.
PARTS = {
    'hour': Part('hour of the day', 'hour({})', pl.Int64(), range(24)),
    'weekday': Part('weekday', "strftime({}, '%a')", pl.String(), ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']),
    'month': Part('month of the year', "strftime({}, '%b')", pl.String(), ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']),
}  # fmt: skip

#: Into how many parts a duration curve is cut, across and up. Of the points in one of them, a chart shows the last.
FINE = 400

#: How far apart two numbers of a chart are, beside its largest, for a solver to have meant one and the same.
SAME = 1e-9


@dataclass(frozen=True)
class Drawn:
    """What a tile of an entry comes to.

    Attributes:
        rows: A column for each dimension on a channel, and ``value``.
        said: What was done to the numbers, in a sentence or two.
        mind: What a reader has to know to read them right.
        instead: The expression that counts each label as often as the model does, where these numbers do not.
        unit: What the numbers are in, or ``''`` where ``units`` do not say enough to know.
        lasting: What the ``duration`` of a duration curve is in, or ``''`` where it counts labels.
        rate: Whether the maths has it as a price or a share, two of which come to nothing together.
    """

    rows: pl.DataFrame
    said: str
    mind: list[str]
    instead: str | None
    unit: str
    lasting: str
    rate: bool


def draw(warehouse: Warehouse, tile: Tile, kept: Mapping[str, Sequence[Any]], limit: int | None) -> Drawn:
    """The numbers of an entry.

    Args:
        warehouse: The runs.
        tile: A tile with ``show``, every dimension of which is settled.
        kept: The labels to keep of a column, by a filter of the dashboard. What the tile says goes first.
        limit: How many rows to return at most, or ``None`` for all.

    Raises:
        ProjectError: What DuckDB refuses, or ``lasts`` that some label has none of or that no one number stands for.
    """
    return _Entry(warehouse, tile, kept).drawn(limit)


class _Entry:
    """One tile, on its way from the rows of the archive to the rows of a chart."""

    def __init__(self, warehouse: Warehouse, tile: Tile, kept: Mapping[str, Sequence[Any]]) -> None:
        self.warehouse, self.tile = warehouse, tile
        self.at = {**kept, **{dim: some if isinstance(some, list) else [some] for dim, some in tile.at.items()}}
        self.by = warehouse.by
        if tile.against and self.by in self.at:
            self.at[self.by] = [*self.at[self.by], tile.against]
        self.parts = tile.parts
        self.how = dict.fromkeys([*tile.every, *self.parts.values()], 'mean') | tile.over
        self.table = warehouse.named(tile.show)
        self.dims = [dim for dim in warehouse.columns(self.table) if dim not in (self.by, 'value')]
        asked = (self.by, *self.dims)
        channels = tile.channels
        self.lasting = tile.duration or []
        self.moving = [dim for dim in asked if dim in (*channels, *self.how, *self.lasting)]
        self.shown = [*(dim for dim in asked if dim in channels), *self.parts]
        kept = {str(name) for name in self.at.get(self.by, warehouse.cases)}
        self.cases = [name for name in warehouse.cases if name in kept]
        self.slices = {key: None for case, key in warehouse.slices.items() if case in self.cases}
        self.natures = [warehouse.nature(case, self.table) for case in self.cases]
        self.among = f'{sql.name(self.by)} in ({", ".join(map(sql.quoted, self.cases)) or "null"})'
        if self.table.startswith(('terms.', 'evaluate.')) and self.cases:
            warehouse.work_out(self.table, self.cases)

    @property
    def price(self) -> bool:
        return self.table.startswith('dual.')

    @property
    def balance(self) -> bool:
        return self.table.startswith('terms.')

    @cached_property
    def measured(self) -> str | None:
        """What the numbers are in before any are put together."""
        return self.warehouse.unit(self.table, self.cases)

    @cached_property
    def counted(self) -> dict[str, str]:
        """The parameter that the model counts each label of a dimension by."""
        return {dim: by for one in self.natures for dim, by in one.counted.items() if dim in self.dims}

    @cached_property
    def uncounted(self) -> dict[str, str]:
        """Those of ``counted`` that the maths of this entry does not name."""
        named = {by for one in self.natures for by in one.uses.get(self.table, ())}
        return {dim: by for dim, by in self.counted.items() if by not in named and self.table != f'source.{by}'}

    def _counts(self, by: str) -> tuple[float, float]:
        """The least and the most that the parameter *by* counts a label here for."""
        rows = f'from ({self._rows(f"source.{by}")})'
        return self.warehouse.told(f'select min(value)::double as least, max(value)::double as most {rows}').row(0)

    @cached_property
    def missed(self) -> tuple[dict[str, str], dict[str, str]]:
        """What the model counts and this tile does not, by the parameter to put right before the labels are put together, or as they are averaged.

        A price is that of all its label stands for, so their sum has nothing
        missing, and any other number of it does. An amount has something
        missing from a sum, and from an average where not all labels count the same.
        """
        before, averaged = {}, {}
        for dim, by in self.uncounted.items():
            (least, most), how = self._counts(by), self.how.get(dim)
            if (dim in self.lasting and not self.price) or least == most == 1:
                continue
            if how == 'mean' and least != most and dim not in self.stepped:
                averaged[dim] = by
            elif self.price is not (how == 'sum'):
                before[dim] = by
        return before, averaged

    @property
    def stepped(self) -> set[str]:
        """The dimensions that are cut into steps, or put together by a part of each label."""
        return {*self.tile.every, *self.parts.values()}

    def drawn(self, limit: int | None) -> Drawn:
        if self.tile.mark == 'map' and self.tile.color is not None and not self._is_whole(self.tile.color):
            raise ProjectError(
                f'The numbers of {self._name} do not add up over {self.tile.color}, so a pie of them is no whole. '
                'Give each a map of its own with facet, or hold one'
            )
        ends = (self.tile.x, self.tile.to) if self.tile.mark == 'sankey' else ()
        if apart := next((dim for dim in ends if not self._is_whole(dim)), None):
            raise ProjectError(
                f'The numbers of {self._name} do not add up over {apart}, so they are no amounts that run from one to another. '
                'Draw them on a map, as cells or as bars'
            )
        columns = [dim for dim in self.dims if dim in self.slices and dim not in self.moving]
        columns = [self.by, *columns, *(dim for dim in self.moving if dim != self.by)]
        text, mind = self._picked(columns), self._cautions()
        columns += self.parts
        for how in HOWS:
            now = [dim for dim in self.moving if self.how.get(dim) == how]
            if not now:
                continue
            if how == 'mean':
                mind += self._left_out(text, columns)
            text, columns = self._level(text, columns, how, now)
        drawn, lasts = [*self.shown, 'value'], ''
        if self.lasting:
            mind += self._left_out(text, columns)
        if self.tile.against:
            text, unlike = self._change(text, columns, self.tile.against)
            mind += unlike
        if self.lasting:
            text, drawn = self._sorted(text, columns), [*self.shown, 'duration', 'value']
            lasts, uncounted = self._lasts()
            mind += uncounted
        rows = self.warehouse.query(f'select {_list(drawn)} from ({text}) order by all', limit=limit, seconds=SECONDS)
        unit, unknown = self._unit()
        if self.tile.against:
            mind += self._same(rows, self.tile.against)
        missed, instead = self._missed()
        mind = [*mind, *missed, *unknown]
        return Drawn(rows, self._said(unit), mind, instead, unit, lasts, self._never_adds(self.tile.x))

    def _missed(self) -> tuple[list[str], str | None]:
        """What there is to mind where the model counts a label for more than one, and the expression that does so too."""
        sums, means = self.missed
        if not (some := sums | means):
            return [], None
        instead = maths.counting(self.table, sums, means)
        words = _and([f'each {dim} by {by}' for dim, by in some.items()])
        said = f'The model counts {words}'
        if self.price:
            said += f', so this is the price of all that a {next(iter(some))} stands for.'
        else:
            said += ', and here each counts once.'
        return [
            said + (f' {instead} is {"that of one" if self.price else "what the model counts"}.' if instead else '')
        ], instead

    def _change(self, text: str, columns: list[str], first: str) -> tuple[str, list[str]]:
        """*text* as how far each number is from that of the case *first*, and what there is to mind in that.

        An amount that one of the two has no row for is a zero there, as what
        cannot run puts out nothing. A price that is not there is not zero, so
        there is no change to draw. Numbers that a solver cannot tell apart are
        the same.
        """
        if first not in self.warehouse.cases:
            raise ProjectError(
                f"'{first}' has no run yet, so there is nothing to hold the others against. Solve it first"
            )
        by, keys = sql.name(self.by), [column for column in columns if column != self.by]
        on = _list(columns)
        both = (
            f'with drawn as materialized ({text}), '
            f'size as (select max(abs(value)) as most from drawn), '
            f'others as (select {on}, value as after from drawn where {by} <> {sql.quoted(first)}), '
            f'before as (select * from (select distinct {by} from others) cross join '
            f'(select {", ".join([*map(sql.name, keys), "value as before"])} from drawn where {by} = {sql.quoted(first)})) '
            f'select {on}, before, after, most from others full join before using ({on}) cross join size'
        )
        found = self.warehouse.query(
            f'select count(*) as n, count(before) as before, count(after) as after from ({both})', seconds=SECONDS
        )
        n, before, after = found.row(0)
        if n == 0:
            raise ProjectError(f"There is nothing here to hold against '{first}'. Choose another case")
        if before == 0:
            raise ProjectError(f"'{first}' has no such number, so there is nothing to hold the others against")
        rate = any(self.table in one.rates for one in self.natures)
        change = 'after - before' if rate else 'coalesce(after, 0) - coalesce(before, 0)'
        changed = f'select {on}, if(abs({change}) <= {SAME} * most, 0, {change}) as value from ({both})' + (
            ' where before is not null and after is not null' if rate else ''
        )
        if before == after == n:
            return changed, []
        what = 'Those are left out' if rate else 'That counts as zero'
        return changed, [f'{self._name} has no row at some labels in one of the two. {what}.']

    def _same(self, rows: pl.DataFrame, first: str) -> list[str]:
        """Which cases have no change to draw."""
        if self.by not in rows.columns:
            return [] if (rows['value'] != 0).any() else [f'Nothing here differs from {first}.']
        moved = rows.filter(pl.col('value') != 0)[self.by]
        same = [name for name in rows[self.by].unique().sort() if name not in moved]
        return [f'{_and(same)} {"do" if len(same) > 1 else "does"} not differ from {first} here.'] if same else []

    def _is_whole(self, color: str) -> bool:
        """Whether the numbers of the labels of *color* come to something together, as those of two days' means do not."""
        dim = self.parts.get(color, color)
        return (
            not self.balance
            and not self._never_adds(dim)
            and self.how.get(dim, 'sum') == 'sum'
            and not {'max', 'min'} & set(self.how.values())
        )

    def _never_adds(self, dim: str | None) -> bool:
        """Whether the maths says that the numbers of two labels of *dim* do not add up."""
        found = [
            one.usual(self.table, dim, nature.handed(self.warehouse.model(case).sweep))
            for case, one in zip(self.cases, self.natures, strict=True)
        ]
        return any(usual is not None and usual.how != 'sum' for usual in found)

    def _sorted(self, text: str, columns: list[str]) -> str:
        """*text* as duration curves: each number with how long there is one as high as it.

        A label lasts as long as ``lasts`` says, or counts as one. Numbers that
        a solver cannot tell apart are one step at the lower of them. Of a year
        of hours, most points lie on each other in any chart. So of those in
        one step across and up, the last is kept. The highest number is in a
        step of its own.
        """
        text, by = self._timed(text, columns) if self.tile.lasts else (text, '1')
        apart = f'partition by {_list(self.shown)}' if self.shown else ''
        named = ''.join(f'{sql.name(dim)}, ' for dim in self.shown)
        return (
            f'with numbers as (select {named}value::double as value, {by} as lasts '
            f'from ({text})), '
            f'lasts as (select {named}min(value) as value, sum(lasts)::double as lasts from numbers group by {named}'
            f'round(value / (select nullif(max(abs(value)), 0) from numbers) / {SAME})), '
            f'curve as (select *, sum(lasts) over ({apart} order by value desc) as duration from lasts), '
            f'placed as (select *, floor(duration / max(duration) over one * {FINE}) as across, '
            f'floor((value - min(value) over one) / nullif(max(value) over one - min(value) over one, 0) * {FINE}) as up '
            f'from curve window one as ({apart})) '
            f'select * from placed window down as ({apart} order by value desc) '
            'qualify (across, up) is distinct from lead((across, up)) over down'
        )

    @cached_property
    def _table_of_lasts(self) -> str | None:
        """The table that says how long each number of a duration curve lasts, worked out where it is an expression."""
        if not self.tile.lasts:
            return None
        table = self.warehouse.named(self.tile.lasts)
        if table.startswith('evaluate.'):
            self.warehouse.work_out(table, self.cases)
        return table

    def _timed(self, text: str, columns: list[str]) -> tuple[str, str]:
        """*text* with how long each number lasts, and the column that says so.

        Raises:
            ProjectError: ``lasts`` has nothing for some label, or differs along a dimension that is put together before.
        """
        table = self._table_of_lasts
        dims = [dim for dim in self.warehouse.columns(table) if dim not in (self.by, 'value')]
        on, name = [self.by, *(dim for dim in dims if dim in columns)], called(self.tile.lasts)
        rows = (
            f'select {_list(on)}, min(value) as least, max(value) as most '
            f'from ({self._rows(table, self._where(dims))}) group by all'
        )
        found = self.warehouse.query(
            f'select count(*) filter (least is null) as none, count(*) filter (least <> most) as several '
            f'from (select distinct {_list(on)} from ({text})) left join ({rows}) using ({_list(on)})'
        )
        if found['none'][0]:
            raise ProjectError(
                f"'{name}' has no number for some {_and(on[1:]) or self.by}, so nothing says how long that lasts"
            )
        if found['several'][0]:
            gone = _and([dim for dim in dims if dim not in on])
            raise ProjectError(
                f"'{name}' differs from {gone} to {gone}, which is put together before the curve is sorted. "
                f'Draw {gone}, or hold it at one label'
            )
        return f'select * from ({text}) join (select * exclude (most) from ({rows})) using ({_list(on)})', 'least'

    def _lasts(self) -> tuple[str, list[str]]:
        """What the length of a duration curve is in, and what keeps that from being known."""
        units, unit, table = self.warehouse.project.units, '1', self._table_of_lasts
        timed = self.warehouse.columns(table) if table else ()
        blind = [
            f'The model counts each {dim} by {by}, and here each lasts as long as any other. Say so with lasts: {by}.'
            for dim, by in self.counted.items()
            if dim in self.lasting and dim not in timed and self._counts(by) != (1, 1)
        ]
        if blind:
            return '', blind
        if table and (unit := self.warehouse.unit(table, self.cases)) is None:
            return '', [_unsaid(f'What a length of {self.tile.lasts} is in', called(self.tile.lasts))]
        for dim in [dim for dim in self.lasting if dim not in timed]:
            if (one := units.said(dim)) is None:
                return '', [_unsaid(f'It counts labels of {dim}. How long each lasts', dim)]
            unit = times(unit, one)
        return unit.removeprefix('1'), []

    def _unit(self) -> tuple[str, list[str]]:
        """What the numbers are in once they are put together, and what keeps that from being known."""
        units, unit = self.warehouse.project.units, self.measured
        if unit is None:
            return '', []
        for dim in [dim for dim, how in self.how.items() if how == 'sum']:
            by = self.uncounted.get(dim)
            if by and self.price:
                continue
            if by and self._counts(by) == (1, 1):
                name, unit_now = by, times(unit, units.said(by))
            else:
                name, unit_now = dim, units.over(unit, dim, scale=self._is_scale(dim), counted=self._is_counted(dim))
            if unit_now is None:
                known = dim in self.missed[0]
                return '', [] if known else [
                    _unsaid(f'{self._name} is in {unit}. What it is in once it is added up over {dim}', name)
                ]
            unit = unit_now
        return unit, []

    def _is_counted(self, dim: str) -> bool:
        """Whether the numbers are multiplied already by what the model counts each label of *dim* by."""
        bodies = [self.warehouse.body(case, self.table) for case in self.cases]
        return any(
            body is not None and one.counted.get(dim) in nature.factored(body)
            for body, one in zip(bodies, self.natures, strict=True)
        )

    def _is_scale(self, dim: str) -> bool:
        """Whether *dim* is a number or a time, along which a label is a stretch of something."""
        dtype = self.warehouse.query(f'select {sql.name(dim)} from {sql.table(self.table)}', limit=0).dtypes[0]
        return dtype.is_numeric() or dtype.is_temporal()

    def _picked(self, columns: list[str]) -> str:
        """The rows the tile is of, as SQL."""
        text = self._rows(self.table, self._where(self.dims))
        parts = ''.join(f'{self._part(column)} as {sql.name(column)}, ' for column in self.parts)
        return f'select {_list(columns)}, {parts}value from ({text})'

    def _part(self, column: str) -> str:
        """What the label of a time has of *column*, such as ``snapshot.hour``, as SQL."""
        return PARTS[column.rpartition('.')[2]].of.format(sql.name(self.parts[column]))

    def _level(self, text: str, columns: list[str], how: str, now: list[str]) -> tuple[str, list[str]]:
        """*text* with the labels of *now* put together, all of them or those of one step, and the columns it has left."""
        after = [one for one in columns if one not in now or one in self.tile.every]
        value = {'sum': 'sum(value)', 'mean': 'avg(value)', 'max': 'max(value)', 'min': 'min(value)'}[how]
        kept = [
            f'{self._step(dim, sql.name(dim))} as {sql.name(dim)}' if dim in now else sql.name(dim) for dim in after
        ]
        return f'select {", ".join([*kept, value])} as value from ({text}) group by all having count(*) > 0', after

    def _step(self, dim: str, label: str) -> str:
        """The first label of the step that *label* is in, as SQL."""
        every = self.tile.every[dim]
        if isinstance(every, str):
            return f"date_trunc('{every}', {label})::timestamp"
        first = f'(select min({sql.name(dim)}) from {self._labels(dim)})'
        return f'({first} + floor(({label} - {first}) / {every}) * {every})::bigint'

    def _rows(self, table: str, where: str = '') -> str:
        """The rows of an entry in the cases of this tile, with those a parameter's data leaves to the model, as SQL."""
        by = sql.name(self.by)
        text = f'select * from {sql.table(table)} where {self.among}'
        fills = {
            case: one.filled[table] for case, one in zip(self.cases, self.natures, strict=True) if table in one.filled
        }
        filled = [
            f'select {_list([self.by, *dims])}, coalesce(value, {fills[case]!r}::double) as value from {grid} '
            f'left join (select * from ({text}) where {by} = {sql.quoted(case)}) using ({_list([self.by, *dims])})'
            for case in fills
            for grid, dims in [self._grid(case, table)]
        ]
        if filled:
            left = f'select * from ({text}) where {by} not in ({", ".join(map(sql.quoted, fills))})'
            text = ' union all by name '.join([*filled, left])
        return f'select * from ({text}){where}'

    def _grid(self, case: str, table: str) -> tuple[str, list[str]]:
        """Every combination of labels that the parameter *table* could have a row for in *case*, as SQL, and its dimensions."""
        dims, held, by = self.warehouse.dims(case, table), [self.by], sql.name(self.by)
        grid = f'(select {sql.quoted(case)} as {by})'
        for dim in dims:
            own = [] if dim in self.slices else self.warehouse.dims(case, f'source.{dim}')
            on = [one for one in held if one in (self.by, *own)]
            of = 'records' if dim in self.slices else sql.table(f'source.{dim}')
            grid += (
                f' join (select distinct {_list([*on, dim])} from {of} where {by} = {sql.quoted(case)}) '
                f'using ({_list(on)})'
            )
            held.append(dim)
        return grid, dims

    def _labels(self, dim: str) -> str:
        """Every label of *dim* in the cases of this tile, as SQL."""
        named = sql.name(dim)
        of = f'from {sql.table(self.table)}' if self.balance and dim == terms.TERM else self.warehouse.labels(dim)
        return f'(select distinct {sql.name(self.by)}, {named} {of} where {self.among} and {named} is not null)'

    def _where(self, dims: Sequence[str]) -> str:
        """What the tile keeps of *dims*, as SQL."""
        found = []
        for dim in dims:
            named = sql.name(dim)
            if dim in self.at:
                found.append(f'{named} in ({", ".join(sql.quoted(str(label)) for label in self.at[dim])})')
            if dim in self.tile.range:
                first, last = (sql.quoted(str(label)) for label in self.tile.range[dim])
                found.append(f'{named} >= {first}')
                whole = len(last) == len("'2030-01-01'") and last.count('-') == 2
                found.append(f'{named} < {last}::date + interval 1 day' if whole else f'{named} <= {last}')
        return f' where {" and ".join(found)}' if found else ''

    def _count(self, dim: str) -> pl.DataFrame:
        """How many labels of *dim* the tile is of in each case, and how many there are."""
        there = self._labels(dim)
        by, named = sql.name(self.by), sql.name(dim)
        kept = f'select distinct {by}, {named} from {there}{self._where([dim])}'
        return self.warehouse.told(
            f'select {by}, count(k.{named}) as kept, count(*) as every '
            f'from {there} left join ({kept}) as k using ({by}, {named}) group by {by}'
        )

    def _rows_at_most(self, case: str, maths: nature.Nature, dims: Sequence[str]) -> int:
        """How many rows *case* has over *dims* if none is left out. Two regions without a line have none to leave out."""
        count, free = 1, list(dims)
        for one, members in maths.picked.get(self.table, {}).items():
            if some := [dim for dim in members if dim in free]:
                listed = f'select distinct {_list(some)} from ({self._rows(f"source.{one}")}{self._where(members)}) where {sql.name(self.by)} = {sql.quoted(case)}'
                count *= self.warehouse.query(f'select count(*) as n from ({listed})')['n'][0]
                free = [dim for dim in free if dim not in some]
        return count * prod(dict(self._count(dim).select(self.by, 'kept').iter_rows()).get(case, 0) for dim in free)

    def _left_out(self, text: str, columns: list[str]) -> list[str]:
        """Whether a mean is one of fewer than all, or a curve is shorter, because an entry has no row somewhere."""
        dims = [one for one in columns if one not in (self.by, *self.parts)]
        stepped = any(self.how.get(dim) == 'sum' for dim in self.tile.every)
        sliced = any(
            {*self.warehouse.dims(case, f'source.{dim}')} & {*self.slices}
            for case in self.cases
            for dim in dims
            if dim not in self.slices and dim != terms.TERM
        )
        if stepped or sliced or not any(self.table in one.sparse for one in self.natures):
            return []
        whole = sum(self._rows_at_most(case, one, dims) for case, one in zip(self.cases, self.natures, strict=True))
        found = self.warehouse.query(f'select count(*) as n from ({text})', seconds=SECONDS)['n'][0]
        if found >= whole:
            return []
        if self.lasting:
            return [f'{self._name} has no row at some labels. Those are left out, and the curve is shorter by them.']
        return [f'{self._name} has no row at some labels. Those are left out of the average, and do not count as zero.']

    @property
    def _name(self) -> str:
        return called(self.tile.show)

    def _cautions(self) -> list[str]:
        """What makes a sum less than it looks: a number that does not add up, a step cut short, a gap in the data."""
        sweep = next((one for case in self.cases if (one := self.warehouse.model(case).sweep)), None)
        handed, found = nature.handed(sweep), []
        if self.warehouse.alike(self.table, self.cases):
            found.append(
                f'{self._name} does not tell one {self.by} from another. '
                f'Several were solved as one, so this is what it is for all of them together.'
            )
        if by := nature.started(sweep).get(self.table):
            found.append(f'This is what the first {sweep["dim"]} starts from. Each later one takes it from {by}.')
        if self.balance and {'max', 'min'} & set(self.how.values()):
            found.append(
                'Each term is at a highest or a lowest of its own, so what is above zero is not what is below it.'
            )
        for dim in [dim for dim, how in self.how.items() if how == 'sum']:
            usual = self.natures[0].usual(self.table, dim, handed) if self.natures else None
            if usual and usual.how == 'mean' and not self.price:
                found.append(
                    f'{self._name} is {usual.why}, so its average over {dim} is usually what is meant, and not a sum.'
                )
            if parts := [column for column, of in self.parts.items() if of == dim]:
                found += self._uneven(dim, parts)
            elif dim in self.tile.every and (cut := self._cut(dim)):
                found.append(f'{cut} not whole, so less is added up there.')
            elif isinstance(self.tile.every.get(dim), int):
                found += self._uneven(dim, [])
        return found

    def _uneven(self, dim: str, parts: list[str]) -> list[str]:
        """Whether some of *parts*, or else some steps, have fewer labels of *dim* than others, as the hours that a cut day has not."""
        step = [self._step(dim, sql.name(dim))] if dim in self.tile.every else []
        labels = f'(select distinct {sql.name(dim)} from {self._labels(dim)}{self._where([dim])})'
        rows = self.warehouse.query(
            f'select count(*) as n from {labels} group by {", ".join([*step, *map(self._part, parts)])}'
        )
        if rows['n'].n_unique() < 2:
            return []
        words = ' and '.join(PARTS[one.rpartition('.')[2]].words for one in parts) or f'step of {self.tile.every[dim]}'
        return [f'Not every {words} has as many labels of {dim}, so less is added up at some.']

    def _cut(self, dim: str) -> str:
        """Which steps at the ends have fewer labels than they would, had the dimension gone on."""
        named = sql.name(dim)
        rows = self.warehouse.query(
            f'with labels as (select distinct {named} as label from {self._labels(dim)}{self._where([dim])}), '
            'gaps as (select label, label - lag(label) over (order by label) as gap from labels), '
            'ends as (select min(label) as first, max(label) as last, min(gap) as gap from gaps) '
            f'select {self._step(dim, "first - gap")} = {self._step(dim, "first")} as first, '
            f'{self._step(dim, "last + gap")} = {self._step(dim, "last")} as last from ends'
        )
        every = self.tile.every[dim]
        step = every if isinstance(every, str) else f'step of {every}'
        cut = [end for end in ('first', 'last') if rows[end][0]]
        return f'The {" and the ".join(cut)} {step} of {dim} {"are" if len(cut) > 1 else "is"}' if cut else ''

    def _said(self, unit: str) -> str:
        """What was done, in the order it was done, what the tile is of, and what that makes of its unit."""
        if not self.cases:
            return ''
        put = sorted(
            self.how, key=lambda dim: (dim in (*self.tile.every, *self.parts.values()), self.moving.index(dim))
        )
        done = [
            f'{words} over {_and([self._over(dim) for dim in put if self.how[dim] == how])}'
            for how, words in HOWS.items()
            if how in self.how.values()
        ]
        if self.lasting:
            each = f', each for as long as {called(self.tile.lasts)} says' if self.tile.lasts else ''
            done.append(f'sorted from the highest, over {_and([self._over(dim) for dim in self.lasting])}{each}')
        of = [
            f'{dim} {_label(some[0])}'
            for dim, some in self.at.items()
            if len(some) == 1 and dim in self.dims and dim not in self.moving
        ]
        of += [f'{dim} {_label(first)} to {_label(last)}' for dim, (first, last) in self.tile.range.items()]
        said = [', then '.join(done), f'at {_and(of)}' if of else '']
        if unit and unit != self.measured:
            said.append(f'so {self.measured} become {unit}')
        if fills := sorted({one.filled[self.table] for one in self.natures if self.table in one.filled}):
            said.append(f'a row that the data leaves out is {_and([f"{fill:g}" for fill in fills])}, as in the model')
        if self.tile.against:
            said.append(f'shown is the change from {self.tile.against}')
        return ' '.join(f'{one[0].upper()}{one[1:]}.' for one in said if one)

    def _over(self, dim: str) -> str:
        """*dim* as it is put together: how many labels, or which step of them."""
        if parts := [one.rpartition('.')[2] for one, of in self.parts.items() if of == dim]:
            step = f' of each {self.tile.every[dim]}' if dim in self.tile.every else ''
            return f'each {_and([one if step else PARTS[one].words for one in parts])}{step}'
        if dim in self.tile.every:
            every = self.tile.every[dim]
            return f'each {every}' if isinstance(every, str) else f'each {every} of {dim}'
        if dim == self.by:
            return f'{dim} ({len(self.cases)})'
        counts = self._count(dim).select('kept', 'every').rows()
        if not counts:
            return dim
        kept, every = counts[0]
        return f'{dim} ({kept})' if kept == every else f'{dim} ({kept} of {every})'


def _unsaid(what: str, name: str) -> str:
    return f'{what} is not known, because units.yaml has nothing for {name}.'


def _list(columns: Sequence[str]) -> str:
    return ', '.join(map(sql.name, columns))


def _and(words: Sequence[str]) -> str:
    return f'{", ".join(words[:-1])} and {words[-1]}' if len(words) > 1 else ''.join(words)


def _label(label: Any) -> str:
    """A label as a reader writes it, midnight as a date alone."""
    if isinstance(label, datetime | date):
        label = label.isoformat()
    return str(label).removesuffix('T00:00:00').replace('T', ' ')
