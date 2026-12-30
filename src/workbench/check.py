"""Everything that can be wrong in a project folder, found without solving."""

from __future__ import annotations

from pathlib import Path

import polars as pl
import polars.selectors as cs

from workbench import bindings, dashboards, places, runs, warehouse
from workbench.project import Project, ProjectError
from workbench.runs import Model


def check(project: Project, folder: Path) -> dict[str, list[str]]:
    """Every problem, with the scenarios it is in where that is not all of them.

    Args:
        project: The project folder.
        folder: Its runs. Where there is no scenario to solve, the views and
            the dashboards are held to the archives there instead. One of them
            may lack what another has, so only what fits none is a problem.
    """
    given = [one.run for one in runs.every(folder) if one.given]
    try:
        scenarios, unread, _ = list(project.scenarios), set(bindings.files(project)), project.dashboards
        unmeasured, prices, first = set(project.units.root), set(), project.overview.reference
        found: dict[str, list[str]] = {problem: [] for problem in places.check(project)}
    except ProjectError as error:
        return {problem: [] for problem in error.problems}
    known = [*scenarios, *given]
    if not known:
        return {problem: [] for problem in runs.nothing(folder).problems}
    if first is not None and first not in known:
        return {f"dashboards/overview.yaml: reference: there is no case '{first}'": []}
    for case in scenarios or given:
        try:
            model, schemas, problems = _solving(project, case) if scenarios else _solved(folder / case)
            unmeasured -= _measured(model)
            prices |= {name for name in unmeasured if name in model.spec.constraints}
            unread -= bindings.columns(model.spec).keys()
            if not problems:
                shapes = warehouse.Shapes.read(model, schemas)
                problems, views = warehouse.check(project, shapes)
                problems += _figures(project, views) + dashboards.check(project, views, shapes, known)
        except ProjectError as error:
            problems = error.problems
        for problem in problems:
            found.setdefault(problem, []).append(case)
    if not scenarios:
        found = {problem: some for problem, some in found.items() if len(some) in (0, len(given))}
    if not found:
        idle = [f"bindings/{name}: no spec declares '{name}'" for name in sorted(unread)]
        idle += [
            f"units.yaml: no spec has '{name}'" + (f". Its price is 'dual.{name}'" if name in prices else '')
            for name in sorted(unmeasured)
        ]
        return {problem: [] for problem in idle}
    return {problem: some if len(some) < len(scenarios) else [] for problem, some in found.items()}


def _solving(project: Project, scenario: str) -> tuple[Model, dict[str, pl.Schema], list[str]]:
    """What *scenario* is solved by, the columns of its sources, and what is wrong with the bindings that make them."""
    case = project.case(scenario)
    bound = bindings.Bindings(project, case)
    problems = bound.check()
    return Model(case.spec.to_yaml(), project.plan.sweep), bound.schemas, problems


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
    """What keeps ``figures`` from being a view with a row per scenario, one that is reported already aside."""
    name = project.overview.figures
    if name is None:
        return []
    if name not in project.views:
        return [f'dashboards/overview.yaml: figures: views/{name}.sql does not exist']
    if name in views and 'scenario' not in views[name]:
        return [
            f"dashboards/overview.yaml: figures: views/{name}.sql returns no column 'scenario', so its rows belong to none"
        ]
    return []
