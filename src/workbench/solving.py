"""The arguments of a solve, and what of a model fits each: what a dimension can be cut into, and what one slice hands the next."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mathspec.spec import Spec

from workbench import runs, source
from workbench.project import Project

#: How many labels a person can choose from.
FEW = 100


def amiss(spec: Spec, over: Mapping[str, Any] | None) -> list[str]:
    """Every reason why a solve of *spec* cannot go along the axis *over*."""
    if over is None:
        return []
    dim, declared, found = over['dim'], over['dim'] in spec.dimensions, []
    if over['each'] == 'label' and declared:
        found.append(
            f"each: label goes along a dimension that the model does not declare, and it declares '{dim}'. "
            f"'workbench solve --each {dim}' solves the labels of one that it does"
        )
    if over['each'] == 'window':
        if not declared:
            found.append(f"each: window goes along a dimension that the model declares, and it declares no '{dim}'")
        elif why := tied(spec, dim):
            found.append(f"each: window cannot cut '{dim}': {why}")
        elif over['lookahead'] < (ahead := spec.program.separability[dim].ahead):
            found.append(f"lookahead: the model reads {ahead} ahead along '{dim}', so it is {ahead} or more")
    for parameter, variable in over.get('carry', {}).items():
        if parameter not in spec.parameters:
            found.append(f"carry: the model declares no parameter '{parameter}'")
        elif variable not in spec.variables:
            found.append(f"carry: the model declares no variable '{variable}'")
        elif variable not in carries(spec, dim).get(parameter, []):
            of, to = spec.program.variables[variable].dims, spec.program.parameters[parameter].dims
            found.append(
                f"carry: '{variable}' is over [{', '.join(of)}] and '{parameter}' over [{', '.join(to)}]. They have "
                f"to be over the same, but for '{dim}', which only the variable can have"
            )
    return [f'solve.yaml: over: {one}' for one in found]


def tied(spec: Spec, dim: str) -> str | None:
    """Why *dim* cannot be solved window by window, or ``None`` where it can.

    A reach that the data decides is left to specsolve, which reads it from
    the sources once it solves.
    """
    if not spec.program.dimensions[dim].ordered:
        return 'spec.yaml does not declare it ordered'
    verdict = spec.program.separability[dim]
    across = [f'{label} {why}' for label, why in verdict.coupled.items()]
    across += [f'{one.label} reads along it through {one.name}' for one in verdict.undecided if one.kind != 'offset']
    return '; '.join(across) or None


def carries(spec: Spec, dim: str) -> dict[str, list[str]]:
    """The variables that each parameter can be taken from in the solve before, along *dim*: those with its dimensions, and maybe *dim* too."""
    variables = {name: {*one.dims} - {dim} for name, one in spec.program.variables.items()}
    found = {
        name: [variable for variable, dims in variables.items() if dims == {*one.dims}]
        for name, one in spec.program.parameters.items()
    }
    return {name: some for name, some in found.items() if some}


def choices(project: Project) -> list[dict[str, Any]]:
    """Each dimension that a solve can be of a part of, or go along.

    Returns:
        A row per dimension: ``name``; ``count``, how many labels it has;
        ``labels``, where they are few enough to choose from; ``declared``,
        whether the model does, or only its data; ``ordered``; ``tied``, why
        it cannot be solved window by window; ``ahead``, how many labels a
        window has to look ahead at least; and ``carries``, as :func:`carries`.

    Raises:
        ProjectError: As :func:`workbench.runs.ask`.
    """
    spec, tables, over = project.spec, runs.sources_of(project), project.solving.over
    named = [name for name, one in spec.dimensions.items() if not one.alias and not one.over]
    along = [over['dim']] if over and over['dim'] not in named else []
    found = []
    for dim in [*named, *along]:
        labels, declared = source.order(spec, tables, dim) or [], dim in spec.dimensions
        ordered = declared and spec.program.dimensions[dim].ordered
        if dim in along or (len(labels) > 1 and (ordered or len(labels) <= FEW)):
            found.append({
                'name': dim,
                'count': len(labels),
                'labels': labels if len(labels) <= FEW else [],
                'declared': declared,
                'ordered': ordered,
                'tied': tied(spec, dim) if declared else None,
                'ahead': spec.program.separability[dim].ahead if declared else 0,
                'carries': carries(spec, dim),
            })  # fmt: skip
    return found
