"""The arguments of a solve, and what of a model fits each: what a dimension can be cut into, and what one slice hands the next."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import yaml
from mathspec.spec import Spec

from workbench import runs, source
from workbench.project import Project

#: How many labels a person can choose from one by one.
FEW = 100


def check(spec: Spec, axis: Mapping[str, Any] | None) -> list[str]:
    """Every reason why a solve of *spec* cannot go along *axis*."""
    if axis is None:
        return []
    dim, each, found = axis['dim'], axis['each'], []
    if dim not in own_labels(spec):
        return [
            f"solve.yaml: over: the model declares no dimension '{dim}' to go along. It has: {', '.join(own_labels(spec))}"
        ]
    ahead, is_ordered = spec.program.separability[dim].ahead, spec.program.dimensions[dim].ordered
    unordered = 'spec.yaml does not declare it ordered' if each == 'window' and not is_ordered else None
    if why := unordered or tied(spec, dim):
        found.append(f"each: {each} cannot cut '{dim}': {why}")
    elif each == 'label' and ahead:
        found.append(
            f"each: label cannot solve each '{dim}' on its own, as the model reads {ahead} ahead along it. "
            f'Write each: window, horizon: 1, lookahead: {ahead}'
        )
    elif each == 'window' and axis['lookahead'] < ahead:
        found.append(f"lookahead: the model reads {ahead} ahead along '{dim}', so it is {ahead} or more")
    if axis.get('carry') and not is_ordered:
        found.append(
            f"carry: one solve hands on to the next along an order, and spec.yaml does not declare '{dim}' ordered"
        )
    for parameter, variable in axis.get('carry', {}).items():
        if parameter not in spec.parameters:
            found.append(f"carry: the model declares no parameter '{parameter}'")
        elif variable not in spec.variables:
            found.append(f"carry: the model declares no variable '{variable}'")
        elif is_ordered and variable not in carries(spec, dim).get(parameter, []):
            of, to = spec.program.variables[variable].dims, spec.program.parameters[parameter].dims
            found.append(
                f"carry: '{variable}' is over [{', '.join(of)}] and '{parameter}' over [{', '.join(to)}]. They have "
                f"to be over the same, but for '{dim}', which only the variable can have"
            )
    return [f'solve.yaml: over: {one}' for one in found]


def own_labels(spec: Spec) -> list[str]:
    """The dimensions with labels of their own, which are those that a solve can be of a part of, or go along."""
    return [name for name, one in spec.dimensions.items() if not one.alias and not one.over]


def tied(spec: Spec, dim: str) -> str | None:
    """Why no solve can be of a few labels of *dim* and leave the others to the next, or ``None`` where one can.

    A reach that the data decides is left to specsolve, which reads it from
    the sources once it solves.
    """
    verdict = spec.program.separability[dim]
    across = [f'{label} {why}' for label, why in verdict.coupled.items()]
    across += [f'{one.label} reads along it through {one.name}' for one in verdict.undecided if one.kind != 'offset']
    return '; '.join(across) or None


def is_independent(spec: Spec, dim: str) -> bool:
    """Whether each label of *dim* is a model of its own, so that some of them have the answers that they have among all.

    No constraint and no variable is then without the dimension, and none ties
    two labels. Of an ordered dimension mathspec does not say what a row reads
    behind it, so none of these is.
    """
    cut = spec.program.separability[dim]
    across = (cut.coupled, cut.undecided, cut.ahead, cut.linking_rows, cut.linking_columns)
    return not spec.program.dimensions[dim].ordered and not any(across)


def carries(spec: Spec, dim: str) -> dict[str, list[str]]:
    """The variables that each parameter can be taken from in the solve before, along *dim*: those with its dimensions, and *dim* too or not.

    Without an order of *dim*, no solve is before another, so there are none.
    A parameter over *dim* has rows of its own in every solve.
    """
    if not spec.program.dimensions[dim].ordered:
        return {}
    variables = {name: {*one.dims} - {dim} for name, one in spec.program.variables.items()}
    found = {
        name: [variable for variable, dims in variables.items() if dims == {*one.dims}]
        for name, one in spec.program.parameters.items()
    }
    return {name: some for name, some in found.items() if some}


def choices(project: Project) -> list[dict[str, Any]]:
    """Each dimension that a solve can be of a part of, or go along.

    Those whose labels are ``independent`` come first, then those that a solve can
    go along, then the others, and within each the order is that of the spec.

    Returns:
        A row per dimension, but for one without an order that has more than
        ``FEW`` labels: ``name``; ``labels``, in order; ``ordered``;
        ``independent``, as :func:`is_independent`; ``few``, whether a person can choose each
        of its labels; ``tied``, why it cannot be solved window by window;
        ``ahead``, how many labels a window has to look ahead at least; and
        ``carries``, as :func:`carries`.

    Raises:
        ProjectError: As :func:`workbench.runs.ask`.
    """
    spec, tables, axis = project.spec, runs.sources(project), project.solving.over
    written = yaml.safe_load((project.root / 'spec.yaml').read_text(encoding='utf-8')).get('dimensions') or {}
    found = []
    for dim in sorted(own_labels(spec), key=[*written, *own_labels(spec)].index):
        labels, ordered = source.labels(spec, tables, dim) or [], spec.program.dimensions[dim].ordered
        if (axis and dim == axis['dim']) or (len(labels) > 1 and (ordered or len(labels) <= FEW)):
            found.append({
                'name': dim,
                'labels': labels,
                'ordered': ordered,
                'independent': is_independent(spec, dim),
                'few': len(labels) <= FEW,
                'tied': tied(spec, dim),
                'ahead': spec.program.separability[dim].ahead,
                'carries': carries(spec, dim),
            })  # fmt: skip
    return sorted(found, key=lambda one: (not one['independent'], not one['ordered']))
