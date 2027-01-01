"""What each label is drawn in. It is given out here, once for the whole project, so every page draws a label in the same.

``colors.yaml`` names the colours of some labels. Any other label of a dimension
has the colour of its place among all of them, and a case one that the file has
no use for. What only a view has is looked up by its name, and then has one that
is free. Once all are taken, a label is grey.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from contextlib import suppress
from pathlib import Path
from typing import Any

import polars as pl

from workbench import runs
from workbench.model import Model
from workbench.project import COLORS, Project, ProjectError, Tile, as_printed
from workbench.terms import TERM, Term

#: What is given, as a load, which is grey beside what was decided.
FIELD = 'field'
#: The colours in the order that cases take them, which starts where a dimension of a few labels does not get to.
OF_CASES = (*COLORS[4:], *COLORS[:4])


class Palette:
    """The colours of *project* over its *folder* of runs.

    Attributes:
        named: What ``colors.yaml`` says, by column and label.
        given: The colours of every dimension and of the cases, by label, or ``None`` for grey. It has the first labels alone
            of a dimension that has more than there are colours.
    """

    def __init__(self, project: Project, folder: Path) -> None:
        self.named = project.colors.root
        cases = runs.cases(project, folder)
        archives = [folder / run for run in dict.fromkeys(one.run.run for one in cases.values())]
        self.given = {
            dim: _filled(_labels(project, archives, dim), _known(self.named.get(dim, {}), [self.named.get(alias, {})]))
            for dim, alias in _dimensions(project, archives).items()
        }
        elsewhere = {
            color for column, some in self.named.items() if column != project.compared for color in some.values()
        }
        self._orders = {project.compared: sorted(OF_CASES, key=lambda color: color in elsewhere)}
        own = self.named.get(project.compared, {})
        self.given[project.compared] = self._fill(project.compared, runs.ordered(project, cases), own)

    def of(self, column: str, labels: Sequence[str]) -> dict[str, str | None]:
        """The colour of each of *labels* of *column*, or ``None`` for grey.

        It is its own, or what the same label has in another column, or one that is free.
        """
        own = self.given.get(column) or self.named.get(column, {})
        return self._fill(column, labels, _known(own, [*self.named.values(), *self.given.values()], labels))

    def of_terms(self, terms: Sequence[Term]) -> dict[str, str | None]:
        """The colour of each of the *terms* of a balance, in order, or ``None`` for grey.

        One that is a label of a sum has the colour of that label, and the
        first that the data decide, such as a load, is a field.
        """
        data = next((one.name for one in terms if one.is_data), None)
        names = [one.name for one in terms]
        summed = [self.given.get(one.dim, {}) for one in terms if one.label is not None]
        found = self._fill(TERM, names, _known({}, summed, names)) | {data: FIELD}
        return {one.name: found[one.name] for one in terms}

    def of_tile(self, tile: Tile, labels: Mapping[str, Sequence[Any]], rows: pl.DataFrame) -> list[tuple[Any, str]]:
        """Each label with a colour in the chart that *tile* is of *rows*, and that colour. Any other is grey.

        Steps of a time or of a number have the colours in their own order.

        Args:
            tile: What is drawn.
            labels: Every label of each column that has labels, in order, whether a row has it or not.
            rows: What it is drawn of.
        """
        column = tile.x if tile.mark == 'sankey' else tile.color
        if column is None or tile.mark in ('table', 'cells'):
            return []
        steps = [] if column in labels else rows[column].drop_nulls().unique().sort().to_list()
        by_text = {_text(label): label for label in steps or labels.get(column, [])}
        if steps:
            found = _filled([*by_text], self.named.get(column, {}))
        elif tile.mark == 'sankey' and len(by_text) > len(COLORS):
            found = self._of_chain(column, by_text)
        else:
            found = self.of(column, [*by_text])
        return [(label, color) for text, label in by_text.items() if (color := found.get(text))]

    def _of_chain(self, column: str, names: Collection[str]) -> dict[str, str | None]:
        """The colours in a Sankey of more *names* than there are colours, which stand beside everything in it.

        So no name has a colour that is free. It has that of the file or of its
        dimension, if every label of that has one and none of them is taken.
        Where no name has any, all have the first.
        """
        found = _known({}, [self.named.get(column, {}), *self.named.values()], names)
        for given in (self.given.get(column, {}), *self.given.values()):
            some = {label: color for label, color in given.items() if label in names and label not in found}
            if None not in given.values() and not {*some.values()} & {*found.values()}:
                found |= some
        return found or dict.fromkeys(names, COLORS[0])

    def _fill(self, column: str, labels: Sequence[str], known: Mapping[str, str | None]) -> dict[str, str | None]:
        return _filled(labels, known, self._orders.get(column, COLORS))


def _filled(
    labels: Sequence[str], known: Mapping[str, str | None], order: Sequence[str] = COLORS
) -> dict[str, str | None]:
    """What is *known*, and for each other label the colour of its place in *order*, or the next free where that is taken.

    So a colour that somebody names moves the one label that had it, and no other. ``None`` is for those that none is left for.
    """
    found = dict(known)
    for label, color in zip(labels, order, strict=False):
        if label not in found and color not in found.values():
            found[label] = color
    free = (color for color in order if color not in found.values())
    return found | {label: next(free, None) for label in labels if label not in found}


def _known(
    own: Mapping[str, str | None], tables: Iterable[Mapping[str, str | None]], among: Collection[str] | None = None
) -> dict[str, str | None]:
    """*own*, and what the first of *tables* to have a label says of it, or of one *among* some, unless the colour is taken."""
    found = dict(own)
    for table in tables:
        for label, color in table.items():
            if color and (among is None or label in among) and label not in found and color not in found.values():
                found[label] = color
    return found


def _dimensions(project: Project, archives: Iterable[Path]) -> dict[str, str | None]:
    """Every dimension of the project and of its runs, with the one that it is an alias of."""
    specs = [Model.of_archive(archive).spec for archive in archives]
    if project.solves:
        with suppress(ProjectError):
            specs.insert(0, project.spec)
    return {name: one.alias for spec in reversed(specs) for name, one in spec.dimensions.items()}


def _labels(project: Project, archives: Iterable[Path], dim: str) -> list[str]:
    """The first labels of *dim*: those that the data has now, and then those of older runs. One more than there are colours is enough."""
    found = dict.fromkeys(runs.labels_of(project, dim) or [])
    for archive in archives:
        if len(found) > len(COLORS):
            break
        found |= dict.fromkeys(runs.solved_labels(archive, dim) or [])
    return [*found][: len(COLORS) + 1]


def _text(label: Any) -> str:
    """*label* as ``colors.yaml`` and the sources have it, in which ``true`` is a word."""
    return str(label).lower() if isinstance(label, bool) else str(as_printed(label))
