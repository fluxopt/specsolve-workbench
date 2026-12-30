"""A project folder: the spec, the data, the bindings between them, and the scenarios.

    project.yaml       the levers, the sweep and the solver
    model.yaml         the spec, in mathspec's language
    patches/*.yaml     changes to the spec, laid over it by the scenarios that name them
    data/*             raw tables, csv or parquet
    bindings/*         one query per name the spec declares, .sql or .py
    places/*.sql       where the labels of a dimension are, for a map
    scenarios/*.yaml   levers and patches, by name
    views/*.sql        queries over the runs
    dashboards/*.yaml  views as tables and charts

Everything here is a text file or a table, so the folder is what a team versions.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from uuid import uuid4

import mathspec
import yaml
from mathspec.errors import MathSpecError
from mathspec.spec import Spec
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    Tag,
    ValidationError,
    model_validator,
)

type Value = StrictBool | StrictInt | StrictFloat | StrictStr
#: A label of a dimension. YAML reads one such as 2030-06-01 as a date, and here it is the text again.
type Label = Annotated[Value, BeforeValidator(lambda one: one.isoformat() if isinstance(one, date) else one)]
#: A step of time that hours, or anything finer than the step, are put together to.
type Period = Literal['hour', 'day', 'week', 'month', 'quarter', 'year']
#: What a label may be drawn in, in the order a chart hands them out.
type Color = Literal['blue', 'orange', 'teal', 'yellow', 'pink', 'green', 'purple', 'red']
#: The keys of a tile that name a column to draw by.
CHANNELS = ('x', 'y', 'color', 'facet', 'to')


class ProjectError(Exception):
    """What is wrong in a project folder, one problem per line.

    Attributes:
        problems: Each problem, starting with the file it is in.
    """

    def __init__(self, *problems: str) -> None:
        super().__init__('\n'.join(problems))
        self.problems = list(problems)


@contextmanager
def whole(file: Path) -> Iterator[Path]:
    """Where to write what *file* is to hold. It takes its place at the end, so a reader finds all of it or nothing.

    Every call has a name of its own, because the threads of a server write one
    file at the same time.
    """
    part = file.with_name(f'.{file.name}.{uuid4().hex}')
    try:
        yield part
        _put(part, file)
    finally:
        part.unlink(missing_ok=True)


def _put(part: Path, file: Path) -> None:
    """Put *part* in the place of *file*.

    Windows refuses that for as long as anything else has the file open, such as
    another thread that reads it, so there it is tried again for up to a second.
    """
    for _ in range(50 if sys.platform == 'win32' else 0):
        try:
            part.replace(file)
            return
        except PermissionError:
            time.sleep(0.02)
    part.replace(file)


def parsed(named: str, read: Callable[[], Spec]) -> Spec:
    """What mathspec has *read*, one spec at a time.

    Raises:
        ProjectError: What it refuses, as a problem of *named*.
    """
    try:
        return read()
    except yaml.YAMLError as error:
        raise ProjectError(f'{named}: this is not YAML: {error}') from error
    except (MathSpecError, FileNotFoundError) as error:
        raise ProjectError(f'{named}: {error}') from error


def _key(loc: tuple[str | int, ...]) -> tuple[str | int, ...]:
    """The key of a file that pydantic has a problem with at *loc*, without the types it tried there."""
    return (*loc[:4], *loc[5:6]) if loc[2:3] == ('lines',) else loc[:4]


class _File(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)


class Lever(_File):
    """A value the bindings read as ``$name``, and a scenario may set, to one of ``choices`` where it lists any."""

    default: Value
    choices: list[Value] = []
    description: str = ''

    @model_validator(mode='after')
    def _chosen(self) -> Self:
        if self.choices and self.default not in self.choices:
            raise ValueError(f'the default {self.default!r} is none of the choices {self.choices}')
        return self


class Solver(_File):
    """Which solver runs, and the options it gets."""

    name: str = 'highs'
    options: dict[str, Any] = {}


class Scenario(_File):
    """What one scenario changes: levers it sets, and patches it lays over the spec, in order."""

    description: str = ''
    levers: dict[str, Value] = {}
    patches: list[str] = []


class Settings(_File):
    """``project.yaml``.

    ``sweep`` is a specsolve axis as plain data; without one, a run is a single
    solve. ``reference`` names the scenario that the others are held against,
    which comes first everywhere; without one, it is the first by name.
    ``figures`` names a view with one row per scenario, the numbers the page
    puts beside each; without one, they are the objective. ``colors`` gives labels of a dimension a colour of
    their own, as ``{generator: {wind: blue}}``. ``weights`` names the parameter
    that says how many each label of a dimension stands for, as ``{day: weight}``
    for typical days, and what is added up over it counts each that often.

    ``units`` gives an entry the unit it is in, named as a tile's ``show`` names
    it, and a dimension the unit that one of its labels counts, as
    ``{p: MW, hour: h}``. It is text that nothing converts, and ``1`` for a count.
    Of MW added up over hours it says MWh.
    """

    levers: dict[str, Lever] = {}
    sweep: dict[str, Any] | None = None
    solver: Solver = Field(default_factory=Solver)
    reference: str | None = None
    figures: str | None = None
    colors: dict[str, dict[str, Color]] = {}
    weights: dict[str, str] = {}
    units: dict[str, Annotated[str, Field(coerce_numbers_to_str=True)]] = {}

    def unit(self, table: str) -> str | None:
        """The unit of an entry by its *table*, as ``primal.p``."""
        return self.units.get(table if table.startswith(('dual.', 'terms.')) else table.partition('.')[2])


Finite = Annotated[StrictFloat, Field(allow_inf_nan=False)]


class Place(_File):
    """Where a tile is on its board, which is 12 columns wide.

    A tile left out of it stands beside the one before it where there is room,
    and is as high as what is in it. How far down it is follows from the tiles
    before it: every tile goes up as far as it can.

    Attributes:
        left: How many columns are left of it.
        width: How many columns it takes.
        height: How many rows it takes.
    """

    left: Annotated[StrictInt, Field(ge=0, lt=12)] | None = None
    width: Annotated[StrictInt, Field(ge=1, le=12)] | None = None
    height: Annotated[StrictInt, Field(ge=1, le=300)] | None = None

    @model_validator(mode='after')
    def _fits(self) -> Self:
        if (self.left or 0) + (self.width or 0) > 12:
            raise ValueError(
                f'{self.left} columns on the left and {self.width} of its own are more than the 12 there are'
            )
        return self


class Line(_File):
    """An entry as a line over the chart of another, and what to do with a dimension where that is not what the chart does.

    Attributes:
        show: The entry.
        title: What the line is called, by default as the entry is.
        at: The labels it is of.
        over: How it puts a dimension together.
    """

    show: str
    title: str = ''
    at: dict[str, Label | Annotated[list[Label], Field(min_length=1)]] = {}
    over: dict[str, Literal['sum', 'mean', 'max', 'min']] = {}

    @property
    def name(self) -> str:
        return self.title or self.show.rpartition('.')[2]


#: A line as a file has it: the name of an entry, or more than that.
type Lined = Annotated[
    Annotated[str, Tag('entry')] | Annotated[Line, Tag('line')],
    Discriminator(lambda one: 'entry' if isinstance(one, str) else 'line'),
]


class Tile(_File):
    """One view, or one entry of the spec, as a table or a chart, a summary of what tells the scenarios apart, or a text.

    ``mark`` is what is drawn: a ``table`` where it is left out, or a ``bar``,
    ``grouped`` bars, a ``line``, an ``area``, ``cells``, a ``map`` or a
    ``sankey``. A chart names columns. ``bar`` stacks what ``color`` tells apart
    and lies on its side where ``y`` is text, ``grouped`` puts it side by side,
    and ``cells`` gives each x and y a colour by the number in ``color``.
    ``facet`` repeats the chart per label.

    With ``view``, the columns are the view's. With ``show``, an entry such as
    ``p`` or ``dual.balance``, they are its dimensions and ``scenario``, and its
    value is the number drawn, which the tile does not name. Every dimension is
    then on a channel, held at a label by ``at``, or put together by ``over``.
    ``at`` with a list keeps those labels, and ``range`` all from the first to
    the last it names. ``every`` cuts a long scale on a channel into steps, as
    ``{snapshot: day}`` or ``{hour: 24}``, and draws the average of each, or
    what ``over`` says of it.

    ``map`` has a circle at the place of each ``x``, which ``places/<x>.sql``
    says. ``color`` makes it a pie, so the numbers of a circle add up. With
    ``to``, it has an arrow from the place of each ``x`` to that of each ``to``.

    ``sankey`` has a ribbon from each ``x`` to each ``to``, as wide as its
    number. Of an entry, one column stands on the left and the other on the
    right. In a view, a name in both columns is one, so rows make a chain.

    With ``summary``, it is one the page knows how to make: ``figures``, the key
    figures of every scenario side by side, or ``differences``, what each of the
    others sets and does otherwise than the first.

    A channel may name a part of a time, as ``snapshot.hour``, and also
    ``weekday`` and ``month``. Its labels are then put together by it, all the
    hours at six for one, or those of one step where ``every`` cuts the time on
    another channel. That is an average too, or what ``over`` says of the time.

    ``duration`` makes the line a duration curve: the numbers of the dimensions
    it lists, sorted from the highest, over how long each lasts, which is the
    weight of its label.

    ``terms.balance`` is the constraint ``balance`` taken apart: its dimensions
    and ``term``, which goes on a channel. What goes in is above zero, and what
    goes out below it.

    ``against`` names the scenario that the others are held against: what is
    drawn is the change from it, and it is not drawn itself.

    ``lines`` draws up to three other entries as lines over a bar, a line or an
    area, as ``[load]``. Each is in the unit of the chart, because there is one
    axis. It has one number at each ``x`` of a panel, and is made as the chart
    is: of the same labels, in the same steps, put together the same way. Where
    it needs something else it says so, as ``{show: capacity, over: {tech: sum}}``
    does over output by technology, with ``at`` and with a ``title`` if it likes.
    A line that has no ``x``, or that puts it together itself, is level.

    ``axis`` sets the first and the last number of the axis, or of the colours
    of ``cells``, with null for an end that the rows decide. ``order: size``
    puts the names of bars and of cells from the largest to the smallest.
    ``unit`` names what the numbers are in, where that is not what project.yaml
    says, and changes none of them. ``description`` is a line below the title.

    With ``text``, it is what somebody wrote, in Markdown, and needs no title.
    ``place`` says where a tile of any kind is, and how large.
    """

    title: str = ''
    text: Annotated[str, Field(min_length=1)] | None = None
    summary: Literal['figures', 'differences'] | None = None
    view: str | None = None
    show: str | None = None
    mark: Literal['table', 'bar', 'grouped', 'line', 'area', 'cells', 'map', 'sankey'] = 'table'
    x: str | None = None
    y: str | None = None
    color: str | None = None
    facet: str | None = None
    to: str | None = None
    at: dict[str, Label | Annotated[list[Label], Field(min_length=1)]] = {}
    range: dict[str, Annotated[list[Label], Field(min_length=2, max_length=2)]] = {}
    every: dict[str, Period | Annotated[StrictInt, Field(gt=1)]] = {}
    over: dict[str, Literal['sum', 'mean', 'max', 'min']] = {}
    duration: Annotated[list[str], Field(min_length=1)] | None = None
    against: str | None = None
    lines: Annotated[list[Lined], Field(max_length=3)] = []
    axis: Annotated[list[StrictInt | Finite | None], Field(min_length=2, max_length=2)] | None = None
    order: Literal['size'] | None = None
    unit: str = ''
    description: str = ''
    place: Place = Field(default_factory=Place)

    def _lasting(self) -> None:
        """Refuse a duration curve that is no line, that says what x is, or that sorts what is somewhere else."""
        if self.duration is None:
            return
        if self.mark != 'line':
            raise ValueError(f"'duration' is drawn as a line, so 'mark' is 'line' and not '{self.mark}'")
        if self.x is not None:
            raise ValueError('how long a number lasts is drawn as x, so leave x out')
        if 'scenario' in self.duration:
            raise ValueError('scenarios are alternatives, so none lasts longer than another')
        if 'scenario' in self.over:
            raise ValueError(
                "a duration curve is of one scenario. Name 'scenario' as color or facet, or hold it with 'at'"
            )
        if twice := {self.color, self.facet, *self.over, *self.parts.values()} & set(self.duration):
            raise ValueError(f"'{min(twice)}' is sorted along 'duration', so it is on no channel and not in 'over'")

    def _changing(self) -> None:
        """Refuse a change that has no two scenarios, or that is drawn as the parts of a whole."""
        if self.against is None:
            return
        if 'scenario' in self.over:
            raise ValueError("'against' holds each scenario against another, so 'over' cannot put them together first")
        if self.at.get('scenario') in (self.against, [self.against]):
            raise ValueError(f"'{self.against}' is held 'against' itself. Name another one with 'at'")
        if self.mark == 'map' and self.color is not None:
            raise ValueError('a pie has the parts of a whole, and a change can be below zero, so leave color out')

    def _flowing(self) -> None:
        """Refuse an end of a flow on a chart that has none, or one that nothing can run to."""
        if self.to is None:
            return
        if self.mark not in ('map', 'sankey'):
            raise ValueError(f"a {self.mark} has no 'to': only a map and a sankey run from one column to another")
        if self.to == self.x:
            raise ValueError(f"'{self.to}' is where the flows come from, so 'to' names another column")
        if self.color is not None:
            raise ValueError("a flow has one colour, so leave color out where there is a 'to'")
        if 'scenario' in (self.x, self.to):
            raise ValueError(
                'scenarios are alternatives, so nothing runs from one to another. Give each a chart of its own with facet'
            )
        if self.mark == 'sankey' and self.against is not None:
            raise ValueError(
                "a sankey has the parts of a whole, and a change can be below zero. Draw 'against' on a map"
            )

    def _crossing(self) -> None:
        """Refuse a line over a chart that has no axis to share with it, and two that a legend would not tell apart."""
        if not self.lines:
            return
        if self.show is None:
            raise ValueError("'lines' go over the chart of an entry, so they go with 'show'")
        if self.mark not in ('bar', 'grouped', 'line', 'area'):
            raise ValueError(f"a {self.mark} has no 'lines': only a bar, a line and an area can have some over them")
        if self.duration is not None:
            raise ValueError('a duration curve is sorted, so nothing runs along it. Leave lines out')
        names = [line.name for line in self.crossing]
        if twice := [name for at, name in enumerate(names) if name in names[:at]]:
            raise ValueError(f"lines: two are called '{twice[0]}'. Give one of them a title")

    @model_validator(mode='after')
    def _reaching(self) -> Self:
        if self.axis is None:
            return self
        if self.mark in ('table', 'map', 'sankey'):
            raise ValueError(f"a {self.mark} has no 'axis'")
        low, high = self.axis
        if low is not None and high is not None and low >= high:
            raise ValueError(f'axis: {low} is not below {high}')
        cut = low if low is not None and low > 0 else high if high is not None and high < 0 else None
        if cut is not None and self.mark not in ('line', 'cells'):
            raise ValueError(f"axis: a bar and an area start at 0, so '{cut}' cuts them off. Draw a line instead")
        return self

    @property
    def parts(self) -> dict[str, str]:
        """The time that each channel of an entry is of, where it names a part of one, as ``snapshot.hour``."""
        named = self.channels if self.show else []
        return {column: column.partition('.')[0] for column in named if '.' in column}

    @property
    def crossing(self) -> list[Line]:
        """The lines over the chart, each in full."""
        return [Line(show=one) if isinstance(one, str) else one for one in self.lines]

    def under(self, line: Line, dims: Collection[str]) -> Tile:
        """The numbers of *line*, which has *dims*, as a tile that does what this one does unless the line says otherwise.

        Raises:
            ValueError: What the two say together makes no tile.
        """
        own = line.at.keys() | line.over.keys()

        def left(said: Mapping[str, Any]) -> dict[str, Any]:
            return {dim: one for dim, one in said.items() if dim in dims and dim not in own}

        def runs(column: str | None) -> bool:
            dim = self.parts.get(column, column)
            stepped = column != dim or dim in self.every
            return dim in dims and dim not in line.at and (stepped or dim not in line.over)

        x, facet = (column if runs(column) else None for column in (self.x, self.facet))
        return Tile(
            title=line.name or line.show or 'A line',
            show=line.show,
            x=x,
            facet=facet,
            at=left(self.at) | line.at,
            range={dim: ends for dim, ends in self.range.items() if dim in dims and dim not in line.at},
            every={dim: step for dim, step in self.every.items() if dim in (x, facet)},
            over=left(self.over) | line.over,
            against=self.against,
        )

    @property
    def channels(self) -> list[str]:
        """Every column the tile names to draw by."""
        return [column for column in (getattr(self, one) for one in CHANNELS) if column is not None]

    @property
    def drawn(self) -> Self:
        """The tile with every channel named: an entry's value is the height of a chart, or the colour of its cells."""
        if self.show is None or self.mark == 'table':
            return self
        return self.model_copy(update={self._implied: 'value'} | ({'x': 'duration'} if self.duration else {}))

    @property
    def _implied(self) -> str:
        return 'color' if self.mark == 'cells' else 'y'

    @model_validator(mode='after')
    def _named(self) -> Self:
        if [self.text, self.summary, self.view, self.show].count(None) != 3:
            raise ValueError(
                "a tile names a view, an entry of the spec as 'show', a 'summary' or a 'text', and one of them alone"
            )
        if not self.title and self.text is None:
            raise ValueError('a tile has a title, unless it is a text')
        if made := next((kind for kind in ('summary', 'text') if getattr(self, kind) is not None), None):
            more = self.model_dump(exclude_defaults=True).keys() - {'title', 'description', 'place', made}
            if more:
                raise ValueError(f"a {made} is laid out by the page, so leave '{min(more)}' out")
        if self.order and self.mark not in ('bar', 'grouped', 'cells'):
            raise ValueError(f"a {self.mark} has no 'order': only bars and cells can stand by their size")
        if self.show is None and (self.at or self.over or self.range or self.every or self.duration or self.against):
            raise ValueError(
                "'at', 'range', 'every', 'over', 'duration' and 'against' go with 'show'. Narrow a view in its query"
            )
        if self.show is not None and getattr(self, self._implied) is not None:
            raise ValueError(f"the value of '{self.show}' is drawn as {self._implied}, so leave {self._implied} out")
        self._lasting()
        self._changing()
        self._flowing()
        self._crossing()
        needed = {'table': [], 'cells': ['x', 'y', 'color'], 'sankey': ['x', 'to', 'y']}.get(self.mark, ['x', 'y'])
        if missing := [channel for channel in needed if getattr(self.drawn, channel) is None]:
            raise ValueError(f"a tile with mark '{self.mark}' names a column as {' and '.join(missing)}")
        channels = {*self.channels}
        if twice := (self.over.keys() & channels) - self.every.keys():
            raise ValueError(
                f"'{min(twice)}' is on a channel, so 'over' cannot put it together, unless 'every' cuts it into steps"
            )
        if whole := (set(self.parts.values()) & channels) - self.every.keys():
            raise ValueError(
                f"'{min(whole)}' is on a channel beside a part of it, "
                f"so cut it into steps with 'every', as {{{min(whole)}: day}}"
            )
        if off := self.every.keys() - channels:
            raise ValueError(f"'every' cuts '{min(off)}' into steps to draw, so name it as x, y, color or facet")
        if self.mark == 'map' and self.color == 'scenario':
            raise ValueError(
                'a pie has the parts of a whole, and scenarios are alternatives. Give each a map of its own with facet'
            )
        if self.over.get('scenario') == 'sum':
            raise ValueError('scenarios are alternatives, so they do not add up')
        if both := self.range.keys() & self.at.keys():
            raise ValueError(f"'at' and 'range' both say which labels of '{min(both)}' to keep. Name one of them")
        return self


class Dashboard(_File):
    """Tiles on one page, and the columns a reader narrows them by, to ``one`` label or to ``many``."""

    title: str
    description: str = ''
    filters: dict[str, Literal['one', 'many']] = {}
    tiles: list[Tile] = Field(min_length=1)


#: The page to start on where a project has not written ``dashboards/overview.yaml``.
OVERVIEW = Dashboard(
    title='Overview',
    description='What each case comes to, and what makes it differ from the first.',
    filters={'scenario': 'many'},
    tiles=[
        Tile(title='Key figures', summary='figures'),
        Tile(title='What makes the difference', summary='differences'),
    ],
)


@dataclass(frozen=True)
class Case:
    """A scenario with every lever settled: what a run answers.

    Attributes:
        label: The scenario's name, then each lever set on top of it, as ``base solar_cost=0.7``.
        spec: The spec with the scenario's patches laid over it.
        levers: Every lever the project declares, with the value this case gives it.
    """

    label: str
    spec: Spec
    levers: Mapping[str, Value]


class Project:
    """A project folder, read when it is asked."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        if not (self.root / 'project.yaml').is_file():
            raise ProjectError(f'{self.root} has no project.yaml, so it is not a project folder')

    @cached_property
    def settings(self) -> Settings:
        return self._read(self.root / 'project.yaml', Settings)

    @cached_property
    def scenarios(self) -> dict[str, Scenario]:
        files = sorted((self.root / 'scenarios').glob('*.yaml'))
        if not files:
            raise ProjectError('scenarios/ has no scenario. Write scenarios/base.yaml; it may be empty')
        found = {file.stem: self._read(file, Scenario) for file in files}
        return {name: found[name] for name in sorted(found, key=lambda name: name != self.settings.reference)}

    @cached_property
    def views(self) -> dict[str, str]:
        """The queries under ``views/``, by name."""
        return {file.stem: file.read_text(encoding='utf-8') for file in sorted((self.root / 'views').glob('*.sql'))}

    @cached_property
    def dashboards(self) -> dict[str, Dashboard]:
        """The files under ``dashboards/``, by name, the ``overview`` first. A project that has written none has one."""
        files = sorted((self.root / 'dashboards').glob('*.yaml'))
        return {'overview': OVERVIEW} | {file.stem: self._read(file, Dashboard) for file in files}

    def case(self, scenario: str, changes: Mapping[str, Value] | None = None) -> Case:
        """The scenario, with *changes* to its levers on top.

        Raises:
            ProjectError: A scenario or a lever the project does not declare, a
                value of another type than the lever's default, or a spec that
                does not load.
        """
        if scenario not in self.scenarios:
            raise ProjectError(
                f'scenarios/{scenario}.yaml does not exist. The scenarios are: {", ".join(self.scenarios)}'
            )
        chosen, changes = self.scenarios[scenario], changes or {}
        levers = {name: lever.default for name, lever in self.settings.levers.items()}
        for name, value in [*chosen.levers.items(), *changes.items()]:
            levers[name] = self._settled(name, value, f'scenarios/{scenario}.yaml')
        label = ' '.join([scenario, *(f'{name}={levers[name]}' for name in sorted(changes))])
        return Case(label, self._spec(chosen.patches), levers)

    def _settled(self, name: str, value: Value, where: str) -> Value:
        """*value* in the type of the lever's default, a whole number passing for a float."""
        if name not in self.settings.levers:
            declared = ', '.join(self.settings.levers) or 'none'
            raise ProjectError(f"{where}: project.yaml declares no lever '{name}'. The levers are: {declared}")
        lever = self.settings.levers[name]
        if isinstance(lever.default, float) and type(value) is int:
            value = float(value)
        if type(value) is not type(lever.default):
            raise ProjectError(
                f"{where}: lever '{name}' is {value!r}, and its default in project.yaml is {lever.default!r}. "
                f'Write a {type(lever.default).__name__}'
            )
        if lever.choices and value not in lever.choices:
            choices = ', '.join(map(str, lever.choices))
            raise ProjectError(f"{where}: lever '{name}' is {value!r}. project.yaml lets it be: {choices}")
        return value

    def _spec(self, patches: list[str]) -> Spec:
        files = [self.root / 'patches' / f'{name}.yaml' for name in patches]
        if missing := [file.name for file in files if not file.is_file()]:
            raise ProjectError(f'patches/{missing[0]} does not exist, and a scenario names it')
        named = ' with '.join(['model.yaml', *(f'patches/{file.name}' for file in files)])
        return parsed(named, lambda: mathspec.override(self.root / 'model.yaml', files))

    def _read[F: _File](self, file: Path, model: type[F]) -> F:
        where = file.relative_to(self.root).as_posix()
        try:
            return model.model_validate(yaml.safe_load(file.read_text(encoding='utf-8')) or {})
        except yaml.YAMLError as error:
            raise ProjectError(f'{where} is not YAML: {error}') from error
        except ValidationError as error:
            at = {'.'.join(map(str, _key(e['loc']))): e['msg'].removeprefix('Value error, ') for e in error.errors()}
            raise ProjectError(*(f'{where}: {key}: {message}' for key, message in at.items())) from error
