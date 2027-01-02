"""Every mistake in a project folder is found before anything is solved, and named by its file."""

import json
from pathlib import Path

import pytest
from conftest import DISPATCH, PATHWAY

from workbench import Project
from workbench.cli import main
from workbench.project import Tile

MODEL, UNITS = ((PATHWAY / name).read_text() for name in ('spec.yaml', 'units.yaml'))


def checked(project: Project, capsys: pytest.CaptureFixture) -> list[str]:
    """What ``workbench check --json`` reports, which exits 1 where it reports anything."""
    try:
        main(['check', '--project', str(project.root), '--json'])
        code = 0
    except SystemExit as stop:
        code = stop.code
    report = json.loads(capsys.readouterr().out)
    assert code == (1 if report['problems'] else 0), 'the exit code says whether the project holds'
    return report['problems']


@pytest.mark.parametrize('name', ['pathway', 'regions', 'trade'])
def test_a_project_as_committed_has_no_problem(name: str, capsys):
    assert checked(Project(PATHWAY.parent / name), capsys) == []


def test_what_a_sweep_goes_along_has_a_unit_too(pathway, capsys):
    project = pathway({'units.yaml': UNITS + 'year: a'})
    assert checked(project, capsys) == [], 'no spec declares year, and p has it all the same'


@pytest.mark.parametrize('axis', ['[null, 5]', '[20, null]', '[20.5, 30]', '[-3, 0]'])
def test_an_axis_that_a_line_can_have(pathway, capsys, axis: str):
    dashboard = f'title: M\ntiles: [{{title: T, view: headline, mark: line, x: scenario, y: cost, axis: {axis}}}]'
    assert checked(pathway({'dashboards/mine.yaml': dashboard}), capsys) == []


@pytest.mark.parametrize(
    'place', ['x: scenario, pattern: scenario, over: {year: sum}', 'x: year, pattern: scenario, facet: scenario']
)
def test_cases_in_a_pattern_that_nothing_stacks(pathway, capsys, place: str):
    dashboard = f'title: M\ntiles: [{{title: T, show: total, mark: bar, color: generator, {place}}}]'
    assert checked(pathway({'dashboards/mine.yaml': dashboard}), capsys) == [], 'a case has a bar or a chart of its own'


def test_a_text_and_a_place_are_no_problem(pathway, capsys):
    tiles = '{text: "# Why", place: {left: 8}}, {title: T, view: headline, place: {left: 2, width: 10, height: 9}}'
    dashboard = f'title: M\nfilters: {{scenario: many}}\ntiles: [{tiles}]'
    assert checked(pathway({'dashboards/mine.yaml': dashboard}), capsys) == []


def test_a_single_solve_with_dates_and_a_mapping_has_no_problem(dispatch, capsys):
    assert checked(dispatch({'views/out.sql': 'select time, unit, value from p'}), capsys) == []


#: Output by technology on a winter day, with room for what goes over it.
LINED = """
    title: M
    tiles:
      - {{title: T, show: p, mark: area, x: hour, color: generator, facet: scenario, at: {{year: 2045, day: winter}}, lines: [{}]}}
    """


#: A duration curve that says how long a number lasts, and a bar of an expression.
SORTED = 'title: M\nfilters: {{scenario: one, year: one}}\ntiles: [{{title: T, show: load, mark: line, duration: [day, hour], lasts: {}}}]'
SHOWN = 'title: M\nfilters: {{scenario: one, year: one}}\ntiles: [{{title: T, mark: bar, x: hour, show: "{}"}}]'


@pytest.mark.parametrize(
    ('files', 'message'),
    [
        pytest.param({'sources/rate.sql': None}, "sources/ has no 'rate', and spec.yaml declares it", id='missing'),
        pytest.param({'sources/rate.sql': 'select generator as tech, 1.0 as value from raw.technology'}, 'sources/rate.sql: has the columns tech, value. It has to have generator, value', id='wrong column'),
        pytest.param({'sources/rate.sql': 'select year, generator, co2_t_per_mwh as value from raw.technology, (select distinct year from raw.build_cost)'}, 'sources/rate.sql: has the columns year, generator, value. It has to have generator, value', id='a column more, which a sweep has no use for either'),
        pytest.param({'sources/rate.sql': 'select generator, generator as value from raw.technology'}, "sources/rate.sql: column 'value' is String, and spec.yaml declares it as float", id='wrong type'),
        pytest.param({'sources/rate.sql': 'select generator, co2 as value from raw.technology'}, 'Referenced column "co2" not found', id='no such raw column'),
        pytest.param({'sources/rate.sql': 'select generator, 1.0 as value from raw.technologies'}, 'technologies does not exist', id='no such raw table'),
        pytest.param({'sources/rate.sql': 'selec 1'}, 'syntax error', id='not SQL'),
        pytest.param({'sources/rate.sql': "copy (select 1) to 'x.csv'"}, 'Write one SELECT', id='a write'),
        pytest.param({'sources/rate.sql': 'select 1; select 2'}, 'Write one SELECT', id='two statements'),
        pytest.param({'sources/rate.sql': "select content as generator, 1.0 as value from read_text('/etc/hostname')"}, 'Cannot access file', id='a file outside data'),
        pytest.param({'sources/generator.sql': 'select generator from raw.technology'}, "the query needs an 'order by'", id='labels in no order'),
        pytest.param({'sources/rate.py': 'def rate(raw): ...'}, 'sources/rate is both .py and .sql. Keep one', id='bound twice'),
        pytest.param({'data/technology.parquet': ''}, 'data/technology is both .csv and .parquet. Keep one', id='a raw table twice'),
        pytest.param({'data/weather.parquet': 'not parquet'}, 'data/weather.parquet: Invalid Input Error', id='a raw file that does not read'),
        pytest.param({'sources/avail.py': "def avail(raw): return raw['weather']"}, "sources/avail.py: 'weather'", id='polars raises'),
        pytest.param({'sources/avail.py': "def avail(raw): return raw['capacity_factor']"}, 'sources/avail.py: has the columns day, hour, solar, wind', id='polars returns other columns'),
        pytest.param({'sources/rates.sql': 'select 1'}, "sources/rates: spec.yaml does not declare 'rates'", id='a source of nothing'),
        pytest.param({'units.yaml': UNITS.replace('hour: h', 'hours: h')}, "units.yaml: no spec has 'hours'", id='units: of nothing'),
        pytest.param({'units.yaml': UNITS.replace('hour: h', 'balance: EUR/MWh')}, "units.yaml: no spec has 'balance'. Its price is 'dual.balance'", id='units: a constraint without its schema'),
        pytest.param({'views/fleet.sql': 'select capacity from total'}, 'views/fleet.sql: Binder Error: Referenced column "capacity" not found', id='view: no such column'),
        pytest.param({'views/fleet.sql': 'select value from totals'}, 'totals does not exist', id='view: no such quantity'),
        pytest.param({'views/fleet.sql': 'from fleet'}, 'views/fleet.sql reads itself', id='view: reads itself'),
        pytest.param({'views/fleet.sql': 'delete from total'}, 'Write one SELECT', id='view: a write'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: p, mark: line, x: hour, at: {year: 2030}, at: {day: winter}}]'}, 'found duplicate key "at" with value "{}" (original value: "{}")', id='a key that is there twice'),
        pytest.param({'spec.yaml': 'version: 0\nparameters: {load: {dims: [}\n'}, 'spec.yaml: this is not YAML: while parsing', id='a spec that is no YAML'),
        pytest.param({'spec.yaml': MODEL.replace('expression: build <= 0', 'expression: built <= 0')}, 'spec.yaml:', id='a spec that does not load'),
        pytest.param({'solve.yaml': 'levers: {}'}, 'solve.yaml: levers: Extra inputs are not permitted', id='solving: no such key'),
        pytest.param({'solve.yaml': 'over: {each: year}'}, "solve.yaml: over: write each: label for specsolve's EachLabel, or each: window", id='solving: no such axis'),
        pytest.param({'solve.yaml': 'over: {each: label}'}, "solve.yaml: over: EachLabel missing 1 required positional argument: 'dim'", id='solving: an axis along nothing'),
        pytest.param({'solve.yaml': 'over: {each: label, dim: year, horizon: 2}'}, "solve.yaml: over: EachLabel got an unexpected keyword argument 'horizon'", id='solving: a key of the other axis'),
        pytest.param({'solve.yaml': 'over: {each: label, dim: period}'}, "solve.yaml: over: the model declares no dimension 'period' to go along. It has: day, generator, hour, scenario, year", id='solving: labels of a dimension that the model has not'),
        pytest.param({'solve.yaml': 'over: {each: window, dim: period, horizon: 1, lookahead: 0}'}, "solve.yaml: over: the model declares no dimension 'period' to go along", id='solving: windows of a dimension that it has not'),
        pytest.param({'solve.yaml': 'over: {each: label, dim: generator}'}, "solve.yaml: over: each: label cannot cut 'generator': constraint 'balance' sums over generator", id='solving: labels that the model ties'),
        pytest.param({'solve.yaml': 'over: {each: label, dim: scenario, carry: {cap: total}}'}, "solve.yaml: over: carry: one solve hands on to the next along an order, and spec.yaml does not declare 'scenario' ordered", id='solving: carry without an order'),
        pytest.param({'solve.yaml': 'over: {each: label, dim: year, carry: {existing: totl}}'}, "solve.yaml: over: carry: the model declares no variable 'totl'", id='solving: carry of no variable'),
        pytest.param({'solve.yaml': 'over: {each: label, dim: year, carry: {existed: total}}'}, "solve.yaml: over: carry: the model declares no parameter 'existed'", id='solving: carry into no parameter'),
        pytest.param({'solve.yaml': 'over: {each: label, dim: year, carry: {cap: p}}'}, "solve.yaml: over: carry: 'p' is over [day, generator, hour, scenario, year] and 'cap' over [scenario, year]. They have to be over the same, but for 'year', which only the variable can have", id='solving: carry of what does not fit'),
        pytest.param({'solve.yaml': 'over: {each: window, dim: hour, horizon: 1, lookahead: 0}'}, "solve.yaml: over: each: window cannot cut 'hour': spec.yaml does not declare it ordered", id='solving: windows without an order'),
        pytest.param({'solve.yaml': 'start: null'}, "solve.yaml: 'start' says what each slice of 'over' starts from, and there is no 'over'", id='solving: a start of nothing'),
        pytest.param({'solve.yaml': 'over: {each: label, dim: year}\nstart: warm'}, "solve.yaml: start: Input should be 'previous'", id='solving: a start that is none'),
        pytest.param({'dashboards/overview.yaml': 'compare: region'}, "dashboards/overview.yaml: compare: spec.yaml has no dimension 'region'. It has: day, generator, hour, scenario, year", id='compare: no such dimension'),
        pytest.param({'dashboards/mine.yaml': 'title: Mine\ntiles: [{title: T, view: nope}]'}, 'dashboards/mine.yaml: tiles.0: views/nope.sql does not exist', id='tile: no such view'),
        pytest.param({'dashboards/mine.yaml': 'title: Mine\ntiles: [{title: T, view: capacity, mark: line, x: period, y: mw}]'}, "tiles.0: x: views/capacity.sql returns no column 'period'. It returns: scenario, year, generator, mw", id='tile: no such column'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T}]'}, "tiles.0: a tile names a view, an entry of the spec as 'show', a 'summary' or a 'text', and one of them alone", id='tile: of nothing'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, summary: figures, view: headline}]'}, 'and one of them alone', id='tile: of two things'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, summary: figures, x: cost}]'}, "tiles.0: a summary is laid out by the page, so leave 'x' out", id='tile: a summary that says how it is drawn'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{text: Hello, mark: line}]'}, "tiles.0: a text is laid out by the page, so leave 'mark' out", id='tile: a text that says how it is drawn'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{text: ""}]'}, 'tiles.0.text: String should have at least 1 character', id='tile: an empty text'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{view: headline}]'}, 'tiles.0: a tile has a title, unless it is a text', id='tile: no title'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: headline, place: {left: 8, width: 6}}]'}, 'tiles.0.place: 8 columns on the left and 6 of its own are more than the 12 there are', id='tile: off the dashboard'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: headline, mark: line, x: scenario, y: cost, axis: [5, 5]}]'}, 'tiles.0: axis: 5 is not below 5', id='tile: an axis of no length'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: headline, mark: bar, x: cost, y: scenario, axis: [20, null]}]'}, "tiles.0: axis: a bar and an area start at 0, so '20' cuts them off. Draw a line instead", id='tile: a bar without its foot'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: headline, mark: area, x: scenario, y: cost, axis: [null, -1]}]'}, "tiles.0: axis: a bar and an area start at 0, so '-1' cuts them off. Draw a line instead", id='tile: an area without its foot'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: headline, axis: [0, 5]}]'}, "tiles.0: a table has no 'axis'", id='tile: a table with an axis'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: headline, mark: line, x: scenario, y: cost, order: size}]'}, "tiles.0: a line has no 'order': only bars and cells can stand by their size", id='tile: a line in order of size'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: headline, mark: line, x: scenario, y: cost, axis: [.nan, 5]}]'}, 'Input should be a finite number', id='tile: an axis from nowhere'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: headline, place: {height: 0}}]'}, 'tiles.0.place.height: Input should be greater than or equal to 1', id='tile: no height'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, summary: totals}]'}, "tiles.0.summary: Input should be 'figures' or 'differences'", id='tile: no such summary'),
        pytest.param({'dashboards/overview.yaml': 'reference: today'}, "dashboards/overview.yaml: reference: there is no case 'today'", id='reference: no such scenario'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: emissions, mark: line, x: year, color: scenario, against: nope}]'}, "tiles.0: against: there is no case 'nope'", id='tile: against no scenario'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: terms.capacity, mark: line, x: year}]'}, "tiles.0: show: 'capacity' is a limit and no balance", id='tile: the terms of a limit'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: terms.accumulate, mark: line, x: year}]'}, "tiles.0: show: 'accumulate' reads 'existing', which each year takes", id='tile: the terms of what a sweep hands on'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: terms.balance, mark: line, x: hour, color: day}]'}, "tiles.0: ", id='tile: terms that are nowhere'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: balance, mark: line, x: year}]'}, "tiles.0: show: the spec has no 'balance'. Its price is 'dual.balance', and what balances in it is 'terms.balance'", id='tile: a constraint by its name alone'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: capacity, at: {year: 2030}}]'}, "tiles.0: 'at', 'range', 'every', 'over', 'duration' and 'against' go with 'show'", id='tile: a view held at a label'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: capacity, against: base}]'}, "tiles.0: 'at', 'range', 'every', 'over', 'duration' and 'against' go with 'show'", id='tile: a view against a scenario'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: capacity, mark: line, y: capacity, duration: [year]}]'}, "tiles.0: 'at', 'range', 'every', 'over', 'duration' and 'against' go with 'show'", id='tile: a duration curve of a view'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, view: capacity, mark: line, x: year, y: mw, lines: [load]}]'}, "tiles.0: 'lines' go over the chart of an entry, so they go with 'show'", id='tile: a line over a view'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: cells, x: hour, y: day, lines: [p]}]'}, "tiles.0: a cells has no 'lines': only a bar, a line and an area can have some over them", id='tile: a line over cells'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: cells, x: hour, y: day, pattern: scenario}]'}, "tiles.0: a cells has no 'pattern': only a bar, a line and an area can have one", id='tile: a pattern on cells'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: total, mark: line, x: year, color: scenario, pattern: tech, over: {generator: sum}}]'}, "tiles.0: pattern: total has no dimension 'tech'", id='tile: a pattern of no dimension'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: line, color: scenario, pattern: day, duration: [hour, day], at: {year: 2045}}]'}, "tiles.0: 'day' is sorted along 'duration', so it is on no channel and not in 'over'", id='tile: a duration curve with one of its days in a pattern'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: total, mark: bar, x: year, color: generator, pattern: scenario}]'}, 'tiles.0: pattern: bars are stacked, and one scenario is an alternative to another. Put them side by side with mark: grouped, or give each scenario a chart with facet', id='tile: scenarios stacked by a pattern'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: total, mark: area, x: year, color: generator, pattern: scenario}]'}, 'tiles.0: pattern: areas are stacked, and one scenario is an alternative to another. Draw lines instead, or give each scenario a chart with facet', id='tile: scenarios stacked by the texture of an area'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: line, duration: [hour], lines: [p]}]'}, 'tiles.0: a duration curve is sorted, so nothing runs along it', id='tile: a line over a duration curve'),
        pytest.param({'dashboards/mine.yaml': LINED.format("load, {show: load, over: {hour: max}}")}, "tiles.0: lines: two are called 'load'. Give one of them a title", id='line: two of one name'),
        pytest.param({'dashboards/mine.yaml': LINED.format('load, build, total, existing')}, 'tiles.0.lines: List should have at most 3 items', id='line: a fourth'),
        pytest.param({'dashboards/mine.yaml': LINED.format('{show: load, mark: bar}')}, 'tiles.0.lines.0.mark: Extra inputs', id='line: a key it has not'),
        pytest.param({'dashboards/mine.yaml': LINED.format('load').replace('facet: scenario,', 'facet: scenario, over: {time: sum},')}, "tiles.0: over: p has no dimension 'time'", id='line: over a tile that has a problem itself'),
        pytest.param({'dashboards/mine.yaml': LINED.format('lode')}, "tiles.0: lines: the spec has no 'lode'", id='line: no such entry'),
        pytest.param({'dashboards/mine.yaml': LINED.format('balance')}, "tiles.0: lines: the spec has no 'balance'. Its price is 'dual.balance'", id='line: a constraint by its name alone'),
        pytest.param({'dashboards/mine.yaml': LINED.format('total')}, "tiles.0: lines: nothing says what total does with 'generator', and a line has one number at each place. Aggregate it, as {show: total, over: {generator: sum}}", id='line: a dimension left open'),
        pytest.param({'dashboards/mine.yaml': LINED.format('{show: load, over: {generator: sum}}')}, "tiles.0: lines: load: over: load has no dimension 'generator'", id='line: a dimension the entry has not'),
        pytest.param({'dashboards/mine.yaml': LINED.format('{show: emissions}')}, 'tiles.0: lines: emissions is in t and p in MW, and a chart has one axis. Give it a tile of its own', id='line: another unit'),
        pytest.param({'dashboards/mine.yaml': LINED.format('{show: load, over: {scenario: sum}}')}, 'tiles.0: lines: load: over: one scenario is an alternative to another, so they do not add up', id='line: scenarios added up'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: line, x: hour, color: scenario, at: {year: 2045, day: winter}, lines: [load]}]'}, "tiles.0: lines: nothing says what load does with 'scenario', and a line has one number at each place. Aggregate it, as {show: load, over: {scenario: mean}}", id='line: one for all scenarios'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: bar, duration: [hour]}]'}, "tiles.0: 'duration' is drawn as a line, so 'mark' is 'line' and not 'bar'", id='tile: a duration curve of bars'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: line, x: hour, duration: [hour]}]'}, 'tiles.0: how long a number lasts is drawn as x, so leave x out', id='tile: a duration curve with an x'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: line, color: day, duration: [hour, day]}]'}, "tiles.0: 'day' is sorted along 'duration', so it is on no channel and not in 'over'", id='tile: a duration curve with one of its own dimensions in colour'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: line, duration: [hour, scenario]}]'}, 'tiles.0: duration: one scenario is an alternative to another, so none lasts longer than another', id='tile: scenarios sorted'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: line, duration: [hour], over: {scenario: mean}}]'}, "tiles.0: over: a duration curve is of one scenario. Name 'scenario' as color or facet, or hold it with 'at'", id='tile: a duration curve of all scenarios together'),
        pytest.param({'dashboards/mine.yaml': 'title: M\nfilters: {scenario: one}\ntiles: [{title: T, show: load, mark: line, color: year, duration: [time]}]'}, "tiles.0: duration: load has no dimension 'time'", id='tile: a duration curve over nothing'),
        pytest.param({'dashboards/mine.yaml': 'title: M\nfilters: {scenario: one, year: one}\ntiles: [{title: T, show: p, mark: line, color: day, duration: [hour, generator]}]'}, "tiles.0: duration: the labels of 'generator' are names, and nothing says how long one lasts. Say so with 'lasts', as a parameter that has it, or aggregate it with 'over'", id='tile: a duration of names'),
        pytest.param({'dashboards/mine.yaml': SORTED.format('avail')}, "tiles.0: lasts: avail has a dimension 'generator', and load has none", id='tile: a length of something else'),
        pytest.param({'dashboards/mine.yaml': SORTED.format('heft * 2')}, "tiles.0: lasts: 'heft' not found", id='tile: a length that is no expression'),
        pytest.param({'dashboards/mine.yaml': SHOWN.format('sum(weight * p, over=dya)')}, "dashboards/mine.yaml: tiles.0: show: sum(over=dya) does not name a declared dimension. Did you mean 'day'?", id='expression: no such dimension'),
        pytest.param({'dashboards/mine.yaml': SHOWN.format('sum(weight * p')}, "tiles.0: show: Cannot parse 'sum(weight * p'", id='expression: no math'),
        pytest.param({'dashboards/mine.yaml': SHOWN.format('sum(existing + build)')}, "tiles.0: show: 'sum(existing + build)' reads 'existing', which each year takes from the one before it", id='expression: what a sweep hands on'),
        pytest.param({'dashboards/mine.yaml': SHOWN.format('sum(weight * p, over=day)')}, "tiles.0: nothing says what to do with 'generator'", id='expression: a dimension left open'),
        pytest.param({'views/mine.sql': 'select day from evaluate."sum(p, over=day)"'}, 'views/mine.sql: Binder Error: Referenced column "day" not found', id='view: a dimension that an expression has not'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: load, mark: line, duration: [hour], every: {hour: 6}}]'}, "tiles.0: 'every' cuts 'hour' into steps to draw, so name it as x, y, color, pattern or facet", id='tile: a duration of steps'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: p, mark: line, x: hour, y: value}]'}, "tiles.0: the value of 'p' is drawn as y, so leave y out", id='tile: an entry with its value named'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: p, mark: line, x: hour, color: scenario, facet: generator, at: {year: 2030}, over: {day: sum}, every: {hour: day}}]'}, "tiles.0: every: 'hour' is a number and no time. Say how many go together, as {hour: 24}", id='tile: steps of time of a number'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: p, mark: line, x: hour, color: scenario, facet: generator, at: {year: 2030}, every: {day: 2}}]'}, "tiles.0: 'every' cuts 'day' into steps to draw, so name it as x, y, color, pattern or facet", id='tile: steps of what is not drawn'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: p, mark: line, x: hour, color: scenario, facet: generator, at: {year: 2030}, over: {day: sum}, range: {hour: [noon, 14]}}]'}, "tiles.0: range: 'noon' is not a number, which the labels of 'hour' are", id='tile: a range of no number'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: p, mark: line, x: hour, color: scenario, facet: generator, at: {year: 2030}, over: {day: sum}, range: {day: [winter, summer]}}]'}, "tiles.0: range: the labels of 'day' are names, in no order of size. Keep some of them with 'at'", id='tile: a range of names'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: p, mark: line, x: hour, color: scenario, facet: generator, at: {year: 2030}, over: {day: sum}, range: {hour: [3]}}]'}, 'tiles.0.range.hour: ', id='tile: a range with one end'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: p, mark: line, x: hour, color: scenario, facet: generator, at: {year: 2030, day: winter}, range: {day: [a, b]}}]'}, "tiles.0: 'at' and 'range' both say which labels of 'day' to keep. Name one of them", id='tile: held and ranged'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: emissions, mark: line, x: year, over: {scenario: sum}}]'}, 'tiles.0: over: one scenario is an alternative to another, so they do not add up', id='tile: scenarios added up'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: p, mark: line, x: hour, over: {hour: sum}}]'}, "tiles.0: 'hour' is on a channel, so 'over' cannot aggregate it, unless 'every' cuts it into steps", id='tile: drawn and added up'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: power, mark: line, x: hour}]'}, "tiles.0: show: the spec has no 'power'", id='tile: no such entry'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: balance, mark: line, x: hour}]'}, "tiles.0: show: the spec has no 'balance'. Its price is 'dual.balance'", id='tile: a constraint without its schema'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: generator}]'}, "tiles.0: show: 'generator' is a list of labels, and has no value to draw", id='tile: a dimension'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: emissions, mark: line, x: hour, color: scenario, over: {year: sum}}]'}, "tiles.0: x: emissions has no dimension 'hour'. It has: scenario, year", id='tile: a dimension the entry has not'),
        pytest.param({'dashboards/mine.yaml': 'title: M\ntiles: [{title: T, show: emissions, mark: line, x: year, color: scenario, at: {hour: 1}}]'}, "tiles.0: at: emissions has no dimension 'hour'", id='tile: held at a dimension the entry has not'),
        pytest.param({'dashboards/mine.yaml': 'title: M\nfilters: {scenario: one}\ntiles: [{title: T, show: total, mark: bar, x: year}]'}, "tiles.0: nothing says what to do with 'generator'", id='tile: a dimension left open'),
        pytest.param({'dashboards/overview.yaml': 'figures: nope'}, 'dashboards/overview.yaml: figures: views/nope.sql does not exist', id='figures: no such view'),
        pytest.param({'views/headline.sql': 'select status from cases', 'dashboards/pathway.yaml': None}, "dashboards/overview.yaml: figures: views/headline.sql returns no column 'scenario'", id='figures: rows that belong to no scenario'),
        pytest.param({'dashboards/mine.yaml': 'title: Mine\ntiles: [{title: T, view: capacity, mark: line, x: year, y: generator}]'}, "tiles.0: a tile with mark 'line' needs a number as y, and 'generator' is text", id='tile: text drawn as a number'),
        pytest.param({'dashboards/mine.yaml': 'title: Mine\ntiles: [{title: T, view: capacity, mark: line, x: year}]'}, "dashboards/mine.yaml: tiles.0: a tile with mark 'line' names a column as y", id='tile: no y'),
        pytest.param({'dashboards/mine.yaml': 'title: Mine\ntiles: [{title: T, view: capacity, mark: pie}]'}, 'dashboards/mine.yaml: tiles.0.mark: Input should be', id='tile: no such mark'),
        pytest.param({'dashboards/mine.yaml': 'title: Mine\ntiles: [{title: T, view: capacity}]\nfilters: {period: one}'}, "dashboards/mine.yaml: filters: none of its tiles has a column 'period'", id='filter: no such column'),
    ],
)  # fmt: skip
def test_a_mistake_is_named_by_its_file(pathway, capsys, files: dict, message: str):
    problems = checked(pathway(files), capsys)
    assert any(message in one for one in problems), f'{message!r} is not among {problems}'


def test_a_check_writes_nothing(pathway, capsys):
    project = pathway({})
    before = {file: file.stat().st_mtime_ns for file in project.root.rglob('*')}
    checked(project, capsys)
    after = {file: file.stat().st_mtime_ns for file in project.root.rglob('*')}
    assert after.keys() == before.keys(), 'no run folder and no other file appears'


def test_a_folder_with_neither_a_model_nor_runs_is_refused(tmp_path: Path):
    with pytest.raises(SystemExit, match=r'has no spec\.yaml to solve, and .*runs is no folder of runs'):
        main(['check', '--project', str(tmp_path)])


def test_a_dimension_called_duration_keeps_its_name_to_itself(dispatch, capsys):
    files = {name.replace('unit', 'duration'): text.replace('unit', 'duration') for name, text in DISPATCH.items()}
    files |= {name: None for name in DISPATCH if 'unit' in name}
    curve = 'title: M\nfilters: {scenario: one}\ntiles: [{title: T, show: p, mark: line, duration: [time], color: duration}]'
    project = dispatch(files | {'dashboards/mine.yaml': curve})
    assert "p has a dimension 'duration' of its own" in str(checked(project, capsys))


@pytest.mark.parametrize(
    ('dashboard', 'message'),
    [
        pytest.param('title: M\nfilters: {scenario: one, bus: one}\ntiles: [{title: T, show: load, mark: cells, x: snapshot, y: snapshot.hour}]', "tiles.0: 'snapshot' is on a channel beside a part of it, so cut it into steps with 'every', as {snapshot: day}", id='a part beside its whole'),
        pytest.param('title: M\nfilters: {scenario: one, bus: one}\ntiles: [{title: T, show: load, mark: line, x: snapshot.minute}]', "tiles.0: x: 'snapshot' has no part 'minute'. It has: hour, weekday, month", id='no such part'),
        pytest.param('title: M\nfilters: {scenario: one, bus: one}\ntiles: [{title: T, show: load, mark: bar, x: bus.hour, over: {snapshot: mean}}]', "tiles.0: x: 'bus' is no time, so it has no hour", id='a part of a name'),
        pytest.param('title: M\nfilters: {scenario: one, bus: one}\ntiles: [{title: T, show: load, mark: bar, x: time.hour, over: {snapshot: mean}}]', "tiles.0: x: load has no dimension 'time.hour'. It has: scenario, snapshot, bus", id='a part of nothing'),
        pytest.param('title: M\nfilters: {scenario: one, bus: one}\ntiles: [{title: T, show: load, mark: line, x: snapshot, every: {snapshot: day}, at: {snapshot.hour: 5}}]', "tiles.0: at: load has no dimension 'snapshot.hour'", id='held at a part'),
        pytest.param('title: M\nfilters: {scenario: one, bus: one}\ntiles: [{title: T, show: load, mark: line, color: snapshot.month, duration: [snapshot]}]', "tiles.0: 'snapshot' is sorted along 'duration', so it is on no channel and not in 'over'", id='a part of what is sorted'),
    ],
)  # fmt: skip
def test_a_part_of_a_time_is_one_of_those_there_are(regions, capsys, dashboard: str, message: str):
    problems = checked(regions({'dashboards/mine.yaml': dashboard}), capsys)
    assert len(problems) == 1
    assert message in problems[0]


def test_a_view_can_have_a_column_with_a_dot():
    tile = Tile(title='T', view='v', mark='cells', x='low', y='low.voltage', color='value')
    assert tile.parts == {}, 'only an entry has times that have parts'


PLACES = "select * from (values ('Alster', 10.0, 53.6), ('Bode', 11.4, 51.8)) as t(bus, lon, lat)"


@pytest.mark.parametrize(
    ('query', 'message'),
    [
        pytest.param('select bus, lon from raw.region', 'returns the columns bus, lon. It has to return bus, lon, lat', id='a column is missing'),
        pytest.param('select bus, lon, lat from raw.regions', 'Catalog Error: Table with name regions does not exist!', id='no such table'),
        pytest.param('delete from raw.region', 'Write one SELECT.', id='a statement that writes'),
        pytest.param(PLACES.replace('10.0', "'10°'").replace('11.4', "'11°'"), "column 'lon' is String, and has to be a number", id='text for a number'),
        pytest.param(PLACES.replace('Bode', 'Alster'), "'Alster' is in more than one place", id='two places'),
        pytest.param(PLACES.replace('11.4', '4468000'), "'Bode' is at lon 4468000.0 and lat 51.8, which are no degrees", id='metres'),
        pytest.param(PLACES.replace('51.8', '151.8'), "'Bode' is at lon 11.4 and lat 151.8, which are no degrees", id='over the pole'),
        pytest.param(PLACES.replace('51.8', 'null'), "'Bode' is at lon 11.4 and lat None, which are no degrees", id='no number'),
        pytest.param(PLACES.replace('51.8', "'nan'::double"), "'Bode' is at lon 11.4 and lat nan, which are no degrees", id='not a number'),
    ],
)  # fmt: skip
def test_a_place_is_one_point_on_the_globe(regions, capsys, query: str, message: str):
    problems = checked(regions({'places/bus.sql': query}), capsys)
    assert len(problems) == 1, 'said once, and not by every scenario'
    assert problems[0].startswith(f'places/bus.sql: {message}')


@pytest.mark.parametrize(
    ('tile', 'message'),
    [
        pytest.param('mark: map, x: tech, over: {snapshot: sum, bus: sum}', 'x: places/tech.sql does not exist, so nothing says where each tech is', id='no places'),
        pytest.param('mark: map, color: tech, over: {snapshot: sum, bus: sum}', "a tile with mark 'map' names a column as x", id='nothing to place'),
        pytest.param('mark: map, x: bus, color: scenario, over: {snapshot: sum, tech: sum}', 'a pie has the parts of a whole, and no scenario is part of another', id='a pie of scenarios'),
        pytest.param('mark: map, x: bus, axis: [0, 5], over: {snapshot: sum, tech: sum}', "a map has no 'axis'", id='an axis'),
        pytest.param('mark: map, x: bus, order: size, over: {snapshot: sum, tech: sum}', "a map has no 'order'", id='an order'),
    ],
)  # fmt: skip
def test_what_a_map_cannot_draw(regions, capsys, tile: str, message: str):
    dashboard = f'title: M\nfilters: {{scenario: one}}\ntiles: [{{title: T, show: p, {tile}}}]'
    problems = checked(regions({'dashboards/mine.yaml': dashboard}), capsys)
    assert len(problems) == 1
    assert message in problems[0]


def test_a_map_of_a_view_goes_by_its_column(regions, capsys):
    view = 'select scenario, bus, sum(value) as mw from p group by all'
    dashboard = 'title: M\ntiles: [{title: T, view: mine, mark: map, x: bus, y: mw, facet: scenario}]'
    assert checked(regions({'views/mine.sql': view, 'dashboards/mine.yaml': dashboard}), capsys) == []
