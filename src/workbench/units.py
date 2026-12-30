"""What numbers are in, as ``units`` says it of the entries, and what adding up and multiplying makes of that.

A unit is text and nothing is converted. MW times h is MWh, EUR/MW by h is
EUR/MWh, and where ``units`` does not say enough to know, nothing is said.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Annotated

from mathspec import program
from mathspec.spec import Spec
from pydantic import ConfigDict, Field, RootModel

from workbench import nature


class Units(RootModel[Mapping[str, Annotated[str, Field(coerce_numbers_to_str=True)]]]):
    """What each entry is in, named as a tile's ``show`` names it, and what one label of a dimension counts.

    ``{p: MW, hour: h, dual.balance: EUR/MW}`` says that MW added up over hours
    are MWh. ``1`` is a count.
    """

    model_config = ConfigDict(frozen=True)

    root: Mapping[str, Annotated[str, Field(coerce_numbers_to_str=True)]] = {}

    def said(self, name: str) -> str | None:
        """What the entry or the dimension *name* is in, if that is said."""
        return self.root.get(name)

    def entry(self, spec: Spec, table: str, body: program.Expression | None = None) -> str | None:
        """What an entry of *spec* is in by its *table*, as ``primal.p``. That of an expression may follow from its *body*."""
        name = table if table.startswith(('dual.', 'terms.')) else table.partition('.')[2]
        return self.said(name) or (None if body is None else self.of(spec, body))

    def of(self, spec: Spec, node: program.Expression) -> str | None:
        """What *node*, an expression over the entries of *spec*, comes to. A number in it may have a unit nobody named."""
        match node:
            case program.ParameterReference() | program.VariableReference():
                return self.said(node.name)
            case program.ExpressionReference():
                return self.said(node.name) or self.of(spec, node.body)
            case program.Dual():
                return self.said(f'dual.{node.constraint}')
            case program.Negate() | program.Join() | program.Translate():
                return self.of(spec, node.operand)
            case program.Add():
                one, other = self.of(spec, node.left), self.of(spec, node.right)
                return one if one == other else None
            case program.Multiply():
                return times(self.of(spec, node.left), self.of(spec, node.right))
            case program.Divide():
                return per(self.of(spec, node.numerator), self.of(spec, node.divisor))
            case program.Sum():
                return self._summed(spec, node)
        return None

    def _summed(self, spec: Spec, node: program.Sum) -> str | None:
        unit, by = self.of(spec, node.operand), nature.factored(node.operand)
        counted = nature.counted(spec)
        for dim in {axis.dimension for axis in node.over}:
            scale = spec.dimensions[dim].dtype in ('int', 'float', 'datetime')
            unit = self.over(unit, dim, scale=scale, counted=counted.get(dim) in by)
        return unit

    def over(self, unit: str | None, dim: str, *, scale: bool, counted: bool) -> str | None:
        """What numbers in *unit* are in once they are added up over *dim*, or ``None`` where that is not known.

        Things beside each other, such as regions, add up to more of the same.

        Args:
            unit: What they are in before.
            dim: The dimension.
            scale: Whether it is a number or a time, along which a label is a stretch of something.
            counted: Whether they are multiplied already by how much each label counts for.
        """
        return times(unit, self.said(dim)) if scale and not counted else unit


def times(one: str | None, other: str | None) -> str | None:
    """*one* times *other*, as a reader writes it: MW times h is MWh, and EUR/h times h is EUR."""
    if one is None or other is None or '1' in (one, other):
        return one and other and (other if one == '1' else one)
    (above, below), (over, under) = _apart(one), _apart(other)
    return _joined([*above, *over], [*below, *under])


def per(one: str | None, other: str | None) -> str | None:
    """*one* divided by *other*: EUR/MW by h is EUR/MWh."""
    if one is None or other is None or other == '1':
        return one and other and one
    (above, below), (over, under) = _apart(one), _apart(other)
    return _joined([*above, *under], [*below, *over])


def _apart(unit: str) -> tuple[list[str], list[str]]:
    """What stands above and what below the line in *unit*, MWh being MW and h."""
    above, *below = unit.split('/')
    return [*_factors([above])], [*_factors(below)]


def _factors(some: Iterable[str]) -> Iterable[str]:
    for one in (part.strip(' ()') for text in some for part in text.split('*')):
        if one.endswith('Wh'):
            yield from (one[:-1], 'h')
        elif one != '1':
            yield one


def _joined(above: list[str], below: list[str]) -> str:
    """The unit with *above* over *below*, without what stands in both."""
    over, under = Counter(above) - Counter(below), Counter(below) - Counter(above)
    divisor = _product(under)
    return (_product(over) or '1') + (divisor and f'/({divisor})' if '*' in divisor else divisor and f'/{divisor}')


def _product(some: Counter[str]) -> str:
    names = [*some.elements()]
    power = next((one for one in names if one.endswith('W')), None)
    if power and 'h' in names:
        names[names.index(power)] = f'{power}h'
        names.remove('h')
    return '*'.join(names)
