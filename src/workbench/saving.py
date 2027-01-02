"""What the page writes into the project folder: dashboards, colours, the spec, its tables and how it is solved, as the files a person would write.

Nothing else in a project folder is ever written. A dashboard, ``colors.yaml`` and
``solve.yaml`` keep their comments and the layout of what did not change, so
that the difference to the last commit is the change that was made. The spec
and a table are the text a person typed.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any

import mathspec
import yaml
from pydantic import BaseModel, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString, SingleQuotedScalarString

from workbench import solving
from workbench.palette import Palette
from workbench.project import (
    ELSE,
    Color,
    Colors,
    Label,
    Project,
    ProjectError,
    Scale,
    Solving,
    Tile,
    as_printed,
    dashboard_type,
    load,
    parsed,
    problems_of,
    whole,
)

#: Held from reading a file's digest to writing the file, so that of two changes at once the second is refused.
SAVING = threading.Lock()


class SavedTile(BaseModel):
    """A tile of a dashboard to save, and its place in the file before, or ``None`` for a new one."""

    was: int | None = None
    tile: Tile


class SavedDashboard(BaseModel):
    """A dashboard to save.

    Attributes:
        digest: The file it was read from, by :func:`digest`; ``None`` for a new one.
        filters: Only for a new one. A file that is there keeps its own.
    """

    digest: str | None
    title: str
    description: str = ''
    filters: dict[str, str] = {}
    tiles: list[SavedTile]


class Text(BaseModel):
    """A file to save, and the one it was read from, by :func:`digest`."""

    digest: str | None
    text: str


class Arguments(BaseModel):
    """What ``solve.yaml`` is to say, by its own keys, and the file it was read from, by :func:`digest`."""

    digest: str | None
    arguments: dict[str, Any]


class Recolored(BaseModel):
    """A label with another colour, as :meth:`workbench.palette.Palette.recolored` takes it."""

    column: str
    label: Label
    color: Color | None
    chart: str
    shown: dict[str, str]


class Rescaled(BaseModel):
    """A column with another scale, or with an automatic one for ``None``."""

    column: str
    scale: Scale | None


def digest(project: Project, name: str) -> str | None:
    """What tells one text of the file *name* from another, or ``None`` where there is no such file."""
    file = project.root / name
    return hashlib.sha256(file.read_bytes()).hexdigest()[:16] if file.is_file() else None


def dashboard(project: Project, name: str, saved: SavedDashboard) -> None:
    """Write ``dashboards/<name>.yaml``.

    Raises:
        ProjectError: A name that is no file name, a file that has changed
            since it was read, or a dashboard the project would refuse.
    """
    _put(_file(project, name), _text_of(project, name, saved))


def tile_texts(project: Project, name: str, edited: SavedDashboard) -> dict[str, Any]:
    """The text of each tile of *edited*, as its file has it or would once it is saved. Nothing is written.

    Returns:
        ``tiles``, each with its ``text``, comments above it included, and the
        ``line`` it starts on; ``there``, whether there is such a file; and
        ``saved``, whether it says all that *edited* does.

    Raises:
        ProjectError: As :func:`dashboard`.
    """
    file, text = _file(project, name), _text_of(project, name, edited)
    before = YAML(typ='safe').load(file.read_text(encoding='utf-8')) or {} if file.is_file() else {}
    kind = dashboard_type(name)
    saved = 'tiles' in before and kind.model_validate(YAML(typ='safe').load(text)) == kind.model_validate(before)
    return {
        'tiles': _split(file.read_text(encoding='utf-8') if saved else text),
        'there': file.is_file(),
        'saved': saved,
    }


def _split(text: str) -> list[dict[str, Any]]:
    """The lines of each tile of a dashboard's *text*, with the comments above it, which are about it."""
    written, lines = YAML().load(text), text.splitlines()
    tiles = written['tiles']
    dash = max(0, tiles.lc.item(0)[1] - 2)

    def above(line: int) -> int:
        """Where what is at *line* starts: with the comments over it, or a dash on a line of its own."""
        while line and re.match(rf'\s{{0,{dash}}}(#|-\s*$)', lines[line - 1]):
            line -= 1
        return line

    starts = [tiles.lc.item(at)[0] for at in range(len(tiles))]
    after = [line for line, _ in map(written.lc.key, written) if line > starts[-1]]
    ends = [*starts[1:], min(after, default=len(lines))]
    return [
        {'line': above(start) + 1, 'text': '\n'.join(lines[above(start) : max(above(end), start + 1)]).rstrip()}
        for start, end in zip(starts, ends, strict=True)
    ]


def _text_of(project: Project, name: str, edited: SavedDashboard) -> str:
    """The text of ``dashboards/<name>.yaml`` that says what *edited* does, and what else the file says already.

    An overview that has no tiles in its file, such as one with ``compare`` alone,
    is cut as the page has cut it so far, and says so from then on.
    """
    file = _file(project, name)
    if edited.digest != digest(project, f'dashboards/{name}.yaml'):
        raise ProjectError(
            f'dashboards/{name}.yaml has changed since this page read it. Read it again, and repeat your change'
            if file.is_file() and edited.digest else f'dashboards/{name}.yaml exists already. Choose another name'
            if file.is_file() else f'dashboards/{name}.yaml is not there any more'
        )  # fmt: skip
    written = _loaded(file)
    before, filters = written.get('tiles', CommentedSeq()), edited.filters
    if 'tiles' not in written and file.is_file():
        filters = written.get('filters', project.overview.filters)
    _set(written, 'title', edited.title, first=True)
    _set(written, 'description', edited.description, after='title')
    if 'tiles' not in written and filters:
        written['filters'] = _flow(filters)
    tiles = CommentedSeq()
    for at, one in enumerate(edited.tiles):
        was_there = one.was is not None and one.was < len(before)
        tiles.append(_changed(before[one.was], one.tile) if was_there else _new(one.tile))
        if was_there and one.was in before.ca.items:
            tiles.ca.items[at] = before.ca.items[one.was]
    written['tiles'] = tiles
    return _dumped(file, written, dashboard_type(name))


def arguments(project: Project, edited: Arguments) -> None:
    """Write ``solve.yaml``, with its comments and every argument that says so already as they were.

    Raises:
        ProjectError: The file has changed since it was read, or it is no argument of a solve, or none that fits the model.
    """
    file = _unchanged(project, 'solve.yaml', edited.digest)
    now = load(file.name, json.dumps(edited.arguments), Solving)
    if problems := solving.check(project.spec, now.over):
        raise ProjectError(*problems)
    written = _loaded(file)
    _merge(written, now.model_dump(exclude_defaults=True))
    _put(file, _dumped(file, written, Solving))


def color(project: Project, runs: Path, edited: Recolored | Rescaled) -> dict[str, dict[str, str | None]]:
    """Write the colour of a label, or the scale of a column, into ``colors.yaml`` as it is now.

    Every other entry stays as it is, and so does every comment beside one that
    stays. A file that would say nothing is removed.

    Returns:
        The colours of each column that they change for, as :meth:`Palette.since` has them.

    Raises:
        ProjectError: The label is gone, or the file would not be read any more.
    """
    file, palette = project.root / 'colors.yaml', Palette(project, runs)
    text = file.read_text(encoding='utf-8') if file.is_file() else ''
    change = palette.recolored if isinstance(edited, Recolored) else palette.rescaled
    for column, said in change(**edited.model_dump()).items():
        text = _with_entry(text, column, said)
    load(file.name, text, Colors)
    if text.strip():
        _put(file, text)
    else:
        file.unlink(missing_ok=True)
    return Palette(Project(project.root), runs).since(palette)


def _with_entry(text: str, column: str, said: str | dict[str, str]) -> str:
    """The *text* of ``colors.yaml`` once it has *said* of *column*, or nothing of it.

    The entry is changed on its own, because ruamel has the comment above the
    next one in it, and would move or drop that too.
    """
    written = _yaml().load(text)
    if written and written.fa.flow_style():
        written.fa.set_block_style()
        text = _as_text(written)
        written = _yaml().load(text)
    lines = text.splitlines() if written else [line for line in text.splitlines() if line.startswith('#')]
    start = end = len(lines)
    if written and column in written:
        start = written.lc.key(column)[0]
        end = min((line for line, _ in map(written.lc.key, written) if line > start), default=end)
        while re.match(r'\s*(#|$)', lines[end - 1]):
            end -= 1
    entry = _yaml().load('\n'.join(lines[start:end])) or CommentedMap()
    _say(entry, column, said)
    now = _as_text(entry).splitlines() if entry else []
    return ''.join(f'{line}\n' for line in [*lines[:start], *now, *lines[end:]]).lstrip('\n')


def _say(entry: CommentedMap, column: str, said: str | dict[str, str]) -> None:
    """Have *entry* say of *column* what is *said*, by the keys that it has for the labels already."""
    before = entry.get(column)
    there = {as_printed(key): key for key in before} if isinstance(before, CommentedMap) else {}
    if isinstance(said, dict):
        said = {there.get(label) or _name(label): one for label, one in said.items()}
    if not said:
        entry.pop(column, None)
    elif there and isinstance(said, dict):
        _merge(before, said)
        if ELSE in before:
            before.move_to_end(ELSE)
    else:
        name = _name(column)
        entry[name if isinstance(name, str) else SingleQuotedScalarString(column)] = _flow(said)


def _name(label: str) -> str | float:
    """*label* as a key that reads as it again, in quotes where YAML would have a word for false, as ``NO`` is, a time or a date."""
    try:
        one = yaml.safe_load(label)
    except (yaml.YAMLError, ValueError):
        one = None
    return one if as_printed(one) == label else SingleQuotedScalarString(label)


def _merge(node: CommentedMap, now: dict[str, Any]) -> None:
    """Have *node* say what *now* does, and leave alone what says so already."""
    for key in [key for key in node if key not in now]:
        del node[key]
    for key, value in now.items():
        if isinstance(value, dict) and isinstance(node.get(key), CommentedMap):
            _merge(node[key], value)
        elif key not in node or node[key] != value:
            node[key] = _flow(value)


def files(project: Project) -> list[str]:
    """The files that a person may type into, by their path in the project folder: the spec, the other arguments of its solve, the colours, and each table that is a text."""
    tables = [file for folder in ('sources', 'data') for file in sorted((project.root / folder).glob('*.csv'))]
    return ['spec.yaml', 'solve.yaml', 'colors.yaml', *(f'{one.parent.name}/{one.name}' for one in tables)]


def text(project: Project, name: str) -> dict[str, str | None]:
    """The file *name* as it stands. The digest is taken first, so a change in between is not saved over.

    Raises:
        ProjectError: It is none of :func:`files`.
    """
    file = _writable(project, name)
    return {'digest': digest(project, name), 'text': file.read_text(encoding='utf-8') if file.is_file() else ''}


def write(project: Project, name: str, typed: Text) -> None:
    """Write the file *name* as it was typed, once it can be read: by mathspec where it is the model, and as a table where it is one.

    A source or a dashboard that no longer fits does not keep it from being
    written, because a change may take more than one file. ``check`` names them.

    Raises:
        ProjectError: It is none of :func:`files`, it has changed since it was read, or its text cannot be read.
    """
    _writable(project, name)
    file = _unchanged(project, name, typed.digest)
    text = typed.text.removesuffix('\n') + '\n'
    if name == 'spec.yaml':
        parsed(name, lambda: mathspec.to_spec(text))
    elif file.suffix == '.csv':
        _table(name, text)
    else:
        load(name, text, Colors if name == 'colors.yaml' else Solving)
    _put(file, text)


def _writable(project: Project, name: str) -> Path:
    if name not in (there := files(project)):
        raise ProjectError(f"'{name}' is no file to write here. There are: {', '.join(there)}")
    return project.root / name


def _unchanged(project: Project, name: str, read: str | None) -> Path:
    if read != digest(project, name):
        raise ProjectError(f'{name} has changed since this page read it. Read it again, and repeat your change')
    return project.root / name


def _table(name: str, text: str) -> None:
    """Refuse *text* that is no table, naming the first row that has another number of cells than the head."""
    rows = [*csv.reader(io.StringIO(text))]
    if not rows[0]:
        raise ProjectError(f'{name}: the first line has to name the columns, and it is empty')
    for at, row in enumerate(rows, 1):
        if len(row) != len(rows[0]):
            raise ProjectError(f'{name}: line {at} has {len(row)} cells, and the first has {len(rows[0])}')


def _file(project: Project, name: str) -> Path:
    if not re.fullmatch(r'\w[\w-]*', name):
        raise ProjectError(f"'{name}' cannot be the name of a file. Use letters, digits, - and _")
    return project.root / 'dashboards' / f'{name}.yaml'


def _yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 10_000
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def _loaded(file: Path) -> CommentedMap:
    """What *file* says, with its comments, and nothing where there is none."""
    return (_yaml().load(file.read_text(encoding='utf-8')) if file.is_file() else None) or CommentedMap()


def _dumped(file: Path, written: CommentedMap, kind: type[BaseModel]) -> str:
    """*written* as the text of *file*, once *kind* accepts what that says."""
    text = _as_text(written)
    try:
        kind.model_validate(YAML(typ='safe').load(text) or {})
    except ValidationError as error:
        raise ProjectError(*(f'{file.name}: {problem}' for problem in problems_of(error))) from error
    return text


def _as_text(written: CommentedMap) -> str:
    text = io.StringIO()
    _yaml().dump(written, text)
    return text.getvalue()


def _put(file: Path, text: str) -> None:
    file.parent.mkdir(exist_ok=True)
    with whole(file) as part:
        part.write_text(text, encoding='utf-8', newline='\n')


def _set(node: CommentedMap, key: str, value: Any, after: str | None = None, *, first: bool = False) -> None:
    """*key* as *value*, left alone where it says so already, and gone where it says nothing."""
    if value in (None, '', {}):
        node.pop(key, None)
    elif key not in node:
        node.insert(0 if first else list(node).index(after) + 1 if after in node else len(node), key, value)
    elif _plain(node[key]) != _plain(value):
        node[key] = value


def _new(tile: Tile) -> CommentedMap:
    """A tile as a person writes one: a key a line, and what it holds or adds up on one."""
    return CommentedMap((key, _flow(one)) for key, one in _as_file(tile).items())


def _changed(node: CommentedMap, tile: Tile) -> CommentedMap:
    """*node* saying what *tile* does, with the keys that say so already as they were."""
    now, before = _as_file(tile), None
    for key in Tile.model_fields:
        if key in now or key in node:
            _set(node, key, _flow(now.get(key)), after=before)
        if key in node:
            before = key
    return node


def _as_file(tile: Tile) -> dict[str, Any]:
    """*tile* as a file has it: every key but those at their default, and a line that is an entry alone by its name."""
    keys = tile.model_dump(exclude_defaults=True)
    if 'lines' in keys:
        keys['lines'] = [_short(line) for line in keys['lines']]
    return keys | {key: _dated(keys[key]) for key in ('at', 'range') if key in keys}


def _short(line: Any) -> Any:
    return line['show'] if isinstance(line, dict) and [*line] == ['show'] else line


def _dated(value: Any) -> Any:
    """*value* with each label that is a date or a time as one, which YAML writes without quotes."""
    if isinstance(value, dict):
        return {dim: _dated(one) for dim, one in value.items()}
    if isinstance(value, list):
        return [_dated(one) for one in value]
    if not isinstance(value, str) or not re.match(r'\d{4}-\d\d-\d\d', value):
        return value
    try:
        return date.fromisoformat(value) if len(value) == 10 else datetime.fromisoformat(value)
    except ValueError:
        return value


def _plain(value: Any) -> Any:
    """*value* in the one way of several that a file can have it: a date as its text, and a line by its name."""
    if isinstance(value, dict):
        return _short({key: _plain(one) for key, one in value.items()})
    if isinstance(value, list):
        return [_plain(one) for one in value]
    return value.isoformat() if isinstance(value, date) else value


def _flow(value: Any) -> Any:
    """*value*, a mapping or a list on one line, and a text of several lines on as many."""
    if isinstance(value, str) and '\n' in value:
        return LiteralScalarString(value)
    if isinstance(value, dict):
        node = CommentedMap((key, _flow(one)) for key, one in value.items())
    elif isinstance(value, list):
        node = CommentedSeq(map(_flow, value))
    else:
        return value
    node.fa.set_flow_style()
    return node
