"""A line over a chart is what a tile of its own would draw, made as the chart is unless it says otherwise."""

from pathlib import Path

import pytest

from workbench import Project, dashboards
from workbench.project import Tile
from workbench.units import Units
from workbench.warehouse import Warehouse

#: What runs on a winter day of the last year, in two cases beside each other.
WINTER = {'show': 'p', 'mark': 'area', 'x': 'hour', 'color': 'generator', 'facet': 'scenario',
          'at': {'year': 2045, 'day': 'winter', 'scenario': ['base', 'carbon_cap']}}  # fmt: skip
#: The same as a tile of a line has it, which has no generators to tell apart.
ALONE = {**WINTER, 'mark': 'line', 'color': None}


def drawn(solved: tuple[Project, Path], **tile: object) -> dict:
    return dashboards.draw(Warehouse(*solved), Tile(title='t', **tile))


@pytest.mark.parametrize(
    ('line', 'tile', 'alone'),
    [
        pytest.param('load', {}, {'show': 'load'}, id='as the chart is'),
        pytest.param({'show': 'load', 'at': {'day': 'summer'}}, {},
                     {'show': 'load', 'at': {**WINTER['at'], 'day': 'summer'}}, id='at a label of its own'),
        pytest.param({'show': 'load', 'at': {'scenario': 'base'}}, {},
                     {'show': 'load', 'facet': None, 'at': {**WINTER['at'], 'scenario': 'base'}}, id='one for every panel'),
        pytest.param({'show': 'total', 'over': {'generator': 'sum'}}, {},
                     {'show': 'total', 'mark': 'table', 'x': None, 'over': {'generator': 'sum'},
                      'at': {'year': 2045, 'scenario': ['base', 'carbon_cap']}}, id='level, as the entry has no x'),
        pytest.param({'show': 'load', 'over': {'hour': 'max'}}, {},
                     {'show': 'load', 'mark': 'table', 'x': None, 'over': {'hour': 'max'}}, id='level, as it puts x together'),
        pytest.param('load', {'every': {'hour': 6}, 'over': {'hour': 'sum'}, 'range': {'hour': [6, 23]}},
                     {'show': 'load', 'every': {'hour': 6}, 'over': {'hour': 'sum'}, 'range': {'hour': [6, 23]}}, id='in the steps of the chart'),
        pytest.param({'show': 'load', 'over': {'hour': 'max'}}, {'every': {'hour': 6}},
                     {'show': 'load', 'every': {'hour': 6}, 'over': {'hour': 'max'}}, id='another way within a step'),
        pytest.param('load', {'against': 'base'}, {'show': 'load', 'against': 'base'}, id='the change of the chart'),
    ],
)  # fmt: skip
def test_a_line_has_the_numbers_of_a_tile_of_its_own(solved, line: str | dict, tile: dict, alone: dict):
    found = drawn(solved, **WINTER | tile, lines=[line])
    assert 'problem' not in found, found
    (crossed,) = found['drawn_lines']
    assert crossed['rows'].height > 0
    assert crossed['rows'].equals(drawn(solved, **ALONE | alone)['rows'])
    assert found['rows'].equals(drawn(solved, **WINTER | tile)['rows']), 'and the chart is as it was'


def test_a_line_says_what_was_done_where_that_is_not_what_the_chart_did(solved):
    chart = drawn(solved, **WINTER)
    line = {'show': 'load', 'title': 'the peak', 'over': {'hour': 'max'}}
    found = drawn(solved, **WINTER, lines=[line, 'load'])
    assert found['aggregation'] == chart['aggregation']
    said = {one['name']: one['aggregation'] for one in found['drawn_lines']}
    assert said == {'the peak': 'The highest over hour (24). At year 2045 and day winter.', 'load': ''}


@pytest.mark.parametrize(
    ('line', 'message'),
    [
        pytest.param({'show': 'emissions'}, 'lines: emissions is in t and p in MW, and a chart has one axis', id='tonnes over power'),
        pytest.param({'show': 'load', 'over': {'day': 'sum', 'hour': 'sum'}}, 'lines: load is in MWh and p in MW', id='energy over power'),
        pytest.param({'show': 'nope'}, "lines: No run has 'nope' yet", id='an entry no run has'),
        pytest.param({'show': 'total'}, "lines: nothing says what total does with 'generator'", id='a dimension left open'),
        pytest.param({'show': 'load', 'at': {'year': 'soon'}}, "Could not convert string 'soon'", id='a label of another type'),
    ],
)  # fmt: skip
def test_a_line_that_cannot_be_drawn_says_why_and_the_chart_stays(solved, line: dict, message: str):
    found = drawn(solved, **WINTER, lines=[line, {'show': 'load', 'title': 'the load'}])
    wrong, load = found['drawn_lines']
    assert message in wrong['problem']
    assert load['rows'].height == 48
    assert found['rows'].equals(drawn(solved, **WINTER)['rows'])


def test_a_line_that_is_nowhere_or_of_no_known_unit_is_said(solved):
    warehouse = Warehouse(*solved)
    (nowhere,) = drawn(solved, **WINTER, lines=[{'show': 'load', 'at': {'day': 'spring'}}])['drawn_lines']
    assert nowhere['notes'] == ['It has no row for this selection, so it is not drawn.']
    units = warehouse.project.units.root
    warehouse.project.units = Units({name: unit for name, unit in units.items() if name != 'load'})
    (unknown,) = dashboards.draw(warehouse, Tile(title='t', **WINTER, lines=['load']))['drawn_lines']
    assert unknown['notes'] == ['Whether it is in what p is in is not known, because units.yaml does not say.']


DASHBOARD = """
    title: Mine
    filters: {scenario: many, year: one, day: one}
    tiles:
      - {title: What runs, show: p, mark: area, x: hour, color: generator, facet: scenario, lines: [load]}
      - title: What is asked for
        show: load
        mark: line
        x: hour
        facet: scenario
        lines: [{show: terms.balance, title: taken, at: {term: load}}]
    """


def test_a_filter_narrows_a_line_as_it_does_the_chart(pathway, solved):
    project = pathway({'dashboards/mine.yaml': DASHBOARD})
    chosen = {'scenario': ['base'], 'year': ['2045'], 'day': ['summer']}
    runs, asked = dashboards.read(project, 'mine', chosen, runs=solved[1])['tiles']
    at = {'scenario': ['base'], 'year': 2045, 'day': 'summer'}
    alone = drawn(solved, show='load', mark='line', x='hour', facet='scenario', at=at)['rows']
    assert runs['drawn_lines'][0]['rows'].equals(alone)
    taken = asked['drawn_lines'][0]['rows']
    assert taken['value'].to_list() == pytest.approx((-alone['value']).to_list()), 'a term of a balance is a line too'
