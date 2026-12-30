"""What the page writes into the project folder: dashboards, scenarios and the model, as the files a person would write.

Nothing else in a project folder is ever written. A dashboard keeps its
comments and the layout of every tile that did not change, so that its
difference to the last commit is the change that was made. The model is the
text a person typed.
"""

from __future__ import annotations

import hashlib
import io
import re
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any

import mathspec
from pydantic import BaseModel, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString

from workbench.project import OVERVIEW, Plan, Project, ProjectError, Scenario, Tile, board, parsed, whole

#: Held from reading a file's digest to writing the file, so that of two changes at once the second is refused.
SAVING = threading.Lock()


class Placed(BaseModel):
    """A tile of a dashboard to save, and its place in the file before, or ``None`` for a new one."""

    was: int | None = None
    tile: Tile


class Board(BaseModel):
    """A dashboard to save.

    Attributes:
        digest: The file it was read from, by :func:`digest`; ``None`` for a new one.
        filters: Only for a new one. A file that is there keeps its own.
    """

    digest: str | None
    title: str
    description: str = ''
    filters: dict[str, str] = {}
    tiles: list[Placed]


class Text(BaseModel):
    """``model.yaml`` to save, and the file it was read from, by :func:`digest`."""

    digest: str | None
    text: str


def digest(project: Project, name: str) -> str | None:
    """What tells one text of the file *name* from another, or ``None`` where there is no such file."""
    file = project.root / name
    return hashlib.sha256(file.read_bytes()).hexdigest()[:16] if file.is_file() else None


def dashboard(project: Project, name: str, sketch: Board) -> None:
    """Write ``dashboards/<name>.yaml``.

    Raises:
        ProjectError: A name that is no file name, a file that has changed
            since it was read, or a dashboard the project would refuse.
    """
    _put(_file(project, 'dashboards', name), _board(project, name, sketch))


def shown(project: Project, name: str, sketch: Board) -> dict[str, Any]:
    """The text of each tile of *sketch*, as its file has it or would once it is saved. Nothing is written.

    Returns:
        ``tiles``, each with its ``text``, comments above it included, and the
        ``line`` it starts on; ``there``, whether there is such a file; and
        ``saved``, whether it says all that *sketch* does.

    Raises:
        ProjectError: As :func:`dashboard`.
    """
    file, text = _file(project, 'dashboards', name), _board(project, name, sketch)
    before = YAML(typ='safe').load(file.read_text()) or {} if file.is_file() else {}
    model = board(name)
    saved = 'tiles' in before and model.model_validate(YAML(typ='safe').load(text)) == model.model_validate(before)
    return {'tiles': _apart(file.read_text() if saved else text), 'there': file.is_file(), 'saved': saved}


def _apart(text: str) -> list[dict[str, Any]]:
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


def _board(project: Project, name: str, sketch: Board) -> str:
    """The text of ``dashboards/<name>.yaml`` that says what *sketch* does, and what else the file says already.

    An overview that has no tiles in its file, such as one with colours alone,
    is cut as the page has cut it so far, and says so from then on.
    """
    file = _file(project, 'dashboards', name)
    if sketch.digest != digest(project, f'dashboards/{name}.yaml'):
        raise ProjectError(
            f'dashboards/{name}.yaml has changed since this page read it. Read it again, and repeat your change'
            if file.is_file() and sketch.digest else f'dashboards/{name}.yaml exists already. Choose another name'
            if file.is_file() else f'dashboards/{name}.yaml is not there any more'
        )  # fmt: skip
    yaml = _yaml()
    written = (yaml.load(file.read_text()) if file.is_file() else None) or CommentedMap()
    before, filters = written.get('tiles', CommentedSeq()), sketch.filters
    if 'tiles' not in written and file.is_file():
        filters = written.get('filters', OVERVIEW['filters'])
    _set(written, 'title', sketch.title, first=True)
    _set(written, 'description', sketch.description, after='title')
    if 'tiles' not in written and filters:
        written['filters'] = _flow(filters)
    tiles = CommentedSeq()
    for at, placed in enumerate(sketch.tiles):
        kept = placed.was is not None and placed.was < len(before)
        tiles.append(_changed(before[placed.was], placed.tile) if kept else _new(placed.tile))
        if kept and placed.was in before.ca.items:
            tiles.ca.items[at] = before.ca.items[placed.was]
    written['tiles'] = tiles
    return _dumped(file, yaml, written, board(name))


def scenario(project: Project, name: str, one: Scenario) -> None:
    """Add a scenario to ``scenarios.yaml``, below those that are there.

    Raises:
        ProjectError: A name that is taken or that no page could ask for, or a scenario the project would refuse.
    """
    if not re.fullmatch(r'\w[\w-]*', name):
        raise ProjectError(f"'{name}' cannot be the name of a scenario. Use letters, digits, - and _")
    if name in project.scenarios:
        raise ProjectError(f"scenarios.yaml has a scenario '{name}' already. Choose another name")
    file, yaml = project.root / 'scenarios.yaml', _yaml()
    written = (yaml.load(file.read_text()) if file.is_file() else None) or CommentedMap()
    if not written.get('scenarios'):
        written['scenarios'] = CommentedMap(base=CommentedMap())
    said = one.model_dump(exclude_defaults=True)
    written['scenarios'][name] = CommentedMap((key, _flow(some)) for key, some in said.items())
    text = _dumped(file, yaml, written, Plan)
    tried = Project(project.root)
    tried.plan = Plan.model_validate(YAML(typ='safe').load(text))
    tried.case(name)
    _put(file, text)


def model(project: Project, typed: Text) -> None:
    """Write ``model.yaml`` as it was typed, once mathspec loads it.

    A binding, a patch or a dashboard that no longer fits does not keep it
    from being written, because a change may take more than one file.
    ``check`` names them.

    Raises:
        ProjectError: A file that has changed since it was read, or a text that mathspec refuses.
    """
    if typed.digest != digest(project, 'model.yaml'):
        raise ProjectError('model.yaml has changed since this page read it. Read it again, and repeat your change')
    text = typed.text.removesuffix('\n') + '\n'
    parsed('model.yaml', lambda: mathspec.to_spec(text))
    _put(project.root / 'model.yaml', text)


def _file(project: Project, folder: str, name: str) -> Path:
    if not re.fullmatch(r'\w[\w-]*', name):
        raise ProjectError(f"'{name}' cannot be the name of a file. Use letters, digits, - and _")
    return project.root / folder / f'{name}.yaml'


def _yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 10_000
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def _dumped(file: Path, yaml: YAML, written: CommentedMap, model: type[BaseModel]) -> str:
    """*written* as the text of *file*, once *model* accepts what that says."""
    text = io.StringIO()
    yaml.dump(written, text)
    try:
        model.model_validate(YAML(typ='safe').load(text.getvalue()) or {})
    except ValidationError as error:
        raise ProjectError(
            *(f'{file.name}: {one["msg"].removeprefix("Value error, ")}' for one in error.errors())
        ) from error
    return text.getvalue()


def _put(file: Path, text: str) -> None:
    file.parent.mkdir(exist_ok=True)
    with whole(file) as part:
        part.write_text(text)


def _set(node: CommentedMap, key: str, value: Any, after: str | None = None, *, first: bool = False) -> None:
    """*key* as *value*, left alone where it says so already, and gone where it says nothing."""
    if value in (None, '', {}):
        node.pop(key, None)
    elif key not in node:
        node.insert(0 if first else list(node).index(after) + 1 if after in node else len(node), key, value)
    elif _text(node[key]) != _text(value):
        node[key] = value


def _new(tile: Tile) -> CommentedMap:
    """A tile as a person writes one: a key a line, and what it holds or adds up on one."""
    return CommentedMap((key, _flow(one)) for key, one in _said(tile).items())


def _changed(node: CommentedMap, tile: Tile) -> CommentedMap:
    """*node* saying what *tile* does, with the keys that say so already as they were."""
    said, before = _said(tile), None
    for key in Tile.model_fields:
        if key in said or key in node:
            _set(node, key, _flow(said.get(key)), after=before)
        if key in node:
            before = key
    return node


def _said(tile: Tile) -> dict[str, Any]:
    """What a file has to say of *tile*: every key but those at their default."""
    said = tile.model_dump(exclude_defaults=True)
    return said | {key: _dated(said[key]) for key in ('at', 'range') if key in said}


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


def _text(value: Any) -> Any:
    """*value* with each date as its text, which is the same label whether a file has it in quotes or not."""
    if isinstance(value, dict):
        return {key: _text(one) for key, one in value.items()}
    if isinstance(value, list):
        return [_text(one) for one in value]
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
