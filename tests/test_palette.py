"""A label has one colour, whichever page, column or chart it is on."""

import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from conftest import ask, git, serving, solve, write

from workbench import Project, changes, dashboards, entries, redrawn
from workbench.palette import Palette
from workbench.project import COLORS, Tile
from workbench.runs import cases
from workbench.warehouse import Warehouse

NONE = {'colors.yaml': None}


def palette(project: Project) -> Palette:
    return Palette(project, project.root / 'runs')


@pytest.mark.parametrize(
    ('colors', 'given'),
    [
        pytest.param('{}', ['blue', 'orange', 'teal'], id='by their place in the data'),
        pytest.param('generator: {wind: pink}', ['blue', 'pink', 'teal'], id='a colour that nobody had moves nobody'),
        pytest.param('generator: {gas: blue}', ['teal', 'orange', 'blue'], id='one that solar had moves solar alone'),
        pytest.param('generator: {wind: red, gas: blue, solar: pink}', ['pink', 'red', 'blue'], id='all by name'),
    ],
)
def test_a_name_moves_the_one_label_that_had_its_colour(pathway, colors: str, given: list[str]):
    found = palette(pathway({'colors.yaml': colors})).given['generator']
    assert [found[one] for one in ('solar', 'wind', 'gas')] == given


@pytest.mark.parametrize(
    ('colors', 'first'),
    [
        pytest.param('{}', ['pink', 'green', 'purple', 'red', 'blue'], id='after the four of a small dimension'),
        pytest.param('generator: {gas: pink}', ['orange', 'green', 'purple', 'red', 'blue'], id='one that the file uses moves one case'),
        pytest.param('part: {gas run: green}', ['pink', 'orange', 'purple', 'red', 'blue'], id='for a column of a view too'),
        pytest.param('generator: {solar: blue, wind: orange, gas: teal}', ['pink', 'green', 'purple', 'red', 'yellow'], id='what the file uses comes last'),
        pytest.param('scenario: {base: blue}', ['blue', 'green', 'purple', 'red', 'pink'], id='but for a case by its name'),
    ],
)  # fmt: skip
def test_a_case_has_a_colour_that_the_file_has_no_use_for(pathway, colors: str, first: list[str]):
    found = palette(pathway({'colors.yaml': colors})).given['scenario']
    assert next(iter(found)) == 'base' and len(found) == 5, (
        'every case has one, solved or not, and the reference is first'
    )
    assert [found[one] for one in ('base', 'carbon_cap', 'cheap_solar', 'high_demand', 'no_new_gas')] == first


def test_a_ninth_label_is_grey(regions):
    found = palette(regions(NONE))
    assert [*found.given['bus'].values()] == [*COLORS, None], 'the ninth of ten regions has none'
    assert found.of('bus', ['Alster', 'island'])['island'] is None, 'nor is one free for what a view adds'
    last = [*found.given['bus']][-1]
    assert found.of('region', [last, 'x']) == {last: 'blue', 'x': 'orange'}, (
        'though a view of few regions has one for each'
    )


@pytest.mark.parametrize(
    ('column', 'labels', 'colors'),
    [
        pytest.param('source', ['gas', 'wind'], {'gas': 'teal', 'wind': 'blue'}, id='that of the dimension, by the name'),
        pytest.param('source', ['2035', 'load'], {'2035': 'orange', 'load': 'blue'}, id='one that nobody named too'),
        pytest.param('source', ['winter', 'wind'], {'wind': 'blue', 'winter': 'orange'}, id='a name of the file comes first'),
        pytest.param('source', ['a', 'b', 'gas'], {'a': 'blue', 'b': 'orange', 'gas': 'teal'}, id='the others by their place'),
        pytest.param('generator', ['solar', 'wind', 'gas', 'sun'], {'solar': 'yellow', 'wind': 'blue', 'gas': 'teal', 'sun': 'orange'}, id='what a view adds to a dimension'),
        pytest.param('part', ['gas run', 'rest'], {'gas run': 'orange', 'rest': 'pink'}, id='a column of a view in the file'),
    ],
)  # fmt: skip
def test_a_label_in_the_column_of_a_view(pathway, column: str, labels: list[str], colors: dict[str, str]):
    found = palette(pathway({})).of(column, labels)
    assert {label: found[label] for label in labels} == colors


def test_the_same_label_in_two_dimensions_has_that_of_its_own_column(pathway):
    found = palette(pathway({'colors.yaml': 'generator: {solar: red}\nday: {winter: green}'}))
    assert found.of('day', ['winter', 'solar']) == {'winter': 'green', 'shoulder': 'orange', 'summer': 'teal', 'solar': 'red'}  # fmt: skip


def test_the_other_end_of_a_line_has_the_colours_of_the_dimension(dispatch):
    model = dispatch({}).root.joinpath('spec.yaml').read_text()
    alias = model.replace('site: {dtype: str}', 'site: {dtype: str}\n          to_site: {alias: site}')
    found = palette(dispatch({'spec.yaml': alias, 'colors.yaml': 'site: {south: red}'}))
    assert found.given['to_site'] == found.given['site'] == {'north': 'blue', 'south': 'red'}
    found = palette(dispatch({'spec.yaml': alias, 'colors.yaml': 'site: {south: red}\nto_site: {south: pink}'}))
    assert found.given['to_site'] == {'north': 'blue', 'south': 'pink'}, 'unless it has some of its own'


def test_a_label_that_only_an_older_run_has_comes_after_those_of_now(dispatch):
    project = ask(dispatch({}).root, impossible=None)
    solve(project, None, runs=project.root / 'runs')
    units = (project.root / 'data' / 'units.csv').read_text().replace('coal', 'sun')
    project = write(project.root, {'data/units.csv': units})
    assert palette(project).given['unit'] == {'gas': 'blue', 'sun': 'orange', 'coal': 'teal'}


def test_a_folder_of_runs_alone_has_colours(solved, tmp_path: Path):
    (tmp_path / 'colors.yaml').write_text('generator: {gas: blue}')
    (archive,) = {one.run.run for name, one in cases(*solved).items() if name == 'base'}
    shutil.copytree(solved[1] / archive, tmp_path / 'runs' / 'theirs')
    found = palette(Project(tmp_path)).given
    assert found['generator'] == {'gas': 'blue', 'wind': 'orange', 'solar': 'teal'}
    assert found['run'] == {'theirs': 'pink'}


#: More names than there are colours, among them the three technologies.
CHAIN = [*'abcdefg', 'gas', 'solar', 'wind']


@pytest.mark.parametrize(
    ('tile', 'labels', 'rows', 'colors'),
    [
        pytest.param({'mark': 'bar', 'x': 'x', 'y': 'y', 'color': 'up'}, {'up': [False, True]}, [], [(False, 'blue'), (True, 'red')], id='a yes and a no'),
        pytest.param({'mark': 'bar', 'x': 'x', 'y': 'y', 'color': 'day'}, {}, [date(2031, 1, 1), None, date(2030, 1, 1), date(2031, 1, 1)], [(date(2030, 1, 1), 'blue'), (date(2031, 1, 1), 'orange')], id='steps of a time in their order'),
        pytest.param({'mark': 'bar', 'x': 'x', 'y': 'y', 'color': 'size'}, {}, [2.5, 1.0, 0.5], [(0.5, 'blue'), (1.0, 'red'), (2.5, 'teal')], id='a step by its name'),
        pytest.param({'mark': 'bar', 'x': 'x', 'y': 'y'}, {}, [], [], id='no column'),
        pytest.param({'mark': 'cells', 'x': 'x', 'y': 'y', 'color': 'mw'}, {}, [1.0, 2.0], [], id='a number has a shade'),
        pytest.param({'mark': 'sankey', 'x': 'source', 'to': 'target', 'y': 'mwh'}, {'source': CHAIN}, [], [('gas', 'teal'), ('solar', 'yellow'), ('wind', 'blue')], id='a long chain has those of the file'),
        pytest.param({'mark': 'sankey', 'x': 'source', 'to': 'target', 'y': 'mwh'}, {'source': [*'abcdefg', 'wind', 'winter']}, [], [('wind', 'blue')], id='before those that nobody named'),
        pytest.param({'mark': 'sankey', 'x': 'source', 'to': 'target', 'y': 'mwh'}, {'source': [*CHAIN[:-3], 'sun', 'sea']}, [], [(one, 'blue') for one in [*CHAIN[:-3], 'sun', 'sea']], id='or one for all'),
        pytest.param({'mark': 'bar', 'x': 'x', 'y': 'mwh', 'color': 'source'}, {'source': [*CHAIN[:-3], 'sun', 'sea']}, [], [*zip([*CHAIN[:-3], 'sun'], COLORS, strict=True)], id='as bars the first eight'),
        pytest.param({'mark': 'sankey', 'x': 'source', 'to': 'target', 'y': 'mwh'}, {'source': ['gas', 'load']}, [], [('gas', 'teal'), ('load', 'orange')], id='a short chain'),
    ],
)  # fmt: skip
def test_what_a_chart_is_drawn_in(pathway, tile: dict, labels: dict, rows: list, colors: list):
    found = palette(
        pathway(
            {'colors.yaml': 'generator: {solar: yellow, wind: blue, gas: teal}\nup: {"true": red}\nsize: {1.0: red}'}
        )
    )
    column = tile.get('color') or 'x'
    assert found.of_tile(Tile(title='t', view='v', **tile), labels, pl.DataFrame({column: rows})) == colors


@pytest.mark.parametrize(
    ('names', 'colors'),
    [
        pytest.param(['gas', 'solar', 'wind'], [('gas', 'teal'), ('solar', 'blue'), ('wind', 'orange')], id='those of a dimension'),
        pytest.param(['gas', 'shoulder', 'summer', 'winter'], [('shoulder', 'orange'), ('summer', 'teal'), ('winter', 'blue')], id='grey rather than another one than elsewhere'),
        pytest.param([*'0123456789'], [(one, 'blue') for one in [*'abcdefg', *'0123456789']], id='more labels than colours have one for all'),
    ],
)  # fmt: skip
def test_a_long_chain_of_which_the_file_names_nobody(pathway, names: list[str], colors: list[tuple[str, str]]):
    tile = Tile(title='t', view='v', mark='sankey', x='source', to='target', y='mwh')
    assert palette(pathway(NONE)).of_tile(tile, {'source': [*'abcdefg', *names]}, pl.DataFrame()) == colors


UNIT, KIND = {'coal': 'blue', 'gas': 'red'}, "select unit as kind, sum(value) as mw from p group by all"  # fmt: skip


def test_every_page_has_a_label_in_the_same_colour(dispatch):
    files = {
        'colors.yaml': 'unit: {gas: red}',
        'views/kinds.sql': KIND,
        'dashboards/units.yaml': 'title: U\ntiles:\n'
        '  - {title: a, show: p, mark: bar, x: scenario, color: unit, over: {time: sum}}\n'
        '  - {title: b, view: kinds, mark: bar, x: kind, y: mw, color: kind}\n',
    }
    project = ask(dispatch(files).root, impossible=None)
    runs = project.root / 'runs'
    solve(project, None, runs=runs)
    tiles = dashboards.read(project, 'units', {}, runs=runs)['tiles']
    assert [dict(one['colors']) for one in tiles] == [UNIT, UNIT], 'of an entry, and of a view that renames the column'
    (one,) = (dim for dim in entries.read(project, runs)['dimensions'] if dim['name'] == 'unit')
    assert one['colors'] == UNIT
    some = {name: case for name, case in cases(project, runs).items() if name == 'peak'}
    tile = Tile(title='t', show='p', mark='bar', x='unit', color='scenario', over={'time': 'sum'})
    assert dashboards.draw(Warehouse(project, runs, some), tile)['colors'] == [('peak', 'green')], (
        'the second case is the second one when it is alone'
    )
    asked = {'title': 't', 'view': 'v', 'mark': 'bar', 'x': 'kind', 'y': 'mw', 'color': 'kind'}
    with serving(project.root, runs) as client:
        found = client.post('/api/query', json={'sql': KIND, 'tile': asked}).json()
    assert dict(found['colors']) == UNIT


def test_the_terms_of_before_can_be_of_a_dimension_that_is_gone(dispatch):
    project = ask(dispatch({'colors.yaml': 'unit: {gas: red}'}).root, impossible=None)
    solve(project, None, runs=project.root / 'runs')
    warehouse = Warehouse(project, project.root / 'runs')
    terms = warehouse.terms('balance')
    assert warehouse.palette.of_terms(terms) == {'coal': 'blue', 'gas': 'red', 'load': 'field'}
    old = [replace(one, dim=one.dim and 'plant') for one in terms]
    assert warehouse.palette.of_terms(old) == {'coal': 'blue', 'gas': 'orange', 'load': 'field'}


def test_a_change_is_drawn_in_the_colours_of_now(dispatch):
    """A label that a change removes, or moves, would shift the colours of one side alone."""
    view = "select unit || ' ran' as part, sum(value) as mw from p group by all"
    files = {
        'colors.yaml': 'unit: {gas: red}',
        'views/parts.sql': view,
        'dashboards/units.yaml': 'title: U\ntiles:\n'
        '  - {title: a, show: p, mark: bar, x: scenario, color: unit, over: {time: sum}}\n'
        '  - {title: b, view: parts, mark: bar, x: part, y: mw, color: part}\n',
    }
    project = ask(dispatch(files).root, impossible=None)
    solve(project, None, runs=project.root / 'runs')
    (project.root / '.gitignore').write_text('runs/\n')
    for command in (['init', '-b', 'main'], ['add', '.'], ['commit', '-m', 'start']):
        git(project.root, *command)
    project = write(project.root, {
        'colors.yaml': 'unit: {gas: green}',
        'views/parts.sql': view.replace('group', "where unit = 'gas' group"),
        'dashboards/units.yaml': files['dashboards/units.yaml'].replace('color: unit', 'color: unit, order: size'),
    })  # fmt: skip
    found = redrawn.read(
        project, project.root / 'runs', 'units', {}, commit=changes.commit_of(project.root, 'HEAD')
    )['tiles']  # fmt: skip
    of = [[dict(tile[side]['colors']) for side in ('before', 'now')] for tile in found]
    assert of == [[{'coal': 'blue', 'gas': 'green'}] * 2, [{'gas ran': 'blue', 'coal ran': 'orange'}] * 2]
