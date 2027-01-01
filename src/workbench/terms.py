"""The terms of a balance: what each comes to, so that what goes in stands against what goes out.

A balance is a constraint that is an equation, and with all of it on one side its
terms come to nothing together. Of ``sum(p, over=tech) + discharge == load``,
output and discharge are above zero and the load is below it. specsolve
evaluates each term at the solution, so the numbers are those of the solver.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import polars as pl
from mathspec import program

# The one spelling of a node that mathspec reads back as the same node. It has no public name yet.
from mathspec._spelling import spelled
from mathspec.spec import Spec

from workbench import nature
from workbench.model import Model
from workbench.project import ProjectError
from workbench.units import Units

#: The schema of the balances, each a table by the name of its constraint.
TERMS = 'terms'
#: The column that says which term a number is of.
TERM = 'term'
#: How many labels a sum may have for each to be a term of its own. A chart has no more colours.
MANY = 8


@dataclass(frozen=True)
class Term:
    """One term of a balance, where all of them are on one side.

    Attributes:
        name: What a chart calls it.
        node: Its math, without its sign.
        sign: ``1`` or ``-1``.
        dim: The dimension of names it adds up, each label of which can be a term of its own.
        label: The label of ``dim`` that it is, where it is one.
    """

    name: str
    node: program.Expression
    sign: int
    dim: str | None
    label: Any = None

    @property
    def is_data(self) -> bool:
        """Whether the data alone decide it, as they do a load."""
        return not nature.names(self.node, program.VariableReference)

    @property
    def rank(self) -> int:
        """Labels come first, in the order and so in the colours of their dimension, and data comes last."""
        return 0 if self.label is not None else 2 if self.is_data else 1

    @property
    def text(self) -> str:
        """What specsolve evaluates for it: for a label, what is added up over its dimension."""
        return spelled(self.node if self.label is None else self.node.operand)


def as_json(terms: Sequence[Term]) -> dict[str, dict[str, Any]]:
    """*terms* for the page: by name, the dimension each is a label of, and whether the data alone decide it."""
    return {one.name: {'dim': None if one.label is None else one.dim, 'is_data': one.is_data} for one in terms}


def of(model: Model, name: str) -> list[Term]:
    """The terms of the constraint *name*, with data below zero.

    Raises:
        ProjectError: It is a limit, or its terms cannot be told apart.
    """
    constraint = model.spec.program.constraints[name]
    if constraint.sense != '==':
        raise ProjectError(f"'{name}' is a limit and no balance, as one side of it may be less than the other")
    if TERM in constraint.dims:
        raise ProjectError(f"'{name}' has a dimension '{TERM}' of its own, which its terms cannot have beside it")
    if why := model.unstored((constraint.lhs, constraint.rhs)):
        raise ProjectError(f"'{name}' {why}, so the terms cannot be told apart")
    found = [
        Term(_name(node), node, sign, _names(model.spec, node))
        for side, first in ((constraint.lhs, 1), (constraint.rhs, -1))
        for node, sign in _split(side, first)
    ]
    if len(found) < 2:
        raise ProjectError(f"'{name}' has one term alone, so there is nothing that it stands against")
    data = [one.sign for one in found if one.is_data]
    return [replace(one, sign=-one.sign) for one in found] if data and min(data) > 0 else found


def refused(model: Model) -> dict[str, str]:
    """The constraints of *model* that are no balance, each with why."""
    found = {}
    for name in model.spec.program.constraints:
        try:
            of(model, name)
        except ProjectError as error:
            found[name] = str(error)
    return found


def unit(units: Units, model: Model, table: str) -> str | None:
    """What *table* is in before any of its numbers are aggregated, where *units* say enough to know.

    An expression follows from what it is made of, and a balance is in what any one of its terms is in.

    Raises:
        ProjectError: It is an expression that :meth:`workbench.model.Model.body` refuses.
    """
    (schema, _, name), body = table.partition('.'), model.body(table)
    if found := units.get(table if schema in ('dual', TERMS) else name):
        return found
    if body is not None:
        return units.of(model.spec, body)
    if schema != TERMS or name not in model.spec.constraints:
        return None
    return next((one for term in of(model, name) if (one := units.of(model.spec, term.node))), None)


def labelled(model: Model, name: str, archive: Path) -> list[Term]:
    """The terms of a constraint as a chart of *archive* has them, in order: a sum over a few names is a term for each.

    Raises:
        ProjectError: As :func:`of`.
    """
    found = []
    for term in of(model, name):
        labels = _labels(archive, model.spec, term.dim) if term.dim else []
        found += [replace(term, label=label) for label in labels] if 0 < len(labels) <= MANY else [term]
    short = [one.name if one.label is None else str(one.label) for one in found]
    long = [one.text if one.label is None else f'{one.name} {one.label}' for one in found]
    names = (brief if short.count(brief) == 1 else full for brief, full in zip(short, long, strict=True))
    return sorted((replace(one, name=name) for one, name in zip(found, names, strict=True)), key=lambda one: one.rank)


def rows(answer: Any, model: Model, name: str, archive: Path) -> pl.DataFrame:
    """A row for each term of a balance wherever the constraint has one, a term without a value there being a zero.

    Raises:
        ProjectError: As :func:`of`.
        MathSpecError: specsolve does not read the archive.
    """
    found, constraint = labelled(model, name, archive), model.spec.program.constraints[name]
    grid = answer.evaluate(f'({spelled(constraint.lhs)}) - ({spelled(constraint.rhs)})').rename({'value': 'left'})
    if (where := model.spec.constraints[name].where) is not None:
        holds = {'when': where, 'expression': '1'}
        admitted = answer.evaluate({'dims': [*constraint.where.dims], 'cases': {'holds': holds}, 'otherwise': '0'})
        grid = _joined(grid, admitted).filter(pl.col('value') == 1).drop('value')
    values = {text: answer.evaluate(text) for text in {one.text for one in found}}
    dims, tables = [column for column in grid.columns if column != 'left'], []
    for one in found:
        own = values[one.text]
        if one.label is not None:
            own = own.filter(pl.col(one.dim) == one.label).drop(one.dim)
        value = pl.col('value').fill_null(0).cast(pl.Float64) * one.sign
        tables.append(_joined(grid, own).select(*dims, pl.lit(one.name).alias(TERM), value))
    table = pl.concat(tables)
    if len({one.name for one in found}) < len(found):
        return table.group_by(*dims, TERM).agg(pl.col('value').sum())
    return table


def _joined(grid: pl.DataFrame, values: pl.DataFrame) -> pl.DataFrame:
    """*grid*, each row with the value it has among *values*, which may be of fewer dimensions."""
    on = [column for column in values.columns if column in grid.columns]
    return grid.join(values, on=on, how='left') if on else grid.join(values, how='cross')


def _labels(archive: Path, spec: Spec, dim: str) -> list[Any]:
    own = spec.program.dimensions[dim].alias or dim
    return pl.read_parquet(archive / 'sources' / f'{own}.parquet')[own].unique(maintain_order=True).to_list()


def _split(node: program.Expression, sign: int) -> Iterator[tuple[program.Expression, int]]:
    """What *node* adds up, each with its sign. A zero, as in ``x - y == 0``, is no term."""
    if isinstance(node, program.Add):
        yield from _split(node.left, sign)
        yield from _split(node.right, sign)
    elif isinstance(node, program.Negate):
        yield from _split(node.operand, -sign)
    elif not (isinstance(node, program.Constant) and node.value == 0):
        yield node, sign


def _names(spec: Spec, node: program.Expression) -> str | None:
    """The one dimension of names that *node* is a sum over."""
    if not isinstance(node, program.Sum) or len(node.over) != 1 or node.over[0].column is not None:
        return None
    dimension = spec.program.dimensions[(dim := node.over[0].dimension)]
    return dim if dimension.dtype == 'str' and not dimension.over else None


def _name(node: program.Expression) -> str:
    """A short name for *node*: that of the entry it is about, as ``charge`` for ``hours * 0.9 * charge``."""
    match node:
        case program.Sum() | program.Join() | program.WindowSum() | program.Negate():
            return _name(node.operand)
        case program.Translate(offset=int(steps)):
            return f'{_name(node.operand)} {abs(steps)} {"before" if steps > 0 else "after"}'
        case program.Divide():
            return _name(node.numerator)
        case program.Multiply():
            decided = [one for one in (node.left, node.right) if nature.names(one, program.VariableReference)]
            return _name(decided[0]) if len(decided) == 1 else spelled(node)
        case _:
            return spelled(node)
