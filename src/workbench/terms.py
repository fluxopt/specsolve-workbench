"""An equation taken apart: what each of its terms comes to, so that what goes in stands against what goes out.

With all of an equation on one side, its terms come to nothing together. Of
``sum(p, over=tech) + discharge - charge == load``, output and discharge are
above zero, and charging and the load are below it. specsolve works out each
term at the solution, so the numbers are the ones that the solver had.

A term is worked out once for each run and kept beside the runs, under
``.terms-1/``, which can be deleted at any time.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

import polars as pl
from mathspec import program

# The one spelling of a node that mathspec reads back as the same node. It has no public name yet.
from mathspec._spelling import spelled
from mathspec.errors import MathSpecError
from mathspec.spec import Spec

from workbench import maths, nature
from workbench.project import ProjectError
from workbench.units import Units

#: The column that says which term a number is of.
TERM = 'term'
#: Where the terms are kept, below the runs. The number changes with what is in the files.
KEPT = '.terms-1'
#: How many labels a sum may have for each to be a term of its own. A chart has no more colours.
MANY = 8


@dataclass(frozen=True)
class Term:
    """One term of an equation, where all of them are on one side.

    Attributes:
        node: Its maths, without its sign.
        sign: ``1`` or ``-1``.
        by: The dimension it adds up, where each label can be a term of its own.
    """

    node: program.Expression
    sign: int
    by: str | None

    @property
    def text(self) -> str:
        return spelled(self.node)

    @property
    def each(self) -> program.Expression:
        """What is added up over ``by``, or the term itself."""
        return self.node.operand if self.by else self.node

    @property
    def name(self) -> str:
        return _called(self.node)

    @cached_property
    def given(self) -> bool:
        """Whether the data alone decide it, as they do a load."""
        return not nature.names(self.node, program.VariableReference)


@dataclass(frozen=True)
class Part:
    """A term as a chart has it: whole, or one label of what it adds up."""

    name: str
    term: Term
    label: Any = None

    @property
    def of(self) -> str | None:
        """The dimension that it is a label of."""
        return None if self.label is None else self.term.by

    @property
    def rank(self) -> int:
        """Labels come first, in the order and so in the colours of their dimension, and what is given comes last."""
        return 0 if self.label is not None else 2 if self.term.given else 1


def told(some: Sequence[Part]) -> dict[str, dict[str, Any]]:
    """*some* as the page is told of them: by name, the dimension each is a label of, and whether the data alone decide it."""
    return {one.name: {'of': one.of, 'given': one.term.given} for one in some}


def of(spec: Spec, name: str, sweep: Mapping[str, Any] | None = None) -> list[Term]:
    """The terms of the constraint *name*, what decides above zero and what is given below it.

    Args:
        spec: The spec that declares it.
        name: A constraint.
        sweep: How the spec is solved slice by slice, if it is.

    Raises:
        ProjectError: It is a limit, or its terms cannot be told apart.
    """
    rule = spec.program.constraints[name]
    if rule.sense != '==':
        raise ProjectError(f"'{name}' is a limit and no balance, as one side of it may be less than the other")
    if TERM in rule.dims:
        raise ProjectError(f"'{name}' has a dimension '{TERM}' of its own, which its terms cannot have beside it")
    handed = nature.started(sweep)
    if lost := sorted(
        one for one in nature.names((rule.lhs, rule.rhs), program.ParameterReference) if f'source.{one}' in handed
    ):
        raise ProjectError(
            f"'{name}' reads '{lost[0]}', which each {sweep['dim']} takes from the one before it. "
            'A run does not store that, so the terms cannot be told apart'
        )  # fmt: skip
    found = [
        Term(node, sign, _adds(spec, node))
        for side, first in ((rule.lhs, 1), (rule.rhs, -1))
        for node, sign in _split(side, first)
    ]
    if len(found) < 2:
        raise ProjectError(f"'{name}' has one term alone, so there is nothing that it stands against")
    given = [one.sign for one in found if one.given]
    turn = -1 if given and min(given) > 0 else 1
    return [Term(one.node, one.sign * turn, one.by) for one in found]


def refused(spec: Spec, sweep: Mapping[str, Any] | None = None) -> dict[str, str]:
    """The constraints of *spec* that are no balance, each with why."""
    found = {}
    for name in spec.program.constraints:
        try:
            of(spec, name, sweep)
        except ProjectError as error:
            found[name] = str(error)
    return found


def unit(units: Units, written: str, table: str, sweep: Mapping[str, Any] | None = None) -> str | None:
    """What *table* is in, before any of its numbers are put together, where *units* say enough to know.

    An expression follows from what it is made of, and the terms of a balance are in what any one of them is in.

    Raises:
        ProjectError: It is an expression that :func:`workbench.maths.read` refuses.
    """
    spec, (schema, _, name) = nature.loaded(written), table.partition('.')
    found = units.entry(spec, table, maths.body(written, table, sweep))
    if found or schema != 'terms' or name not in spec.constraints:
        return found
    return next((one for term in of(spec, name, sweep) if (one := units.of(spec, term.node))), None)


def parts(archive: Path, name: str, sweep: Mapping[str, Any] | None = None) -> list[Part]:
    """The terms of a run's constraint as a chart has them, in order.

    Raises:
        ProjectError: As :func:`of`.
    """
    spec = nature.loaded((archive / 'spec.yaml').read_text(encoding='utf-8'))
    found = []
    for term in of(spec, name, sweep):
        labels = _labels(archive, spec, term.by) if term.by else []
        found += [(term, label) for label in labels] if 0 < len(labels) <= MANY else [(term, None)]
    short = [term.name if label is None else str(label) for term, label in found]
    long = [term.text if label is None else f'{term.name} {label}' for term, label in found]
    named = [
        Part(brief if short.count(brief) == 1 else full, term, label)
        for (term, label), brief, full in zip(found, short, long, strict=True)
    ]
    return sorted(named, key=lambda one: one.rank)


def kept(runs: Path, run: str, name: str, sweep: Mapping[str, Any] | None = None) -> Path | None:
    """The file with the terms of a run's equation, worked out now if they never were; ``None`` for a run without a solution.

    Raises:
        ProjectError: As :func:`of`, or specsolve does not read the archive.
    """
    archive = runs / run
    try:
        return maths.once(runs / KEPT, archive, name, lambda answer: _worked_out(answer, archive, name, sweep))
    except MathSpecError as error:
        raise ProjectError(f"'{name}' cannot be taken apart: {error}") from error


def _worked_out(answer: Any, archive: Path, name: str, sweep: Mapping[str, Any] | None) -> pl.DataFrame:
    """A row for each term wherever the constraint has one, a term with no value of its own there being a zero."""
    spec, found = nature.loaded((archive / 'spec.yaml').read_text(encoding='utf-8')), parts(archive, name, sweep)
    rule, where = spec.program.constraints[name], spec.constraints[name].where
    there = answer.evaluate(f'({spelled(rule.lhs)}) - ({spelled(rule.rhs)})').rename({'value': 'left'})
    if where is not None:
        holds = {'when': where, 'expression': '1'}
        asked = answer.evaluate({'dims': [*rule.where.dims], 'cases': {'holds': holds}, 'otherwise': '0'})
        there = _beside(there, asked).filter(pl.col('value') == 1).drop('value')
    values = {id(one.term): answer.evaluate(spelled(one.term.each if one.label is not None else one.term.node)) for one in found}  # fmt: skip
    dims = [column for column in there.columns if column != 'left']
    rows = []
    for one in found:
        now = values[id(one.term)]
        if one.label is not None:
            now = now.filter(pl.col(one.of) == one.label).drop(one.of)
        value = pl.col('value').fill_null(0).cast(pl.Float64) * one.term.sign
        rows.append(_beside(there, now).select(*dims, pl.lit(one.name).alias(TERM), value))
    if len({one.name for one in found}) < len(found):
        return pl.concat(rows).group_by(*dims, TERM).agg(pl.col('value').sum())
    return pl.concat(rows)


def _beside(rows: pl.DataFrame, values: pl.DataFrame) -> pl.DataFrame:
    """*rows*, each with the value it has among *values*, which may be of fewer dimensions."""
    on = [column for column in values.columns if column in rows.columns]
    return rows.join(values, on=on, how='left') if on else rows.join(values, how='cross')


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


def _adds(spec: Spec, node: program.Expression) -> str | None:
    """The one dimension of names that *node* is a sum over."""
    if not isinstance(node, program.Sum) or len(node.over) != 1 or node.over[0].column is not None:
        return None
    dimension = spec.program.dimensions[(dim := node.over[0].dimension)]
    return dim if dimension.dtype == 'str' and not dimension.over else None


def _called(node: program.Expression) -> str:
    """A short name for *node*: that of the entry it is about, as ``charge`` for ``hours * 0.9 * charge``."""
    match node:
        case program.Sum() | program.Join() | program.WindowSum() | program.Negate():
            return _called(node.operand)
        case program.Translate(offset=int(steps)):
            return f'{_called(node.operand)} {abs(steps)} {"before" if steps > 0 else "after"}'
        case program.Divide():
            return _called(node.numerator)
        case program.Multiply():
            decided = [one for one in (node.left, node.right) if nature.names(one, program.VariableReference)]
            return _called(decided[0]) if len(decided) == 1 else spelled(node)
        case _:
            return spelled(node)
