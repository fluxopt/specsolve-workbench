"""Everything that can be wrong in a project folder, found without solving."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import polars as pl
import polars.selectors as cs

from workbench import bindings, dashboards, places, runs, warehouse
from workbench.project import RUN, Project, ProjectError
from workbench.runs import Model


def check(project: Project, folder: Path) -> list[str]:
    """Every problem.

    Args:
        project: The project folder.
        folder: Its runs. Where there is no model to solve, the views and
            the dashboards are held to the archives there instead. One of them
            may lack what another has, so only what fits none is a problem.
    """
    given = [] if project.solves else [one.run for one in runs.every(folder) if one.given]
    if not project.solves and not given:
        return runs.nothing(folder).problems
    try:
        if project.solves and (amiss := _axis(project)):
            return amiss
        unread, _ = set(bindings.files(project)), project.dashboards
        unmeasured, prices = set(project.units.root), set()
        problems = [*places.check(project), *_compared(project)]
        known = [*runs.asks(project), *runs.cases(project, folder)]
    except ProjectError as error:
        return error.problems
    first = project.overview.reference
    if first is not None and first not in known and not problems:
        problems.append(f"dashboards/overview.yaml: reference: there is no case '{first}'")
    found: Counter[str] = Counter()
    for archive in given or [None]:
        try:
            model, schemas, amiss = _solved(folder / archive) if archive else _solving(project)
            unmeasured -= _measured(model)
            prices |= {name for name in unmeasured if name in model.spec.constraints}
            unread -= bindings.columns(model.spec).keys()
            if not amiss:
                shapes = warehouse.Shapes.read(model, schemas, project.by)
                amiss, views = warehouse.check(project, shapes)
                amiss += _figures(project, views) + dashboards.check(project, views, shapes, known)
        except ProjectError as error:
            amiss = error.problems
        found.update(dict.fromkeys(amiss, 1))
    problems += [problem for problem, times in found.items() if times == max(1, len(given))]
    if problems:
        return problems
    return [f"bindings/{name}: model.yaml does not declare '{name}'" for name in sorted(unread)] + [
        f"units.yaml: no spec has '{name}'" + (f". Its price is 'dual.{name}'" if name in prices else '')
        for name in sorted(unmeasured)
    ]


def _axis(project: Project) -> list[str]:
    """What the axis of ``solve.yaml`` names that the model has not. Every binding would look wrong as well, so this comes first."""
    over, spec = project.solving.over, project.spec
    if over is None:
        return []
    dim, carry, found = over['dim'], over.get('carry', {}), []
    if over['each'] == 'label' and dim in spec.dimensions:
        found.append(
            f"each: label goes along a dimension that the model does not declare, and it declares '{dim}'. "
            f"'workbench run --each {dim}' solves the labels of one that it does"
        )
    if over['each'] == 'window' and dim not in spec.dimensions:
        found.append(f"each: window goes along a dimension that the model declares, and it declares no '{dim}'")
    found += [f"carry: the model declares no parameter '{one}'" for one in carry if one not in spec.parameters]
    found += [f"carry: the model declares no variable '{one}'" for one in carry.values() if one not in spec.variables]
    return [f'solve.yaml: over: {one}' for one in found]


def _compared(project: Project) -> list[str]:
    """What keeps the dimension under ``compare`` from telling any case from another."""
    dim = project.by
    if dim == RUN or not project.solves:
        return []
    names = [*project.spec.dimensions, *filter(None, [bindings.sliced(project.solving.over)])]
    if dim in names:
        return []
    return [f"dashboards/overview.yaml: compare: model.yaml has no dimension '{dim}'. It has: {', '.join(names)}"]


def _solving(project: Project) -> tuple[Model, dict[str, pl.Schema], list[str]]:
    """What the project is solved by, the columns of its sources, and what is wrong with the bindings that make them."""
    bound = bindings.Bindings(project)
    problems = bound.check()
    return Model(project.spec.to_yaml(), project.solving.over), bound.schemas, problems


def _solved(archive: Path) -> tuple[Model, dict[str, pl.Schema], list[str]]:
    """What *archive* was solved by, and the columns of its sources, with which nothing is wrong any more."""
    files = (archive / 'sources').glob('*.parquet')
    return (
        Model.of(archive),
        {file.stem: pl.scan_parquet(file).unnest(cs.struct()).collect_schema() for file in files},
        [],
    )


def _measured(model: Model) -> set[str]:
    """What ``units`` can name: the dimensions, and the entries as a tile's ``show`` names them."""
    spec, sliced = model.spec, bindings.sliced(model.sweep)
    named = [*spec.dimensions, *spec.parameters, *spec.variables, *spec.expressions]
    return {
        *named,
        *(f'{schema}.{name}' for schema in ('dual', 'terms') for name in spec.constraints),
        *([sliced] if sliced else []),
    }


def _figures(project: Project, views: dict[str, pl.Schema]) -> list[str]:
    """What keeps ``figures`` from being a view with a row per case, one that is reported already aside."""
    name = project.overview.figures
    if name is None:
        return []
    if name not in project.views:
        return [f'dashboards/overview.yaml: figures: views/{name}.sql does not exist']
    if name in views and project.by not in views[name]:
        return [
            f"dashboards/overview.yaml: figures: views/{name}.sql returns no column '{project.by}', so its rows belong to none"
        ]
    return []
