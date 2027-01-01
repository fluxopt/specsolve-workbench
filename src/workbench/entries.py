"""The model as a reader meets it: every entry of the spec, with its math, what it is made from, and its data.

An entry is a parameter, a variable, a named expression or a constraint. Each
is known by its table, as a query names it: ``source.load``, ``primal.p``,
``expression.capex``, ``dual.balance``. A balance is there twice: its price, and
what its terms come to, as ``terms.balance``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

import mathspec
from mathspec import program
from mathspec.errors import MathSpecError
from mathspec.spec import Spec

from workbench import places, source, sql, terms
from workbench.dashboards import in_order
from workbench.model import Model
from workbench.nature import EVALUATE, TYPED, Usual
from workbench.project import Project, ProjectError
from workbench.runs import every, no_run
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
        dims: Its dimensions but for the one that is compared, a sweep's own first where its values have it.
        is_shared: Whether it does not tell one compared label from another, and its spec has those.
        tex: Its math, as LaTeX. A parameter has none.
        uses: The table of each entry its math or its bounds name.
        file: The file that a parameter's rows are from.
        text: The query or the function in it, where it is no table.
        only: The models that have it, by name, where that is not all of them.
        usual: How it is aggregated over each dimension, and why, where its math says so.
        unit: What it is in, where units.yaml says so.
        terms: The terms of a balance once it is solved, in order, with the colour of each or ``None`` for grey.
    """

    table: str
    dims: list[str]
    description: str
    tex: str | None = None
    uses: list[str] = field(default_factory=list)
    file: str | None = None
    text: str | None = None
    only: list[str] = field(default_factory=list)
    is_shared: bool = False
    usual: dict[str, Usual] = field(default_factory=dict)
    unit: str | None = None
    terms: dict[str, str | None] | None = None


def read(project: Project, runs: Path) -> dict[str, Any]:
    """The entries of the model and of that of every archive that was put into *runs*, and the dimensions with their labels.

    Returns:
        ``entries``, those of the first model first, and ``dimensions``, each
        with the ``kind`` of its labels; ``is_axis``, whether a sweep goes along
        it label by label; the parameter it is ``counted_by``; ``has_places``,
        whether a map knows where they are; and, once something has run, its
        ``labels`` in order and the ``colors`` they have.

    Raises:
        ProjectError: No model that loads, and no archive.
    """
    solved, warehouse = models(project, runs), _warehouse(project, runs)
    found: dict[str, Entry] = {}
    for name, model in solved.items():
        for entry in _entries(project, model):
            found.setdefault(entry.table, entry).only.append(name)
    for entry in found.values():
        _complete(project, warehouse, entry, solved)
    natures, axes, known = [model.nature for model in solved.values()], _axes(solved), places.files(project)
    counted = {dim: by for one in reversed(natures) for dim, by in one.counted.items()}
    aliases = {name: dim for one in natures for name, dim in one.aliases.items()}
    declared = {
        name: one
        for model in solved.values()
        for name, one in model.spec.program.dimensions.items()
        if not one.over and name != project.compared
    }
    dimensions = []
    for name, one in declared.items():
        labels = _labels(warehouse, name) if warehouse else []
        dimensions.append({
            'name': name,
            'kind': 'text' if any(isinstance(one, str) for one in labels) else KINDS.get(one.dtype, 'text'),
            'is_axis': name in axes,
            'description': one.description or '',
            'labels': labels,
            'colors': warehouse.palette.given[name] if warehouse else {},
            'counted_by': counted.get(name),
            'has_places': name in known or aliases.get(name) in known,
        })  # fmt: skip
    return {'entries': list(found.values()), 'dimensions': dimensions}


def expression(project: Project, runs: Path, text: str) -> Entry:
    """An expression over the entries, as an entry itself: ``evaluate.<text>``.

    Raises:
        ProjectError: No model that has all that it names, and why the first has not.
    """
    solved, found, refused, table = models(project, runs), {}, [], f'{EVALUATE}.{text}'
    for name, model in solved.items():
        try:
            model.body(table)
            found[name] = model.extended(text)
        except ProjectError as error:
            refused.append(error)
    if not found:
        raise refused[0]
    spec = next(iter(found.values()))
    body = spec.program.expressions[TYPED]
    tex = (_tex(spec, TYPED) or '').partition(' = ')[2] or None
    entry = Entry(table, [*source.label_columns(spec, body.dims)], '', tex, _uses(body), only=list(found))
    _complete(project, _warehouse(project, runs), entry, solved)
    return entry


def models(project: Project, runs: Path) -> dict[str, Model]:
    """The model of the project, as ``spec.yaml``, and that of every archive that was put into *runs*, by the name of its folder.

    Raises:
        ProjectError: There is none, and this is why.
    """
    found, refused = {}, []
    if project.solves:
        try:
            found['spec.yaml'] = Model.of_project(project)
        except ProjectError as error:
            refused += error.problems
    for one in every(runs):
        if one.is_imported:
            found.setdefault(one.run, Model.of_archive(runs / one.run))
    if not found:
        raise ProjectError(*refused) if refused else no_run(runs)
    return found


def _axes(solved: Mapping[str, Model]) -> list[str]:
    """The dimensions that the *solved* models go along label by label, each once."""
    axes = [model.axis for model in solved.values() if model.axis]
    return list(dict.fromkeys(axis['dim'] for axis in axes if axis['each'] == 'label'))


def _warehouse(project: Project, runs: Path) -> Warehouse | None:
    try:
        return Warehouse(project, runs)
    except ProjectError:
        return None


def _complete(project: Project, warehouse: Warehouse | None, entry: Entry, solved: Mapping[str, Model]) -> None:
    """Have *entry* say what follows from the runs and the math of the first model that has it."""
    model, compared, table = solved[entry.only[0]], project.compared, entry.table
    entry.only = [] if len(entry.only) == len(solved) else entry.only
    entry.is_shared = (
        compared in model.spec.dimensions and compared not in entry.dims and not table.startswith('source.')
    )
    columns = _unless_refused(lambda: warehouse.columns(table).names(), []) if warehouse else []
    axes = [dim for dim in _axes(solved) if dim in {*columns, *entry.dims}]
    entry.dims = [dim for dim in dict.fromkeys([*axes, *entry.dims]) if dim != compared]
    entry.usual = {dim: usual for dim in entry.dims if (usual := model.usual(table, dim))}
    entry.unit = terms.unit(project.units, model, table)
    if table.startswith(f'{terms.TERMS}.'):
        name = table.partition('.')[2]
        entry.terms = (
            _unless_refused(lambda: warehouse.palette.of_terms(warehouse.terms(name)), {}) if warehouse else {}
        )


def _unless_refused[T](work: Callable[[], T], other: T) -> T:
    try:
        return work()
    except ProjectError:
        return other


#: The kind of a dimension's labels, by the dtype the spec declares: a chart runs along a number or a time.
KINDS = {'int': 'number', 'float': 'number', 'datetime': 'time'}


def _labels(warehouse: Warehouse, name: str) -> list[Any]:
    """The labels of a dimension, in order, a sweep's own being those that were solved."""
    try:
        solved = warehouse.query(
            f'select distinct {sql.name(name)} as label from records where label is not null order by all'
        )
        return solved['label'].to_list()
    except ProjectError:
        return in_order(warehouse, name, [])


def _entries(project: Project, model: Model) -> Iterator[Entry]:
    files, spec = source.files(project), model.spec
    built = spec.program
    for name, one in spec.parameters.items():
        file = files.get(name)
        text = file.read_text(encoding='utf-8') if file and file.suffix in source.MADE else None
        yield Entry(
            f'source.{name}',
            [*source.label_columns(spec, one.dims)],
            one.description or '',
            file=file and f'sources/{file.name}',
            text=text,
        )
    for schema, group in (('primal', built.variables), ('expression', built.expressions), ('dual', built.constraints)):
        for name, one in group.items():
            table, dims = f'{schema}.{name}', [*source.label_columns(spec, one.dims)]
            uses = [use for use in _uses(one) if use != table]
            yield Entry(table, dims, one.description or '', _tex(spec, name), uses)
    limits = terms.refused(model)
    for name, one in built.constraints.items():
        if name not in limits:
            dims = [*source.label_columns(spec, one.dims), terms.TERM]
            yield Entry(f'{terms.TERMS}.{name}', dims, one.description or '', _tex(spec, name), _uses(one))


def _tex(spec: Spec, name: str) -> str | None:
    """The line the typeset spec has for *name*; none where a variable and a constraint share it, which names two."""
    try:
        return mathspec.typeset_line(spec, name, 'latex', inline_expressions=False)
    except MathSpecError:
        return None


def _uses(node: Any) -> list[str]:
    """The table of every entry that *node* names, each once and in order, a named expression counting as itself."""
    if use := USES.get(type(node)):
        schema, name = use
        return [f'{schema}.{getattr(node, name)}']
    parts = [getattr(node, one.name) for one in fields(node)] if is_dataclass(node) else node
    return list(dict.fromkeys(use for one in parts for use in _uses(one))) if isinstance(parts, tuple | list) else []
