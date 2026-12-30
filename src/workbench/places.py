"""Where the labels of a dimension are, for a map: one query for each, over the raw tables.

``places/<column>.sql`` returns a row per label: the column itself, and ``lon``
and ``lat`` in degrees. A solve never sees it, so a place that is corrected
leaves every run as it is.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from workbench import bindings, sql
from workbench.project import Project, ProjectError, Tile

#: What is wrong with a map of a column that has no such query.
NOWHERE = 'places/{0}.sql does not exist, so nothing says where each {0} is'


def files(project: Project) -> dict[str, Path]:
    """The query for the places of each column that has one."""
    return bindings.by_name(project.root / 'places', ['.sql'])


def missing(project: Project, tile: Tile, aliases: Mapping[str, str]) -> str | None:
    """What keeps *tile* from being a map: the first of its columns that has no places."""
    known = files(project)
    for channel in ('x', 'to'):
        column = getattr(tile, channel)
        if tile.mark == 'map' and column is not None and (name := _of(column, known, aliases)) not in known:
            return f'{channel}: {NOWHERE.format(name)}'
    return None


def _of(column: str, known: Mapping[str, Path], aliases: Mapping[str, str]) -> str:
    """The query that has the places of *column*: its own, or that of the dimension whose labels it takes."""
    return column if column in known else aliases.get(column, column)


def drawn(project: Project, tile: Tile, aliases: Mapping[str, str]) -> dict[str, Any]:
    """The places that *tile* needs, if it is a map: for each of its columns the ``file`` and where each label is ``at``.

    Raises:
        ProjectError: There is no query for one, or it returns something else.
    """
    if tile.mark != 'map':
        return {}
    names = {column: _of(column, files(project), aliases) for column in (tile.x, tile.to) if column is not None}
    return {
        'places': {column: {'file': f'places/{name}.sql', 'at': read(project, name)} for column, name in names.items()}
    }


def check(project: Project) -> list[str]:
    """Every query that returns no places."""
    problems = []
    for column in files(project):
        try:
            read(project, column)
        except ProjectError as error:
            problems += error.problems
    return problems


def read(project: Project, column: str) -> dict[str, tuple[float, float]]:
    """The longitude and the latitude of each label of *column*, by the label as text.

    Raises:
        ProjectError: There is no query for it, or it returns something else.
    """
    where = f'places/{column}.sql'
    if column not in (known := files(project)):
        raise ProjectError(NOWHERE.format(column))
    con = bindings.raw(project)
    try:
        rows = con.sql(sql.statement(con, known[column].read_text(encoding='utf-8'))).pl()
    except duckdb.Error as error:
        raise ProjectError(f'{where}: {str(error).splitlines()[0]}') from error
    if wrong := _wrong(rows, column):
        raise ProjectError(f'{where}: {wrong}')
    degrees = rows.select(column, pl.col('lon', 'lat').cast(pl.Float64))
    return {str(label): (lon, lat) for label, lon, lat in degrees.iter_rows()}


def _wrong(rows: pl.DataFrame, column: str) -> str | None:
    """What keeps *rows* from being one place on the globe for each label."""
    if set(rows.columns) != {column, 'lon', 'lat'}:
        return f'returns the columns {", ".join(rows.columns)}. It has to return {column}, lon, lat'
    if text := [name for name in ('lon', 'lat') if not rows[name].dtype.is_numeric()]:
        return f"column '{text[0]}' is {rows[text[0]].dtype}, and has to be a number"
    if (twice := rows.filter(pl.col(column).is_duplicated())).height:
        return f"'{twice[column][0]}' is in more than one place"
    on = pl.col('lon').is_between(-180, 180) & pl.col('lat').is_between(-90, 90)
    if (off := rows.filter(~on.fill_null(False))).height:
        label, lon, lat = off.select(column, 'lon', 'lat').row(0)
        return f"'{label}' is at lon {lon} and lat {lat}, which are no degrees of longitude and latitude"
    return None
