"""The model as a reader meets it: every entry of the spec, with its maths, what it is made from, and its data.

An entry is a parameter, a variable, a named expression or a constraint. Each
is known by its table, as a query names it: ``source.load``, ``primal.p``,
``expression.capex``, ``dual.balance``. An equation is there twice: its price,
and what its terms come to, as ``terms.balance``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

import mathspec
from mathspec import program
from mathspec.errors import MathSpecError
from mathspec.spec import Spec

from workbench import bindings, maths, nature, places, sql, terms
from workbench.dashboards import labelled
from workbench.project import Project, ProjectError
from workbench.runs import Model, every, nothing
from workbench.warehouse import Warehouse

#: What a node of the program is a use of: the schema of what it names, and the field that has the name.
USES = {
    program.ParameterReference: ('source', 'name'),
    program.ParameterDefined: ('source', 'name'),
    program.ParameterComparison: ('source', 'name'),
    program.VariableReference: ('primal', 'name'),
    program.VariableDefined: ('primal', 'name'),
    program.ExpressionReference: ('expression', 'name'),
    program.Dual: ('dual', 'constraint'),
}


@dataclass
class Entry:
    """One entry of the spec.

    Attributes:
        table: Where a query finds its values, as ``primal.p``.
        dims: Its dimensions, a sweep's own first where its values have it.
        tex: Its maths, as LaTeX. A parameter has none.
        uses: The table of each entry its maths or its bounds name.
        file: The binding that makes a parameter's rows.
        text: The text of that binding.
        scenarios: The cases whose spec has it, where that is not all of them.
        usual: How it is put together over each dimension, and why, where its maths says so.
        unit: What it is in, where units.yaml says so.
        terms: The terms of an equation once it is solved, in order, as :func:`workbench.terms.told` has them.
    """

    table: str
    dims: list[str]
    description: str
    tex: str | None = None
    uses: list[str] = field(default_factory=list)
    file: str | None = None
    text: str | None = None
    scenarios: list[str] = field(default_factory=list)
    usual: dict[str, nature.Usual] = field(default_factory=dict)
    unit: str | None = None
    terms: dict[str, dict[str, Any]] | None = None


def read(project: Project, runs: Path) -> dict[str, Any]:
    """The entries of the spec of every scenario and of every archive that was put into *runs*, and the dimensions with their labels.

    Returns:
        ``entries``, those of the first scenario first, and ``dimensions``,
        each with the ``kind`` of its labels, whether a sweep ``swept`` it,
        the parameter that the model ``counted`` each label by, whether a
        map knows where they are, as ``placed``, and, once something has run, its ``labels`` in order.

    Raises:
        ProjectError: No scenario whose spec loads, and no archive.
    """
    cases, warehouse = models(project, runs), _warehouse(project, runs)
    found: dict[str, Entry] = {}
    for case, model in cases.items():
        for entry in _entries(project, model):
            found.setdefault(entry.table, entry).scenarios.append(case)
    for entry in found.values():
        _told(project, warehouse, entry, cases)
        if entry.table.startswith('terms.'):
            entry.terms = _parts(warehouse, entry.table.removeprefix('terms.')) if warehouse else {}
    natures = [nature.written(model.written) for model in cases.values()]
    declared = {
        name: one for model in cases.values() for name, one in model.spec.program.dimensions.items() if not one.over
    }
    sliced = _sliced(cases)
    dimensions = [
        *(_dimension(warehouse, name, 'number', 'what the sweep solves one after the other', swept=True) for name in sliced),
        *(_dimension(warehouse, name, KINDS.get(one.dtype, 'text'), one.description or '') for name, one in declared.items() if name not in sliced),
    ]  # fmt: skip
    counted = {dim: by for one in reversed(natures) for dim, by in one.counted.items()}
    aliases = {name: dim for one in natures for name, dim in one.aliases.items()}
    placed = places.files(project)
    for one in dimensions:
        one['counted'] = counted.get(one['name'])
        one['placed'] = one['name'] in placed or aliases.get(one['name']) in placed
    return {'entries': list(found.values()), 'dimensions': dimensions}


def expression(project: Project, runs: Path, text: str) -> Entry:
    """An expression over the entries, as an entry itself: ``maths.<text>``.

    Raises:
        ProjectError: No case whose spec has all that it names, and why the first has not.
    """
    cases, found, refused = models(project, runs), {}, []
    for case, model in cases.items():
        try:
            maths.read(model.written, text, model.sweep)
            found[case] = maths.within(model.written, text)
        except ProjectError as error:
            refused.append(error)
    if not found:
        raise refused[0]
    one = next(iter(found.values()))
    body = one.program.expressions[maths.CALLED]
    entry = Entry(
        f'{maths.MATHS}.{text}',
        [*bindings.labels(one, body.dims)],
        '',
        (_tex(one, maths.CALLED) or '').partition(' = ')[2] or None,
        [f'{schema}.{used}' for schema, used in dict.fromkeys(_uses(body))],
        scenarios=list(found),
    )
    _told(project, _warehouse(project, runs), entry, cases)
    return entry


def models(project: Project, runs: Path) -> dict[str, Model]:
    """The model of every scenario that has one, and of every archive that was put into *runs*, by the name of its case.

    Raises:
        ProjectError: There is none, and this is why.
    """
    found, refused = {}, []
    for scenario in project.scenarios:
        try:
            found[scenario] = Model(project.case(scenario).spec.to_yaml(), project.plan.sweep)
        except ProjectError as error:
            refused += error.problems
    for one in every(runs):
        if one.given:
            found.setdefault(one.run, Model.of(runs / one.run))
    if not found:
        raise ProjectError(*refused) if refused else nothing(runs)
    return found


def _sliced(cases: Mapping[str, Model]) -> list[str]:
    """What the sweeps cut the sources of the *cases* by, each once."""
    return list(dict.fromkeys(filter(None, (bindings.sliced(model.sweep) for model in cases.values()))))


def _warehouse(project: Project, runs: Path) -> Warehouse | None:
    try:
        return Warehouse(project, runs)
    except ProjectError:
        return None


def _told(project: Project, warehouse: Warehouse | None, entry: Entry, cases: Mapping[str, Model]) -> None:
    """Have *entry* say what follows from the runs and the maths of the first case that has it."""
    model = cases[entry.scenarios[0]]
    entry.scenarios = [] if len(entry.scenarios) == len(cases) else entry.scenarios
    stored = _stored(warehouse, entry.table) if warehouse else []
    entry.dims = [*(dim for dim in _sliced(cases) if dim in stored and dim not in entry.dims), *entry.dims]
    schema, _, text = entry.table.partition('.')
    one = maths.written(model.written, text) if schema == maths.MATHS else nature.written(model.written)
    usual = {dim: one.usual(entry.table, dim, nature.handed(model.sweep)) for dim in entry.dims}
    entry.usual = {dim: how for dim, how in usual.items() if how}
    entry.unit = terms.unit(project.units, model.written, entry.table, model.sweep)


#: The kind of a dimension's labels, by the dtype the spec declares: a chart runs along a number or a time.
KINDS = {'int': 'number', 'float': 'number', 'datetime': 'time'}


def _dimension(
    warehouse: Warehouse | None, name: str, kind: str, description: str, swept: bool = False
) -> dict[str, Any]:
    labels = _labels(warehouse, name) if warehouse else []
    if any(isinstance(label, str) for label in labels):
        kind = 'text'
    return {'name': name, 'kind': kind, 'swept': swept, 'description': description, 'labels': labels}


def _labels(warehouse: Warehouse, name: str) -> list[Any]:
    """The labels of a dimension, in order, a sweep's own being those that were solved."""
    try:
        solved = warehouse.query(
            f'select distinct {sql.name(name)} as label from solves where label is not null order by all'
        )
        return solved['label'].to_list()
    except ProjectError:
        return labelled(warehouse, name, [])


def _stored(warehouse: Warehouse, table: str) -> list[str]:
    """The columns of *table* over the runs, none where no run has it."""
    try:
        return warehouse.columns(table).names()
    except ProjectError:
        return []


def _parts(warehouse: Warehouse, name: str) -> dict[str, dict[str, Any]]:
    """The terms of an equation in the runs, none where no run has it."""
    try:
        return terms.told(warehouse.parts(name))
    except ProjectError:
        return {}


def _entries(project: Project, model: Model) -> Iterator[Entry]:
    files, spec = bindings.files(project), model.spec
    built = spec.program
    for name, one in spec.parameters.items():
        file = files.get(name)
        text = file.read_text() if file else None
        yield Entry(
            f'source.{name}',
            [*bindings.labels(spec, one.dims)],
            one.description or '',
            file=file and f'bindings/{file.name}',
            text=text,
        )
    for schema, group in (('primal', built.variables), ('expression', built.expressions), ('dual', built.constraints)):
        for name, one in group.items():
            uses = [f'{found}.{used}' for found, used in dict.fromkeys(_uses(one))]
            table = f'{schema}.{name}'
            yield Entry(
                table,
                [*bindings.labels(spec, one.dims)],
                one.description or '',
                _tex(spec, name),
                [use for use in uses if use != table],
            )
    limits = terms.refused(spec, model.sweep)
    for name, one in built.constraints.items():
        if name not in limits:
            uses = [f'{found}.{used}' for found, used in dict.fromkeys(_uses(one))]
            dims = [*bindings.labels(spec, one.dims), terms.TERM]
            yield Entry(f'terms.{name}', dims, one.description or '', _tex(spec, name), uses)


def _tex(spec: Spec, name: str) -> str | None:
    """The line the typeset spec has for *name*; none where a variable and a constraint share it, which names two."""
    try:
        return mathspec.typeset_line(spec, name, 'latex', inline_expressions=False)
    except MathSpecError:
        return None


def _uses(node: Any) -> Iterator[tuple[str, str]]:
    """Every entry that *node* names, in the order it names them, a named expression counting as itself."""
    if use := USES.get(type(node)):
        schema, name = use
        yield schema, getattr(node, name)
    elif is_dataclass(node):
        for one in fields(node):
            yield from _uses(getattr(node, one.name))
    elif isinstance(node, tuple | list):
        for one in node:
            yield from _uses(one)
