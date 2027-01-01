"""SQL over every case, and the check of a view against the spec before any run exists.

A query sees these tables. Each says which case a row is of in its first
column, which has the name of the compared dimension, or else ``run``:

    cases                      one row per case, for the run that answered it last: archive, status, answered, together
    records                    one row per solve, so per slice of a sweep: termination_condition, objective, solved_at
    primal.<variable>          the dimensions and value
    dual.<constraint>          the same, for a shadow price
    terms.<constraint>         the same, for each term of a balance, by its name in the column term
    expression.<name>          the same, for a named expression
    evaluate.<expression>      the same, for any other, as evaluate."sum(weight * p, over=day)"
    source.<name>              an input, as it was solved
    <view>                     a query under views/, by name

A name without its schema is looked up in that order, duals apart: ``p`` is
``primal.p``. In a sweep by label every answer also has the column of its axis.
Of a rolling horizon there is what each window decided for good, and nothing of
what it only looked ahead at.

Where several compared labels were solved as one, an entry that does not tell
them apart is there for each. ``cases`` says so in ``together``, and the
objective, which is that of all of them, is null.
"""

from __future__ import annotations

import re
import threading
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path

import duckdb
import polars as pl

from workbench import computed, source, sql, terms
from workbench.model import Model
from workbench.nature import EVALUATE, Nature
from workbench.palette import Palette
from workbench.project import Project, ProjectError, is_name
from workbench.runs import Case, as_text, cases, key, no_run, ordered
from workbench.terms import TERMS, Term
from workbench.units import Units

SCHEMAS = {'primal': 'answer/primal', 'dual': 'answer/dual', 'expression': 'answer/expression', 'source': 'sources'}
#: Which window of a rolling horizon decides what, in the archive of one.
HORIZON = 'answer/horizon.parquet'
#: Where a name without its schema is looked up, in order.
SEARCHED = ['primal', 'expression', 'source']
#: The domains of a variable that is a whole number, and how far from one a solver may leave it.
WHOLE, NEAR = ('binary', 'integer'), 1e-6
#: How long a query that the page asks for may take.
SECONDS = 30
#: The file a row is from, and the archive that is in, by names that no spec can give a dimension.
FILE, ARCHIVE = sql.name('its file'), sql.name('its archive')
#: The table of the cases that each archive has, with the label of each that has one.
OF_ARCHIVE = sql.name('its cases')
RECORDS = {'termination_condition': pl.String, 'objective': pl.Float64, 'solved_at': pl.Datetime('us', 'UTC')}
CASES = {'archive': pl.String, 'status': pl.String, 'answered': pl.Boolean, 'together': pl.Int64, 'select': pl.String, 'commit': pl.String, 'asked_at': pl.String}  # fmt: skip


def query(project: Project, text: str, *, runs: Path) -> pl.DataFrame:
    """The rows of one query over the cases.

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
    """The cases as they are now, for one query or several.

    Args:
        project: The project folder, for its views.
        runs: The folder of runs.
        among: The cases to have, by the name each goes by.
            By default every one, with the run that answered it last.

    Raises:
        ProjectError: No run to query.

    Attributes:
        compared: The column that tells one case from another.
        cases: The cases it has, by the name each goes by.
        order: All that the project has, solved or not, or those to read alone.
        models: What each archive was solved by.
        slices: The column that tells the solves of each case apart that is a sweep, by the case.
    """

    def __init__(self, project: Project, runs: Path, among: Mapping[str, Case] | None = None) -> None:
        self.project, self.runs, self.compared = project, runs, project.compared
        self.cases = cases(project, runs) if among is None else among
        if not self.cases:
            raise no_run(runs)
        self.order = ordered(project, self.cases) if among is None else [*self.cases]
        self.archives = sorted({one.run.run for one in self.cases.values()})
        linked = [archive for one in self.archives if (archive := runs / one).is_symlink()]
        self.models = {one: Model.of_archive(runs / one) for one in self.archives}
        self._con, self._defined, self._columns, self._rows_of = _connection(runs, *linked), set(), {}, {}
        self._computed: dict[str, dict[str, Path | None]] = {}
        self._keys = {one: found for one in self.archives if (found := key(runs / one))}
        self.slices = {
            name: found
            for name, one in self.cases.items()
            if (found := self._keys.get(one.run.run)) and found != self.compared
        }
        _create(self._con, 'cases', _cases(self.compared, self.cases))
        named = [(one.run.run, one.label, name, one.together) for name, one in self.cases.items()]
        columns = {'archive': pl.String, 'label': pl.String, 'name': pl.String, 'together': pl.Int64}
        _create(self._con, OF_ARCHIVE, pl.DataFrame(named, schema=columns, orient='row'))
        self._con.execute(f'create view records as {self._records()}')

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
            statement = sql.statement(self._con, f'from {sql.name(text)}' if text in self.project.views else text)
            _define(self._con, self.project, statement, self._create_table, self._defined)
            rows = self._con.sql(statement)
            return (rows if limit is None else rows.limit(limit)).pl()
        except duckdb.InterruptException as error:
            raise ProjectError(f'The query was stopped after {seconds:g} seconds') from error
        except duckdb.CatalogException as error:
            raise ProjectError(self._no_such(error, statement)) from error
        except duckdb.Error as error:
            raise ProjectError(str(error)) from error
        finally:
            timer.cancel()

    def _no_such(self, error: duckdb.CatalogException, statement: str) -> str:
        """What a query names that there is none of. For a table, that is with those there are."""
        missing = re.match(r'Catalog Error: Table with name (.+?) does not exist', str(error))
        if not missing:
            return str(error)
        written = {name: f'{schema}.{name}' for schema, name in sql.tables(self._con, statement) if schema}
        entries = {
            f'{schema}.{file.stem}': None
            for schema, below in SCHEMAS.items()
            for one in self.archives
            for file in sorted((self.runs / one / below).glob('*'))
        }
        balances = {
            f'{TERMS}.{name}': None
            for model in self.models.values()
            for name in model.spec.constraints.keys() - terms.refused(model).keys()
        }
        there = ', '.join(['cases', 'records', *self.project.views, *entries, *sorted(balances)])
        return f"There is no table '{written.get(missing[1], missing[1])}'. The tables are: {there}"

    def query_once(self, text: str) -> pl.DataFrame:
        """The rows of *text*, remembered: for the few rows that every chart of a dimension needs again."""
        if text not in self._rows_of:
            self._rows_of[text] = self.query(text)
        return self._rows_of[text]

    def columns(self, table: str) -> pl.Schema:
        """The columns of a table, by its name with its schema.

        Raises:
            ProjectError: No run has it.
        """
        if table not in self._columns:
            is_computed = table.partition('.')[0] in computed.SCHEMAS
            self._columns[table] = self.query(
                self._no_rows(table) if is_computed else f'from {sql.table(table)}', limit=0
            ).schema
        return self._columns[table]

    def table(self, show: str) -> str:
        """The table of *show*, as ``primal.p`` for ``p``, looked up as a query looks it up.

        Raises:
            ProjectError: No run has it, it is no balance, or it is an expression that no run can evaluate.
        """
        if not is_name(show) or show.startswith(f'{TERMS}.'):
            table = show if is_name(show) else f'{EVALUATE}.{show}'
            self.columns(table)
            return table
        for table in [show] if '.' in show else [f'{schema}.{show}' for schema in SEARCHED]:
            try:
                self.columns(table)
            except ProjectError:
                continue
            return table
        raise ProjectError(f"No run has '{show}' yet. Solve a model that declares it")

    def model(self, case: str) -> Model:
        """What *case* was solved by."""
        return self.models[self.cases[case].run.run]

    def nature(self, case: str, table: str) -> Nature:
        """What the spec of *case* says of its entries, and of *table* where that is an expression that it can evaluate."""
        model = self.model(case)
        return model.nature_of(table) if case in self.having(table) else model.nature

    def unit(self, table: str, some: Collection[str]) -> str | None:
        """What *table* is in before it is aggregated, as the spec of any of the cases *some* can tell."""
        able = (self.model(case) for case in self.having(table) if case in some)
        found = (terms.unit(self.project.units, model, table) for model in able)
        return next((one for one in found if one), None)

    def dims(self, case: str, table: str) -> list[str]:
        """The dimensions of a parameter, or the columns of the labels of a dimension, in *case*."""
        name, spec = table.partition('.')[2], self.model(case).spec
        dims = spec.parameters[name].dims if name in spec.parameters else {name} & spec.dimensions.keys()
        return [one for one in source.label_columns(spec, dims) if one != self.compared]

    def shared_note(self, table: str, some: Collection[str]) -> str | None:
        """What to say of *table* where it does not tell labels apart that were solved as one, in any of the cases *some*."""
        together = [case for case in some if self.cases[case].together > 1 and not table.startswith('source.')]
        models = [self.model(case) for case in self.having(table) if case in together]
        if all(self.compared in source.label_columns(one.spec, self._dims(one, table)) for one in models):
            return None
        return (
            f'{table.partition(".")[2]} does not tell one {self.compared} from another. '
            f'Several were solved as one, so this is what it is for all of them together.'
        )

    def _dims(self, model: Model, table: str) -> Iterable[str]:
        """The dimensions of an answer, and the one that is compared where *model* does not have it."""
        built, (schema, _, name) = model.spec.program, table.partition('.')
        if (body := model.body(table)) is not None:
            return body.dims
        there = built.variables if schema == 'primal' else built.constraints
        return there[name].dims if name in there else [self.compared]

    def labels(self, dim: str) -> str:
        """Where every label of *dim* is with its case, as SQL: with the dimension, or with the solves where it is what names a window."""
        with suppress(ProjectError):
            self.columns(f'source.{dim}')
            return f'from source.{sql.name(dim)}'
        return 'from records'

    def terms(self, name: str) -> list[Term]:
        """The terms of the constraint *name* in every case, each once, in the order a chart has them.

        Raises:
            ProjectError: No run has it, or it is no balance.
        """
        found = {}
        for archive in self._archives(self.having(f'{TERMS}.{name}')):
            for one in terms.labelled(self.models[archive], name, self.runs / archive):
                found.setdefault(one.name, one)
        return sorted(found.values(), key=lambda one: one.rank)

    def _archives(self, some: Iterable[str]) -> list[str]:
        """The archives of the cases *some*, each once."""
        return list(dict.fromkeys(self.cases[case].run.run for case in some))

    def compute(self, table: str, some: Collection[str]) -> None:
        """Evaluate *table*, a balance or an expression, in the cases *some*, which may take a second for each run that never had it.

        Raises:
            ProjectError: None of them has it, or none can evaluate it.
        """
        schema, _, name = table.partition('.')
        files = self._computed.setdefault(table, {})
        missing = [one for one in self._archives(self.having(table, some)) if one not in files]
        for one in missing:
            files[one] = computed.read(self.runs, one, table, self.models[one])
        if not any(files.values()):
            raise ProjectError(f"No run has a solution to evaluate '{name}' at")
        if twin := next((one for one in self._computed if one != table and one.lower() == table.lower()), None):
            raise ProjectError(
                f"'{twin}' and '{table}' differ in the case of a letter alone, and SQL has one table for both"
            )
        if missing:
            rows = self._read([file.as_posix() for file in files.values() if file], self.runs / computed.FOLDER)
            self._con.execute(f'create or replace view {schema}.{sql.name(name)} as {self._by_case(rows)}')
            self._defined.add((schema, name))

    def _no_rows(self, table: str) -> str:
        """The columns that *table* has, as SQL, before it is evaluated for any run."""
        found = {}
        for case in self.having(table):
            model = self.model(case)
            dims = self._dims(model, table)
            if case in self.slices and not (model.axis['each'] == 'window' and model.axis['dim'] in dims):
                found.setdefault(self.slices[case], 'records')
            columns = source.label_columns(model.spec, dims)
            found |= {dim: f'source.{sql.name(dim)}' for dim in columns if dim not in found}
        found.pop(self.compared, None)
        named = ''.join(f'(select {sql.name(dim)} from {of} limit 0) as {sql.name(dim)}, ' for dim, of in found.items())
        term = f"''::varchar as {terms.TERM}, " if table.startswith(f'{TERMS}.') else ''
        return f"select ''::varchar as {sql.name(self.compared)}, {named}{term}0::double as value"

    def having(self, table: str, some: Collection[str] | None = None) -> list[str]:
        """The cases, or those among *some*, that can evaluate *table*, and all of them where a run stores it.

        Raises:
            ProjectError: None can, and this is why the last could not.
        """
        schema, _, name = table.partition('.')
        cases = [case for case in self.cases if some is None or case in some]
        if schema not in computed.SCHEMAS or not cases:
            return cases
        able, why = set(), ProjectError(f"No run has a balance '{name}' yet. Solve a model that declares it")
        for one in self._archives(cases):
            model = self.models[one]
            if schema == TERMS and name not in model.spec.constraints:
                continue
            try:
                terms.of(model, name) if schema == TERMS else model.body(table)
                able.add(one)
            except ProjectError as error:
                why = error
        if not able:
            raise why
        return [case for case in cases if self.cases[case].run.run in able]

    @cached_property
    def aliases(self) -> dict[str, str]:
        """The dimensions without a table of their own in any run, each with the one whose labels it takes."""
        return {name: dim for model in self.models.values() for name, dim in model.nature.aliases.items()}

    @cached_property
    def palette(self) -> Palette:
        """What each label of the project is drawn in, whichever cases it has."""
        return Palette(self.project, self.runs)

    def _create_table(self, schema: str, name: str) -> None:
        """Create ``<schema>.<name>`` over every case that has it, an alias having the labels of its dimension."""
        if schema in computed.SCHEMAS:
            self.compute(f'{schema}.{name}', self.cases)
        elif rows := self._rows(schema, name):
            self._con.execute(f'create view {schema}.{sql.name(name)} as {rows}')
        elif schema == 'source' and (dim := self.aliases.get(name)):
            self._con.execute(
                f'create view source.{sql.name(name)} as '
                f'select * rename ({sql.name(dim)} as {sql.name(name)}) from ({self._rows(schema, dim)})'
            )

    def _rows(self, schema: str, name: str) -> str | None:
        """The rows of a table over the cases, as SQL: from one file for a solve, and from one per slice for a sweep.

        Windows of a rolling horizon overlap, so a row is that of the window
        that decides it for good, and which one that is, is no label of it.
        """
        under, found = f'{SCHEMAS[schema]}/{name}', defaultdict(list)
        for one in self.archives:
            folder = self.runs / one
            for file in [folder / f'{under}.parquet', *sorted((folder / under).glob('*.parquet'))]:
                if file.is_file():
                    found[None if schema == 'source' else self._window(one)].append(file.as_posix())
        rows = []
        for window, files in found.items():
            text = self._read(files, self.runs)
            if window and window[1] in self._con.sql(text).columns:
                ends = [(self.runs / one / HORIZON).as_posix() for one in self._keys if self._window(one) == window]
                text = (
                    f'select * exclude ({sql.name(window[0])}) from ({text}) '
                    f'semi join ({self._read(ends, self.runs)}) using ({ARCHIVE}, {sql.names(window)})'
                )
            rows.append(text)
        if not rows:
            return None
        text = ' union all by name '.join(f'select * from ({text})' for text in rows)
        return self._by_case(self._rounded(text, name) if schema == 'primal' else text)

    def _by_case(self, rows: str) -> str:
        """*rows*, which say what archive each is from, as those of its cases.

        A row at a compared label is of the case with that label, and one that
        is at none is of each that the archive has.
        """
        compared = sql.name(self.compared)
        there = [column for column in self._con.sql(rows).columns if column == self.compared]
        named = f'select one.name as {compared}, row.* exclude ({", ".join([ARCHIVE, *map(sql.name, there)])})'
        text = f'{named} from ({rows}) as row join {OF_ARCHIVE} as one on row.{ARCHIVE} = one.archive'
        if not there:
            return text
        return f'{text} and row.{compared}::varchar = one.label union all {text} where row.{compared} is null'

    def _records(self) -> str:
        """``records`` over the record of every archive, which names a slice as text: it is cast to the type of its own dimension."""
        files = [
            file.as_posix() for one in self.archives for file in sorted((self.runs / one / 'answer').glob('record*'))
        ]
        record = _parquet([file if file.endswith('.parquet') else f'{file}/*.parquet' for file in files])
        slices = ''
        for name in sorted({*self._keys.values()}):
            of = [
                (self.runs / one / 'answer' / 'keys.parquet').as_posix()
                for one in self._keys
                if self._keys[one] == name
            ]
            ((_, dtype, *_),) = self._con.execute(f'describe select {sql.name(name)} from {_parquet(of)}').fetchall()
            slices += f'case slice_axis when {sql.quoted(name)} then slice::{dtype} end as {sql.name(name)}, '
        rows = f'select {_archive(self.runs)} as {ARCHIVE}, {slices}{", ".join(RECORDS)} from {record}'
        return (
            f'select solved.* replace (if(one.together > 1, null, solved.objective) as objective) '
            f'from ({self._by_case(rows)}) as solved join {OF_ARCHIVE} as one on solved.{sql.name(self.compared)} = one.name'
        )

    def _rounded(self, rows: str, name: str) -> str:
        """*rows* of the variable *name*, whole where its spec has it whole: a solver calls 0.9999999 one as well."""
        declared = {one: model.spec.variables.get(name) for one, model in self.models.items()}
        whole = [archive for archive, one in declared.items() if one and one.domain in WHOLE]
        if not whole:
            return rows
        near = f'{ARCHIVE} in ({", ".join(map(sql.quoted, whole))}) and abs(value - round(value)) <= {NEAR}'
        return f'select * replace (case when {near} then round(value) + 0 else value end as value) from ({rows})'

    def _window(self, archive: str) -> tuple[str, str] | None:
        """The columns that name a window of *archive*, a rolling horizon, and what it rolls along; ``None`` for any other."""
        axis = self.models[archive].axis
        return (self._keys[archive], axis['dim']) if axis and axis['each'] == 'window' else None

    def _read(self, files: list[str], folder: Path) -> str:
        """The rows of *files*, each with the archive it is of, which is the folder below *folder* that its file is in."""
        return _unpacked(
            self._con, f'select * exclude ({FILE}), {_archive(folder)} as {ARCHIVE} from {_parquet(files)}'
        )


@dataclass(frozen=True)
class Shapes:
    """The columns of every table that a case will have, known from its spec before anything is solved.

    Attributes:
        compared: The column that tells one case from another, which is the first of each.
        model: What it is solved by.
        key: The column that tells the slices apart, with its type.
        tables: The columns of its entries, by the table of each, as ``primal.p``.
        limits: Why a constraint is no balance, by its name.
    """

    compared: str
    model: Model
    key: Mapping[str, pl.DataType]
    tables: Mapping[str, pl.Schema]
    limits: Mapping[str, str]

    @classmethod
    def of(cls, model: Model, sources: Mapping[str, pl.Schema], compared: str) -> Shapes:
        """Those of a case that *model* solves, whose sources have the columns that *sources* names."""
        axis, built, key = model.axis, model.spec.program, {}
        if axis:
            along = axis['dim'] if axis['each'] == 'label' else f'{axis["dim"]}_start'
            dtype = next((found[axis['dim']] for found in sources.values() if axis['dim'] in found), None)
            key = {axis.get('key_name') or along: dtype} if dtype is not None else {}
            key.pop(compared, None)
        found = cls(compared, model, key, {}, terms.refused(model))
        declared = {'primal': built.variables, 'dual': built.constraints, 'expression': built.expressions}
        tables = {
            f'{schema}.{name}': found.numbers(one.dims)
            for schema, some in declared.items()
            for name, one in some.items()
        }
        tables |= {
            f'{TERMS}.{name}': pl.Schema({**tables[f'dual.{name}'], terms.TERM: pl.String})
            for name in built.constraints.keys() - found.limits.keys()
        }
        tables |= {f'source.{name}': found.by_case(schema) for name, schema in sources.items()}
        tables |= {
            f'source.{name}': found.by_case(
                {name if column == one.alias else column: dtype for column, dtype in sources[one.alias].items()}
            )
            for name, one in built.dimensions.items()
            if one.alias in sources
        }
        return replace(found, tables=tables)

    def numbers(self, dims: Iterable[str]) -> pl.Schema:
        """The columns of numbers over *dims*. What a window decides along its own dimension belongs to no window."""
        dims, axis = [*dims], self.model.axis
        whole = axis and axis['each'] == 'window' and axis['dim'] in dims
        labels = {name: source.TYPES[dtype] for name, dtype in source.label_columns(self.model.spec, dims).items()}
        return self.by_case({**({} if whole else self.key), **labels, 'value': pl.Float64})

    def by_case(self, columns: Mapping[str, pl.DataType]) -> pl.Schema:
        """*columns* of a table as those of the cases, the one that tells them apart in front."""
        others = {name: one for name, one in columns.items() if name != self.compared}
        return pl.Schema({self.compared: pl.String(), **others})

    def columns(self, show: str) -> pl.Schema:
        """The columns of the entry or the expression *show*.

        Raises:
            ProjectError: The spec has no such entry, it has no numbers, or mathspec refuses the expression.
        """
        if not is_name(show):
            return self.numbers(self.model.body(self.table(show)).dims)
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
        """The table of *show*, looked up as a query looks it up."""
        if not is_name(show):
            return f'{EVALUATE}.{show}'
        names = [show] if '.' in show else [f'{schema}.{show}' for schema in SEARCHED]
        return next((name for name in names if name in self.tables), show)

    def unit(self, show: str, units: Units) -> str | None:
        """What *show* is in before it is aggregated, where *units* say enough to know."""
        return terms.unit(units, self.model, self.table(show))


def check(project: Project, shapes: Shapes) -> tuple[list[str], dict[str, pl.Schema]]:
    """Every view that names a table or a column that *shapes* do not have, and the columns of the others.

    Each view is bound over empty tables in those shapes, so nothing is solved
    and no row is read.
    """
    con = _connection(project.root / 'views')

    def create(table: str, shape: Mapping[str, pl.DataType]) -> None:
        _create(con, sql.table(table), pl.DataFrame(schema=shape))

    def create_table(schema: str, name: str) -> None:
        if schema == EVALUATE:
            create(f'{EVALUATE}.{name}', shapes.columns(f'({name})'))

    _create(con, 'cases', _cases(shapes.compared, {}))
    _create(con, 'records', pl.DataFrame(schema=shapes.by_case({**shapes.key, **RECORDS})))
    for table, shape in shapes.tables.items():
        create(table, shape)
    problems, columns, defined = [], {}, set()
    for name in project.views:
        try:
            statement = sql.statement(con, f'from {sql.name(name)}')
            _define(con, project, statement, create_table, defined)
            columns[name] = con.sql(statement).limit(0).pl().schema
        except (duckdb.Error, ProjectError) as error:
            problems.append(f'views/{name}.sql: {str(error).splitlines()[0]}')
    return problems, columns


def _connection(*folders: Path) -> duckdb.DuckDBPyConnection:
    """A database with the schemas a query may name, that reads *folders* and nothing else."""
    con = duckdb.connect()
    for schema in (*SCHEMAS, *computed.SCHEMAS):
        con.execute(f'create schema {schema}')
    con.execute(f"set search_path = 'main,{','.join(SEARCHED)}'")
    sql.lock(con, *folders)
    return con


def _define(
    con: duckdb.DuckDBPyConnection,
    project: Project,
    statement: str,
    create_table: Callable[[str, str], None],
    defined: set[tuple[str, str]],
    inside: tuple[str, ...] = (),
) -> None:
    """Create each table and view that *statement* names, and that those name in turn, and no other.

    Opening a table reads the head of every run's file, so the ones a query
    does not name are left alone, and the ones in *defined* are not opened again.
    """
    for schema, name in sorted(sql.tables(con, statement)):
        if not schema and name in project.views:
            if name in inside:
                raise ProjectError(f'views/{name}.sql reads itself')
            if ('', name) not in defined:
                text = sql.statement(con, project.views[name])
                _define(con, project, text, create_table, defined, (*inside, name))
                con.execute(f'create view main.{sql.name(name)} as {text}')
                defined.add(('', name))
            continue
        for candidate in [schema] if schema else SEARCHED:
            if candidate in (*SCHEMAS, *computed.SCHEMAS) and (candidate, name) not in defined:
                create_table(candidate, name)
                defined.add((candidate, name))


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


def _archive(folder: Path) -> str:
    """The archive a row of :func:`_parquet` is from, which is the folder below *folder* that its file is in."""
    return f"split_part({FILE}, '/', {len(folder.as_posix().split('/')) + 1})"


def _cases(compared: str, some: Mapping[str, Case]) -> pl.DataFrame:
    """One row per case, with its name in the column *compared*."""
    rows = [
        (name, one.run.run, one.status, one.answered, one.together, as_text(asked.select), asked.commit, asked.at)
        for name, one in some.items()
        for asked in [one.asked]
    ]
    return pl.DataFrame(rows, schema={compared: pl.String, **CASES}, orient='row')


def _create(con: duckdb.DuckDBPyConnection, table: str, rows: pl.DataFrame) -> None:
    con.register('rows_', rows.to_arrow())
    con.execute(f'create table {table} as from rows_')
    con.unregister('rows_')
