"""The numbers of an entry or of an expression as a tile asks for them, and in words how they were aggregated.

Each label counts once. The model may count one for several, as it does a
typical day, which a tile asks for with ``weight * p`` in place of ``p``, and a
tile that does not says so. A row that the data of a parameter leaves out is
the number that the model takes for it.

Sums come first, then means, then the highest and the lowest: the peak of a
sum, and not the sum of the peaks. The change from another case is that of what
this comes to, and a duration curve sorts it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import cached_property, partial
from math import prod
from typing import Any, NamedTuple

import polars as pl

from workbench import computed, sql, terms
from workbench.nature import EVALUATE, Nature, Usual
from workbench.project import ProjectError, Tile, is_scale, short_name
from workbench.units import times
from workbench.warehouse import SECONDS, Warehouse

#: Every aggregation, in the order they are done, and the words for each.
AGGREGATIONS = {'sum': 'added up', 'mean': 'the average', 'max': 'the highest', 'min': 'the lowest'}


class Part(NamedTuple):
    """What a time has in common with others: in words, as SQL of the time, and every label there is, in order."""

    words: str
    sql: str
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
        aggregation: What was done to the numbers, in a sentence or two.
        notes: What a reader has to know to read them right.
        instead: The expression that counts each label as often as the model does, where these numbers do not.
        derived_unit: What the numbers are in, or ``''`` where ``units`` do not say enough to know.
        duration_unit: What the ``duration`` of a duration curve is in, or ``''`` where it counts labels.
        is_rate: Whether the numbers of a map are prices or shares, which have a shade and no size.
    """

    rows: pl.DataFrame
    aggregation: str
    notes: list[str]
    instead: str | None
    derived_unit: str
    duration_unit: str
    is_rate: bool


def draw(warehouse: Warehouse, tile: Tile, chosen: Mapping[str, Sequence[Any]], limit: int | None) -> Drawn:
    """The numbers of an entry.

    Args:
        warehouse: The runs.
        tile: A tile with ``show``, every dimension of which is settled.
        chosen: The labels that a filter of the dashboard keeps of a column. What the tile says goes first.
        limit: How many rows to return at most, or ``None`` for all.

    Raises:
        ProjectError: What DuckDB refuses, or ``lasts`` that some label has none of or that no one number stands for.
    """
    return _Drawing(warehouse, tile, chosen).draw(limit)


class _Drawing:
    """One tile, on its way from the rows of the archive to the rows of a chart."""

    def __init__(self, warehouse: Warehouse, tile: Tile, chosen: Mapping[str, Sequence[Any]]) -> None:
        self.warehouse, self.tile = warehouse, tile
        self.at = {**chosen, **{dim: some if isinstance(some, list) else [some] for dim, some in tile.at.items()}}
        self.compared = warehouse.compared
        if tile.against and self.compared in self.at:
            self.at[self.compared] = [*self.at[self.compared], tile.against]
        self.parts = tile.parts
        self.over = dict.fromkeys([*tile.every, *self.parts.values()], 'mean') | tile.over
        self.table = warehouse.table(tile.show)
        self.dims = [dim for dim in warehouse.columns(self.table) if dim not in (self.compared, 'value')]
        columns, channels = (self.compared, *self.dims), tile.channels
        self.sorted = tile.duration or []
        self.varying = [dim for dim in columns if dim in (*channels, *self.over, *self.sorted)]
        self.shown = [*(dim for dim in columns if dim in channels), *self.parts]
        cases = {str(name) for name in self.at.get(self.compared, warehouse.cases)}
        self.cases = [name for name in warehouse.cases if name in cases]
        self.able = {*warehouse.having(self.table)} if self.cases else set()
        self.slices = {key: None for case, key in warehouse.slices.items() if case in self.cases}
        self.natures = [warehouse.nature(case, self.table) for case in self.cases]
        self.in_cases = sql.among(self.compared, self.cases)
        if self.table.partition('.')[0] in computed.SCHEMAS and self.cases:
            warehouse.compute(self.table, self.cases)

    @property
    def is_price(self) -> bool:
        return self.table.startswith('dual.')

    @property
    def is_balance(self) -> bool:
        return self.table.startswith('terms.')

    @cached_property
    def unit(self) -> str | None:
        """What the numbers are in before they are aggregated."""
        return self.warehouse.unit(self.table, self.cases)

    @cached_property
    def counted(self) -> dict[str, str]:
        """The parameter that the model counts each label of a dimension by."""
        return {dim: by for one in self.natures for dim, by in one.counted.items() if dim in self.dims}

    @cached_property
    def uncounted(self) -> dict[str, str]:
        """Those of ``counted`` that the math of this entry does not name."""
        named = {by for one in self.natures for by in one.uses.get(self.table, ())}
        return {dim: by for dim, by in self.counted.items() if by not in named and self.table != f'source.{by}'}

    def _counts(self, by: str) -> tuple[float, float]:
        """The least and the most that the parameter *by* counts a label here for."""
        rows = f'from ({self._rows(f"source.{by}")})'
        return self.warehouse.query_once(f'select min(value)::double as least, max(value)::double as most {rows}').row(
            0
        )

    @cached_property
    def missed(self) -> tuple[dict[str, str], dict[str, str]]:
        """What the model counts and this tile does not, by the parameter to put right before the labels are aggregated, or as they are averaged.

        A price is that of all its label stands for, so their sum has nothing
        missing, and any other number of it does. An amount has something
        missing from a sum, and from an average where not all labels count the same.
        """
        before, averaged = {}, {}
        for dim, by in self.uncounted.items():
            (least, most), aggregation = self._counts(by), self.over.get(dim)
            if (dim in self.sorted and not self.is_price) or least == most == 1:
                continue
            if aggregation == 'mean' and least != most and dim not in self.stepped:
                averaged[dim] = by
            elif self.is_price is not (aggregation == 'sum'):
                before[dim] = by
        return before, averaged

    @property
    def stepped(self) -> set[str]:
        """The dimensions that are cut into steps, or aggregated by a part of each label."""
        return {*self.tile.every, *self.parts.values()}

    def draw(self, limit: int | None) -> Drawn:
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
        slices = [dim for dim in self.dims if dim in self.slices and dim not in self.varying]
        columns = [self.compared, *slices, *(dim for dim in self.varying if dim != self.compared)]
        text, notes = self._selected(columns), self._cautions()
        columns += self.parts
        for aggregation in AGGREGATIONS:
            now = [dim for dim in self.varying if self.over.get(dim) == aggregation]
            if not now:
                continue
            if aggregation == 'mean':
                notes += self._left_out(text, columns)
            text, columns = self._aggregated(text, columns, aggregation, now)
        shown, duration_unit = [*self.shown, 'value'], ''
        if self.sorted:
            notes += self._left_out(text, columns)
        if self.tile.against:
            text, unlike = self._change(text, columns, self.tile.against)
            notes += unlike
        if self.sorted:
            text, shown = self._duration_curve(text, columns), [*self.shown, 'duration', 'value']
            duration_unit, uncounted = self._duration_unit()
            notes += uncounted
        rows = self.warehouse.query(
            f'select {sql.names(shown)} from ({text}) order by all', limit=limit, seconds=SECONDS
        )
        unit, unknown = self._aggregated_unit()
        if self.tile.against:
            notes += self._unchanged(rows, self.tile.against)
        missed, instead = self._missed_counts()
        notes = [*notes, *missed, *unknown]
        is_rate = self.tile.mark == 'map' and self._never_adds(self.tile.x)
        return Drawn(rows, self._description(unit), notes, instead, unit, duration_unit, is_rate)

    def _missed_counts(self) -> tuple[list[str], str | None]:
        """What to say where the model counts a label for more than one, and the expression that does so too."""
        sums, means = self.missed
        if not (some := sums | means):
            return [], None
        instead = counting(self.table, sums, means)
        words = _and([f'each {dim} by {by}' for dim, by in some.items()])
        note = f'The model counts {words}'
        if self.is_price:
            note += f', so this is the price of all that a {next(iter(some))} stands for.'
        else:
            note += ', and here each counts once.'
        if instead:
            note += f' {instead} is {"that of one" if self.is_price else "what the model counts"}.'
        return [note], instead

    def _change(self, text: str, columns: list[str], reference: str) -> tuple[str, list[str]]:
        """*text* as how far each number is from that of the case *reference*, and what a reader has to know of that.

        An amount that one of the two has no row for is a zero there, as what
        cannot run puts out nothing. A price that is not there is not zero, so
        there is no change to draw. Numbers that a solver cannot tell apart are
        the same.
        """
        if reference not in self.warehouse.cases:
            raise ProjectError(
                f"'{reference}' has no run yet, so there is nothing to compare the others with. Solve it first"
            )
        compared, keys = sql.name(self.compared), [column for column in columns if column != self.compared]
        on = sql.names(columns)
        both = (
            f'with drawn as materialized ({text}), '
            f'size as (select max(abs(value)) as most from drawn), '
            f'others as (select {on}, value as after from drawn where {compared} <> {sql.quoted(reference)}), '
            f'before as (select * from (select distinct {compared} from others) cross join '
            f'(select {", ".join([*map(sql.name, keys), "value as before"])} from drawn where {compared} = {sql.quoted(reference)})) '
            f'select {on}, before, after, most from others full join before using ({on}) cross join size'
        )
        found = self.warehouse.query(
            f'select count(*) as n, count(before) as before, count(after) as after from ({both})', seconds=SECONDS
        )
        n, before, after = found.row(0)
        if n == 0:
            raise ProjectError(f"There is nothing here to compare with '{reference}'. Choose another case")
        if before == 0:
            raise ProjectError(f"'{reference}' has no such number, so there is nothing to compare the others with")
        is_rate = any(self.table in one.rates for one in self.natures)
        change = 'after - before' if is_rate else 'coalesce(after, 0) - coalesce(before, 0)'
        changed = f'select {on}, if(abs({change}) <= {SAME} * most, 0, {change}) as value from ({both})' + (
            ' where before is not null and after is not null' if is_rate else ''
        )
        if before == after == n:
            return changed, []
        what = 'Those are left out' if is_rate else 'That counts as zero'
        return changed, [f'{self._name} has no row at some labels in one of the two. {what}.']

    def _unchanged(self, rows: pl.DataFrame, reference: str) -> list[str]:
        """Which cases have no change to draw."""
        if self.compared not in rows.columns:
            return [] if (rows['value'] != 0).any() else [f'Nothing here differs from {reference}.']
        moved = rows.filter(pl.col('value') != 0)[self.compared]
        same = [name for name in rows[self.compared].unique().sort() if name not in moved]
        return [f'{_and(same)} {"do" if len(same) > 1 else "does"} not differ from {reference} here.'] if same else []

    def _is_whole(self, color: str) -> bool:
        """Whether the numbers of the labels of *color* come to something together, as those of two days' means do not."""
        dim = self.parts.get(color, color)
        return (
            not self.is_balance
            and not self._never_adds(dim)
            and self.over.get(dim, 'sum') == 'sum'
            and not {'max', 'min'} & set(self.over.values())
        )

    def _never_adds(self, dim: str | None) -> bool:
        """Whether the math says that the numbers of two labels of *dim* do not add up."""
        return dim is not None and any(
            usual is not None and usual.aggregation != 'sum' for usual in map(partial(self._usual, dim), self.cases)
        )

    def _usual(self, dim: str, case: str) -> Usual | None:
        """How the math of *case* has the entry aggregated over *dim*."""
        model = self.warehouse.model(case)
        return model.usual(self.table, dim) if case in self.able else None

    def _duration_curve(self, text: str, columns: list[str]) -> str:
        """*text* as duration curves: each number with how long there is one as high as it.

        A label lasts as long as ``lasts`` says, or counts as one. Numbers that
        a solver cannot tell apart are one step at the lower of them. Of a year
        of hours, most points lie on each other in any chart. So of those in
        one step across and up, the last is kept. The highest number is in a
        step of its own.
        """
        text, lasts = self._with_lasts(text, columns) if self.tile.lasts else (text, '1')
        apart = f'partition by {sql.names(self.shown)}' if self.shown else ''
        named = ''.join(f'{sql.name(dim)}, ' for dim in self.shown)
        return (
            f'with numbers as (select {named}value::double as value, {lasts} as lasts '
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
    def _lasts(self) -> str | None:
        """The table that says how long each number of a duration curve lasts."""
        if not self.tile.lasts:
            return None
        table = self.warehouse.table(self.tile.lasts)
        if table.startswith(f'{EVALUATE}.'):
            self.warehouse.compute(table, self.cases)
        return table

    def _with_lasts(self, text: str, columns: list[str]) -> tuple[str, str]:
        """*text* with how long each number lasts, and the column that says so.

        Raises:
            ProjectError: ``lasts`` has nothing for some label, or differs along a dimension that is aggregated before.
        """
        table = self._lasts
        dims = [dim for dim in self.warehouse.columns(table) if dim not in (self.compared, 'value')]
        on, name = [self.compared, *(dim for dim in dims if dim in columns)], short_name(self.tile.lasts)
        rows = (
            f'select {sql.names(on)}, min(value) as least, max(value) as most '
            f'from ({self._rows(table, self._where(dims))}) group by all'
        )
        found = self.warehouse.query(
            f'select count(*) filter (least is null) as none, count(*) filter (least <> most) as several '
            f'from (select distinct {sql.names(on)} from ({text})) left join ({rows}) using ({sql.names(on)})'
        )
        if found['none'][0]:
            raise ProjectError(
                f"'{name}' has no number for some {_and(on[1:]) or self.compared}, so nothing says how long that lasts"
            )
        if found['several'][0]:
            gone = _and([dim for dim in dims if dim not in on])
            raise ProjectError(
                f"'{name}' differs from {gone} to {gone}, which is aggregated before the curve is sorted. "
                f'Draw {gone}, or hold it at one label'
            )
        return f'select * from ({text}) join (select * exclude (most) from ({rows})) using ({sql.names(on)})', 'least'

    def _duration_unit(self) -> tuple[str, list[str]]:
        """What the length of a duration curve is in, and what keeps that from being known."""
        units, unit, table = self.warehouse.project.units, '1', self._lasts
        timed = self.warehouse.columns(table) if table else ()
        uncounted = [
            f'The model counts each {dim} by {by}, and here each lasts as long as any other. Say so with lasts: {by}.'
            for dim, by in self.counted.items()
            if dim in self.sorted and dim not in timed and self._counts(by) != (1, 1)
        ]
        if uncounted:
            return '', uncounted
        if table and (unit := self.warehouse.unit(table, self.cases)) is None:
            return '', [_unknown(f'What a length of {self.tile.lasts} is in', short_name(self.tile.lasts))]
        for dim in [dim for dim in self.sorted if dim not in timed]:
            if (one := units.get(dim)) is None:
                return '', [_unknown(f'It counts labels of {dim}. How long each lasts', dim)]
            unit = times(unit, one)
        return unit.removeprefix('1'), []

    def _aggregated_unit(self) -> tuple[str, list[str]]:
        """What the numbers are in once they are aggregated, and what keeps that from being known."""
        units, unit = self.warehouse.project.units, self.unit
        if unit is None:
            return '', []
        for dim in self._summed:
            by = self.uncounted.get(dim)
            if by and self.is_price:
                continue
            if by and self._counts(by) == (1, 1):
                name, summed = by, times(unit, units.get(by))
            else:
                scale = is_scale(self.warehouse.columns(self.table)[dim])
                counted = any(self.warehouse.model(case).is_counted(self.table, dim) for case in self.able)
                name, summed = dim, units.summed(unit, dim, scale=scale, counted=counted)
            if summed is None:
                known = dim in self.missed[0]
                return '', [] if known else [
                    _unknown(f'{self._name} is in {unit}. What it is in once it is added up over {dim}', name)
                ]
            unit = summed
        return unit, []

    @property
    def _summed(self) -> list[str]:
        """The dimensions that are added up."""
        return [dim for dim, aggregation in self.over.items() if aggregation == 'sum']

    def _selected(self, columns: list[str]) -> str:
        """The rows the tile is of, as SQL."""
        text = self._rows(self.table, self._where(self.dims))
        parts = ''.join(f'{self._part(column)} as {sql.name(column)}, ' for column in self.parts)
        return f'select {sql.names(columns)}, {parts}value from ({text})'

    def _part(self, column: str) -> str:
        """What the label of a time has of *column*, such as ``snapshot.hour``, as SQL."""
        return PARTS[column.rpartition('.')[2]].sql.format(sql.name(self.parts[column]))

    def _aggregated(self, text: str, columns: list[str], aggregation: str, now: list[str]) -> tuple[str, list[str]]:
        """*text* with the labels of *now* aggregated, all of them or those of one step, and the columns it has left."""
        after = [one for one in columns if one not in now or one in self.tile.every]
        value = {'sum': 'sum(value)', 'mean': 'avg(value)', 'max': 'max(value)', 'min': 'min(value)'}[aggregation]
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
        compared = sql.name(self.compared)
        text = f'select * from {sql.table(table)} where {self.in_cases}'
        fills = {
            case: one.filled[table] for case, one in zip(self.cases, self.natures, strict=True) if table in one.filled
        }
        filled = [
            f'select {sql.names([self.compared, *dims])}, coalesce(value, {fills[case]!r}::double) as value from {grid} '
            f'left join (select * from ({text}) where {compared} = {sql.quoted(case)}) '
            f'using ({sql.names([self.compared, *dims])})'
            for case in fills
            for grid, dims in [self._grid(case, table)]
        ]
        if filled:
            left = f'select * from ({text}) where not {sql.among(self.compared, fills)}'
            text = ' union all by name '.join([*filled, left])
        return f'select * from ({text}){where}'

    def _grid(self, case: str, table: str) -> tuple[str, list[str]]:
        """Every combination of labels that the parameter *table* could have a row for in *case*, as SQL, and its dimensions."""
        dims, joined, compared = self.warehouse.dims(case, table), [self.compared], sql.name(self.compared)
        grid = f'(select {sql.quoted(case)} as {compared})'
        for dim in dims:
            on = [one for one in joined if one in (self.compared, *self.warehouse.dims(case, f'source.{dim}'))]
            of = sql.table(f'source.{dim}')
            grid += (
                f' join (select distinct {sql.names([*on, dim])} from {of} where {compared} = {sql.quoted(case)}) '
                f'using ({sql.names(on)})'
            )
            joined.append(dim)
        return grid, dims

    def _labels(self, dim: str) -> str:
        """Every label of *dim* in the cases of this tile, as SQL."""
        named = sql.name(dim)
        of = f'from {sql.table(self.table)}' if self.is_balance and dim == terms.TERM else self.warehouse.labels(dim)
        return (
            f'(select distinct {sql.name(self.compared)}, {named} {of} where {self.in_cases} and {named} is not null)'
        )

    def _where(self, dims: Sequence[str]) -> str:
        """The labels that the tile is of, as SQL."""
        found = []
        for dim in dims:
            named = sql.name(dim)
            if dim in self.at:
                found.append(sql.among(dim, self.at[dim]))
            if dim in self.tile.range:
                first, last = (sql.quoted(str(label)) for label in self.tile.range[dim])
                found.append(f'{named} >= {first}')
                whole = len(last) == len("'2030-01-01'") and last.count('-') == 2
                found.append(f'{named} < {last}::date + interval 1 day' if whole else f'{named} <= {last}')
        return f' where {" and ".join(found)}' if found else ''

    def _count(self, dim: str) -> pl.DataFrame:
        """How many labels of *dim* the tile is of in each case, and how many there are."""
        there = self._labels(dim)
        compared, named = sql.name(self.compared), sql.name(dim)
        kept = f'select distinct {compared}, {named} from {there}{self._where([dim])}'
        return self.warehouse.query_once(
            f'select {compared}, count(k.{named}) as kept, count(*) as every '
            f'from {there} left join ({kept}) as k using ({compared}, {named}) group by {compared}'
        )

    def _rows_at_most(self, case: str, nature: Nature, dims: Sequence[str]) -> int:
        """How many rows *case* has over *dims* if none is left out. Two regions without a line have none to leave out."""
        count, free = 1, list(dims)
        for one, members in nature.members.get(self.table, {}).items():
            if some := [dim for dim in members if dim in free]:
                rows = f'{self._rows(f"source.{one}")}{self._where(members)}'
                listed = f'select distinct {sql.names(some)} from ({rows}) where {sql.among(self.compared, [case])}'
                count *= self.warehouse.query(f'select count(*) as n from ({listed})')['n'][0]
                free = [dim for dim in free if dim not in some]
        return count * prod(
            dict(self._count(dim).select(self.compared, 'kept').iter_rows()).get(case, 0) for dim in free
        )

    def _left_out(self, text: str, columns: list[str]) -> list[str]:
        """Whether a mean is one of fewer than all, or a curve is shorter, because an entry has no row somewhere."""
        dims = [one for one in columns if one not in (self.compared, *self.parts)]
        stepped = any(self.over.get(dim) == 'sum' for dim in self.tile.every)
        if stepped or not any(self.table in one.sparse for one in self.natures):
            return []
        whole = sum(self._rows_at_most(case, one, dims) for case, one in zip(self.cases, self.natures, strict=True))
        found = self.warehouse.query(f'select count(*) as n from ({text})', seconds=SECONDS)['n'][0]
        if found >= whole:
            return []
        if self.sorted:
            return [f'{self._name} has no row at some labels. Those are left out, and the curve is shorter by them.']
        return [f'{self._name} has no row at some labels. Those are left out of the average, and do not count as zero.']

    @property
    def _name(self) -> str:
        return short_name(self.tile.show)

    def _cautions(self) -> list[str]:
        """What makes a sum less than it looks: a number that does not add up, a step cut short, a gap in the data."""
        found, name = [], self.table.removeprefix('source.')
        if note := self.warehouse.shared_note(self.table, self.cases):
            found.append(note)
        models = [self.warehouse.model(case) for case in self.cases]
        if carrying := next((one for one in models if self.table == f'source.{name}' and name in one.carry), None):
            first, variable = carrying.axis['dim'], carrying.carry[name]
            found.append(f'This is what the first {first} starts from. Each later one takes it from {variable}.')
        if self.is_balance and {'max', 'min'} & set(self.over.values()):
            found.append(
                'Each term is at a highest or a lowest of its own, so what is above zero is not what is below it.'
            )
        for dim in self._summed:
            usual = self._usual(dim, self.cases[0]) if self.cases else None
            if usual and usual.aggregation == 'mean' and not self.is_price:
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

    def _description(self, unit: str) -> str:
        """What was done, in the order it was done, what the tile is of, and what that makes of its unit."""
        if not self.cases:
            return ''
        dims = sorted(self.over, key=lambda dim: (dim in self.stepped, self.varying.index(dim)))
        done = [
            f'{words} over {_and([self._extent(dim) for dim in dims if self.over[dim] == aggregation])}'
            for aggregation, words in AGGREGATIONS.items()
            if aggregation in self.over.values()
        ]
        if self.sorted:
            each = f', each for as long as {short_name(self.tile.lasts)} says' if self.tile.lasts else ''
            done.append(f'sorted from the highest, over {_and([self._extent(dim) for dim in self.sorted])}{each}')
        of = [
            f'{dim} {_label(some[0])}'
            for dim, some in self.at.items()
            if len(some) == 1 and dim in self.dims and dim not in self.varying
        ]
        of += [f'{dim} {_label(first)} to {_label(last)}' for dim, (first, last) in self.tile.range.items()]
        clauses = [', then '.join(done), f'at {_and(of)}' if of else '']
        if unit and unit != self.unit:
            clauses.append(f'so {self.unit} become {unit}')
        if fills := sorted({one.filled[self.table] for one in self.natures if self.table in one.filled}):
            clauses.append(
                f'a row that the data leaves out is {_and([f"{fill:g}" for fill in fills])}, as in the model'
            )
        if self.tile.against:
            clauses.append(f'shown is the change from {self.tile.against}')
        return ' '.join(f'{one[0].upper()}{one[1:]}.' for one in clauses if one)

    def _extent(self, dim: str) -> str:
        """*dim* as it is aggregated: how many labels, or which step of them."""
        if parts := [one.rpartition('.')[2] for one, of in self.parts.items() if of == dim]:
            step = f' of each {self.tile.every[dim]}' if dim in self.tile.every else ''
            return f'each {_and([one if step else PARTS[one].words for one in parts])}{step}'
        if dim in self.tile.every:
            every = self.tile.every[dim]
            return f'each {every}' if isinstance(every, str) else f'each {every} of {dim}'
        if dim == self.compared:
            return f'{dim} ({len(self.cases)})'
        counts = self._count(dim).select('kept', 'every').rows()
        if not counts:
            return dim
        kept, every = counts[0]
        return f'{dim} ({kept})' if kept == every else f'{dim} ({kept} of {every})'


def _unknown(what: str, name: str) -> str:
    return f'{what} is not known, because units.yaml has nothing for {name}.'


def _and(words: Sequence[str]) -> str:
    return f'{", ".join(words[:-1])} and {words[-1]}' if len(words) > 1 else ''.join(words)


def _label(label: Any) -> str:
    """A label as a reader writes it, midnight as a date alone."""
    if isinstance(label, datetime | date):
        label = label.isoformat()
    return str(label).removesuffix('T00:00:00').replace('T', ' ')


def counting(table: str, sums: Mapping[str, str], means: Mapping[str, str]) -> str | None:
    """The expression that has each label of an entry count as often as the model counts it.

    Args:
        table: The entry, as ``primal.p``. The terms of a balance have no such expression.
        sums: The dimensions to add up afterwards, each with the parameter to count its labels by. They are still there.
        means: The same for those to average, which the expression does itself.
    """
    schema, _, name = table.partition('.')
    if schema == terms.TERMS:
        return None
    if schema == 'dual':
        text = by = ' / '.join([f'dual({name})', *sums.values()])
    else:
        shown = f'({name})' if schema == EVALUATE else name
        text, by = ' * '.join([*sums.values(), shown]), ' * '.join([*means.values(), *sums.values(), shown])
    return f'{summed(by, means)} / {summed(" * ".join(means.values()), means)}' if means else text


def summed(text: str, dims: Iterable[str]) -> str:
    """The expression that adds *text* up over *dims*."""
    names = ', '.join(dims)
    return f'sum({text}, over={f"[{names}]" if "," in names else names})'
