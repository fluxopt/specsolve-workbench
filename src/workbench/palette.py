"""What each label is drawn in. It is given out here, once for the whole project, so every page draws a label in the same.

``colors.yaml`` names the colours of some labels, and the scale that the others
of a column are drawn in. Where it names no scale, labels with an order go from
light to dark. Any other label of a dimension has the colour of its place among
all of them, and a case one that the file has no use for. What only a view has is
looked up by its name, and then has one that is free. Once all are taken, a
label is grey.

A colour is as :class:`workbench.project.Colored` has it, or a step of a scale
by its place among all labels, such as ``blues 0/4`` for the first of four.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from contextlib import suppress
from pathlib import Path
from typing import Any

import polars as pl
from mathspec.spec import DimensionSpec

from workbench import runs, source, sql
from workbench.model import Model
from workbench.project import COLORS, DISTINCT, ELSE, GREY, HUES, ORDERED, SETS, Project, ProjectError, Tile, as_printed
from workbench.terms import TERM, Term

#: How many labels of a dimension have a colour on every page. A scale of more has them in the charts alone.
MANY = 1_000
#: The colours in the order that cases take them, which starts where a dimension of a few labels does not get to.
OF_CASES = tuple(color for turn in (COLORS[:8], COLORS[8:16], COLORS[16:]) for color in (*turn[4:], *turn[:4]))


class Palette:
    """The colours of *project* over its *folder* of runs.

    Attributes:
        named: The colours that ``colors.yaml`` names, by column and label.
        given: The colours of every dimension and of the cases, by label, or ``None`` for grey. Of a dimension that has more
            labels than there are colours it has the first alone, and of one with a scale and more than ``MANY`` none.
    """

    def __init__(self, project: Project, folder: Path) -> None:
        said = project.colors.root
        self.named = {column: one.named for column, one in said.items()}
        self._scales = {column: one.scale for column, one in said.items() if one.scale}
        cases = runs.cases(project, folder)
        archives = [folder / run for run in dict.fromkeys(one.run.run for one in cases.values())]
        imported = [folder / one.run.run for one in cases.values() if one.run.is_imported]
        dims = _dimensions(project, archives)
        self._aliases = {name: one.alias for name, one in dims.items()}
        self._ordered = {name for name, one in dims.items() if dims.get(one.alias or name, one).ordered}
        self._there = {
            dim: dict.fromkeys(runs.known_labels(project, dim, imported))
            for dim in self._aliases
            if dim != project.compared
        } | {project.compared: dict.fromkeys([*runs.own_cases(project), *cases])}
        self._views = [*project.views.values()]
        self._compared = project.compared
        self._elsewhere = {
            color for column, some in self.named.items() if column != project.compared for color in some.values()
        }
        labels = {dim: self._labels(project, archives, dim) for dim in dims}
        labels[project.compared] = runs.ordered(project, cases)
        self.given = {
            dim: self._fill(dim, some, self._own(dim)) if len(some) <= MANY else {} for dim, some in labels.items()
        }

    def _labels(self, project: Project, archives: Iterable[Path], dim: str) -> list[str]:
        """The labels of *dim* that the data has now, and those of older runs: after them, or in between for a scale.

        Of a dimension that has too many, one more than get a colour is enough.
        """
        has_scale = self.scale_of(dim) != DISTINCT
        most, found = MANY if has_scale else len(COLORS), list(dict.fromkeys(runs.labels_of(project, dim) or []))
        for archive in archives:
            if len(found) > most:
                break
            older = runs.solved_labels(archive, dim) or []
            found = _woven(found, older) if has_scale else list(dict.fromkeys([*found, *older]))
        return found[: most + 1]

    def _own(self, column: str) -> dict[str, str | None]:
        """The colours that the file names for *column*, or for the dimension that it is an alias of."""
        return _known(self.named.get(column, {}), [self.named.get(self._aliases.get(column), {})])

    def scale_of(self, column: str) -> str:
        """The scale of those labels of *column* that have no colour by their name."""
        is_ordered = column in self._ordered or column.rpartition('.')[0] in self._aliases
        return self._said(column) or (ORDERED if is_ordered and column != self._compared else DISTINCT)

    def _said(self, column: str) -> str | None:
        """The scale that the file names for *column*, or for the dimension that it is an alias of."""
        return self._scales.get(column) or self._scales.get(self._aliases.get(column))

    def of(self, column: str, labels: Sequence[str]) -> dict[str, str | None]:
        """The colour of each of *labels* of *column*, or ``None`` for grey.

        It is its own, or what the same label has in another column, or one that is free. In a column with a scale, it is a
        step of that, and what a view adds to such a dimension is grey.
        """
        if self.scale_of(column) != DISTINCT:
            own = self.given.get(column) or self._fill(column, labels, self._own(column))
            return {label: own.get(label) for label in labels}
        own = self.given.get(column) or self.named.get(column, {})
        return self._fill(column, labels, _known(own, [*self.named.values(), *self.given.values()], {*labels}))

    def of_terms(self, terms: Sequence[Term]) -> dict[str, str | None]:
        """The colour of each of the *terms* of a balance, in order, or ``None`` for grey.

        One that is a label of a sum has the colour of that label, and the
        first that the data decide, such as a load, is grey by that name.
        """
        names = [one.name for one in terms]
        summed = [self.given.get(one.dim, {}) for one in terms if one.label is not None]
        found = self._fill(TERM, names, _known({}, summed, names)) | {_field(terms): GREY}
        return {one.name: found[one.name] for one in terms}

    def of_tile(self, tile: Tile, labels: Mapping[str, Sequence[Any]], rows: pl.DataFrame) -> list[tuple[Any, str]]:
        """Each label with a colour in the chart that *tile* is of *rows*, and that colour. Any other is grey.

        Steps of a time or of a number go from light to dark, unless the file says so of another scale.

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
            found = self._fill(column, [*by_text], self._own(column), self._said(column) or ORDERED)
        elif tile.mark == 'sankey' and len(by_text) > len(HUES) and self.scale_of(column) == DISTINCT:
            found = self._of_chain(column, by_text)
        else:
            found = self.of(column, [*by_text])
        return [(label, color) for text, label in by_text.items() if (color := found.get(text))]

    def _of_chain(self, column: str, names: Collection[str]) -> dict[str, str | None]:
        """The colours in a Sankey of more *names* than there are hues, which stand beside everything in it.

        So no name needs a colour that is free. It has that of the file or of its
        dimension, if every label of that has one and none of them is taken.
        Where no name has any, all have the first.
        """
        found = _known({}, [self.named.get(column, {}), *self.named.values()], names)
        for given in (self.given.get(column, {}), *self.given.values()):
            some = {label: color for label, color in given.items() if label in names and label not in found}
            if None not in given.values() and not {*some.values()} & {*found.values()}:
                found |= some
        return found or dict.fromkeys(names, COLORS[0])

    def _fill(
        self, column: str, labels: Sequence[str], known: Mapping[str, str | None], scale: str | None = None
    ) -> dict[str, str | None]:
        """What is *known* of *column*, and for each other label the step at its place in the *scale*, or a colour that is free.

        A set of colours has each of them twice, the second time as a dark shade. A light one too would look like another of them.
        """
        if (scale := scale or self.scale_of(column)) != DISTINCT:
            most = 2 * SETS[scale] if scale in SETS else len(labels)
            steps = {label: f'{scale} {at}/{len(labels)}' if at < most else None for at, label in enumerate(labels)}
            return steps | dict(known)
        if column == self._compared:
            return _filled(labels, known, OF_CASES, self._elsewhere)
        return _filled(labels, known)

    def column_of(self, column: str, label: str) -> str | None:
        """The column of ``colors.yaml`` in which *label* of *column* is given another colour: that which it has its own from.

        So ``wind`` under ``source`` is ``wind`` under ``generator``, and has
        its new colour there too. An alias has those of its dimension, and a
        column with a scale its own. A label that only an older run has is none
        that the file can name.
        """
        own = self.given.get(column) or self.named.get(column, {})
        tables = [(column, own), *self.named.items(), *self.given.items()]
        has_scale = self.scale_of(column) != DISTINCT
        found = column if has_scale else next((name for name, some in tables if label in some), column)
        kept = found if found in self.named else self._aliases.get(found) or found
        return kept if self._can_name(kept, label) else None

    def _can_name(self, column: str, label: str) -> bool:
        """Whether ``check`` has nothing against *label* under *column*, and it is not the word for all the others."""
        there = self._there.get(column)
        return label != ELSE and (
            not there
            or label in there
            or label in self.named.get(column, {})
            or any(sql.writes(view, label) for view in self._views)
        )

    def columns_of(self, tile: Tile, labels: Mapping[str, Sequence[Any]]) -> dict[str, str]:
        """What :meth:`column_of` has for each label that tells the parts of *tile* apart. A step of a time or of a number is none."""
        if tile.color is None:
            return {}
        found = {text: self.column_of(tile.color, text) for text in map(_text, labels.get(tile.color, []))}
        return {text: column for text, column in found.items() if column}

    def columns_of_terms(self, terms: Sequence[Term]) -> dict[str, str]:
        """The same for each of the *terms* of a balance that is a label of a sum. Any other has no column, nor has the field."""
        labels = [one for one in terms if one.label is not None and one.name != _field(terms)]
        found = {one.name: self.column_of(one.dim, one.name) for one in labels}
        return {name: column for name, column in found.items() if column}

    def recolored(
        self, column: str, label: str, color: str | None, *, chart: str, shown: Mapping[str, str]
    ) -> dict[str, str | dict[str, str]]:
        """What ``colors.yaml`` is to say of each column that changes once *label* has *color*.

        Another label that has it takes the one that *label* had, if that has a
        name. Every other keeps what it has, by name from then on where it has
        no step of a scale.

        Args:
            column: Where the colour is kept, as :meth:`column_of` has it.
            label: The label.
            color: Its new colour, or ``None`` for an automatic one.
            chart: The column of the chart that it was chosen in.
            shown: The colour of each label there.

        Raises:
            ProjectError: The data has no such label any more.
        """
        if color is None:
            named = self.named.get(column, {})
            return {column: self._written(column, {one: had for one, had in named.items() if one != label})}
        if not self._can_name(column, label):
            raise ProjectError(f"{column}: there is no '{label}'. There are: {source.listed([*self._there[column]])}")
        now = self._recolored(column, label, color, chart, shown)
        return {column: self._written(column, named) for column, named in now.items()}

    def _recolored(
        self, column: str, label: str, color: str, chart: str, shown: Mapping[str, str]
    ) -> dict[str, dict[str, str]]:
        before = self.named.get(column, {})
        if self.scale_of(column) == DISTINCT:
            seen = {one: had for one, had in shown.items() if had == color or self.column_of(chart, one) == column}
            before = _known(before, [seen if chart == column else {}, self.given.get(column, {})])
            before = {one: had for one, had in before.items() if self._can_name(column, one)}
        found = {column: _swapped(before, color, before.get(label)) | {label: color}}
        if chart == column:
            return found
        own, old = self.named.get(chart, {}), _by_name(shown.get(label))
        if own:
            found[chart] = _swapped(own, color, None if old in own.values() else old)
        for other in (one for one, had in shown.items() if had == color != GREY and one != label):
            place = self.column_of(chart, other)
            if place in self.given and place not in found:
                taken = {*shown.values(), *self.given[place].values()}
                free = old or next((one for one in COLORS if one not in taken), GREY)
                found |= self._recolored(place, other, free, place, self.given[place])
        return found

    def since(self, before: Palette) -> dict[str, dict[str, str | None]]:
        """The colours of each column that is not as *before*, by label, or ``None`` for grey. A view's own has those of its names alone."""
        now, old = ({**one.named, **{dim: some for dim, some in one.given.items() if some}} for one in (self, before))
        return {column: some for column, some in now.items() if some != old.get(column)}

    def rescaled(self, column: str, scale: str | None) -> dict[str, str | dict[str, str]]:
        """What ``colors.yaml`` is to say of *column* once its labels are drawn in *scale*, or in an automatic one for ``None``.

        A label that stands apart from a scale by its name does so from the next
        one too. One that has its name beside all the others has it no more.
        """
        if scale is None:
            return {column: {}}
        stays = self.named.get(column, {}) if self.scale_of(column) != DISTINCT else {}
        return {column: self._written(column, stays, scale)}

    def _written(self, column: str, named: Mapping[str, str], scale: str | None = None) -> str | dict[str, str]:
        """What the file has of a *column* with these colours: those, the *scale* of the others, or nothing."""
        scale = scale or self._scales.get(column)
        return scale or {} if not named else {**named, ELSE: scale} if scale else dict(named)


def _field(terms: Sequence[Term]) -> str | None:
    """The first of *terms* that the data decide, which is grey."""
    return next((one.name for one in terms if one.is_data), None)


def _by_name(color: str | None) -> str | None:
    """*color*, unless it is a step of a scale, which the file has no name for."""
    return None if color is None or '/' in color else color


def _swapped(some: Mapping[str, str], color: str, other: str | None) -> dict[str, str]:
    """*some* with *other* in place of *color*, or without the label that had it. Any number of labels can be grey."""
    if color == GREY:
        return dict(some)
    found = {label: other if had == color else had for label, had in some.items()}
    return {label: had for label, had in found.items() if had}


def _filled(
    labels: Sequence[str], known: Mapping[str, str | None], order: Sequence[str] = COLORS, last: Collection[str] = ()
) -> dict[str, str | None]:
    """What is *known*, and for each other label the colour of its place in *order*, or the next free where that is taken.

    So a colour that somebody names moves the one label that had it, and no other. ``None`` is for those that none is left for.
    Those in *last* are free only once every other is taken.
    """
    found = dict(known)
    for label, color in zip(labels, order, strict=False):
        if label not in found and color not in found.values() and color not in last:
            found[label] = color
    free = (color for color in sorted(order, key=lambda color: color in last) if color not in found.values())
    found |= {label: next(free, None) for label in labels if label not in found}
    return {label: found[label] for label in dict.fromkeys([*labels, *found])}


def _known(
    own: Mapping[str, str | None], tables: Iterable[Mapping[str, str | None]], among: Collection[str] | None = None
) -> dict[str, str | None]:
    """*own*, and what the first of *tables* to have a label says of it, or of one *among* some, unless the colour is taken."""
    found = dict(own)
    for table in tables:
        for label, color in table.items():
            if not color or label in found or (among is not None and label not in among):
                continue
            if color == GREY or color not in found.values():
                found[label] = color
    return found


def _dimensions(project: Project, archives: Iterable[Path]) -> dict[str, DimensionSpec]:
    """Every dimension of the project and of its runs, as the first of them that has it declares it."""
    specs = [Model.of_archive(archive).spec for archive in archives]
    if project.solves:
        with suppress(ProjectError):
            specs.insert(0, project.spec)
    return {name: one for spec in reversed(specs) for name, one in spec.dimensions.items()}


def _woven(labels: Sequence[str], others: Sequence[str]) -> list[str]:
    """*labels*, and each of *others* that is none of them at its place: as numbers or dates go up, or else after the one that it follows."""
    for key in (float, str):
        with suppress(ValueError):
            if all([*some] == sorted(some, key=key) for some in (labels, others)):
                return sorted(dict.fromkeys([*labels, *others]), key=key)
    last, after = '', {label: [label] for label in ('', *labels)}
    for label in dict.fromkeys(others):
        if label in after:
            last = label
        else:
            after[last].append(label)
    return [label for some in after.values() for label in some][1:]


def _text(label: Any) -> str:
    """*label* as ``colors.yaml`` and the sources have it, in which ``true`` is a word."""
    return str(label).lower() if isinstance(label, bool) else str(as_printed(label))
