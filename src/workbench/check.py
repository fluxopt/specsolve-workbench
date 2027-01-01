"""Everything that can be wrong in a project folder, found without solving."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Collection
from pathlib import Path

import polars as pl
import polars.selectors as cs

from workbench import dashboards, places, runs, solving, source, sql, warehouse
from workbench.aggregate import PARTS
from workbench.model import Model
from workbench.project import RUN, Project, ProjectError


def check(project: Project, folder: Path) -> list[str]:
    """Every problem.

    Args:
        project: The project folder.
        folder: Its runs. Where there is no model to solve, the views and
            the dashboards are held to the archives there instead. One of them
            may lack what another has, so only what fits none is a problem.
    """
    beside = [run.run for run in runs.every(folder) if run.is_imported]
    imported = [] if project.solves else beside
    if not project.solves and not imported:
        return runs.no_run(folder).problems
    try:
        if project.solves and (wrong := solving.check(project.spec, project.solving.over)):
            return wrong
        unread, _, _ = set(source.files(project)), project.dashboards, project.colors
        unknown, prices = set(project.units.root), set()
        problems = [*places.check(project), *_compared(project)]
        known = [*runs.own_cases(project), *runs.cases(project, folder)]
    except ProjectError as error:
        return error.problems
    reference = project.overview.reference
    if reference is not None and reference not in known and not problems:
        problems.append(f"dashboards/overview.yaml: reference: there is no case '{reference}'")
    dims: dict[str, str] = {}
    columns: set[str] = set()
    found: Counter[str] = Counter()
    for archive in imported or [None]:
        try:
            model, schemas, wrong = _of_archive(folder / archive) if archive else _of_project(project)
            own = source.label_columns(model.spec, model.spec.dimensions)
            dims |= own
            columns |= {f'{dim}.{part}' for dim, dtype in own.items() if dtype == 'datetime' for part in PARTS}
            unknown -= _with_unit(model)
            prices |= {name for name in unknown if name in model.spec.constraints}
            unread -= source.columns(model.spec).keys()
            if not wrong:
                shapes = warehouse.Shapes.of(model, schemas, project.compared)
                wrong, views = warehouse.check(project, shapes)
                columns |= {column for schema in views.values() for column in schema}
                wrong += _figures(project, views) + dashboards.check(project, views, shapes, known)
        except ProjectError as error:
            wrong = error.problems
        found.update(dict.fromkeys(wrong, 1))
    problems += [problem for problem, times in found.items() if times == max(1, len(imported))]
    problems = problems or _colors(project, dims, columns, [folder / run for run in beside], known)
    if problems:
        return problems
    return [f"sources/{name}: spec.yaml does not declare '{name}'" for name in sorted(unread)] + [
        f"units.yaml: no spec has '{name}'" + (f". Its price is 'dual.{name}'" if name in prices else '')
        for name in sorted(unknown)
    ]


def _compared(project: Project) -> list[str]:
    """What keeps the dimension under ``compare`` from telling any case from another."""
    dim = project.compared
    if dim == RUN or not project.solves or dim in project.spec.dimensions:
        return []
    return [
        f"dashboards/overview.yaml: compare: spec.yaml has no dimension '{dim}'. "
        f'It has: {", ".join(project.spec.dimensions)}'
    ]


def _of_project(project: Project) -> tuple[Model, dict[str, pl.Schema], list[str]]:
    """What the project is solved by, the columns of its sources, and what is wrong with those."""
    bound = source.Sources(project)
    problems = bound.check()
    return Model.of_project(project), bound.schemas, problems


def _of_archive(archive: Path) -> tuple[Model, dict[str, pl.Schema], list[str]]:
    """What *archive* was solved by, and the columns of its sources, with which nothing is wrong any more."""
    files = (archive / 'sources').glob('*.parquet')
    return (
        Model.of_archive(archive),
        {file.stem: pl.scan_parquet(file).unnest(cs.struct()).collect_schema() for file in files},
        [],
    )


def _with_unit(model: Model) -> set[str]:
    """What ``units`` can name: the dimensions, and the entries as a tile's ``show`` names them."""
    spec = model.spec
    named = [*spec.dimensions, *spec.parameters, *spec.variables, *spec.expressions]
    return {
        *named,
        *(f'{schema}.{name}' for schema in ('dual', 'terms') for name in spec.constraints),
    }


def _figures(project: Project, views: dict[str, pl.Schema]) -> list[str]:
    """What keeps ``figures`` from being a view with a row per case, one that is reported already aside."""
    name = project.overview.figures
    if name is None:
        return []
    if name not in project.views:
        return [f'dashboards/overview.yaml: figures: views/{name}.sql does not exist']
    if name in views and project.compared not in views[name]:
        return [
            f"dashboards/overview.yaml: figures: views/{name}.sql returns no column '{project.compared}', so its rows belong to none"
        ]
    return []


def _colors(
    project: Project, dims: Collection[str], columns: Collection[str], archives: list[Path], cases: Collection[str]
) -> list[str]:
    """Every column and label in ``colors.yaml`` that no chart has, and the labels of one column that have the same colour.

    A label that only a view makes is there once something is solved. So
    nothing is said of those of a column that views alone have, nor of one
    that a view writes.

    Args:
        project: The project folder.
        dims: The columns of the labels of every model.
        columns: Those of every view, and the parts of every time.
        archives: The imported runs.
        cases: The labels of what is compared.
    """
    known = {project.compared, *dims, *columns}
    problems = []
    for column, named in project.colors.root.items():
        if column not in known:
            problems.append(
                f"colors.yaml: there is no dimension '{column}', and no view has a column by that name. "
                f'The dimensions are: {", ".join(dims)}'
            )
        where, by_color = f'colors.yaml: {column}', defaultdict(list)
        for label, color in named.items():
            by_color[color].append(label)
        problems += [
            f'{where}: {" and ".join(labels)} are {color}, so no chart tells them apart'
            for color, labels in by_color.items()
            if len(labels) > 1
        ]
        found = [runs.labels_of(project, column), *(runs.solved_labels(archive, column) for archive in archives)]
        there = list(dict.fromkeys(label for labels in found for label in labels or []))
        if column == project.compared:
            there = [*cases]
        problems += [
            f"{where}: there is no '{label}'. There are: {source.listed(there)}"
            for label in named
            if there and label not in there and not any(_writes(text, label) for text in project.views.values())
        ]
    return problems


def _writes(view: str, label: str) -> bool:
    """Whether the SQL of a *view* has *label* as a text or a number of its own."""
    number = rf'(?<![\w.]){re.escape(label)}(?![\w.])'
    return sql.quoted(label) in view or (label.replace('.', '', 1).isdecimal() and re.search(number, view) is not None)
