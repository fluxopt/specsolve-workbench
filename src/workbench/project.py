"""A project folder: the runs, how they are shown, and, where the workbench solves them itself, all they are made from.

    runs/<run>/        an archive as specsolve writes it, one per run
    dashboards/*.yaml  views and entries as tables and charts
    views/*.sql        queries over the runs
    places/*.sql       where the labels of a dimension are, for a map
    units.yaml         what the numbers are in
    colors.yaml        what labels are drawn in

    spec.yaml          the spec, in mathspec's language
    sources/*          one per name the spec declares: a table, or a query or a function that makes it
    data/*             raw tables for those to read, csv or parquet
    solve.yaml         the other arguments of the solve, where it is not one by highs

The second group is the arguments of ``specsolve.solve_over``, and ``runs/`` is
where its ``archive`` goes. Each file is there only where it is needed: a folder
of runs is a project, and so is one with a spec alone.
"""

from __future__ import annotations

import re
import sys
import time
from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import contextmanager
from datetime import date
from difflib import get_close_matches
from functools import cached_property
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from uuid import uuid4

import mathspec
import polars as pl
import specsolve as sps
import yaml
from mathspec.errors import MathSpecError
from mathspec.spec import Spec
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    RootModel,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from workbench.units import Units

type Value = StrictBool | StrictInt | StrictFloat | StrictStr
#: A label of a dimension. YAML reads one such as 2030-06-01 as a date, and here it is the text again.
type Label = Annotated[Value, BeforeValidator(lambda one: one.isoformat() if isinstance(one, date) else one)]
#: A step of time that finer labels are aggregated to.
type Period = Literal['hour', 'day', 'week', 'month', 'quarter', 'year']
#: How labels become one number.
type Aggregation = Literal['sum', 'mean', 'max', 'min']
#: An entry by name, or an expression over some.
type Shown = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
#: The colours with a name. The page has each of them for light and for dark, and as a light and a dark shade.
HUES = ('blue', 'orange', 'teal', 'yellow', 'pink', 'green', 'purple', 'red')
#: What labels are drawn in where nobody says so, in the order that they take them: those, then the dark shades, then the light ones.
COLORS = (*HUES, *(f'dark {hue}' for hue in HUES), *(f'light {hue}' for hue in HUES))
#: What is drawn beside the others, such as a load. It is the one colour that several labels of a column can have.
GREY = 'grey'
#: The scale that has the colours of :data:`COLORS`.
DISTINCT = 'distinct'
#: The scale of labels that have an order, where nobody says so.
ORDERED = 'blues'
#: The word in ``colors.yaml`` for every label that it does not name.
ELSE = 'else'
#: The sets of colours of d3-scale-chromatic, by the names that Observable Plot has for them, each with how many it has.
SETS = {
    'accent': 8, 'category10': 10, 'dark2': 8, 'observable10': 10, 'paired': 12, 'pastel1': 9, 'pastel2': 8,
    'set1': 9, 'set2': 8, 'set3': 12, 'tableau10': 10,
}  # fmt: skip
#: The scales of the same, which have a step for any number of labels, and those sets. The page draws them.
SCALES = (
    *('blues', 'greens', 'greys', 'oranges', 'purples', 'reds', 'bugn', 'bupu', 'gnbu', 'orrd', 'pubu', 'pubugn'),
    *('purd', 'rdpu', 'ylgn', 'ylgnbu', 'ylorbr', 'ylorrd'),
    *('viridis', 'cividis', 'magma', 'inferno', 'plasma', 'turbo', 'cubehelix', 'warm', 'cool'),
    *('brbg', 'prgn', 'piyg', 'puor', 'rdbu', 'rdgy', 'rdylbu', 'rdylgn', 'spectral'),
    *('rainbow', 'sinebow'),
    *SETS,
)
#: The keys of a tile that name a column to draw by.
CHANNELS = ('x', 'y', 'color', 'pattern', 'facet', 'to')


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


#: The column that tells one run from another, so that no dimension can have its name.
RUN = 'run'


def parsed(where: str, read: Callable[[], Spec]) -> Spec:
    """The spec that mathspec makes of the file *where*, by *read*.

    Raises:
        ProjectError: What it refuses, or a dimension with the name ``RUN``.
    """
    try:
        spec = read()
    except yaml.YAMLError as error:
        raise ProjectError(f'{where}: this is not YAML: {error}') from error
    except (MathSpecError, FileNotFoundError) as error:
        raise ProjectError(f'{where}: {error}') from error
    if taken := [name for name in spec.dimensions if name.lower() == RUN]:
        raise ProjectError(
            f"{where}: dimension '{taken[0]}' has the name of the column that tells one run from another, so rename it"
        )
    return spec


class _File(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)


class Solving(_File):
    """``solve.yaml``: what specsolve solves the model with, by the names of its own arguments.

    ``over`` is an axis of ``specsolve.solve_over`` as plain data, which is
    ``each: label`` with the fields of ``EachLabel``, or ``each: window`` with
    those of ``EachWindow``. Without one, a run is a single solve, and
    ``start``, what each slice of an axis starts from, says nothing.
    """

    over: dict[str, Any] | None = None
    solver_name: str = 'highs'
    solver_options: dict[str, Any] | None = None
    start: Literal['previous'] | None = 'previous'

    @model_validator(mode='after')
    def _starts_a_slice(self) -> Self:
        if self.start is None and self.over is None:
            raise ValueError("'start' says what each slice of 'over' starts from, and there is no 'over'")
        return self

    @field_validator('over')
    @classmethod
    def _is_an_axis(cls, over: dict[str, Any] | None) -> dict[str, Any] | None:
        if over is None:
            return None
        kinds, fields = {'label': sps.EachLabel, 'window': sps.EachWindow}, dict(over)
        kind = kinds.get(fields.pop('each', None))
        if kind is None:
            raise ValueError("write each: label for specsolve's EachLabel, or each: window for its EachWindow")
        try:
            return kind(**fields).to_dict()
        except TypeError as error:
            raise ValueError(str(error).replace('.__init__()', '')) from error


Finite = Annotated[StrictFloat, Field(allow_inf_nan=False)]


class Place(_File):
    """Where a tile is on its dashboard, which is 12 columns wide.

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


def is_scale(dtype: pl.DataType) -> bool:
    """Whether labels of *dtype* are numbers or times, which have an order of size, and no names."""
    return dtype.is_numeric() or dtype.is_temporal()


def is_name(show: str) -> bool:
    """Whether *show* is an entry, as ``p`` or ``dual.balance``, and no expression over some."""
    return re.fullmatch(r'\w+(\.\w+)*', show) is not None


def short_name(show: str) -> str:
    """*show* without its schema, as ``balance`` for ``dual.balance``. An expression is its own name."""
    return show.rpartition('.')[2] if is_name(show) else show


class Line(_File):
    """An entry as a line over the chart of another. A file may have the name of the entry alone.

    Attributes:
        show: The entry, or an expression over some.
        title: What the line is called, by default as the entry is.
        at: The labels it is of.
        over: How it aggregates a dimension.
    """

    show: Shown
    title: str = ''
    at: dict[str, Label | Annotated[list[Label], Field(min_length=1)]] = {}
    over: dict[str, Aggregation] = {}

    @model_validator(mode='before')
    @classmethod
    def _by_name(cls, file: Any) -> Any:
        return {'show': file} if isinstance(file, str) else file

    @property
    def name(self) -> str:
        return self.title or short_name(self.show)


class Tile(_File):
    """One view, or one entry of the spec, as a table or a chart, a summary of the cases, or a text.

    ``mark`` is what is drawn: a ``table`` where it is left out, or a ``bar``,
    ``grouped`` bars, a ``line``, an ``area``, ``cells``, a ``map`` or a
    ``sankey``. A chart names columns. ``bar`` stacks what ``color`` tells apart
    and lies on its side where ``y`` is text, ``grouped`` puts it side by side,
    and ``cells`` gives each x and y a colour by the number in ``color``.
    ``pattern`` tells its labels apart as ``color`` does, by how a line is dashed or
    by the texture of an area and of bars, so a chart can have both.
    ``facet`` repeats the chart per label.

    With ``view``, the columns are the view's. With ``show``, an entry such as
    ``p`` or ``dual.balance``, they are its dimensions and the column of the
    cases, and its value is the number drawn, which the tile does not name. That
    column is what the overview has under ``compare``, or ``run``. ``show`` is also any
    expression over the entries, as the model itself would write it:
    ``sum(weight * p, over=day)`` for the energy of a year of typical days, and
    ``dual(balance) / weight`` for the price in one of them. Every dimension is
    then on a channel, held at a label by ``at``, or aggregated by ``over``.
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
    figures of every case side by side, or ``differences``, what makes
    each of the others differ from the reference.

    A channel may name a part of a time, as ``snapshot.hour``, and also
    ``weekday`` and ``month``. Its labels are then aggregated by it, all the
    hours at six for one, or those of one step where ``every`` cuts the time on
    another channel. That is an average too, or what ``over`` says of the time.

    ``duration`` makes the line a duration curve: the numbers of the dimensions
    it lists, sorted from the highest, over how long each lasts. A label counts
    as one, or as ``lasts`` says, a parameter or an expression such as ``hours``.

    ``terms.balance`` is the constraint ``balance`` by its terms: its dimensions
    and ``term``, which goes on a channel. What goes in is above zero, and what
    goes out below it.

    ``against`` names the reference, the case that the others are compared with:
    what is drawn is the change from it, and it is not drawn itself.

    ``lines`` draws up to three other entries or expressions as lines over a bar,
    a line or an area, as ``[load]``. Each is in the unit of the chart, because there is one
    axis. It has one number at each ``x`` of a panel, and is made as the chart
    is: of the same labels, in the same steps, aggregated the same way. Where
    it needs something else it says so, as ``{show: capacity, over: {tech: sum}}``
    does over output by technology, with ``at`` and with a ``title`` if it likes.
    A line that has no ``x``, or that aggregates it itself, is level.

    ``axis`` sets the first and the last number of the axis, or of the colours
    of ``cells``, with null for an end that the rows decide. ``order: size``
    puts the names of bars and of cells from the largest to the smallest.
    ``unit`` names what the numbers are in, where that is not what units.yaml
    says, and changes none of them. ``description`` is a line below the title.

    With ``text``, it is what somebody wrote, in Markdown, and needs no title.
    ``place`` says where a tile of any kind is, and how large.
    """

    title: str = ''
    text: Annotated[str, Field(min_length=1)] | None = None
    summary: Literal['figures', 'differences'] | None = None
    view: str | None = None
    show: Shown | None = None
    mark: Literal['table', 'bar', 'grouped', 'line', 'area', 'cells', 'map', 'sankey'] = 'table'
    x: str | None = None
    y: str | None = None
    color: str | None = None
    pattern: str | None = None
    facet: str | None = None
    to: str | None = None
    at: dict[str, Label | Annotated[list[Label], Field(min_length=1)]] = {}
    range: dict[str, Annotated[list[Label], Field(min_length=2, max_length=2)]] = {}
    every: dict[str, Period | Annotated[StrictInt, Field(gt=1)]] = {}
    over: dict[str, Aggregation] = {}
    duration: Annotated[list[str], Field(min_length=1)] | None = None
    lasts: Shown | None = None
    against: str | None = None
    lines: Annotated[list[Line], Field(max_length=3)] = []
    axis: Annotated[list[StrictInt | Finite | None], Field(min_length=2, max_length=2)] | None = None
    order: Literal['size'] | None = None
    unit: str = ''
    description: str = ''
    place: Place = Field(default_factory=Place)

    def _check_duration(self) -> None:
        """Refuse a duration curve that is no line, that says what x is, or that sorts what is somewhere else."""
        if self.duration is None:
            if self.lasts is not None:
                raise ValueError("'lasts' says how long a number of a duration curve does, so it goes with 'duration'")
            return
        if self.mark != 'line':
            raise ValueError(f"'duration' is drawn as a line, so 'mark' is 'line' and not '{self.mark}'")
        if self.x is not None:
            raise ValueError('how long a number lasts is drawn as x, so leave x out')
        if twice := {self.color, self.pattern, self.facet, *self.over, *self.parts.values()} & set(self.duration):
            raise ValueError(f"'{min(twice)}' is sorted along 'duration', so it is on no channel and not in 'over'")

    def _check_to(self) -> None:
        """Refuse an end of a flow on a chart that has none, or one that nothing can run to."""
        if self.to is None:
            return
        if self.mark not in ('map', 'sankey'):
            raise ValueError(f"a {self.mark} has no 'to': only a map and a sankey run from one column to another")
        if self.to == self.x:
            raise ValueError(f"'{self.to}' is where the flows come from, so 'to' names another column")
        if self.color is not None:
            raise ValueError("a flow has one colour, so leave color out where there is a 'to'")
        if self.mark == 'sankey' and self.against is not None:
            raise ValueError(
                "a sankey has the parts of a whole, and a change can be below zero. Draw 'against' on a map"
            )

    def _check_pattern(self) -> None:
        """Refuse a pattern on a chart that has neither a line to dash nor an area or a bar with a texture."""
        if self.pattern is not None and self.mark not in ('bar', 'grouped', 'line', 'area'):
            raise ValueError(f"a {self.mark} has no 'pattern': only a bar, a line and an area can have one")

    def _check_lines(self) -> None:
        """Refuse a line over a chart that has no axis to share with it, and two that a legend would not tell apart."""
        if not self.lines:
            return
        if self.show is None:
            raise ValueError("'lines' go over the chart of an entry, so they go with 'show'")
        if self.mark not in ('bar', 'grouped', 'line', 'area'):
            raise ValueError(f"a {self.mark} has no 'lines': only a bar, a line and an area can have some over them")
        if self.duration is not None:
            raise ValueError('a duration curve is sorted, so nothing runs along it. Leave lines out')
        names = [line.name for line in self.lines]
        if twice := [name for at, name in enumerate(names) if name in names[:at]]:
            raise ValueError(f"lines: two are called '{twice[0]}'. Give one of them a title")

    @model_validator(mode='after')
    def _check_axis(self) -> Self:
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

    def under(self, line: Line, dims: Collection[str]) -> Tile:
        """The numbers of *line*, which has *dims*, as a tile that does what this one does unless the line says otherwise.

        Raises:
            ValueError: What the two say together makes no tile.
        """
        own = line.at.keys() | line.over.keys()

        def inherited(mine: Mapping[str, Any]) -> dict[str, Any]:
            return {dim: one for dim, one in mine.items() if dim in dims and dim not in own}

        def is_shared(column: str | None) -> bool:
            dim = self.parts.get(column, column)
            stepped = column != dim or dim in self.every
            return dim in dims and dim not in line.at and (stepped or dim not in line.over)

        x, facet = (column if is_shared(column) else None for column in (self.x, self.facet))
        return Tile(
            title=line.name or line.show or 'A line',
            show=line.show,
            x=x,
            facet=facet,
            at=inherited(self.at) | line.at,
            range={dim: ends for dim, ends in self.range.items() if dim in dims and dim not in line.at},
            every={dim: step for dim, step in self.every.items() if dim in (x, facet)},
            over=inherited(self.over) | line.over,
            against=self.against,
        )

    @property
    def channels(self) -> list[str]:
        """Every column the tile names to draw by."""
        return [column for column in (getattr(self, one) for one in CHANNELS) if column is not None]

    @property
    def explicit(self) -> Self:
        """The tile with every channel named: an entry's value is the height of a chart, or the colour of its cells."""
        if self.show is None or self.mark == 'table':
            return self
        return self.model_copy(update={self._implied: 'value'} | ({'x': 'duration'} if self.duration else {}))

    @property
    def _implied(self) -> str:
        return 'color' if self.mark == 'cells' else 'y'

    @model_validator(mode='after')
    def _check_keys(self) -> Self:
        if [self.text, self.summary, self.view, self.show].count(None) != 3:
            raise ValueError(
                "a tile names a view, an entry of the spec as 'show', a 'summary' or a 'text', and one of them alone"
            )
        if not self.title and self.text is None:
            raise ValueError('a tile has a title, unless it is a text')
        if kind := next((one for one in ('summary', 'text') if getattr(self, one) is not None), None):
            more = self.model_dump(exclude_defaults=True).keys() - {'title', 'description', 'place', kind}
            if more:
                raise ValueError(f"a {kind} is laid out by the page, so leave '{min(more)}' out")
        if self.order and self.mark not in ('bar', 'grouped', 'cells'):
            raise ValueError(f"a {self.mark} has no 'order': only bars and cells can stand by their size")
        if self.show is None and (self.at or self.over or self.range or self.every or self.duration or self.against):
            raise ValueError(
                "'at', 'range', 'every', 'over', 'duration' and 'against' go with 'show'. Narrow a view in its query"
            )
        if self.show is not None and getattr(self, self._implied) is not None:
            raise ValueError(f"the value of '{self.show}' is drawn as {self._implied}, so leave {self._implied} out")
        self._check_duration()
        if self.against is not None and self.mark == 'map' and self.color is not None:
            raise ValueError('a pie has the parts of a whole, and a change can be below zero, so leave color out')
        self._check_to()
        self._check_pattern()
        self._check_lines()
        needed = {'table': [], 'cells': ['x', 'y', 'color'], 'sankey': ['x', 'to', 'y']}.get(self.mark, ['x', 'y'])
        if missing := [channel for channel in needed if getattr(self.explicit, channel) is None]:
            raise ValueError(f"a tile with mark '{self.mark}' names a column as {' and '.join(missing)}")
        channels = {*self.channels}
        if twice := (self.over.keys() & channels) - self.every.keys():
            raise ValueError(
                f"'{min(twice)}' is on a channel, so 'over' cannot aggregate it, unless 'every' cuts it into steps"
            )
        if whole := (set(self.parts.values()) & channels) - self.every.keys():
            raise ValueError(
                f"'{min(whole)}' is on a channel beside a part of it, "
                f"so cut it into steps with 'every', as {{{min(whole)}: day}}"
            )
        if off := self.every.keys() - channels:
            raise ValueError(
                f"'every' cuts '{min(off)}' into steps to draw, so name it as x, y, color, pattern or facet"
            )
        if both := self.range.keys() & self.at.keys():
            raise ValueError(f"'at' and 'range' both say which labels of '{min(both)}' to keep. Name one of them")
        return self


class Dashboard(_File):
    """Tiles on one page, and the columns a reader narrows them by, to ``one`` label or to ``many``."""

    title: str
    description: str = ''
    filters: dict[str, Literal['one', 'many']] = {}
    tiles: list[Tile] = Field(min_length=1)


class Overview(Dashboard):
    """``dashboards/overview.yaml``: the dashboard to start on, and what every other one shares with it.

    ``compare`` names the dimension whose labels are alternatives, such as
    ``scenario``. Each of them is a case then, whichever run it is from, and
    the cases are never added up. Without one, every run is a case.
    ``reference`` names the case that the others are compared with, which
    comes first everywhere; without one, it is the first there is. ``figures``
    names a view with one row per case, the numbers the page puts beside
    each; without one, they are the objective.

    Without ``tiles`` it has those of a project that has no such file.
    """

    compare: str = RUN
    reference: str | None = None
    figures: str | None = None

    @model_validator(mode='before')
    @classmethod
    def _with_tiles(cls, file: dict[str, Any]) -> dict[str, Any]:
        return file if 'tiles' in file else {**OVERVIEW, 'filters': {file.get('compare', RUN): 'many'}, **file}


def as_printed(label: Any) -> Any:
    """*label*, and a number as the text that a chart prints, on which ``1.0`` is 1."""
    if isinstance(label, bool) or not isinstance(label, int | float):
        return label
    return f'{label:.0f}' if isinstance(label, float) and label.is_integer() else str(label)


#: The name of a label, which may be a number in YAML.
type Label = Annotated[str, BeforeValidator(as_printed)]


def _color(said: Any) -> str:
    """*said* as the name of a colour, a name with ``light`` or ``dark``, or a code in small letters."""
    if said is None:
        raise ValueError("there is no colour. A code needs quotes, as '#7a5230', because # starts a comment")
    shade, _, hue = str(said).rpartition(' ')
    if hue in (*HUES, GREY) and shade in ('', 'light', 'dark'):
        return f'{shade} {hue}'.strip()
    if re.fullmatch(r'#[0-9a-fA-F]{6}', str(said)):
        return str(said).lower()
    raise ValueError(
        f"'{said}' is no colour. There are {', '.join(HUES)} and {GREY}, each also as light or dark, such as "
        "'dark blue', and codes such as '#7a5230'"
    )


def _scale(said: str) -> str:
    if said in (DISTINCT, *SCALES):
        return said
    near = get_close_matches(str(said), [DISTINCT, *SCALES], 1)
    raise ValueError(
        f"'{said}' is no scale. {f'Is it {near[0]}? ' if near else ''}There is {DISTINCT}, and each of "
        f'd3-scale-chromatic, such as {ORDERED}, viridis and tableau10'
    )


type Color = Annotated[str, BeforeValidator(_color)]
type Scale = Annotated[str, AfterValidator(_scale)]


class Colored(BaseModel):
    """What the labels of one column are drawn in: some by their name, and the others by the *scale*.

    A file has ``{base: grey, else: purples}``, or the name of the scale alone.
    """

    model_config = ConfigDict(frozen=True, extra='allow')
    __pydantic_extra__: dict[str, Color] = Field(init=False)

    scale: Scale | None = Field(None, alias=ELSE)

    @model_validator(mode='before')
    @classmethod
    def _as_written(cls, said: Any) -> Any:
        if isinstance(said, str):
            return {ELSE: said}
        return {as_printed(label): one for label, one in said.items()} if isinstance(said, dict) else said

    @property
    def named(self) -> dict[str, str]:
        """The colour of each label that has one by its name."""
        return self.__pydantic_extra__


class Colors(RootModel[Mapping[str, Colored]]):
    """``colors.yaml``: what the labels of a dimension, or of a column of a view, are drawn in on every chart.

    ``{generator: {solar: yellow, wind: blue}, year: viridis}`` says so of two
    labels and of a whole dimension. Any other has its colour from
    :class:`workbench.palette.Palette`.
    """

    model_config = ConfigDict(frozen=True)

    root: Mapping[str, Colored] = {}


#: What the overview has where nobody has written its tiles.
OVERVIEW = {
    'title': 'Overview',
    'description': 'What each case comes to, and what makes it differ from the first.',
    'tiles': [
        {'title': 'Key figures', 'summary': 'figures'},
        {'title': 'What makes the difference', 'summary': 'differences'},
    ],
}


def read(text: str) -> Any:
    """What the YAML *text* says, by the rules that :mod:`workbench.saving` writes it by: ``NO`` and ``12:30`` are texts.

    Raises:
        YAMLError: It is no YAML, or has a key twice.
    """
    return YAML(typ='safe').load(text)


def load[F: BaseModel](where: str, text: str, kind: type[F]) -> F:
    """The *text* of the file *where*, as *kind*.

    Raises:
        ProjectError: It is no YAML, or *kind* refuses it.
    """
    try:
        return kind.model_validate(read(text) or {})
    except YAMLError as error:
        reason = str(error).partition('\n\nTo suppress')[0]
        raise ProjectError(f'{where} is not YAML: {reason}') from error
    except ValidationError as error:
        raise ProjectError(*(f'{where}: {problem}' for problem in problems_of(error))) from error


def problems_of(error: ValidationError) -> list[str]:
    """What pydantic refuses, one problem per key of the file, without the types it tried there."""
    found = {}
    for one in error.errors():
        loc = one['loc'][: 5 if one['loc'][2:3] == ('lines',) else 4]
        found['.'.join(map(str, loc))] = one['msg'].removeprefix('Value error, ')
    return [': '.join(filter(None, one)) for one in found.items()]


def dashboard_type(name: str) -> type[Dashboard]:
    """What ``dashboards/<name>.yaml`` is."""
    return Overview if name == 'overview' else Dashboard


class Project:
    """A project folder, read when it is asked."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    @property
    def solves(self) -> bool:
        """Whether it has a model to solve, or runs alone."""
        return (self.root / 'spec.yaml').is_file()

    @cached_property
    def spec(self) -> Spec:
        """The model.

        Raises:
            ProjectError: There is none, or it does not load.
        """
        return parsed('spec.yaml', lambda: mathspec.to_spec(self.root / 'spec.yaml'))

    @cached_property
    def solving(self) -> Solving:
        """How the model is solved, which ``solve.yaml`` says."""
        return self._read(self.root / 'solve.yaml', Solving)

    @cached_property
    def units(self) -> Units:
        """What the numbers are in, which ``units.yaml`` says."""
        return self._read(self.root / 'units.yaml', Units)

    @cached_property
    def colors(self) -> Colors:
        """What labels are drawn in, which ``colors.yaml`` says."""
        return self._read(self.root / 'colors.yaml', Colors)

    @cached_property
    def overview(self) -> Overview:
        """The dashboard to start on, with the figures and the reference of all of them."""
        return self._read(self.root / 'dashboards' / 'overview.yaml', Overview)

    @property
    def compared(self) -> str:
        """The dimension that is compared, or ``run``, which is the column of the cases in every table."""
        return self.overview.compare

    @cached_property
    def views(self) -> dict[str, str]:
        """The queries under ``views/``, by name."""
        return {file.stem: file.read_text(encoding='utf-8') for file in sorted((self.root / 'views').glob('*.sql'))}

    @cached_property
    def dashboards(self) -> dict[str, Dashboard]:
        """The files under ``dashboards/``, by name, the ``overview`` first. A project that has written none has one."""
        files = sorted((self.root / 'dashboards').glob('*.yaml'))
        others = {file.stem: self._read(file, Dashboard) for file in files if file.stem != 'overview'}
        return {'overview': self.overview, **others}

    def _read[F: BaseModel](self, file: Path, kind: type[F]) -> F:
        """*file* as *kind*, one that is not there being empty."""
        text = file.read_text(encoding='utf-8') if file.is_file() else ''
        return load(file.relative_to(self.root).as_posix(), text, kind)
