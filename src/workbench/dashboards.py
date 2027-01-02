"""Dashboards: views and entries of the spec as tables and charts, checked against their columns before anything is solved."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any

import polars as pl
from pydantic import ValidationError

from workbench import aggregate, places, sql, terms
from workbench.project import CHANNELS, PATTERNS, Dashboard, Line, Project, ProjectError, Tile, is_scale, problems_of
from workbench.warehouse import SECONDS, Shapes, Warehouse

#: How many rows a tile may have. More than a page can draw, and a sign that the view should aggregate.
ROWS = 20_000


def check(project: Project, views: Mapping[str, pl.Schema], shapes: Shapes, cases: Collection[str]) -> list[str]:
    """Every tile and filter that names a view, an entry or a column there is none of, or shows what is no expression.

    Args:
        project: The project folder.
        views: The columns of each view that holds to the spec. A tile of
            another view is left alone, because the view is reported already.
        shapes: The columns of every entry and of every expression.
        cases: The cases that a tile can compare the others with.
    """
    problems = []
    for name, dashboard in project.dashboards.items():
        where = f'dashboards/{name}.yaml'
        schemas = [_columns(tile, views, shapes) for tile in dashboard.tiles]
        held = {column for column, pick in dashboard.filters.items() if pick == 'one'}
        for at, (tile, schema) in enumerate(zip(dashboard.tiles, schemas, strict=True)):
            problems += [f'{where}: tiles.{at}: {one}' for one in _problems(project, tile, schema, shapes, held, cases)]
        for column in dashboard.filters:
            if all(isinstance(one, pl.Schema) and column not in one for one in schemas):
                problems.append(f"{where}: filters: none of its tiles has a column '{column}'")
    return problems


def _problems(
    project: Project,
    tile: Tile,
    schema: pl.Schema | str | None,
    shapes: Shapes,
    held: set[str],
    cases: Collection[str],
) -> list[str]:
    """What is wrong with *tile*, whose columns are *schema* as :func:`_columns` has them, where a filter holds *held* at one label."""
    if schema is None:
        return [] if tile.view in project.views else [f'views/{tile.view}.sql does not exist']
    if isinstance(schema, str):
        return [schema]
    if wrong := _unsettled(tile, schema, held, shapes.compared, _entry(tile.lasts, shapes.columns)) or _mismatch(
        tile.explicit, _drawn_columns(tile, schema)
    ):
        return [wrong]
    if tile.against is not None and tile.against not in cases:
        return [f"against: there is no case '{tile.against}'"]
    if wrong := places.missing(project, tile, shapes.model.nature.aliases):
        return [wrong]
    return [wrong for line in tile.lines if (wrong := _line_problem(project, tile, schema, line, shapes, held))]


def _columns(tile: Tile, views: Mapping[str, pl.Schema], shapes: Shapes) -> pl.Schema | str | None:
    """The columns *tile* may name, why there are none, or ``None`` for a view that is not among *views*."""
    if tile.text is not None:
        return pl.Schema()
    if tile.summary:
        return pl.Schema({shapes.compared: pl.String})
    if tile.show is None:
        return views.get(tile.view)
    found = _entry(tile.show, shapes.columns)
    return f'show: {found}' if isinstance(found, str) else found


def _entry(show: str | None, columns: Callable[[str], pl.Schema]) -> pl.Schema | str | None:
    """The *columns* of an entry or an expression, or why there are none."""
    if show is None:
        return None
    try:
        return columns(show)
    except ProjectError as error:
        return str(error)


def _drawn_columns(tile: Tile, schema: Mapping[str, pl.DataType]) -> Mapping[str, pl.DataType]:
    """The columns that *tile* has once it is drawn: those of its entry, the parts of a time, and how long a number lasts."""
    parts = {column: aggregate.PARTS[_part(column)].dtype for column in tile.parts}
    return {**schema, **parts, **({'duration': pl.Float64()} if tile.duration else {})}


def _part(column: str) -> str:
    return column.rpartition('.')[2]


def _mismatch(tile: Tile, schema: Mapping[str, pl.DataType]) -> str | None:
    """The first column *tile* names that it does not have, or that is no number where a number is drawn."""
    for channel in CHANNELS:
        column = getattr(tile, channel)
        if column is not None and column not in schema:
            what = f"views/{tile.view}.sql returns no column '{column}'. It returns" if tile.view else (
                f"{tile.show} has no dimension '{column}'. It has")  # fmt: skip
            return f'{channel}: {what}: {", ".join(name for name in schema if tile.view or name != "value")}'
    if tile.mark == 'table' or schema[value(tile, schema)].is_numeric():
        return None
    needs = {'bar': 'a number as x or y', 'cells': 'a number as color'}.get(tile.mark, 'a number as y')
    return f"a tile with mark '{tile.mark}' needs {needs}, and '{value(tile, schema)}' is text"


def _alternatives(tile: Tile, compared: str) -> str | None:
    """What *tile* makes of the cases as if they were parts of something, or came one after another. They are alternatives."""
    if compared in (tile.duration or []):
        return f'duration: one {compared} is an alternative to another, so none lasts longer than another'
    if tile.over.get(compared) == 'sum':
        return f'over: one {compared} is an alternative to another, so they do not add up'
    if tile.duration and compared in tile.over:
        return f"over: a duration curve is of one {compared}. Name '{compared}' as color or facet, or hold it with 'at'"
    if tile.against and compared in tile.over:
        return f"over: 'against' compares each {compared} with another, so they cannot be aggregated first"
    if tile.against and _as_list(tile.at.get(compared)) == [tile.against]:
        return f"at: '{tile.against}' is held 'against' itself. Name another one"
    if tile.to and compared in (tile.x, tile.to):
        return f'to: nothing runs from one {compared} to another. Give each a chart of its own with facet'
    if tile.mark == 'map' and tile.color == compared:
        return (
            f'color: a pie has the parts of a whole, and no {compared} is part of another. Give each a map with facet'
        )
    if tile.pattern == compared and tile.mark in ('bar', 'area') and compared not in (tile.x, tile.facet):
        what, instead = {
            'bar': ('bars', 'Put them side by side with mark: grouped'),
            'area': ('areas', 'Draw lines instead'),
        }[tile.mark]
        return (
            f'pattern: {what} are stacked, and one {compared} is an alternative to another. '
            f'{instead}, or give each {compared} a chart with facet'
        )
    return None


def _unsettled(
    tile: Tile,
    schema: Mapping[str, pl.DataType],
    held: set[str],
    compared: str,
    lasts: Mapping[str, pl.DataType] | str | None = None,
) -> str | None:
    """What *tile* says of a dimension that the entry does not have or that is of another kind, or the first it leaves open.

    Adding a dimension up unasked draws a number nobody meant, so it is refused.

    Args:
        tile: A tile of an entry. One of a view has nothing to settle.
        schema: The entry's columns.
        held: What a filter holds at one label.
        compared: The dimension that is compared, or ``run``.
        lasts: The columns of what says how long a number of a duration curve lasts, or why there are none.
    """
    if tile.show is None:
        return None
    dims = _dims(schema)
    duration = tile.duration or []
    for key, named in (
        ('at', tile.at), ('range', tile.range), ('every', tile.every), ('over', tile.over), ('duration', duration),
    ):  # fmt: skip
        if wrong := [column for column in named if column not in dims]:
            return f"{key}: {tile.show} has no dimension '{wrong[0]}'. It has: {', '.join(dims)}"
    if wrong := _alternatives(tile, compared):
        return wrong
    if tile.show.startswith('terms.') and terms.TERM in tile.over:
        return (
            f'over: all the terms of {tile.show.removeprefix("terms.")} come to nothing together. '
            f"Draw them, as with color: {terms.TERM}, or hold one with 'at'"
        )
    if wrong := _wrong_scale(tile, schema):
        return wrong
    if duration and 'duration' in schema:
        return f"{tile.show} has a dimension 'duration' of its own, which a curve over how long cannot have beside it"
    if isinstance(lasts, str):
        return f'lasts: {lasts}'
    if wrong := [dim for dim in _dims(lasts or {}) if dim not in dims]:
        return f"lasts: {tile.lasts} has a dimension '{wrong[0]}', and {tile.show} has none"
    if wrong := [dim for dim in duration if dim not in (lasts or {}) and not is_scale(schema[dim])]:
        return (
            f"duration: the labels of '{wrong[0]}' are names, and nothing says how long one lasts. "
            "Say so with 'lasts', as a parameter that has it, or aggregate it with 'over'"
        )
    if wrong := _wrong_part(tile, schema):
        return wrong
    if loose := _loose(tile, dims, held):
        return (
            f"nothing says what to do with '{loose[0]}'. "
            "Draw it as x, color or facet, hold it at one label with 'at', or add it up with 'over'"
        )
    return None


def _loose(tile: Tile, dims: Sequence[str], held: set[str]) -> list[str]:
    """Which of *dims* are on no channel of *tile*, at no one label and not aggregated."""
    one = held | {column for column, kept in tile.at.items() if len(_as_list(kept)) == 1}
    shown = {*tile.channels, *(tile.duration or []), *tile.parts.values()} | tile.over.keys()
    return [column for column in dims if column not in shown | one]


def _line_tile(tile: Tile, line: Line, schema: Mapping[str, pl.DataType] | str, held: set[str], compared: str) -> Tile:
    """*line* over *tile* as a tile of its own, which has one number at each place across a panel.

    Args:
        tile: The tile that the line is drawn over.
        line: One of its lines.
        schema: The columns of the entry of the line, or why there are none.
        held: What a filter holds at one label.
        compared: The dimension that is compared, or ``run``.

    Raises:
        ProjectError: What the line says of a dimension that its entry does not have, or the first it leaves open.
    """
    if isinstance(schema, str):
        raise ProjectError(f'lines: {schema}')
    dims = _dims(schema)
    try:
        one = tile.under(line, dims)
    except ValidationError as error:
        raise ProjectError(f'lines: {line.name}: {problems_of(error)[0]}') from error
    held = held - one.at.keys()
    if loose := _loose(one, dims, held):
        aggregation = 'mean' if loose[0] == compared else 'sum'
        raise ProjectError(
            f"lines: nothing says what {line.name} does with '{loose[0]}', and a line has one number at each place. "
            f"Aggregate it, as {{show: {line.show}, over: {{{loose[0]}: {aggregation}}}}}, or hold it at one label with 'at'"
        )
    if wrong := _unsettled(one, schema, held, compared):
        raise ProjectError(f'lines: {line.name}: {wrong}')
    return one


def _line_problem(
    project: Project, tile: Tile, schema: Mapping[str, pl.DataType], line: Line, shapes: Shapes, held: set[str]
) -> str | None:
    """What keeps *line* from being drawn over *tile*, as far as that is known before anything is solved."""
    found = _entry(line.show, shapes.columns)
    try:
        one = _line_tile(tile, line, found, held, shapes.compared)
    except ProjectError as error:
        return str(error)
    unit, other = _unit(tile, schema, shapes, project), _unit(one, found, shapes, project)
    return _other_unit(tile, line, unit, other) if unit and other and unit != other else None


def _other_unit(tile: Tile, line: Line, unit: str, other: str) -> str:
    return (
        f'lines: {line.name} is in {other} and {tile.show} in {unit}, and a chart has one axis. '
        'Give it a tile of its own'
    )


def _unit(tile: Tile, schema: Mapping[str, pl.DataType], shapes: Shapes, project: Project) -> str | None:
    """What *tile* is in, where that is what its entry is in: a sum over a time makes something else of it."""
    if any(one == 'sum' and is_scale(schema[dim]) for dim, one in tile.over.items()):
        return None
    return shapes.unit(tile.show, project.units)


def _wrong_part(tile: Tile, schema: Mapping[str, pl.DataType]) -> str | None:
    """A channel that names a part of what is no time, or a part that a time has not."""
    for channel in CHANNELS:
        column = getattr(tile, channel)
        if (dim := tile.parts.get(column)) is None:
            continue
        if dim not in schema:
            return f"{channel}: {tile.show} has no dimension '{column}'. It has: {', '.join(_dims(schema))}"
        if _part(column) not in aggregate.PARTS:
            return f"{channel}: '{dim}' has no part '{_part(column)}'. It has: {', '.join(aggregate.PARTS)}"
        if not schema[dim].is_temporal():
            return f"{channel}: '{dim}' is no time, so it has no {_part(column)}"
    return None


def _dims(schema: Mapping[str, pl.DataType]) -> list[str]:
    return [column for column in schema if column != 'value']


def _wrong_scale(tile: Tile, schema: Mapping[str, pl.DataType]) -> str | None:
    """A range or a step that the labels of its dimension are of no kind for."""
    for column in [*tile.range, *tile.every]:
        if not is_scale(schema[column]):
            key = 'range' if column in tile.range else 'every'
            return f"{key}: the labels of '{column}' are names, in no order of size. Keep some of them with 'at'"
    for column, every in tile.every.items():
        if schema[column].is_numeric() and isinstance(every, str):
            return f"every: '{column}' is a number and no time. Say how many go together, as {{{column}: 24}}"
        if schema[column].is_temporal() and not isinstance(every, str):
            return f"every: '{column}' is a time. Say which step of it, as {{{column}: day}}"
    for column, ends in tile.range.items():
        kind = 'a number' if schema[column].is_numeric() else 'a date, as 2030-06-01'
        if wrong := [end for end in ends if not (_is_time if schema[column].is_temporal() else _is_number)(end)]:
            return f"range: '{wrong[0]}' is not {kind}, which the labels of '{column}' are"
    return None


def _is_number(label: Any) -> bool:
    return isinstance(label, int | float) and not isinstance(label, bool)


def _is_time(label: Any) -> bool:
    try:
        return bool(datetime.fromisoformat(label))
    except (TypeError, ValueError):
        return False


def _as_list(kept: Any) -> list[Any]:
    return kept if isinstance(kept, list) else [kept]


def value(tile: Tile, schema: Mapping[str, pl.DataType]) -> str:
    """The column a chart draws as length, height or colour. A bar lies on its side where ``y`` is no number."""
    if tile.mark == 'cells':
        return tile.color
    return tile.x if tile.mark in ('bar', 'grouped') and not schema[tile.y].is_numeric() else tile.y


def read(project: Project, name: str, chosen: Mapping[str, Sequence[str]], *, runs: Path) -> dict[str, Any]:
    """A dashboard with its rows.

    Args:
        project: The project folder.
        name: A file under ``dashboards/``, by name.
        chosen: The labels to keep of each column the dashboard filters by, as
            text. A filter left out keeps all of ``many`` and the first of ``one``.
        runs: The folder of runs.

    Returns:
        The dashboard, its ``filters`` with the labels there are and the ones
        that were ``chosen``, ``labels`` with every label of each column that is
        no measure, in the order a chart lays them out, and ``tiles``, each with
        its ``rows`` and its ``colors``, as
        :meth:`workbench.palette.Palette.of_tile` has them, or the ``problem``
        that kept it from having any. A summary and a text have neither. A tile
        of an entry also has what :class:`workbench.aggregate.Drawn` says of its
        numbers, and the same of each of its ``lines`` as ``drawn_lines``, each
        with its ``name``.

    Raises:
        ProjectError: No dashboard by that name, or no run to read.
    """
    if name not in project.dashboards:
        raise ProjectError(f'dashboards/{name}.yaml does not exist. There are: {", ".join(project.dashboards)}')
    dashboard = project.dashboards[name]
    reader = Reader(Warehouse(project, runs), dashboard)
    filters = reader.filters(chosen)
    tiles = [reader.draw(tile, filters) for tile in dashboard.tiles]
    return dashboard.model_dump() | {'filters': filters, 'tiles': tiles, 'labels': reader.drawn_labels}


def draw(warehouse: Warehouse, tile: Tile) -> dict[str, Any]:
    """One tile on its own, as :func:`read` returns it, with the ``labels`` it is drawn by."""
    reader = Reader(warehouse, Dashboard(title=tile.title, tiles=[tile]))
    return reader.draw(tile, []) | {'labels': reader.drawn_labels}


class Reader:
    """Reads the tiles of a dashboard over the runs as they are now.

    Attributes:
        labels: Every label of each column that a filter or a chart reads as labels, in order, by which it has its colour.
        drawn_labels: Those of a chart.
    """

    def __init__(self, warehouse: Warehouse, dashboard: Dashboard) -> None:
        self.warehouse, self.dashboard = warehouse, dashboard
        self.tiles = [tile for tile in dashboard.tiles if tile.text is None]
        self.schemas = {(tile.view, tile.show): self._schema(tile) for tile in self.tiles}
        others = [one for tile in self.tiles for one in (tile.lasts, *(line.show for line in tile.lines)) if one]
        self.schemas |= {(None, show): self._schema(Tile(title=show, show=show)) for show in others}
        self.terms = {
            show: warehouse.terms(show.removeprefix('terms.'))
            for (_, show), schema in self.schemas.items()
            if (show or '').startswith('terms.') and not isinstance(schema, str)
        }
        drawn = self._label_columns()
        self.present = {column: self._present(column) for column in {**dashboard.filters, **drawn}}
        self.labels = {column: in_order(warehouse, column, present) for column, present in self.present.items()}
        if self.terms and terms.TERM in self.labels:
            names = [one.name for some in self.terms.values() for one in some]
            self.labels[terms.TERM] = list(dict.fromkeys([*names, *self.labels[terms.TERM]]))
        self.drawn_labels = {column: self.labels[column] for column in drawn}

    def columns(self, tile: Tile) -> pl.Schema | str:
        """The columns that *tile*, which is no text, may name, or why there are none."""
        return self.schemas[tile.view, tile.show]

    def _schema(self, tile: Tile) -> pl.Schema | str:
        """The columns *tile* may name, or why there are none."""
        if tile.summary:
            return pl.Schema({self.warehouse.compared: pl.String})
        try:
            if tile.show is None:
                return self.warehouse.query(f'from {sql.name(tile.view)}', limit=0).schema
            return _entry(tile.show, lambda show: self.warehouse.columns(self.warehouse.table(show)))
        except ProjectError as error:
            return str(error)

    def _present(self, column: str) -> list[Any]:
        """Every label of *column* that a tile has, whatever a filter keeps, sorted.

        An entry has those of its dimension, which a run keeps beside the
        millions of rows that would have to be read for them otherwise.
        """
        found = set()
        for (view, show), schema in self.schemas.items():
            if show in self.terms and column == terms.TERM:
                found |= {one.name for one in self.terms[show]}
            elif not isinstance(schema, str) and column in schema:
                rows = self.warehouse.query(
                    f'select distinct {sql.name(column)} as label {self._from(view, column)}', seconds=SECONDS
                )
                found |= set(rows['label'].drop_nulls())
        return sorted(found)

    def _from(self, view: str | None, column: str) -> str:
        """Where the labels of a *column* are, as SQL: in the view that has it, or beside the entries."""
        if view or column == self.warehouse.compared:
            return f'from {sql.name(view or "cases")}'
        return self.warehouse.labels(column)

    def _label_columns(self) -> dict[str, None]:
        """Every column a chart reads as labels: all but the number it draws, and a scale such as a time."""
        found = {}
        for tile in self.tiles:
            schema = self.columns(tile)
            if not (isinstance(schema, str) or _mismatch(tile.explicit, _drawn_columns(tile, schema))):
                found |= dict.fromkeys(_label_columns(tile.explicit, _drawn_columns(tile, schema)))
        return found

    def filters(self, chosen: Mapping[str, Sequence[str]]) -> list[dict[str, Any]]:
        """Each filter of the dashboard with the labels there are, and those that are kept of the ones *chosen*."""
        return [self._filter(column, pick, chosen.get(column, [])) for column, pick in self.dashboard.filters.items()]

    def _filter(self, column: str, pick: str, chosen: Sequence[str]) -> dict[str, Any]:
        options = [label for label in self.labels[column] if label in self.present[column]]
        kept = [option for option in options if str(option) in chosen]
        if pick == 'one':
            kept = (kept or options)[:1]
        return {'column': column, 'pick': pick, 'options': options, 'chosen': kept or options}

    def draw(self, tile: Tile, filters: list[dict[str, Any]]) -> dict[str, Any]:
        """*tile* with its rows, or with the problem that keeps it from having any."""
        try:
            return tile.model_dump() | self._rows(tile, filters)
        except ProjectError as error:
            return tile.model_dump() | {'problem': str(error)}

    def _rows(self, tile: Tile, filters: list[dict[str, Any]]) -> dict[str, Any]:
        if tile.summary or tile.text is not None:
            return {}
        schema = self.columns(tile)
        if isinstance(schema, str):
            raise ProjectError(schema)
        chosen = _chosen(filters, schema)
        held = {column for column, labels in chosen.items() if len(labels) == 1 and column not in tile.at}
        lasts = self.schemas.get((None, tile.lasts)) if tile.lasts else None
        if wrong := _unsettled(tile, schema, held, self.warehouse.compared, lasts):
            raise ProjectError(wrong)
        if tile.show is None:
            found = {'rows': self.warehouse.query(_select(tile, chosen), limit=ROWS + 1, seconds=SECONDS)}
        else:
            drawn = aggregate.draw(self.warehouse, tile, chosen, ROWS + 1)
            found = {**vars(drawn)}
            if tile.lines:
                found['drawn_lines'] = [self._draw_line(tile, line, drawn, filters) for line in tile.lines]
        found |= places.of_tile(self.warehouse.project, tile, self.warehouse.aliases)
        if wrong := problem(tile.explicit, found['rows']):
            raise ProjectError(wrong)
        return found | {'colors': self._colors(tile, found['rows'])}

    def _colors(self, tile: Tile, rows: pl.DataFrame) -> list[tuple[Any, str]]:
        """Each label with a colour in *tile*, and that colour."""
        palette = self.warehouse.palette
        if tile.show in self.terms and tile.color == terms.TERM:
            return [(name, one) for name, one in palette.of_terms(self.terms[tile.show]).items() if one]
        return palette.of_tile(tile, self.labels, rows)

    def _draw_line(
        self, tile: Tile, line: Line, chart: aggregate.Drawn, filters: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """The rows of *line* over *tile*, with what was done to them where that is not what the *chart* says of its own.

        Or the problem that keeps it from having any, such as another unit,
        for which there is no axis. The chart stays without it.
        """
        schema = self.schemas[None, line.show]
        chosen = {} if isinstance(schema, str) else _chosen(filters, schema)
        held = {column for column, labels in chosen.items() if len(labels) == 1}
        try:
            one = _line_tile(tile, line, schema, held, self.warehouse.compared)
            found = aggregate.draw(self.warehouse, one, chosen, ROWS + 1)
            if found.derived_unit and chart.derived_unit and found.derived_unit != chart.derived_unit:
                raise ProjectError(_other_unit(tile, line, chart.derived_unit, found.derived_unit))
            if found.rows.height > ROWS:
                raise ProjectError(f"lines: {line.name} has more than {ROWS:,} rows. Take fewer steps with 'every'")
        except ProjectError as error:
            return {'name': line.name, 'problem': str(error)}
        notes = [note for note in found.notes if note not in chart.notes]
        if not (found.derived_unit and chart.derived_unit):
            notes.append(f'Whether it is in what {tile.show} is in is not known, because units.yaml does not say.')
        if found.rows.is_empty():
            notes.append('It has no row for this selection, so it is not drawn.')
        aggregation = '' if found.aggregation == chart.aggregation else found.aggregation
        return {'name': line.name, 'rows': found.rows, 'aggregation': aggregation, 'notes': notes}


def _chosen(filters: list[dict[str, Any]], schema: Mapping[str, pl.DataType]) -> dict[str, list[Any]]:
    """The labels that the *filters* keep of each column that *schema* has."""
    return {one['column']: one['chosen'] for one in filters if one['column'] in schema}


def _select(tile: Tile, chosen: Mapping[str, list[Any]]) -> str:
    """The rows of a view that have the *chosen* labels, as SQL."""
    where = ' and '.join(sql.among(column, labels) for column, labels in chosen.items())
    return f'from {sql.name(tile.view)}' + (f' where {where}' if where else '')


def problem(tile: Tile, rows: pl.DataFrame) -> str | None:
    """Why *tile* cannot draw *rows*: too many, a column that is not there, or several numbers drawn as one.

    Five cases stacked into one bar look like one case that costs five
    times as much, so rows that no channel tells apart are refused.
    """
    if rows.height > ROWS:
        rewrite = (
            "Take fewer steps with 'every', a part of them with 'range', or aggregate a dimension with 'over'"
            if tile.show else 'Aggregate or filter them in the query'
        )  # fmt: skip
        return f'There are more than {ROWS:,} rows. {rewrite}'
    if (mismatch := _mismatch(tile, rows.schema)) or tile.mark == 'table':
        return mismatch
    if tile.pattern is not None and (many := rows[tile.pattern].n_unique()) > PATTERNS:
        return (
            f"pattern: '{tile.pattern}' has {many} labels here, and no more than {PATTERNS} patterns can be told apart. "
            'Name it as color or facet, or keep fewer of them'
        )
    drawn = value(tile, rows.schema)
    keys = [column for column in dict.fromkeys(tile.channels) if column != drawn]
    repeated = rows.select(keys).filter(rows.select(keys).is_duplicated()).sort(keys)
    if repeated.is_empty():
        return _circle(tile, rows) if tile.mark == 'sankey' and tile.view is not None else None
    at = ', '.join(f'{column} {repeated[column][0]}' for column in keys)
    return (
        f'There are several rows for {at}. '
        'Name the column that tells them apart as color or facet, or let a filter pick one of it'
    )


def _circle(tile: Tile, rows: pl.DataFrame) -> str | None:
    """Why the chain that *rows* make has no first and no last name to put on the left and on the right."""
    some = rows.filter(pl.col(tile.y) > 0, pl.col(tile.y).is_finite())
    for _, panel in some.group_by(tile.facet, maintain_order=True) if tile.facet else [(None, some)]:
        before: dict[Any, set[Any]] = {}
        for one, other in panel.select(tile.x, tile.to).iter_rows():
            before.setdefault(other, set()).add(one)
        try:
            TopologicalSorter(before).prepare()
        except CycleError as error:
            return (
                f'The rows run in a circle, from {" to ".join(map(str, error.args[1]))}. '
                'Give a name that both sends and gets another one on either side in the query'
            )
    return None


def labels(warehouse: Warehouse, tile: Tile, rows: pl.DataFrame) -> dict[str, list[Any]]:
    """Every label of each column *tile* reads as labels, as `read` orders them, for *rows* it can draw."""
    present = {one: rows[one].drop_nulls().unique().sort().to_list() for one in _label_columns(tile, rows.schema)}
    return {column: in_order(warehouse, column, some) for column, some in present.items()}


def _label_columns(tile: Tile, schema: Mapping[str, pl.DataType]) -> list[str]:
    """Every column of a chart that is read as labels: all but the number it draws, and a scale such as a time."""
    if tile.mark == 'table':
        return [column for column in (tile.x, tile.color, tile.facet) if column is not None]
    named = [column for column in tile.channels if column != value(tile, schema)]
    return [column for column in named if not (schema[column].is_float() or schema[column].is_temporal())]


def in_order(warehouse: Warehouse, column: str, present: list[Any]) -> list[Any]:
    """*present* in the column's own order: the cases' as every page has them, a dimension's source, or as they are.

    A label no row has is in it too, so that a chart gives the others the same
    colours once it is there.
    """
    if column == warehouse.compared:
        known = warehouse.order
    elif (part := _part(column)) != column and part in aggregate.PARTS:
        known = list(aggregate.PARTS[part].labels)
    else:
        try:
            rows = warehouse.query(f'select {sql.name(column)} as label from source.{sql.name(column)}')
            known = rows['label'].unique(maintain_order=True).to_list()
        except ProjectError:
            known = []
    return known + [label for label in present if label not in known]
