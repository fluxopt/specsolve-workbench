"""What a change makes of a dashboard: each tile that is written otherwise, drawn as it was and as it is."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from workbench import changes
from workbench.dashboards import Page
from workbench.project import Dashboard, Project, ProjectError, Tile
from workbench.runs import Case, cases, ordered
from workbench.warehouse import Warehouse

#: What a tile and the one it was have in common, the surest first: all but the place, the title, and what they are of.
ALIKE: list[Callable[[Tile], Any]] = [
    lambda tile: tile.model_dump(exclude={'place'}),
    lambda tile: tile.title or None,
    lambda tile: (tile.show, tile.view, tile.summary, tile.text is None),
]


class _Side:
    """A dashboard on one side of a change, over the runs of its time."""

    def __init__(self, project: Project, name: str, warehouse: Warehouse, chosen: Mapping[str, Sequence[str]]) -> None:
        self.project, self.board, self.warehouse = project, project.dashboards[name], warehouse
        self.page = Page(warehouse, self.board)
        self.filters = self.page.filters(chosen)

    def drawn(self, at: int) -> dict[str, Any]:
        tile = self.board.tiles[at]
        return tile.model_dump() | self.page.draw(tile, self.filters)

    def cuts(self, tile: Tile, columns: set[str]) -> bool:
        """Whether *tile* is cut by a filter of one of the *columns*."""
        there = self.page.columns(tile) if tile.text is None else ''
        return not isinstance(there, str) and not columns.isdisjoint(there)

    def queries(self, tile: Tile) -> dict[str, str]:
        """What *tile* selects, by the file it is in."""
        views = changes.reads(self.project, tile.view) if tile.view else ()
        return {f'views/{view}.sql': self.project.views.get(view, '') for view in sorted(views)}


def read(
    project: Project, runs: Path, name: str, chosen: Mapping[str, Sequence[str]], *, commit: str
) -> dict[str, Any]:
    """The dashboard *name* as it was at *commit* beside what it is.

    Each side has the views of its time, and the results: of a case that
    asked something else, those of the run that answered it, where there is one.

    Args:
        project: The project folder.
        runs: The folder of runs.
        name: A file under ``dashboards/``, by name, there or removed.
        chosen: The labels to keep of each column it filters by, as
            :func:`workbench.dashboards.read` takes them.
        commit: What to compare with.

    Returns:
        ``title``; ``by``, the keys of the dashboard but its tiles that are
        written otherwise; ``tiles``, each that is, with the keys and the files
        that make it so as ``by``, and as it ``was`` and is ``now`` with its
        rows, or ``None`` where there was none or is none; how many tiles are
        the ``same``, and how many of those ``moved``; ``labels``, as a
        dashboard has them; ``apart``, whether the two are over other results;
        and ``unread``, why nobody can say what it was.

    Raises:
        ProjectError: No dashboard by that name, then or now, or no run to read.
    """
    with changes.committed(project.root, commit) as old:
        there, unread = False, None
        try:
            there = old is not None and name in old.dashboards
        except ProjectError as error:
            unread = str(error)
        if not there and name not in project.dashboards:
            raise ProjectError(unread or f'dashboards/{name}.yaml does not exist, and did not')
        warehouse = Warehouse(project, runs)
        now = _Side(project, name, warehouse, chosen) if name in project.dashboards else None
        was = _Side(old, name, Warehouse(old, runs, _then(project, old, warehouse, commit)), chosen) if there else None
        pairs = _pairs(was.board.tiles if was else [], now.board.tiles if now else [])
        why = {pair: _why(was, now, *pair) for pair in pairs}
        same = [pair for pair in pairs if why[pair] == []]
        return {
            'title': (now or was).board.title,
            'by': _keys(was.board, now.board, {'tiles'}) if was and now else [],
            'tiles': [
                {
                    'by': why[one, other] or [],
                    'was': None if one is None else was.drawn(one),
                    'now': None if other is None else now.drawn(other),
                }
                for one, other in pairs
                if (one, other) not in same
            ],
            'same': len(same),
            'moved': _moved(was, now, same) if same else 0,
            'labels': _labels(now, was),
            'apart': bool(was and now) and _apart(was.warehouse, now.warehouse, chosen),
            'unread': unread,
        }


def _then(project: Project, old: Project, warehouse: Warehouse, commit: str) -> dict[str, Case]:
    """The cases of now, but where one asked something else at *commit*, the run that answered that."""
    found = dict(warehouse.cases) if old.by == project.by else cases(old, warehouse.runs)
    if changes.asking(changes.paths(project.root, commit)):
        found |= changes.answers(old, warehouse.runs)
    return {name: found[name] for name in ordered(old, found) if name in found}


def _pairs(before: Sequence[Tile], after: Sequence[Tile]) -> list[tuple[int | None, int | None]]:
    """Each tile that was with the one it is now, by their places in the two files, and those that have no other."""
    left, right, found = list(range(len(before))), list(range(len(after))), []
    for alike in ALIKE:
        for other in right.copy():
            what = alike(after[other])
            one = next((at for at in left if what is not None and alike(before[at]) == what), None)
            if one is not None:
                left.remove(one)
                right.remove(other)
                found.append((one, other))
    return [*sorted([*found, *((None, at) for at in right)], key=lambda pair: pair[1]), *((at, None) for at in left)]


def _why(was: _Side | None, now: _Side | None, one: int | None, other: int | None) -> list[str] | None:
    """The keys and the files that make a tile another one than it was, or ``None`` for one that is on one side alone."""
    if one is None or other is None:
        return None
    before, after = was.board.tiles[one], now.board.tiles[other]
    found = _keys(before, after, {'place'})
    picks = was.board.filters.items() ^ now.board.filters.items()
    if was.cuts(before, filtered := {column for column, _ in picks}) or now.cuts(after, filtered):
        found.append('filters')
    if before.view == after.view:
        old, new = was.queries(before), now.queries(after)
        found += [file for file in {**new, **old} if old.get(file) != new.get(file)]
    return found


def _keys(before: Tile | Dashboard, after: Tile | Dashboard, but: set[str]) -> list[str]:
    old, new = before.model_dump(exclude=but), after.model_dump(exclude=but)
    return [key for key in new if old[key] != new[key]]


def _moved(was: _Side, now: _Side, same: list[tuple[int, int]]) -> int:
    """How many of the tiles that are the *same* are in another place, by what their file says of it or by their order."""
    blocks = SequenceMatcher(None, sorted(same), same, autojunk=False).get_matching_blocks()
    order = {pair for block in blocks for pair in same[block.b : block.b + block.size]}
    return sum(
        (one, other) not in order or was.board.tiles[one].place != now.board.tiles[other].place for one, other in same
    )


def _labels(now: _Side | None, was: _Side | None) -> dict[str, list[Any]]:
    """The labels of both, in the order they have now, so that each has one colour on either side."""
    found = {}
    for side in (now, was):
        for column, labels in side.page.colours().items() if side else ():
            found[column] = list(dict.fromkeys([*found.get(column, []), *labels]))
    return found


def _apart(before: Warehouse, after: Warehouse, chosen: Mapping[str, Sequence[str]]) -> bool:
    """Whether a case that is drawn on both sides is of another run on each."""
    both = [name for name in chosen.get(after.by) or after.cases if name in before.cases and name in after.cases]
    return any(before.cases[name].id != after.cases[name].id for name in both)
