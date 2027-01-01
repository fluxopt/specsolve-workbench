"""What kind of number an entry is, read off the math of the spec, so that it is aggregated as it should be.

Output adds up over technologies and a price does not. What the model
multiplies by a variable is a rate, and what a balance carries from one step to
the next is a stock.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, fields, is_dataclass
from typing import Any, Literal

from mathspec import program
from mathspec.spec import Spec

#: The schema of the expressions that a tile shows, each a table by its text.
EVALUATE = 'evaluate'
#: What such an expression is called among the named ones of a spec while it is read.
TYPED = 'this_expression'


@dataclass(frozen=True)
class Usual:
    """How an entry is aggregated over a dimension where nobody says otherwise, and why."""

    aggregation: Literal['sum', 'mean']
    why: str = ''


def stock(dim: str) -> Usual:
    """How a stock along *dim* is aggregated over it."""
    return Usual('mean', f'a stock along {dim}')


@dataclass(frozen=True)
class Nature:
    """What the math of one spec says of its entries, each known by its table, as ``primal.p``.

    Attributes:
        rates: The entries that are no amounts, each with why.
        stocks: The dimensions along which an entry is carried on, and not made anew.
        amounts: The parameters that stand in a sum with a variable, so they add up as it does.
        uses: The parameters that the math of an entry names.
        filled: What the model takes where the data of a parameter has no row.
        sparse: The entries that may have no row at a coordinate.
        members: The dimensions of an entry that list only some combinations of others, each with those others.
        aliases: The dimensions that take the labels of another, each with that other.
        counted: The dimensions whose labels the model counts more than once, each with the parameter that says how
            often, as ``weight`` does for typical days.
    """

    rates: Mapping[str, str]
    stocks: Mapping[str, frozenset[str]]
    amounts: frozenset[str]
    uses: Mapping[str, frozenset[str]]
    filled: Mapping[str, float]
    sparse: frozenset[str]
    members: Mapping[str, Mapping[str, tuple[str, ...]]]
    aliases: Mapping[str, str]
    counted: Mapping[str, str]

    def usual(self, table: str, dim: str) -> Usual | None:
        """How *table* is aggregated over *dim*, or ``None`` where the math does not say."""
        if dim in self.stocks.get(table, ()):
            return stock(dim)
        if table in self.rates:
            return Usual('mean', self.rates[table])
        if table.startswith('source.') and table not in self.amounts:
            return None
        return Usual('sum')


def of(spec: Spec, typed: str = '') -> Nature:
    """What the math of *spec* says of its entries, the named expression ``TYPED`` being ``evaluate.<typed>``."""
    built = spec.program
    sides = {name: (one.lhs, one.rhs) for name, one in built.constraints.items()}
    bodies = {name: one.expression for name, one in built.expressions.items()}
    bounds = [bound for one in built.variables.values() for bound in (one.lower, one.upper) if bound is not None]
    math = [*_rows(spec), *bodies.values(), *bounds]

    def table(name: str) -> str:
        return f'{EVALUATE}.{typed}' if name == TYPED else f'expression.{name}'

    amounts = {name for one in math for name in _added(one, program.ParameterReference)}
    rates = dict.fromkeys((name for one in math for name in _factors(one)), 'a rate, which the model multiplies')
    divisors = {name for one in math for name in _divisors(one)} - amounts
    rates |= dict.fromkeys(divisors, 'a rate, which the model divides by')
    rates = {f'source.{name}': why for name, why in rates.items()}
    rates |= {f'dual.{name}': 'a price' for name in sides}
    rates |= {table(name): 'a ratio' for name, body in bodies.items() if _is_ratio(body)}

    variables = _stocks(built.constraints.values())
    balances = {name: both for name, both in sides.items() if built.constraints[name].sense == '=='}

    def along(names: Iterable[str]) -> frozenset[str]:
        return frozenset(dim for name in names for dim in variables.get(name, ()))

    stocks = {f'primal.{name}': frozenset(dims) for name, dims in variables.items()}
    stocks |= {table(name): along(_added(body, program.VariableReference)) for name, body in bodies.items()}
    stocks |= {f'terms.{name}': along(names(both, program.VariableReference)) for name, both in balances.items()}

    return Nature(
        rates=rates,
        stocks=stocks,
        amounts=frozenset({f'source.{name}' for name in amounts} - rates.keys()),
        uses={
            **{f'{schema}.{name}': _parameters(both) for name, both in sides.items() for schema in ('dual', 'terms')},
            **{table(name): _parameters(body) for name, body in bodies.items()},
        },
        filled={
            f'source.{name}': float(one.missing)
            for name, one in spec.parameters.items()
            if type(one.missing) in (int, float) and not _has_members(spec, one.dims)
        },
        sparse=frozenset([*_sparse(spec), *map(table, bodies)]),
        members=_members(spec, table),
        aliases={name: one.alias for name, one in spec.dimensions.items() if one.alias},
        counted=counted(spec),
    )


def _rows(spec: Spec) -> list[program.Expression]:
    """Both sides of every constraint, and the objective."""
    built = spec.program
    sides = [side for one in built.constraints.values() for side in (one.lhs, one.rhs)]
    return [*sides, *([built.objective.expression] if built.objective else [])]


def counted(spec: Spec) -> dict[str, str]:
    """Each dimension whose labels the model counts more than once, with the parameter that says how often.

    That is the one parameter over the dimension alone that every sum over it
    multiplies by. Where there are two, neither is it. ``cost`` is none for a
    technology, because a balance adds output up without it.
    """
    found = {}
    for one in _nodes(_rows(spec)):
        if not isinstance(one, program.Sum) or not names(one.operand, program.VariableReference):
            continue
        by = [name for name in factored(one.operand) if spec.parameters[name].dtype in ('int', 'float')]
        for dim in {axis.dimension for axis in one.over}:
            alone = {name for name in by if [*spec.parameters[name].dims] == [dim]}
            found[dim] = found.get(dim, alone) & alone
    return {dim: min(some) for dim, some in found.items() if len(some) == 1}


def factored(node: Any) -> set[str]:
    """The parameters that all of *node* that has a variable is multiplied by."""
    match node:
        case program.ParameterReference():
            return {node.name}
        case program.Multiply():
            return factored(node.left) | factored(node.right)
        case program.Divide():
            return factored(node.numerator)
        case program.Negate() | program.Sum():
            return factored(node.operand)
        case program.ExpressionReference():
            return factored(node.body)
        case program.Add():
            some = [factored(one) for one in (node.left, node.right) if names(one, program.VariableReference)]
            return set.intersection(*some) if some else set()
    return set()


def _sparse(spec: Spec) -> Iterator[str]:
    built = spec.program
    for name, one in spec.parameters.items():
        if one.missing == 'absent' or _has_members(spec, one.dims):
            yield f'source.{name}'
    for schema, group in (('primal', built.variables), ('dual', built.constraints), ('terms', built.constraints)):
        yield from (
            f'{schema}.{name}' for name, one in group.items() if one.where is not None or _has_members(spec, one.dims)
        )


def _members(spec: Spec, expression: Callable[[str], str]) -> dict[str, dict[str, tuple[str, ...]]]:
    """Every dimension with members that an entry has, by its table, which *expression* says of a named expression."""
    built, over = spec.program, {name: tuple(one.over) for name, one in spec.program.dimensions.items() if one.over}
    groups = [('source', spec.parameters), ('primal', built.variables)]
    groups += [('dual', built.constraints), ('terms', built.constraints)]
    dims = {f'{schema}.{name}': one.dims for schema, group in groups for name, one in group.items()}
    dims |= {expression(name): one.dims for name, one in built.expressions.items()}
    found = {table: {dim: over[dim] for dim in some if dim in over} for table, some in dims.items()}
    return {table: some for table, some in found.items() if some}


def _has_members(spec: Spec, dims: Iterable[str]) -> bool:
    """Whether one of *dims* has members, and lists some of their combinations only."""
    return any(spec.program.dimensions[dim].over for dim in dims)


def _nodes(node: Any) -> Iterator[Any]:
    """Every node of an expression, *node* first."""
    if is_dataclass(node):
        yield node
        for one in fields(node):
            yield from _nodes(getattr(node, one.name))
    elif isinstance(node, tuple | list):
        for one in node:
            yield from _nodes(one)


def names(node: Any, kind: type) -> set[str]:
    """The name of every *kind* of reference in *node*."""
    return {one.name for one in _nodes(node) if isinstance(one, kind)}


def _parameters(node: Any) -> frozenset[str]:
    return frozenset(names(node, program.ParameterReference))


def _factors(node: Any) -> Iterator[str]:
    """Every parameter that *node* multiplies by a variable."""
    for one in _nodes(node):
        if isinstance(one, program.Multiply):
            for factor, other in ((one.left, one.right), (one.right, one.left)):
                if names(other, program.VariableReference) and not names(factor, program.VariableReference):
                    yield from _parameters(factor)


def _divisors(node: Any) -> Iterator[str]:
    """Every parameter that *node* divides by, an amount such as a load among them."""
    for one in _nodes(node):
        if isinstance(one, program.Divide):
            yield from _parameters(one.divisor)


def _added(node: Any, kind: type) -> set[str]:
    """The names of *kind* that *node* adds up, a variable times a number being one of them."""
    if isinstance(node, kind):
        return {node.name}
    if isinstance(node, program.Divide):
        return _added(node.numerator, kind) if kind is program.VariableReference else set()
    if isinstance(node, program.Multiply) and kind is program.ParameterReference:
        return set()
    if isinstance(node, program.Translate) and kind is program.VariableReference:
        return set()
    if is_dataclass(node):
        return {name for one in fields(node) for name in _added(getattr(node, one.name), kind)}
    if isinstance(node, tuple | list):
        return {name for one in node for name in _added(one, kind)}
    return set()


def _is_ratio(body: Any) -> bool:
    """Whether a named expression is a price or a share: what it is made of is divided, or is the price of a constraint."""
    while isinstance(body, program.Negate | program.ExpressionReference):
        body = body.operand if isinstance(body, program.Negate) else body.body
    if isinstance(body, program.Multiply):
        return _is_ratio(body.left) or _is_ratio(body.right)
    return isinstance(body, program.Divide | program.Dual)


def _stocks(constraints: Any) -> dict[str, set[str]]:
    """The dimensions along which a balance has a variable twice, once as another step left it, by the variable."""
    found: dict[str, set[str]] = {}
    for rule in constraints:
        if rule.sense != '==':
            continue
        here = _added((rule.lhs, rule.rhs), program.VariableReference)
        for one in _nodes((rule.lhs, rule.rhs)):
            if isinstance(one, program.Translate):
                for name in names(one.operand, program.VariableReference) & here:
                    found.setdefault(name, set()).add(one.along)
    return found
