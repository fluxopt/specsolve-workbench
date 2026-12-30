"""SQL over every run, and the check that holds a view to the spec before any run exists.

A query sees these tables, each with a ``run`` column:

    scenarios                  one row per case, for the run that answered it last: scenario, status, answered, levers
    solves                     one row per solve, so per slice of a sweep: termination_condition, objective, solved_at
    primal.<variable>          the dimensions and value
    dual.<constraint>          the same, for a shadow price
    terms.<constraint>         the same, for each term of an equation, by its name in the column term
    expression.<name>          the same, for a named expression
    maths.<expression>         the same, for any other, as maths."sum(weight * p, over=day)"
    source.<name>              an input, as it was solved
    <view>                     a query under views/, by name

A name without its schema is looked up in that order, duals apart: ``p`` is
``primal.p``. In a sweep by label every answer also has the sweep's own column.
Of a rolling horizon there is what each window decided for good, and nothing of
what it only looked ahead at. Terms and expressions are worked out when they are
first asked for, and only for the runs in ``scenarios``.
"""

from __future__ import annotations

import json
import re
import threading
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
from mathspec import program

from workbench import bindings, maths, nature, sql, terms
from workbench.maths import MATHS
from workbench.project import Project, ProjectError, is_name
from workbench.runs import Model, Run, every, last, latest, nothing
from workbench.units import Units

SCHEMAS = {'primal': 'answer/primal', 'dual': 'answer/dual', 'expression': 'answer/expression', 'source': 'sources'}
#: The schema of the terms of each balance, which are worked out from an answer, and are in none.
TERMS = 'terms'
#: Every schema whose tables are worked out, with the folder that keeps them below the runs.
WORKED_OUT = {TERMS: terms.KEPT, MATHS: maths.KEPT}
#: Which window of a rolling horizon decides what, in the archive of one.
HORIZON = 'answer/horizon.parquet'
#: Where a name without its schema is looked up, in order.
SEARCHED = ['primal', 'expression', 'source']
#: The domains of a variable that is a whole number, and how far from one a solver may leave it.
WHOLE, NEAR = ('binary', 'integer'), 1e-6
#: How long a query that the page asks for may take.
SECONDS = 30
#: The file a row is from, by a name that no spec can give a dimension.
FILE = sql.name('its file')
SOLVES = {'termination_condition': pl.String, 'objective': pl.Float64, 'solved_at': pl.Datetime('us', 'UTC')}


def query(project: Project, text: str, *, runs: Path) -> pl.DataFrame:
    """The rows of one query over the runs.

    Args:
        project: The project folder, for its views.
        text: One SELECT, or the name of a view.
        runs: The folder of runs.

    Raises:
        ProjectError: No run to query, or what DuckDB refuses in the query. A
            query reads ``runs/`` and nothing else, and writes nothing.
    """
    return Warehouse(project, runs).query(text)


class Warehouse:
    """The runs as they are now, for one query or several.

    Args:
        project: The project folder, for its views.
        runs: The folder of runs.
        cases: The runs that ``scenarios`` has, by the name each goes by there.
            By default every label that asked, with the run that answered it last.

    Raises:
        ProjectError: No run to query.

    Attributes:
        cases: The runs that ``scenarios`` has, by the name each goes by there.
        order: The scenarios as the project's files name them, or the *cases* as they were given.
        slices: The column that tells the solves of each run apart that is a sweep, by the run.
    """

    def __init__(self, project: Project, runs: Path, cases: Mapping[str, Run] | None = None) -> None:
        self.project, self.runs, self.known = project, runs, every(runs)
        if not self.known:
            raise nothing(runs)
        linked = [archive for one in self.known if (archive := runs / one.run).is_symlink()]
        self._con, self._defined, self._columns, self._told = _connection(runs, *linked), set(), {}, {}
        self._worked_out: dict[str, dict[str, Path | None]] = {}
        self.slices = {one.run: key for one in self.known if (key := _key(runs / one.run))}
        self.order = project.ordered({*project.scenarios, *latest(self.known)}) if cases is None else [*cases]
        self.cases = latest(self.known) if cases is None else cases
        _create(self._con, 'scenarios', _scenarios(project, self.cases))
        _solves(self._con, runs, self.known, self.slices)

    def query(self, text: str, *, limit: int | None = None, seconds: float | None = None) -> pl.DataFrame:
        """The rows of *text*, one SELECT or the name of a view.

        Args:
            text: What to select.
            limit: How many rows to return at most; all by default.
            seconds: When to give up; never by default.

        Raises:
            ProjectError: What DuckDB refuses in the query, or a query that took longer than *seconds*.
        """
        timer = threading.Timer(seconds or 0, self._con.interrupt)
        if seconds:
            timer.start()
        try:
            asked = sql.statement(self._con, f'from {sql.name(text)}' if text in self.project.views else text)
            _define(self._con, self.project, asked, self._stored, self._defined)
            rows = self._con.sql(asked)
            return (rows if limit is None else rows.limit(limit)).pl()
        except duckdb.InterruptException as error:
            raise ProjectError(f'The query was stopped after {seconds:g} seconds') from error
        except duckdb.CatalogException as error:
            raise ProjectError(self._no_such(error, asked)) from error
        except duckdb.Error as error:
            raise ProjectError(str(error)) from error
        finally:
            timer.cancel()

    def _no_such(self, error: duckdb.CatalogException, asked: str) -> str:
        """What a query names that there is none of. For a table, that is with those there are."""
        missing = re.match(r'Catalog Error: Table with name (.+?) does not exist', str(error))
        if not missing:
            return str(error)
        written = {name: f'{schema}.{name}' for schema, name in sql.tables(self._con, asked) if schema}
        entries = {
            f'{schema}.{file.stem}': None
            for schema, below in SCHEMAS.items()
            for run in self.cases.values()
            for file in sorted((self.runs / run.run / below).glob('*'))
        }
        balances = {
            f'{TERMS}.{name}': None
            for run in self.cases.values()
            for spec in [nature.loaded(self.spec(run.run))]
            for name in spec.constraints.keys() - terms.refused(spec, self.sweep(run.run)).keys()
        }
        there = ', '.join(['scenarios', 'solves', *self.project.views, *entries, *sorted(balances)])
        return f"There is no table '{written.get(missing[1], missing[1])}'. The tables are: {there}"

    def told(self, text: str) -> pl.DataFrame:
        """The rows of *text*, asked once: for the few rows that every chart of a dimension needs again."""
        if text not in self._told:
            self._told[text] = self.query(text)
        return self._told[text]

    def columns(self, table: str) -> pl.Schema:
        """The columns of a table over the runs, by its name with its schema.

        Raises:
            ProjectError: No run has it.
        """
        if table not in self._columns:
            made = table.partition('.')[0] in WORKED_OUT
            asked = self._unsolved(table) if made else f'from {sql.table(table)}'
            self._columns[table] = self.query(asked, limit=0).schema
        return self._columns[table]

    def named(self, show: str) -> str:
        """The table that *show* names, as ``primal.p`` for ``p``, looked up as a query looks it up, or that it is the maths of.

        Raises:
            ProjectError: No run has it, it is no balance, or it is an expression that no run can work out.
        """
        if not is_name(show) or show.startswith(f'{TERMS}.'):
            table = show if is_name(show) else f'{MATHS}.{show}'
            self.columns(table)
            return table
        for table in [show] if '.' in show else [f'{schema}.{show}' for schema in SEARCHED]:
            try:
                self.columns(table)
            except ProjectError:
                continue
            return table
        raise ProjectError(f"No run has '{show}' yet. Solve a scenario whose spec declares it")

    def spec(self, run: str) -> str:
        """The spec that *run* was solved with, as YAML."""
        return Model.of(self.runs / run).written

    def sweep(self, run: str) -> Mapping[str, Any] | None:
        """How *run* was solved slice by slice, as specsolve's own axis, or ``None`` for one solve."""
        return Model.of(self.runs / run).sweep

    def nature(self, run: str, table: str = '') -> nature.Nature:
        """What the spec that *run* was solved with says of its entries, and of *table* where that is an expression."""
        schema, _, text = table.partition('.')
        if schema == MATHS and run in self._having(table):
            return maths.written(self.spec(run), text)
        return nature.written(self.spec(run))

    def body(self, run: str, table: str) -> program.Expression | None:
        """The maths of *table* in the spec of *run*, where it is an expression that this has."""
        if table.startswith(f'{MATHS}.') and run not in self._having(table):
            return None
        return maths.body(self.spec(run), table, self.sweep(run))

    def unit(self, table: str, runs: Iterable[str]) -> str | None:
        """What *table* is in before any of its numbers are put together, as the spec of any of *runs* can tell."""
        units, having = self.project.units, self._having(table) if table.startswith(f'{MATHS}.') else runs
        some = (terms.unit(units, self.spec(run), table, self.sweep(run)) for run in runs if run in having)
        return next((one for one in some if one), None)

    def dims(self, run: str, table: str) -> list[str]:
        """The dimensions of a parameter, or the columns of the labels of a dimension, in *run*, a sweep's own first where the data has it."""
        name, spec = table.partition('.')[2], nature.loaded(self.spec(run))
        dims = spec.parameters[name].dims if name in spec.parameters else {name} & spec.dimensions.keys()
        of = spec.dimensions[name].alias if name in spec.dimensions else None
        file = self.runs / run / SCHEMAS['source'] / f'{of or name}.parquet'
        key = self.slices.get(run)
        there = file.is_file() and key in pl.read_parquet_schema(file)
        return [*([key] if there else []), *bindings.labels(spec, dims)]

    def labels(self, dim: str) -> str:
        """Where every label of *dim* is with its run, as SQL: with the dimension, with the solves of a sweep, or with both."""
        found = [f'select run, {sql.name(dim)} from solves'] if dim in self.slices.values() else []
        with suppress(ProjectError):
            self.columns(f'source.{dim}')
            found.append(f'select run, {sql.name(dim)} from source.{sql.name(dim)}')
        return f'from ({" union all ".join(found)})'

    def parts(self, name: str) -> list[terms.Part]:
        """The terms of the constraint *name* in the runs of ``scenarios``, each once, in the order a chart has them.

        Raises:
            ProjectError: No run has it, or it is no balance.
        """
        found = {}
        for run in self._having(f'{TERMS}.{name}'):
            for one in terms.parts(self.runs / run, name, self.sweep(run)):
                found.setdefault(one.name, one)
        return sorted(found.values(), key=lambda one: one.rank)

    def work_out(self, table: str, runs: Collection[str]) -> None:
        """Have what *table*, a balance taken apart or an expression, comes to in *runs*, which may take a second for each that never had it.

        Raises:
            ProjectError: None of them has it, or none can work it out.
        """
        schema, _, name = table.partition('.')
        have = self._worked_out.setdefault(table, {})
        lacking = [run for run in self._having(table, runs) if run not in have]
        for run in lacking:
            have[run] = (
                terms.kept(self.runs, run, name, self.sweep(run))
                if schema == TERMS
                else maths.kept(self.runs, run, name)
            )
        if not (files := [file.as_posix() for file in have.values() if file]):
            what = f"take '{name}' apart at" if schema == TERMS else f"work out '{name}' at"
            raise ProjectError(f'No run has a solution to {what}')
        if twin := next((one for one in self._worked_out if one != table and one.lower() == table.lower()), None):
            raise ProjectError(
                f"'{twin}' and '{table}' differ in the case of a letter alone, and SQL has one table for both"
            )
        if lacking:
            rows = self._read(files, self.runs / WORKED_OUT[schema])
            self._con.execute(f'create or replace view {schema}.{sql.name(name)} as {rows}')
            self._defined.add((schema, name))

    def _unsolved(self, table: str) -> str:
        """The columns that *table* has, as SQL, before it is worked out for any run."""
        found = {}
        for run in self._having(table):
            spec, sweep, body = nature.loaded(self.spec(run)), self.sweep(run), self.body(run, table)
            dims = spec.program.constraints[table.partition('.')[2]].dims if body is None else body.dims
            if run in self.slices and not (sweep and sweep['each'] == 'window' and sweep['dim'] in dims):
                found.setdefault(self.slices[run], 'solves')
            found |= {dim: f'source.{sql.name(dim)}' for dim in bindings.labels(spec, dims) if dim not in found}
        named = ''.join(f'(select {sql.name(dim)} from {of} limit 0) as {sql.name(dim)}, ' for dim, of in found.items())
        term = f"''::varchar as {terms.TERM}, " if table.startswith(f'{TERMS}.') else ''
        return f"select ''::varchar as run, {named}{term}0::double as value"

    def _having(self, table: str, among: Collection[str] | None = None) -> list[str]:
        """The runs of ``scenarios``, or those *among* them, that can work *table* out.

        Raises:
            ProjectError: None can, and this is why the last could not.
        """
        schema, _, name = table.partition('.')
        found, why = [], ProjectError(f"No run has a balance '{name}' yet. Solve a scenario whose spec declares it")
        for run in dict.fromkeys(one.run for one in self.cases.values()):
            if among is not None and run not in among:
                continue
            spec = nature.loaded(self.spec(run))
            if schema == TERMS and name not in spec.constraints:
                continue
            try:
                if schema == TERMS:
                    terms.of(spec, name, self.sweep(run))
                else:
                    maths.read(self.spec(run), name, self.sweep(run))
            except ProjectError as error:
                why = error
            else:
                found.append(run)
        if not found:
            raise why
        return found

    @cached_property
    def aliases(self) -> dict[str, str]:
        """The dimensions without a table of their own in any run, each with the one whose labels it takes."""
        return {name: dim for one in self.known for name, dim in self.nature(one.run).aliases.items()}

    def _stored(self, schema: str, name: str) -> None:
        """``<schema>.<name>`` over every run that has it, an alias being the labels of its dimension."""
        if schema in WORKED_OUT:
            self.work_out(f'{schema}.{name}', [one.run for one in self.cases.values()])
        elif rows := self._rows(schema, name):
            self._con.execute(f'create view {schema}.{sql.name(name)} as {rows}')
        elif schema == 'source' and (dim := self.aliases.get(name)):
            self._con.execute(
                f'create view source.{sql.name(name)} as '
                f'select * rename ({sql.name(dim)} as {sql.name(name)}) from ({self._rows(schema, dim)})'
            )

    def _rows(self, schema: str, name: str) -> str | None:
        """The rows of a table over the runs, as SQL: from one file for a solve, and from one per slice for a sweep.

        Windows of a rolling horizon overlap, so a row is that of the window
        that decides it for good, and which one that is, is no label of it.
        """
        under, found = f'{SCHEMAS[schema]}/{name}', defaultdict(list)
        for run in (one.run for one in self.known):
            folder = self.runs / run
            for file in [folder / f'{under}.parquet', *sorted((folder / under).glob('*.parquet'))]:
                if file.is_file():
                    found[None if schema == 'source' else self._window(run)].append(file.as_posix())
        rows = []
        for window, files in found.items():
            text = self._read(files, self.runs)
            if window and window[1] in self._con.sql(text).columns:
                ends = [(self.runs / run / HORIZON).as_posix() for run in self.slices if self._window(run) == window]
                text = (
                    f'select * exclude ({sql.name(window[0])}) from ({text}) '
                    f'semi join ({self._read(ends, self.runs)}) using (run, {", ".join(map(sql.name, window))})'
                )
            rows.append(text)
        text = ' union all by name '.join(f'select * from ({text})' for text in rows)
        return self._whole(text, name) if text and schema == 'primal' else text or None

    def _whole(self, rows: str, name: str) -> str:
        """*rows* of the variable *name*, whole where its spec has it whole: a solver calls 0.9999999 one as well."""
        named = (one.run for one in self.known if name in nature.loaded(self.spec(one.run)).variables)
        whole = [run for run in named if nature.loaded(self.spec(run)).variables[name].domain in WHOLE]
        if not whole:
            return rows
        near = f'run in ({", ".join(map(sql.quoted, whole))}) and abs(value - round(value)) <= {NEAR}'
        return f'select * replace (case when {near} then round(value) + 0 else value end as value) from ({rows})'

    def _window(self, run: str) -> tuple[str, str] | None:
        """The columns that name a window of *run*, a rolling horizon, and what it rolls along; ``None`` for any other."""
        sweep = self.sweep(run)
        return (self.slices[run], sweep['dim']) if sweep and sweep['each'] == 'window' else None

    def _read(self, files: list[str], folder: Path) -> str:
        """The rows of *files*, each with the run it is of, which is the folder below *folder* that its file is in."""
        return _unpacked(self._con, f'select * exclude ({FILE}), {_run(folder)} as run from {_parquet(files)}')


@dataclass(frozen=True)
class Shapes:
    """The columns of every table that a case will have, known from its spec before anything is solved.

    Attributes:
        model: What it is solved by.
        key: The column that tells the slices apart, with its type.
        tables: The columns of its entries, by the table of each, as ``primal.p``.
        limits: Why a constraint is no balance, by its name.
    """

    model: Model
    key: Mapping[str, pl.DataType]
    tables: Mapping[str, pl.Schema]
    limits: Mapping[str, str]

    @classmethod
    def read(cls, model: Model, sources: Mapping[str, pl.Schema]) -> Shapes:
        """Those of a case that *model* solves, whose sources have the columns that *sources* names."""
        sweep, built = model.sweep, model.spec.program
        key = {}
        if sweep:
            along = sweep['dim'] if sweep['each'] == 'label' else f'{sweep["dim"]}_start'
            dtype = next((found[sweep['dim']] for found in sources.values() if sweep['dim'] in found), None)
            key = {sweep.get('key_name') or along: dtype} if dtype is not None else {}
        limits = terms.refused(model.spec, sweep)
        found = cls(model, key, {}, limits)
        declared = {'primal': built.variables, 'dual': built.constraints, 'expression': built.expressions}
        tables = {
            f'{schema}.{name}': found.over(one.dims) for schema, some in declared.items() for name, one in some.items()
        }
        tables |= {f'source.{name}': schema for name, schema in sources.items()}
        tables |= {
            f'{TERMS}.{name}': pl.Schema({**tables[f'dual.{name}'], terms.TERM: pl.String})
            for name in built.constraints.keys() - limits.keys()
        }
        tables |= {
            f'source.{name}': pl.Schema(
                {name if column == one.alias else column: dtype for column, dtype in sources[one.alias].items()}
            )
            for name, one in built.dimensions.items()
            if one.alias in sources
        }
        return replace(found, tables=tables)

    def over(self, dims: Iterable[str]) -> pl.Schema:
        """The columns of numbers over *dims*. What a window decides along its own dimension belongs to no window."""
        dims = [*dims]
        sweep = self.model.sweep
        whole = sweep and sweep['each'] == 'window' and sweep['dim'] in dims
        labels = {name: bindings.TYPES[dtype] for name, dtype in bindings.labels(self.model.spec, dims).items()}
        return pl.Schema({**({} if whole else self.key), **labels, 'value': pl.Float64})

    def of(self, show: str) -> pl.Schema:
        """The columns of what *show* names, or of the expression that it is.

        Raises:
            ProjectError: The spec has no such entry, it has no numbers, or mathspec refuses the expression.
        """
        if not is_name(show):
            return self.over(maths.read(self.model.written, show, self.model.sweep).dims)
        found = self.tables.get(self.table(show))
        if found is None:
            if show.startswith(f'{TERMS}.') and (why := self.limits.get(show.partition('.')[2])):
                raise ProjectError(why)
            also = f". Its price is 'dual.{show}'" if f'dual.{show}' in self.tables else ''
            also += f", and what balances in it is '{TERMS}.{show}'" if f'{TERMS}.{show}' in self.tables else ''
            raise ProjectError(f"the spec has no '{show}'{also}")
        if 'value' not in found:
            raise ProjectError(f"'{show}' is a list of labels, and has no value to draw")
        return found

    def table(self, show: str) -> str:
        """The table that *show* names, looked up as a query looks it up, or that it is the maths of."""
        if not is_name(show):
            return f'{MATHS}.{show}'
        named = [show] if '.' in show else [f'{schema}.{show}' for schema in SEARCHED]
        return next((name for name in named if name in self.tables), show)

    def unit(self, show: str, units: Units) -> str | None:
        """What *show* is in before any of its numbers are put together, where *units* say enough to know."""
        return terms.unit(units, self.model.written, self.table(show), self.model.sweep)


def check(project: Project, shapes: Shapes) -> tuple[list[str], dict[str, pl.Schema]]:
    """Every view that names a table or a column that *shapes* do not have, and the columns of the others.

    Each view is bound over empty tables in those shapes, so nothing is solved
    and no row is read.
    """
    con = _connection(project.root / 'views')

    def stored(schema: str, name: str) -> None:
        if schema == MATHS:
            made(f'{MATHS}.{name}', shapes.of(f'({name})'))

    def made(table: str, shape: Mapping[str, pl.DataType]) -> None:
        _create(con, sql.table(table), pl.DataFrame(schema={**shape, 'run': pl.String}))

    _create(con, 'scenarios', _scenarios(project, {}))
    _create(con, 'solves', pl.DataFrame(schema={'run': pl.String, **shapes.key, **SOLVES}))
    for table, shape in shapes.tables.items():
        made(table, shape)
    problems, columns, defined = [], {}, set()
    for name in project.views:
        try:
            asked = sql.statement(con, f'from {sql.name(name)}')
            _define(con, project, asked, stored, defined)
            columns[name] = con.sql(asked).limit(0).pl().schema
        except (duckdb.Error, ProjectError) as error:
            problems.append(f'views/{name}.sql: {str(error).splitlines()[0]}')
    return problems, columns


def _connection(*folders: Path) -> duckdb.DuckDBPyConnection:
    """A database with the schemas a query may name, that reads *folders* and nothing else."""
    con = duckdb.connect()
    for schema in (*SCHEMAS, *WORKED_OUT):
        con.execute(f'create schema {schema}')
    con.execute(f"set search_path = 'main,{','.join(SEARCHED)}'")
    sql.lock(con, *folders)
    return con


def _define(
    con: duckdb.DuckDBPyConnection,
    project: Project,
    asked: str,
    stored: Callable[[str, str], None],
    defined: set[tuple[str, str]],
    inside: tuple[str, ...] = (),
) -> None:
    """Create each table and view that *asked* names, and that those name in turn, and no other.

    Opening a table reads the head of every run's file, so the ones a query
    does not name are left alone, and the ones in *defined* are not opened again.
    """
    for schema, name in sorted(sql.tables(con, asked)):
        if not schema and name in project.views:
            if name in inside:
                raise ProjectError(f'views/{name}.sql reads itself')
            if ('', name) not in defined:
                text = sql.statement(con, project.views[name])
                _define(con, project, text, stored, defined, (*inside, name))
                con.execute(f'create view main.{sql.name(name)} as {text}')
                defined.add(('', name))
            continue
        for candidate in [schema] if schema else SEARCHED:
            if candidate in (*SCHEMAS, *WORKED_OUT) and (candidate, name) not in defined:
                stored(candidate, name)
                defined.add((candidate, name))


def _solves(con: duckdb.DuckDBPyConnection, runs: Path, known: list[Run], slices: Mapping[str, str]) -> None:
    """``solves`` over every run's record, which names a slice as text: it is cast to the type of its own dimension."""
    files = [file.as_posix() for one in known for file in sorted((runs / one.run / 'answer').glob('record*'))]
    record = _parquet([file if file.endswith('.parquet') else f'{file}/*.parquet' for file in files])
    keys = ''
    for key in sorted({*slices.values()}):
        of = [(runs / run / 'answer' / 'keys.parquet').as_posix() for run in slices if slices[run] == key]
        ((_, dtype, *_),) = con.execute(f'describe select {sql.name(key)} from {_parquet(of)}').fetchall()
        keys += f'case slice_axis when {sql.quoted(key)} then slice::{dtype} end as {sql.name(key)}, '
    con.execute(f'create view solves as select {_run(runs)} as run, {keys}{", ".join(SOLVES)} from {record}')


def _key(archive: Path) -> str | None:
    """The column that tells the solves of *archive* apart, where it is a sweep."""
    sweep = archive / 'answer' / 'sweep.json'
    return json.loads(sweep.read_text())['key_name'] if sweep.is_file() else None


def _parquet(files: list[str]) -> str:
    """The rows of *files*, each with the file it is from as ``FILE``."""
    return f'read_parquet([{", ".join(map(sql.quoted, files))}], union_by_name = true, filename = {FILE})'


def _unpacked(con: duckdb.DuckDBPyConnection, rows: str) -> str:
    """*rows* with one column per member in place of a label that is a struct of them, as an archive stores it.

    A run whose spec had the members as dimensions of the entry has those
    columns already, and the two are one column.
    """
    columns = dict(zip((found := con.sql(rows)).columns, found.dtypes, strict=True))
    packed = {column: dtype.children for column, dtype in columns.items() if dtype.id == 'struct'}
    if not packed:
        return rows
    members = {one: f'{sql.name(column)}.{sql.name(one)}' for column, some in packed.items() for one, _ in some}
    taken = [f'{of} as {sql.name(one)}' for one, of in members.items() if one not in columns]
    for column in (one for one in columns if one not in packed):
        named = sql.name(column)
        taken.append(f'coalesce({named}, {members[column]}) as {named}' if column in members else named)
    return f'select {", ".join(taken)} from ({rows})'


def _run(folder: Path) -> str:
    """The run a row of :func:`_parquet` is from, which is the folder below *folder* that its file is in."""
    return f"split_part({FILE}, '/', {len(folder.as_posix().split('/')) + 1})"


def _scenarios(project: Project, cases: Mapping[str, Run]) -> pl.DataFrame:
    """One row per case, with its levers as one struct."""
    levers = {name: pl.Series([lever.default]).dtype for name, lever in project.plan.levers.items()}
    rows = [
        {
            'scenario': label,
            'run': one.run,
            'status': one.status,
            'answered': one.answered,
            'commit': asked.commit,
            'asked_at': asked.at,
        }
        | ({'levers': {name: asked.levers.get(name) for name in levers}} if levers else {})
        for label, one in sorted(cases.items())
        for asked in [one.asked.get(label) or last(one)]
    ]
    schema = dict.fromkeys(['scenario', 'run', 'status', 'answered', 'commit', 'asked_at'], pl.String)
    schema |= {'answered': pl.Boolean} | ({'levers': pl.Struct(levers)} if levers else {})
    return pl.DataFrame(rows, schema=schema, strict=False)


def _create(con: duckdb.DuckDBPyConnection, table: str, rows: pl.DataFrame) -> None:
    con.register('rows_', rows.to_arrow())
    con.execute(f'create table {table} as from rows_')
    con.unregister('rows_')
