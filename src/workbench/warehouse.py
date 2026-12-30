"""SQL over every run, and the check that holds a view to the spec before any run exists.

A query sees these tables, each with a ``run`` column:

    scenarios                  one row per scenario label, for the run that answered it last: scenario, status, levers
    solves                     one row per solve, so per slice of a sweep: termination_condition, objective, solved_at
    primal.<variable>          the dimensions and value
    dual.<constraint>          the same, for a shadow price
    terms.<constraint>         the same, for each term of an equation, by its name in the column term
    expression.<name>          the same, for a named expression
    source.<name>              an input, as it was solved
    <view>                     a query under views/, by name

A name without its schema is looked up in that order, duals apart: ``p`` is
``primal.p``. In a sweep by label every answer also has the sweep's own column.
Terms are worked out when they are first asked for, and only for the runs in
``scenarios``.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Collection, Mapping
from functools import cached_property
from pathlib import Path

import duckdb
import polars as pl

from workbench import bindings, nature, sql, terms
from workbench.project import Case, Project, ProjectError
from workbench.runs import Run, every, last

SCHEMAS = {'primal': 'answer/primal', 'dual': 'answer/dual', 'expression': 'answer/expression', 'source': 'sources'}
#: The schema of what is worked out from an answer, and is in none.
TERMS = 'terms'
#: Where a name without its schema is looked up, in order.
SEARCHED = ['primal', 'expression', 'source']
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
        slices: The dimension a sweep solves label by label, if there is a sweep.
    """

    def __init__(self, project: Project, runs: Path, cases: Mapping[str, Run] | None = None) -> None:
        self.project, self.runs, self.known = project, runs, every(runs)
        if not self.known:
            raise ProjectError(f'{runs} has no run yet. Solve one first: workbench run')
        self._con, self._defined, self._columns, self._told = _connection(runs), set(), {}, {}
        self._apart: dict[str, dict[str, Path | None]] = {}
        self.slices = bindings.sliced(project)
        self.order = list(project.scenarios if cases is None else cases)
        self.cases = _latest(self.known) if cases is None else cases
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
            for spec in [nature.loaded((self.runs / run.run / 'spec.yaml').read_text())]
            for name in spec.constraints.keys() - terms.refused(spec, self.project.settings.sweep).keys()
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
            schema, _, name = table.partition('.')
            asked = f'from {sql.table(table)}' if schema != TERMS else self._unsolved(name)
            self._columns[table] = self.query(asked, limit=0).schema
        return self._columns[table]

    def named(self, show: str) -> str:
        """The table that *show* names, as ``primal.p`` for ``p``, looked up as a query looks it up.

        Raises:
            ProjectError: No run has it, or it is no balance.
        """
        if show.startswith(f'{TERMS}.'):
            self.columns(show)
            return show
        for table in [show] if '.' in show else [f'{schema}.{show}' for schema in SEARCHED]:
            try:
                self.columns(table)
            except ProjectError:
                continue
            return table
        raise ProjectError(f"No run has '{show}' yet. Solve a scenario whose spec declares it")

    def nature(self, run: str) -> nature.Nature:
        """What the spec that *run* was solved with says of its entries."""
        return nature.written((self.runs / run / 'spec.yaml').read_text())

    def parts(self, name: str) -> list[terms.Part]:
        """The terms of the constraint *name* in the runs of ``scenarios``, each once, in the order a chart has them.

        Raises:
            ProjectError: No run has it, or it is no balance.
        """
        found = {}
        for run in self._balanced(name):
            for one in terms.parts(self.runs / run, name, self.project.settings.sweep):
                found.setdefault(one.name, one)
        return sorted(found.values(), key=lambda one: one.rank)

    def apart(self, name: str, runs: Collection[str]) -> None:
        """Have the terms of the constraint *name* in *runs*, which takes a second or so for each that never had them.

        Raises:
            ProjectError: None of them has it, or it is no balance there.
        """
        have = self._apart.setdefault(name, {})
        lacking = [run for run in self._balanced(name, runs) if run not in have]
        for run in lacking:
            have[run] = terms.kept(self.runs, run, name, self.project.settings.sweep)
        if not (files := [file.as_posix() for file in have.values() if file]):
            raise ProjectError(f"No run has a solution to take '{name}' apart at")
        if lacking:
            rows = self._read(files, self.runs / terms.KEPT)
            self._con.execute(f'create or replace view {TERMS}.{sql.name(name)} as {rows}')
            self._defined.add((TERMS, name))

    def _unsolved(self, name: str) -> str:
        """The columns that the terms of *name* have, as SQL, before any is worked out."""
        spec = nature.loaded((self.runs / self._balanced(name)[0] / 'spec.yaml').read_text())
        tables = {dim: f'source.{sql.name(dim)}' for dim in bindings.labels(spec, spec.program.constraints[name].dims)}
        if self.slices:
            tables = {self.slices: 'solves'} | tables
        dims = ''.join(f'(select {sql.name(dim)} from {of} limit 0) as {sql.name(dim)}, ' for dim, of in tables.items())
        return f"select ''::varchar as run, {dims}''::varchar as {terms.TERM}, 0::double as value"

    def _balanced(self, name: str, among: Collection[str] | None = None) -> list[str]:
        """The runs of ``scenarios``, or those *among* them, that have *name* as an equation, or why the last is none."""
        found, why = [], ProjectError(f"No run has a balance '{name}' yet. Solve a scenario whose spec declares it")
        for run in dict.fromkeys(one.run for one in self.cases.values()):
            if among is not None and run not in among:
                continue
            spec = nature.loaded((self.runs / run / 'spec.yaml').read_text())
            if name not in spec.constraints:
                continue
            try:
                terms.of(spec, name, self.project.settings.sweep)
            except ProjectError as error:
                why = error
            else:
                found.append(run)
        if not found:
            raise why
        return found

    @cached_property
    def _aliases(self) -> dict[str, str]:
        """The dimensions without a table of their own in any run, each with the one whose labels it takes."""
        return {name: dim for one in self.known for name, dim in self.nature(one.run).aliases.items()}

    def _stored(self, schema: str, name: str) -> None:
        """``<schema>.<name>`` over every run that has it, an alias being the labels of its dimension."""
        if schema == TERMS:
            self.apart(name, [one.run for one in self.cases.values()])
        elif rows := self._rows(schema, name):
            self._con.execute(f'create view {schema}.{sql.name(name)} as {rows}')
        elif schema == 'source' and (dim := self._aliases.get(name)):
            self._con.execute(
                f'create view source.{sql.name(name)} as '
                f'select * rename ({sql.name(dim)} as {sql.name(name)}) from ({self._rows(schema, dim)})'
            )

    def _rows(self, schema: str, name: str) -> str | None:
        """The rows of a table over the runs, as SQL: from one file for a solve, and from one per slice for a sweep."""
        under = f'{SCHEMAS[schema]}/{name}'
        files = [
            file.as_posix()
            for folder in (self.runs / one.run for one in self.known)
            for file in [folder / f'{under}.parquet', *sorted((folder / under).glob('*.parquet'))]
            if file.is_file()
        ]
        return self._read(files, self.runs) if files else None

    def _read(self, files: list[str], folder: Path) -> str:
        """The rows of *files*, each with the run it is of, which is the folder below *folder* that its file is in."""
        return _unpacked(self._con, f'select * exclude ({FILE}), {_run(folder)} as run from {_parquet(files)}')


def check(
    project: Project, case: Case, sources: dict[str, pl.Schema], limits: Mapping[str, str]
) -> tuple[list[str], dict[str, pl.Schema], dict[str, pl.Schema]]:
    """Every view that names a table or a column that *case* does not have, and the columns of the others.

    Each view is bound over empty tables in the shapes the spec declares, so
    nothing is solved and no row is read. *limits* names the constraints that
    are no balance, and so have no terms.

    Returns:
        The problems, the columns of each view without one, and the columns of
        each table, by its name with its schema.
    """
    slices = bindings.sliced(project)
    key = next(({slices: found[slices]} for found in sources.values() if slices in found), {})
    program = case.spec.program
    declared = {'primal': program.variables, 'dual': program.constraints, 'expression': program.expressions}
    shapes = {
        (schema, name): key
        | {column: bindings.TYPES[dtype] for column, dtype in bindings.labels(case.spec, entry.dims).items()}
        | {'value': pl.Float64}
        for schema, entries in declared.items()
        for name, entry in entries.items()
    } | {('source', name): dict(found) for name, found in sources.items()}
    shapes |= {
        (TERMS, name): {**shapes['dual', name], terms.TERM: pl.String}
        for name in program.constraints.keys() - limits.keys()
    }
    shapes |= {
        ('source', name): {
            name if column == one.alias else column: dtype for column, dtype in sources[one.alias].items()
        }
        for name, one in program.dimensions.items()
        if one.alias in sources
    }

    con = _connection(project.root / 'views')
    _create(con, 'scenarios', _scenarios(project, {}))
    _create(con, 'solves', pl.DataFrame(schema={'run': pl.String, **key, **SOLVES}))
    for (schema, table), shape in shapes.items():
        _create(con, f'{schema}.{sql.name(table)}', pl.DataFrame(schema={**shape, 'run': pl.String}))
    problems, columns, defined = [], {}, set()
    for name in project.views:
        try:
            asked = sql.statement(con, f'from {sql.name(name)}')
            _define(con, project, asked, lambda schema, table: None, defined)
            columns[name] = con.sql(asked).limit(0).pl().schema
        except (duckdb.Error, ProjectError) as error:
            problems.append(f'views/{name}.sql: {str(error).splitlines()[0]}')
    return problems, columns, {f'{schema}.{table}': pl.Schema(shape) for (schema, table), shape in shapes.items()}


def _connection(folder: Path) -> duckdb.DuckDBPyConnection:
    """A database with the schemas a query may name, that reads *folder* and nothing else."""
    con = duckdb.connect()
    for schema in (*SCHEMAS, TERMS):
        con.execute(f'create schema {schema}')
    con.execute(f"set search_path = 'main,{','.join(SEARCHED)}'")
    sql.lock(con, folder)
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
            if candidate in (*SCHEMAS, TERMS) and (candidate, name) not in defined:
                stored(candidate, name)
                defined.add((candidate, name))


def _solves(con: duckdb.DuckDBPyConnection, runs: Path, known: list[Run], slices: str | None) -> None:
    """``solves`` over every run's record, which names a slice as text: it is cast to the type of its own dimension."""
    answers = [runs / one.run / 'answer' for one in known]
    files = [file.as_posix() for answer in answers for file in sorted(answer.glob('record*'))]
    record = _parquet([file if file.endswith('.parquet') else f'{file}/*.parquet' for file in files])
    keys = [file.as_posix() for answer in answers if (file := answer / 'keys.parquet').is_file()]
    key = ''
    if slices and keys:
        column = sql.name(slices)
        ((_, dtype, *_),) = con.execute(f'describe select {column} from {_parquet(keys)}').fetchall()
        key = f'case slice_axis when {sql.quoted(slices)} then slice::{dtype} end as {column}, '
    con.execute(f'create view solves as select {_run(runs)} as run, {key}{", ".join(SOLVES)} from {record}')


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


def _latest(known: list[Run]) -> dict[str, Run]:
    """Every scenario label, with the run that answered it last."""
    every_ask = [(asked.at, label, one) for one in known for label, asked in one.asked.items()]
    return {label: one for _, label, one in sorted(every_ask, key=lambda ask: ask[0])}


def _scenarios(project: Project, cases: Mapping[str, Run]) -> pl.DataFrame:
    """One row per case, with its levers as one struct."""
    levers = {name: pl.Series([lever.default]).dtype for name, lever in project.settings.levers.items()}
    rows = [
        {'scenario': label, 'run': one.run, 'status': one.status, 'commit': asked.commit, 'asked_at': asked.at}
        | ({'levers': {name: asked.levers.get(name) for name in levers}} if levers else {})
        for label, one in sorted(cases.items())
        for asked in [one.asked.get(label) or last(one)]
    ]
    text = dict.fromkeys(['scenario', 'run', 'status', 'commit', 'asked_at'], pl.String)
    return pl.DataFrame(rows, schema=text | ({'levers': pl.Struct(levers)} if levers else {}), strict=False)


def _create(con: duckdb.DuckDBPyConnection, table: str, rows: pl.DataFrame) -> None:
    con.register('rows_', rows.to_arrow())
    con.execute(f'create table {table} as from rows_')
    con.unregister('rows_')
