"""``colors.yaml`` says what labels are drawn in, and ``check`` holds it to the labels there are."""

import pytest
from conftest import PATHWAY, serving, write

from workbench import Project
from workbench.check import check
from workbench.runs import labels_of

OVERVIEW, GENERATORS = 'dashboards/overview.yaml', 'There are: solar, wind, gas'


def checked(project: Project) -> list[str]:
    return check(project, project.root / 'runs')


@pytest.mark.parametrize(
    'colors',
    [
        pytest.param('generator: {wind: pink}\nscenario: {base: pink}', id='the same in two dimensions'),
        pytest.param('year: {2030: blue, 2045: red}', id='numbers'),
        pytest.param('part: {wind built: blue, whatever: red}', id='a column of a view, whose labels nobody knows yet'),
        pytest.param('', id='nothing'),
        pytest.param("generator: {wind: light blue, solar: dark blue, gas: '#1F5FA8'}", id='shades and a code'),
        pytest.param('generator: {wind: grey, solar: grey}', id='any number in grey'),
        pytest.param('part: {scale: red, named: blue}', id='labels with the names of our own fields'),
        pytest.param('year: viridis\npart: tableau10', id='the name of a scale alone'),
        pytest.param('scenario: {base: grey, else: purples}\nyear: {else: distinct}', id='a scale for the others'),
    ],
)
def test_labels_that_have_a_colour(pathway, colors: str):
    assert checked(pathway({'colors.yaml': colors})) == []


@pytest.mark.parametrize(
    ('colors', 'problem'),
    [
        pytest.param('generatr: {wind: blue}', "there is no dimension 'generatr', and no view has a column by that name. The dimensions are: day, generator, hour, scenario, year", id='no such column'),
        pytest.param('generator: {wnd: blue}', f"generator: there is no 'wnd'. {GENERATORS}", id='no such label'),
        pytest.param('scenario: {bse: blue}', "scenario: there is no 'bse'. There are: base, carbon_cap, ", id='no such case'),
        pytest.param('year: {2031: blue}', "year: there is no '2031'. There are: 2030, 2035, 2040, 2045", id='no such number'),
        pytest.param('generator: {wind: blue, gas: blue}', 'generator: wind and gas are blue, so no chart tells them apart', id='one colour for two labels'),
        pytest.param('part: {one: red, two: red, three: red}', 'part: one and two and three are red, so no chart tells them apart', id='and of a view'),
        pytest.param('generator: {wind: mauve}', "generator.wind: 'mauve' is no colour. There are blue, orange, teal, yellow, pink, green, purple, red and grey, each also as light or dark, such as 'dark blue', and codes such as '#7a5230'", id='no such colour'),
        pytest.param('generator: {wind: pale blue}', "generator.wind: 'pale blue' is no colour. ", id='no such shade'),
        pytest.param("generator: {wind: '#1f5fa'}", "generator.wind: '#1f5fa' is no colour. ", id='no such code'),
        pytest.param('generator: {wind: 3}', "generator.wind: '3' is no colour. ", id='a number'),
        pytest.param('generator: {wind: #1f5fa8\n}', "generator.wind: there is no colour. A code needs quotes, as '#7a5230', because # starts a comment", id='a code without quotes'),
        pytest.param('generator: {wind: blues}', "generator.wind: 'blues' is no colour. ", id='a scale for a label'),
        pytest.param('generator: viridi', "generator.else: 'viridi' is no scale. Is it viridis? There is distinct, and each of d3-scale-chromatic, such as blues, viridis and tableau10", id='no such scale'),
        pytest.param('generator: {wind: blue, else: xyz}', "generator.else: 'xyz' is no scale. There is distinct, ", id='nor for the others'),
    ],
)  # fmt: skip
def test_a_colour_that_nothing_has(pathway, colors: str, problem: str):
    (found,) = checked(pathway({'colors.yaml': colors}))
    assert found.startswith('colors.yaml: ') and problem in found


def test_a_label_that_a_view_writes_into_a_dimension_can_have_a_colour(regions):
    colors = (PATHWAY.parent / 'regions' / 'colors.yaml').read_text(encoding='utf-8')
    project = regions({'colors.yaml': colors.replace('solar', 'load not met: red, solar')})
    assert checked(project) == [], 'views/cost_parts.sql has it beside the technologies'


@pytest.mark.parametrize(
    ('year', 'problems'),
    [
        pytest.param('2050', 0, id='as it is in the view'),
        pytest.param('205', 1, id='a piece of a number is none'),
        pytest.param('2050.0', 0, id='as a chart prints it'),
    ],
)
def test_a_number_that_a_view_writes_into_a_dimension_can_have_a_colour(pathway, year: str, problems: int):
    view = 'select scenario, 2050 as year, 1.0 as value from cases'
    found = checked(pathway({'views/later.sql': view, 'colors.yaml': f'year: {{{year}: blue}}'}))
    assert len(found) == problems, found


def test_a_view_that_is_no_query_is_reported_without_its_colours(pathway):
    (problem,) = checked(pathway({'views/fleet.sql': 'select', 'colors.yaml': 'nobody: {knows: red}'}))
    assert problem.startswith('views/fleet.sql: ')


def test_a_part_of_a_time_and_the_other_end_of_a_line_can_have_a_colour(dispatch):
    alias = {
        'spec.yaml': dispatch({})
        .root.joinpath('spec.yaml')
        .read_text()
        .replace('site: {dtype: str}', 'site: {dtype: str}\n          to_site: {alias: site}')
    }
    project = dispatch(alias | {'colors.yaml': 'time.month: {Jan: blue}\nto_site: {north: teal}'})
    assert labels_of(project, 'to_site') == ['north', 'south'], 'an alias has the labels of its dimension'
    assert checked(project) == []
    (problem,) = checked(write(project.root, {'colors.yaml': 'to_site: {nroth: teal}'}))
    assert problem == "colors.yaml: to_site: there is no 'nroth'. There are: north, south"


def test_the_page_asks_again_what_is_wrong_once_the_colours_change(pathway):
    project = pathway({'colors.yaml': 'year: {2030: blue}'})
    with serving(project.root, project.root / 'runs') as client:
        assert client.get('/api/check').json() == []
        write(project.root, {'colors.yaml': 'year: {1999: blue}'})
        assert len(client.get('/api/check').json()) == 1, 'what was found before is not remembered'


def test_the_overview_has_no_colours(pathway):
    (problem,) = checked(pathway({OVERVIEW: 'compare: scenario\ncolors: {generator: {wind: blue}}'}))
    assert problem.startswith(f'{OVERVIEW}: colors: ')


def test_a_label_can_have_the_name_of_a_field(pathway):
    project = pathway({'colors.yaml': 'part: {scale: red, named: blue, else: reds}'})
    part = project.colors.root['part']
    assert (part.named, part.scale) == ({'scale': 'red', 'named': 'blue'}, 'reds')
