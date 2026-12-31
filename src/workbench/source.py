"""The ``sources`` of a solve, one per name that the spec declares, as specsolve takes them.

Each is a file under ``sources/`` with that name. A table, ``.csv`` or
``.parquet``, is the source as it is. ``<name>.sql`` is a query that makes it
from ``raw.<table>``, and ``<name>.py`` a function ``<name>(raw)`` that returns
a polars table. The spec is the contract for all of them: a parameter's source
has its dimensions and ``value``, a dimension's its labels in order.
:meth:`Sources.check` holds every source to that and computes no rows;
:meth:`Sources.resolve` computes them.

SQL runs in a DuckDB that reads ``data/`` and nothing else. Python can do
anything, so it is for the few sources SQL cannot write, and for committed
files only.
"""

from __future__ import annotations

import functools
import re
import runpy
from collections.abc import Collection, Iterable, Mapping, Sequence
from itertools import groupby
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import polars.selectors as cs
from mathspec.spec import Spec

from workbench import sql
from workbench.project import Project, ProjectError

#: How a source is made, where it is no table as it stands.
MADE = ('.sql', '.py')
#: How SQL and polars each read a table. Polars takes a CSV column's type from
#: the first 10,000 rows, which is a year of hours.
READERS = {
    '.csv': ('read_csv', functools.partial(pl.scan_csv, infer_schema_length=10_000, try_parse_dates=True)),
    '.parquet': ('read_parquet', pl.scan_parquet),
}

#: How many labels a message lists.
SHOWN = 12
#: A day, as it begins every time in it.
DAY = re.compile(r'\d{4}-\d\d-\d\d')
#: The polars type a source's column gets, by the dtype the spec declares.
TYPES = {'float': pl.Float64, 'int': pl.Int64, 'str': pl.String, 'bool': pl.Boolean, 'datetime': pl.Datetime('us')}


def labels(spec: Spec, dims: Iterable[str]) -> dict[str, str]:
    """The columns that a label of each of *dims* is, with their dtypes: one, or one per member where it has members."""
    dimensions = spec.program.dimensions
    return {one: dimensions[one].dtype for dim in dims for one in dimensions[dim].over or (dim,)}


def columns(spec: Spec) -> dict[str, dict[str, str]]:
    """What each source holds: a dtype per column, by the name the spec declares, a mapping's being ``subject.mapping``.

    An alias takes the labels of its dimension, and has no source.
    """
    dimensions = spec.program.dimensions
    return {
        **{name: labels(spec, [name]) for name, dimension in dimensions.items() if not dimension.alias},
        **{
            f'{subject}.{name}': labels(spec, [subject]) | {name: dimensions[mapping.dim].dtype}
            for subject, mappings in spec.mappings.items()
            for name, mapping in mappings.items()
        },
        **{name: labels(spec, p.dims) | {'value': p.dtype} for name, p in spec.parameters.items()},
    }


def sliced(sweep: Mapping[str, Any] | None) -> str | None:
    """The dimension that *sweep* cuts the sources by and the spec does not declare, such as the year."""
    return sweep['dim'] if sweep and sweep.get('each') == 'label' else None


class Sources:
    """The sources of a project, over the raw tables.

    Attributes:
        schemas: The columns of each source :meth:`check` found nothing wrong with.
    """

    def __init__(self, project: Project) -> None:
        self.project, self.spec = project, project.spec
        self.files, self.slices = files(project), sliced(project.solving.over)
        self.schemas: dict[str, pl.Schema] = {}
        self._con = raw(project)

    def check(self, some: Collection[str] | None = None) -> list[str]:
        """Every problem in the sources that the spec needs, or in *some* of them."""
        problems = []
        for name, needed in self._needed(some).items():
            if name not in self.files:
                problems.append(f"sources/ has no '{name}', and spec.yaml declares it")
                continue
            where = f'sources/{self.files[name].name}'
            try:
                found = self._frame(name, 'limit 0').collect_schema()
            except Exception as error:  # a source is the user's code, and may raise anything
                problems.append(f'{where}: {str(error).splitlines()[0]}')
                continue
            if mismatch := _mismatch(found, needed, self.slices):
                problems.append(f'{where}: {mismatch}')
            else:
                self.schemas[name] = found
        return problems

    def _needed(self, some: Collection[str] | None) -> dict[str, dict[str, str]]:
        return {name: one for name, one in columns(self.spec).items() if some is None or name in some}

    def resolve(self, some: Collection[str] | None = None) -> dict[str, pl.DataFrame]:
        """The sources of the spec, or *some* of them: every one computed, in its columns and types.

        A parameter's rows are sorted by their labels, so the same rows give
        the same table whatever order a query returned them in. A dimension's
        rows keep their order, which is the order of its labels.

        Raises:
            ProjectError: Every problem :meth:`check` finds, or the first
                source that fails on its rows, such as a text cast to a number.
        """
        if problems := self.check(some):
            raise ProjectError(*problems)
        sources = {}
        for name, needed in self._needed(some).items():
            kept = [self.slices] * (self.slices in self.schemas[name]) + list(needed)
            labels = [column for column in kept if column != 'value']
            ordered = name in self.spec.dimensions or not labels
            try:
                table = self._frame(name).select(kept).with_columns(pl.col(c).cast(TYPES[t]) for c, t in needed.items())
                sources[name] = (table if ordered else table.sort(labels)).collect()
            except Exception as error:  # a source is the user's code, and may raise anything
                raise ProjectError(f'sources/{self.files[name].name}: {str(error).splitlines()[0]}') from error
        return sources

    def _frame(self, name: str, limit: str = '') -> pl.LazyFrame:
        """The source of *name*. SQL is computed here, up to *limit*, and polars when it is collected."""
        match self.files[name].suffix:
            case '.sql':
                return self._sql(name, limit)
            case '.py':
                return self._python(name)
            case _:
                return self._table(name)

    def _table(self, name: str) -> pl.LazyFrame:
        """The table of *name*. A label that the spec has as a text is one, though a CSV file may have it look like a number."""
        file, needed = self.files[name], columns(self.spec)[name]
        texts = {column: pl.String for column, dtype in needed.items() if dtype == 'str'}
        typed = {'schema_overrides': texts} if file.suffix == '.csv' else {}
        return READERS[file.suffix][1](file, **typed).unnest(cs.struct())

    def _sql(self, name: str, limit: str) -> pl.LazyFrame:
        query = sql.statement(self._con, self.files[name].read_text())
        if name in self.spec.dimensions and not re.search(r'\border\s+by\b', query, re.IGNORECASE):
            raise duckdb.InvalidInputException(
                "The rows of a dimension are its labels in order, so the query needs an 'order by'"
            )
        return self._con.sql(f'select * from (\n{query}\n) {limit}').pl().lazy()

    def _python(self, name: str) -> pl.LazyFrame:
        data = by_name(self.project.root / 'data', READERS)
        raw = {table: READERS[file.suffix][1](file) for table, file in data.items()}
        function = runpy.run_path(str(self.files[name]))[name.replace('.', '_')]
        return function(raw).lazy()


def order(spec: Spec, sources: Mapping[str, pl.DataFrame], dim: str) -> list[str] | None:
    """The labels of *dim* in *sources*, in order and as text, or ``None`` where nothing has such a column.

    A dimension that the spec does not declare, such as the one a sweep goes
    along, has no table of its own, so its labels are those that any has.
    """
    if (one := spec.dimensions.get(dim)) and one.alias:
        dim = one.alias
    if dim in sources and dim in sources[dim].columns:
        return told(sources[dim][dim]).to_list()
    found = [table[dim].unique() for table in sources.values() if dim in table.columns]
    return told(pl.concat(found).unique().sort()).to_list() if found else None


def told(labels: pl.Series) -> pl.Series:
    """*labels* as a person types them, so a time without the microseconds that it does not have."""
    text = labels.cast(pl.String)
    return text.str.strip_suffix('.000000') if labels.dtype.is_temporal() else text


def cut(
    spec: Spec, sources: Mapping[str, pl.DataFrame], select: Mapping[str, Sequence[str]]
) -> dict[str, pl.DataFrame]:
    """The *sources* at the labels that *select* names of a dimension, as :func:`picked` reads them, and at all of any other.

    Every table with a column of that dimension is cut, those of an alias of
    it included, and any other is left as it is.

    Raises:
        ProjectError: As :func:`picked`.
    """
    found = dict(sources)
    for dim, some in select.items():
        labels = picked(spec, sources, dim, some)
        named = [dim, *(name for name, one in spec.dimensions.items() if one.alias == dim)]
        for name, table in found.items():
            kept = [told(table[one]).is_in(labels) for one in named if one in table.columns]
            found[name] = table.filter(*kept) if kept else table
    return found


def picked(spec: Spec, sources: Mapping[str, pl.DataFrame], dim: str, some: Iterable[str]) -> list[str]:
    """The labels of *dim* that *some* name, in order: each one label, or all from one to another as ``<first>..<last>``.

    A day names every time in it, so ``2030-01-01..2030-01-07`` is a week of hours.

    Raises:
        ProjectError: A dimension or a label that there is none of, or a last one before the first.
    """
    if (known := order(spec, sources, dim)) is None:
        there = [name for name, one in spec.dimensions.items() if not one.alias and not one.over]
        raise ProjectError(f"There is no dimension '{dim}' to select from. There are: {', '.join(there)}")
    at, found = {label: n for n, label in enumerate(known)}, set[int]()

    def named(text: str) -> list[int]:
        if text in at:
            return [at[text]]
        if DAY.fullmatch(text) and (day := [n for label, n in at.items() if label.startswith(f'{text} ')]):
            return day
        listed = ', '.join(known[:SHOWN]) + (f' and {len(known) - SHOWN} more' if len(known) > SHOWN else '')
        raise ProjectError(f"There is no {dim} '{text}'. There are: {listed}")

    for one in some:
        ends = [named(text) for text in ([one] if one in at else one.split('..', 1))]
        if ends[-1][-1] < ends[0][0]:
            raise ProjectError(f'{dim}={one} ends before it begins')
        found.update(range(ends[0][0], ends[-1][-1] + 1))
    return [known[n] for n in sorted(found)]


def shortened(spec: Spec, sources: Mapping[str, pl.DataFrame], dim: str, some: Iterable[str]) -> list[str]:
    """What *some* name of *dim*, in the one way that it is written down.

    Three neighbours or more in an ordered dimension are ``<first>..<last>``,
    by their days where they are all the times of whole days.

    Raises:
        ProjectError: As :func:`picked`.
    """
    labels = picked(spec, sources, dim, some)
    if not (one := spec.program.dimensions.get(dim)) or not one.ordered:
        return labels
    known = order(spec, sources, dim) or []
    at, found = {label: n for n, label in enumerate(known)}, []
    for _, group in groupby(enumerate(labels), key=lambda one: at[one[1]] - one[0]):
        stretch = [label for _, label in group]
        first, last = at[stretch[0]], at[stretch[-1]]
        days = [label.partition(' ')[0] for label in (stretch[0], stretch[-1])]
        beside = [*known[max(first - 1, 0) : first], *known[last + 1 : last + 2]]
        whole = all(map(DAY.fullmatch, days)) and not any(label.partition(' ')[0] in days for label in beside)
        ends = dict.fromkeys(days if whole else (stretch[0], stretch[-1]))
        found += ['..'.join(ends)] if len(stretch) > 2 else stretch
    return found


def raw(project: Project) -> duckdb.DuckDBPyConnection:
    """A DuckDB with every table under ``data/`` as ``raw.<table>``, that reads nothing else.

    Raises:
        ProjectError: A table that DuckDB cannot read.
    """
    con = duckdb.connect()
    con.execute('create schema raw')
    for name, file in by_name(project.root / 'data', READERS).items():
        reader, _ = READERS[file.suffix]
        try:
            con.execute(f'create view raw.{sql.name(name)} as from {reader}({sql.quoted(file.as_posix())})')
        except duckdb.Error as error:
            raise ProjectError(f'data/{file.name}: {str(error).splitlines()[0]}') from error
    sql.lock(con, project.root / 'data')
    return con


def files(project: Project) -> dict[str, Path]:
    """The file of each source, by its name.

    Raises:
        ProjectError: A name with two of them, such as a ``.sql`` and a ``.py``.
    """
    return by_name(project.root / 'sources', [*MADE, *READERS])


def by_name(folder: Path, suffixes: Iterable[str]) -> dict[str, Path]:
    """Each file in *folder* with one of *suffixes*, by its name without it. Any other file is left alone."""
    found: dict[str, Path] = {}
    for file in sorted(folder.glob('*')):
        if file.suffix not in suffixes:
            continue
        if other := found.get(file.stem):
            raise ProjectError(f'{folder.name}/{file.stem} is both {other.suffix} and {file.suffix}. Keep one')
        found[file.stem] = file
    return found


def _mismatch(found: pl.Schema, needed: dict[str, str], slices: str | None) -> str | None:
    """How *found* differs from the columns the spec needs, a sweep's own column being allowed."""
    if found.keys() - {slices} != needed.keys():
        also = f", and may have '{slices}'" if slices else ''
        extra = [*(found.keys() - needed.keys())]
        if slices is None and len(extra) == 1 and 'value' in needed and needed.keys() < found.keys():
            also = (
                f". To solve each '{extra[0]}' on its own, write over: {{each: label, dim: {extra[0]}}} in solve.yaml"
            )
        return f'has the columns {", ".join(found)}. It has to have {", ".join(needed)}{also}'
    wrong = [column for column, dtype in needed.items() if not _fits(found[column], dtype)]
    if wrong:
        return f"column '{wrong[0]}' is {found[wrong[0]]}, and spec.yaml declares it as {needed[wrong[0]]}"
    return None


def _fits(found: pl.DataType, dtype: str) -> bool:
    match dtype:
        case 'float':
            return found.is_numeric()
        case 'int':
            return found.is_integer()
        case 'str':
            return found == pl.String or isinstance(found, pl.Enum | pl.Categorical)
        case 'bool':
            return found == pl.Boolean
        case _:
            return found == pl.Datetime or found == pl.Date
