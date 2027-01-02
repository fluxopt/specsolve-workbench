"""A click in a legend gives a label another colour in ``colors.yaml``, and no other label a new one that nobody asked for."""

import re
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from conftest import ask, git, serving, solve, write

from workbench import Project, ProjectError, check, dashboards, saving
from workbench.palette import Palette
from workbench.project import COLORS, DISTINCT, GREY, HUES, SCALES, Tile
from workbench.runs import cases, labels_of
from workbench.warehouse import Warehouse


def recolor(project: Project, chart: str, labels: list[str], label: str, color: str | None) -> dict[str, str | None]:
    """The colours of *labels* in a chart by the column *chart*, once *label* has been given *color* there."""
    runs = project.root / 'runs'
    now = Palette(project, runs)
    shown = {one: hue for one, hue in now.of(chart, labels).items() if hue and one in labels}
    column = now.column_of(chart, label)
    asked = {'column': column, 'label': label, 'color': color, 'chart': chart, 'shown': shown}
    saving.color(project, runs, saving.Recolored(**asked))
    found = Palette(Project(project.root), runs).of(chart, labels)
    return {one: found[one] for one in labels}


def text(project: Project) -> str | None:
    file = project.root / 'colors.yaml'
    return file.read_text() if file.is_file() else None


TECHS = ['solar', 'wind', 'gas']


@pytest.mark.parametrize(
    ('before', 'chart', 'label', 'color', 'after'),
    [
        pytest.param(None, 'generator', 'wind', 'pink', 'generator: {solar: blue, wind: pink, gas: teal}\n', id='the first one writes all as they are'),
        pytest.param(None, 'generator', 'wind', 'teal', 'generator: {solar: blue, wind: teal, gas: orange}\n', id='two change places'),
        pytest.param(None, 'generator', 'wind', 'orange', 'generator: {solar: blue, wind: orange, gas: teal}\n', id='the one that it has stays'),
        pytest.param('generator: {gas: red}\n', 'generator', 'wind', 'red', 'generator: {gas: orange, solar: blue, wind: red}\n', id='with one that has a name'),
        pytest.param('# ours\ngenerator:\n  wind: blue  # the sea\n  gas: red\n', 'generator', 'wind', 'green', '# ours\ngenerator:\n  wind: green # the sea\n  gas: red\n  solar: orange\n', id='comments and lines stay'),
        pytest.param('generator: {wind: pink}\nday: {winter: red}\n', 'generator', 'wind', None, 'day: {winter: red}\n', id='automatic again'),
        pytest.param('generator: {wind: pink}\n', 'generator', 'wind', None, None, id='a file that says nothing is gone'),
        pytest.param('# ours\ngenerator: {wind: pink}\n', 'generator', 'wind', None, '# ours\n', id='unless it has a comment'),
        pytest.param('# ours\n', 'generator', 'wind', 'pink', '# ours\ngenerator: {solar: blue, wind: pink, gas: teal}\n', id='to which an entry comes again'),
        pytest.param('# ours\n{}\n', 'generator', 'wind', 'pink', '# ours\ngenerator: {solar: blue, wind: pink, gas: teal}\n', id='or to a file that says nothing'),
        pytest.param('{generator: {gas: red}, year: reds}', 'generator', 'gas', 'pink', 'generator: {gas: pink, solar: blue, wind: orange}\nyear: reds\n', id='all on one line'),
        pytest.param('generator:\n  wind: blue  # the sea\n\n# by age\nyear: reds\n', 'generator', 'gas', 'red', 'generator:\n  wind: blue  # the sea\n  solar: orange\n  gas: red\n\n# by age\nyear: reds\n', id='the comment of the next entry stays there'),
        pytest.param('generator: {solar: yellow, wind: pink, gas: teal}\n', 'generator', 'wind', None, 'generator: {solar: yellow, gas: teal}\n', id='and the others keep theirs'),
        pytest.param('year: {2030: blue, 2045: red}\n', 'year', '2045', 'blue', 'year: {2030: red, 2045: blue}\n', id='a number stays one'),
        pytest.param("year: {'2030': red}\n", 'year', '2045', 'blue', "year: {'2030': red, 2045: blue}\n", id='and a text stays one'),
        pytest.param(None, 'generator', 'wind', '#1F5FA8', "generator: {solar: blue, wind: '#1f5fa8', gas: teal}\n", id='a code of ones own'),
        pytest.param(None, 'generator', 'wind', 'dark blue', 'generator: {solar: blue, wind: dark blue, gas: teal}\n', id='a shade'),
        pytest.param('generator: {solar: blue, wind: grey, gas: teal}\n', 'generator', 'gas', 'grey', 'generator: {solar: blue, wind: grey, gas: grey}\n', id='many can be grey'),
        pytest.param(None, 'year', '2045', 'red', "year: {2045: red}\n", id='one label apart from a scale'),
        pytest.param('year: {2030: red}\n', 'year', '2045', 'red', "year: {2045: red}\n", id='the other has its step again'),
        pytest.param('year: viridis # ours\n', 'year', '2045', 'red', "year: {2045: red, else: viridis} # ours\n", id='a scale stays for the others'),
        pytest.param('year: {2030: red, else: viridis}\n', 'year', '2045', 'blue', "year: {2030: red, 2045: blue, else: viridis}\n", id='and stays the last'),
        pytest.param('year: {2030: red, else: viridis}\n', 'year', '2030', None, 'year: viridis\n', id='the scale alone'),
        pytest.param('generator: {wind: blue, else: distinct}\n', 'generator', 'gas', 'red', 'generator: {wind: blue, solar: orange, gas: red, else: distinct}\n', id='all by name beside no scale'),
    ],
)  # fmt: skip
def test_what_the_file_says(pathway, before: str | None, chart: str, label: str, color: str | None, after: str | None):
    project = pathway({'colors.yaml': before})
    found = recolor(project, chart, TECHS if chart == 'generator' else ['2030', '2045'], label, color)
    assert text(project) == after
    assert color is None or found[label] == color.lower()
    assert check.check(Project(project.root), project.root / 'runs') == []


@pytest.mark.parametrize(
    ('before', 'column', 'scale', 'after'),
    [
        pytest.param(None, 'year', 'viridis', 'year: viridis\n', id='the first one'),
        pytest.param('# ours\nyear: viridis  # by age\n\n# theirs\nday: reds\n', 'year', 'reds', '# ours\nyear: reds     # by age\n\n# theirs\nday: reds\n', id='comments stay'),
        pytest.param('year: viridis\nday: reds\n', 'year', None, 'day: reds\n', id='automatic again'),
        pytest.param('year: viridis\n', 'year', None, None, id='a file that says nothing is gone'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}\n', 'generator', 'reds', 'generator: reds\n', id='in place of colours one by one'),
        pytest.param('scenario: {base: grey, else: purples}\n', 'scenario', 'reds', 'scenario: {base: grey, else: reds}\n', id='a label that stands apart still does'),
        pytest.param('year: {2045: red}\n', 'year', 'viridis', 'year: {2045: red, else: viridis}\n', id='from the automatic one too'),
        pytest.param('year: {2045: red, else: reds}\n', 'year', None, None, id='but not from automatic colours for all'),
        pytest.param('generator: {wind: blue, else: distinct}\n', 'generator', 'reds', 'generator: reds\n', id='beside no scale none stands apart'),
        pytest.param('generator:\n  wind: blue  # the sea\n\n# by age\nyear: reds\n', 'generator', 'greys', 'generator: greys\n\n# by age\nyear: reds\n', id='the comment of the next one stays'),
        pytest.param('generator:\n  wind: blue  # the sea\n\n# by age\nyear: reds\n', 'generator', None, '# by age\nyear: reds\n', id='if the one before goes too'),
        pytest.param('day: reds\n\n# by age\nyear: reds\n# the end', 'year', None, 'day: reds\n\n# by age\n# the end\n', id='as does every other'),
    ],
)  # fmt: skip
def test_what_the_file_says_of_a_scale(pathway, before: str | None, column: str, scale: str | None, after: str | None):
    project = pathway({'colors.yaml': before})
    saving.color(project, project.root / 'runs', saving.Rescaled(column=column, scale=scale))
    assert text(project) == after
    assert check.check(Project(project.root), project.root / 'runs') == []


@pytest.mark.parametrize(
    ('colors', 'label', 'color', 'after', 'said'),
    [
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}', 'wind', 'red', ['red', 'orange', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'red', 'gas': 'teal'}}, id='wind is the wind of the dimension'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}', 'shed', 'red', ['blue', 'red', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'blue', 'gas': 'teal'}, 'source': {'shed': 'red'}}, id='what a view alone has is in its column'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}', 'shed', 'blue', ['orange', 'blue', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'blue', 'gas': 'teal'}, 'source': {'shed': 'blue', 'wind': 'orange'}}, id='and swaps with one of a dimension in this column alone'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}\nsource: {shed: pink}', 'wind', 'pink', ['pink', 'blue', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'pink', 'gas': 'teal'}, 'source': {'shed': 'blue'}}, id='a column of its own gives way'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}\nsource: {wind: pink}', 'wind', 'red', ['red', 'orange', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'blue', 'gas': 'teal'}, 'source': {'wind': 'red', 'shed': 'orange'}}, id='unless the file has it there'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}\nsource: viridis', 'wind', 'red', ['red', 'viridis 1/3', 'viridis 2/3'], {'generator': {'solar': 'yellow', 'wind': 'blue', 'gas': 'teal'}, 'source': {'wind': 'red', 'else': 'viridis'}}, id='or the column has a scale'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: grey}\nsource: {shed: pink}', 'wind', 'grey', ['grey', 'pink', 'grey'], {'generator': {'solar': 'yellow', 'wind': 'grey', 'gas': 'grey'}, 'source': {'shed': 'pink'}}, id='no grey label gives way'),
    ],
)  # fmt: skip
def test_a_label_in_a_column_of_a_view(pathway, colors: str, label: str, color: str, after: list[str], said: dict):
    project = pathway({'colors.yaml': colors})
    assert list(recolor(project, 'source', ['wind', 'shed', 'gas'], label, color).values()) == after
    assert yaml.safe_load(text(project)) == said


def test_a_colour_for_a_grey_label_makes_another_one_grey(regions):
    project = regions({'colors.yaml': 'snapshot: distinct'})
    labels = labels_of(project, 'snapshot')[:25]
    before = Palette(project, project.root / 'runs').of('snapshot', labels)
    assert before[labels[24]] is None
    after = recolor(project, 'snapshot', labels, labels[24], 'teal')
    assert after == {**before, labels[2]: None, labels[24]: 'teal'}
    assert sorted(hue for hue in after.values() if hue) == sorted(COLORS)


def test_a_new_colour_moves_the_case_that_had_it_alone(pathway):
    project = pathway({'colors.yaml': 'generator: {solar: yellow, wind: teal, gas: orange}'})
    cases = lambda: Palette(Project(project.root), project.root / 'runs').given['scenario']  # noqa: E731
    before = cases()
    recolor(project, 'generator', TECHS, 'wind', 'pink')
    assert before['base'] == 'pink' and cases() == before | {'base': 'teal'}, 'and not every one after it'


def test_the_other_end_of_a_line_is_the_dimension(dispatch):
    model = dispatch({}).root.joinpath('spec.yaml').read_text()
    alias = model.replace('site: {dtype: str}', 'site: {dtype: str}\n          to_site: {alias: site}')
    project = dispatch({'spec.yaml': alias})
    assert recolor(project, 'to_site', ['north', 'south'], 'south', 'red') == {'north': 'blue', 'south': 'red'}
    assert text(project) == 'site: {north: blue, south: red}\n'
    write(project.root, {'colors.yaml': 'to_site: {south: pink}\n'})
    recolor(Project(project.root), 'to_site', ['north', 'south'], 'south', 'green')
    assert text(project) == 'to_site: {south: green, north: blue}\n', 'unless the file has some for it alone'


@pytest.mark.parametrize(
    'label',
    ['NO', '2030', '1.5', '12:30', '010', 'a: b', 'x, {y}', "it's", '#1', '2030-01-01', '2030-02-30', '@home', '{', ''],
)
def test_any_label_can_be_a_key(pathway, label: str):
    project = pathway({'colors.yaml': None})
    assert recolor(project, 'source', [label, 'other'], label, 'red') == {label: 'red', 'other': 'orange'}


def test_a_label_that_only_an_older_run_has_cannot_be_in_the_file(dispatch):
    project = ask(dispatch({}).root, impossible=None)
    runs = project.root / 'runs'
    solve(project, None, runs=runs)
    units = (project.root / 'data' / 'units.csv').read_text().replace('coal', 'sun')
    project = write(project.root, {'data/units.csv': units})
    tile = Tile(title='t', show='p', mark='bar', x='scenario', color='unit', over={'time': 'sum'})
    found = dashboards.draw(Warehouse(project, runs), tile)
    assert found['colored_by'] == {'gas': 'unit'} and 'coal' in dict(found['colors'])
    recolor(project, 'unit', ['gas', 'sun', 'coal'], 'gas', 'teal')
    assert text(project) == 'unit: {gas: teal, sun: orange}\n', 'check would say that there is no coal'
    assert check.check(Project(project.root), runs) == []
    write(project.root, {'colors.yaml': 'unit: {coal: pink}\n'})
    recolor(Project(project.root), 'unit', ['gas', 'sun', 'coal'], 'gas', 'teal')
    assert text(project) == 'unit: {coal: pink, gas: teal, sun: orange}\n', 'what somebody wrote stays'


def test_a_label_that_is_gone_by_the_time_of_the_click_is_refused(pathway):
    project = pathway({'colors.yaml': 'generator: {wind: blue}\n'})
    asked = saving.Recolored(column='generator', label='coal', color='red', chart='generator', shown={'coal': 'teal'})
    with pytest.raises(ProjectError, match="there is no 'coal'"):
        saving.color(project, project.root / 'runs', asked)
    assert text(project) == 'generator: {wind: blue}\n'


def test_a_colour_that_the_file_could_not_have_is_not_written(pathway):
    project = pathway({'colors.yaml': 'generator: {wind: blue}\n'})
    asked = saving.Recolored(column='generator', label='wind', color='red', chart='generator', shown={'gas': 'mauve'})
    with pytest.raises(ProjectError, match="'mauve' is no colour"):
        saving.color(project, project.root / 'runs', asked)
    assert text(project) == 'generator: {wind: blue}\n'


def test_a_case_that_is_gone_has_no_colour_to_change(pathway):
    project = pathway({'colors.yaml': None})
    palette = Palette(project, project.root / 'runs')
    assert palette.column_of('scenario', 'base') == 'scenario'
    assert palette.column_of('scenario', 'last_year') is None, 'check would say that there is no such case'


def test_the_case_of_an_imported_run_can_change(dispatch):
    project = ask(dispatch({}).root, impossible=None)
    runs = project.root / 'runs'
    solve(project, None, runs=runs)
    (run,) = {one.run.run for one in cases(project, runs).values()}
    shutil.copytree(runs / run, runs / 'theirs')
    assert Palette(project, runs).column_of('scenario', 'theirs base') == 'scenario'


def test_a_total_that_a_view_adds_to_a_dimension_can_change(pathway):
    view = "select generator, year, value from total union all select 'all', year, sum(value) from total group by all"
    project = pathway({'colors.yaml': None, 'views/totals.sql': view})
    assert recolor(project, 'generator', [*TECHS, 'all'], 'all', 'red')['all'] == 'red'
    assert check.check(Project(project.root), project.root / 'runs') == []


@pytest.mark.parametrize(
    ('file', 'asked', 'colors'),
    [
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}', {'column': 'generator', 'label': 'wind', 'color': 'teal'}, {'generator': {'solar': 'yellow', 'wind': 'teal', 'gas': 'blue'}}, id='every label of a dimension'),
        pytest.param('generator: greys', {'column': 'generator', 'label': 'wind', 'color': 'red'}, {'generator': {'solar': 'greys 0/3', 'wind': 'red', 'gas': 'greys 2/3'}}, id='its steps too'),
        pytest.param('source: {shed: pink, other: red}', {'column': 'source', 'label': 'shed', 'color': 'green'}, {'source': {'shed': 'green', 'other': 'red'}}, id='the names of what only a view has'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}', {'column': 'generator', 'label': 'wind', 'color': 'blue'}, {}, id='nothing that stays'),
    ],
)  # fmt: skip
def test_a_save_says_which_colours_are_others_now(pathway, file: str, asked: dict, colors: dict):
    project = pathway({'colors.yaml': file})
    asked = saving.Recolored(chart=asked['column'], shown={}, **asked)
    found = saving.color(project, project.root / 'runs', asked)
    assert {column: some for column, some in found.items() if column != 'scenario'} == colors


def test_a_save_says_the_names_in_a_dimension_of_very_many(regions):
    project = regions({})
    first = labels_of(project, 'snapshot')[0]
    asked = saving.Recolored(column='snapshot', label=first, color='red', chart='snapshot', shown={})
    assert saving.color(project, project.root / 'runs', asked) == {'snapshot': {first: 'red'}}


def test_grey_in_one_dimension_takes_it_from_none_in_another(pathway):
    project = pathway({'colors.yaml': 'generator: {solar: yellow, wind: grey, gas: teal}\n'})
    assert recolor(project, 'source', ['wind', 'winter'], 'winter', 'grey') == {'wind': 'grey', 'winter': 'grey'}
    assert text(project).startswith('generator: {solar: yellow, wind: grey, gas: teal}\n')


def test_a_step_of_a_scale_is_nothing_to_give_in_return(pathway):
    project = pathway({'colors.yaml': 'source: {shed: red}\n'})
    assert recolor(project, 'source', ['2035', 'shed'], '2035', 'red') == {'2035': 'red', 'shed': 'orange'}
    assert text(project) == 'year: {2035: red}\n', 'shed has one that is free, and the file says nothing of it'


def test_a_label_that_is_called_else_has_no_colour_to_change(pathway):
    palette = Palette(pathway({}), pathway({}).root / 'runs')
    assert palette.column_of('source', 'other') == 'source'
    assert palette.column_of('source', 'else') is None, 'it is the word for the scale of the others'


def test_two_labels_of_two_dimensions_change_places(pathway):
    project = pathway({'colors.yaml': 'generator: {solar: yellow, wind: blue, gas: teal}\nday: {winter: pink}\n'})
    assert recolor(project, 'source', ['wind', 'winter'], 'winter', 'blue') == {'wind': 'pink', 'winter': 'blue'}
    assert text(project).startswith('generator: {solar: yellow, wind: pink, gas: teal}\nday: {winter: blue')


def test_a_label_that_gives_its_colour_to_one_that_has_none_to_give_back(pathway):
    project = pathway({'colors.yaml': 'generator: {solar: yellow, wind: blue, gas: teal}\n'})
    palette = Palette(project, project.root / 'runs')
    said = palette.recolored('day', 'winter', 'blue', chart='source', shown={'wind': 'blue'})
    assert said['generator'] == {'solar': 'yellow', 'wind': 'orange', 'gas': 'teal'}, 'wind has one that is free'
    shown = {'wind': 'blue'} | {str(at): color for at, color in enumerate(COLORS)}
    said = palette.recolored('day', 'winter', 'blue', chart='source', shown=shown)
    assert said['generator']['wind'] == 'grey', 'or the one that winter had'


def test_a_label_gets_the_colour_of_one_that_the_file_does_not_name(pathway):
    project = pathway({'colors.yaml': 'generator: {solar: yellow, wind: blue, gas: teal}\n'})
    runs, labels = project.root / 'runs', ['wind', 'shed', 'gas']
    shed = Palette(project, runs).of('source', labels)['shed']
    found = recolor(project, 'source', labels, 'wind', shed)
    assert found['wind'] == shed != found['shed']
    assert text(project) == f'generator: {{solar: yellow, wind: {shed}, gas: teal}}\n', 'and shed has one that is free'


def test_a_label_whose_colour_is_taken_in_a_chart_gets_the_one_that_is_chosen_there(pathway):
    project = pathway({'colors.yaml': 'generator: {solar: yellow, wind: blue, gas: red}\nsource: {shed: blue}\n'})
    assert recolor(project, 'source', ['wind', 'shed', 'gas'], 'wind', 'red')['wind'] == 'red'


def test_two_labels_never_have_one_colour_after_somebody_else_has_changed_the_file(pathway):
    project = pathway({'colors.yaml': 'generator: {wind: orange}\nsource: {shed: pink, other: blue}\n'})
    seen = {'wind': 'blue', 'shed': 'pink', 'other': 'red'}
    asked = saving.Recolored(column='generator', label='wind', color='pink', chart='source', shown=seen)
    saving.color(project, project.root / 'runs', asked)
    assert yaml.safe_load(text(project))['source'] == {'other': 'blue'}, 'shed has one that is free'


@pytest.mark.parametrize('column', ['on', '2030', 'a: b'])
def test_any_column_can_be_a_key(pathway, column: str):
    project = pathway({'colors.yaml': None})
    assert recolor(project, column, ['a', 'b'], 'a', 'red') == {'a': 'red', 'b': 'orange'}
    assert recolor(Project(project.root), column, ['a', 'b'], 'a', 'pink') == {'a': 'pink', 'b': 'orange'}


def test_a_term_that_is_always_grey_cannot_change(dispatch):
    project = ask(dispatch({}).root, impossible=None)
    solve(project, None, runs=project.root / 'runs')
    warehouse = Warehouse(project, project.root / 'runs')
    terms = warehouse.terms('balance')
    (load,) = [one for one in terms if one.is_data]
    labelled = [replace(load, name=site, dim='site', label=site) for site in ('north', 'south')]
    assert warehouse.palette.columns_of_terms([*terms[:2], *labelled]) == {
        'coal': 'unit',
        'gas': 'unit',
        'south': 'site',
    }


def test_a_term_of_a_balance_has_the_colour_of_its_label_alone(dispatch):
    project = ask(dispatch({}).root, impossible=None)
    solve(project, None, runs=project.root / 'runs')
    warehouse = Warehouse(project, project.root / 'runs')
    terms = warehouse.terms('balance')
    assert warehouse.palette.columns_of_terms(terms) == {'coal': 'unit', 'gas': 'unit'}
    assert warehouse.palette.columns_of_terms([replace(one, label=None) for one in terms]) == {}, (
        'a variable that is called gas is not the gas of a dimension'
    )


@pytest.mark.parametrize(
    ('tile', 'columns'),
    [
        pytest.param({'show': 'p', 'mark': 'bar', 'x': 'scenario', 'color': 'unit', 'over': {'time': 'sum'}}, {'coal': 'unit', 'gas': 'unit'}, id='a dimension'),
        pytest.param({'show': 'terms.balance', 'mark': 'area', 'x': 'time', 'color': 'term', 'facet': 'scenario'}, {'coal': 'unit', 'gas': 'unit'}, id='a balance, but for the load'),
        pytest.param({'view': 'kinds', 'mark': 'bar', 'x': 'kind', 'y': 'mw', 'color': 'kind'}, {'coal': 'unit', 'gas': 'unit', 'all': 'kind'}, id='a view'),
        pytest.param({'show': 'p', 'mark': 'bar', 'x': 'unit', 'color': 'scenario', 'over': {'time': 'sum'}}, {'base': 'scenario', 'peak': 'scenario'}, id='the cases'),
        pytest.param({'show': 'p', 'mark': 'bar', 'x': 'unit', 'facet': 'scenario', 'over': {'time': 'sum'}}, {}, id='no colour'),
        pytest.param({'show': 'p', 'mark': 'cells', 'x': 'unit', 'y': 'scenario', 'over': {'time': 'sum'}}, {}, id='shades'),
    ],
)  # fmt: skip
def test_where_the_page_can_change_a_colour(dispatch, tile: dict, columns: dict[str, str]):
    view = "select unit as kind, sum(value) as mw from p group by all union all select 'all', sum(value) from p"
    project = ask(dispatch({'views/kinds.sql': view}).root, impossible=None)
    runs = project.root / 'runs'
    solve(project, None, runs=runs)
    assert dashboards.draw(Warehouse(project, runs), Tile(title='t', **tile)).get('colored_by') == columns


def test_the_page_saves_a_colour_and_sees_it_on_every_chart(dispatch):
    project = ask(dispatch({}).root, impossible=None)
    runs = project.root / 'runs'
    solve(project, None, runs=runs)
    tile = {'title': 't', 'show': 'p', 'mark': 'bar', 'x': 'scenario', 'color': 'unit', 'over': {'time': 'sum'}}
    with serving(project.root, runs) as client:
        drawn = lambda: client.post('/api/tile', json={'tile': tile}).json()  # noqa: E731
        before = drawn()
        assert client.get('/api/project').json()['colored'] == {}
        edit = {'column': before['colored_by']['gas'], 'label': 'gas', 'chart': 'unit', 'shown': dict(before['colors'])}
        saved = client.put('/api/colors', json=edit | {'color': 'red'})
        assert saved.status_code == 200 and saved.json()['digest'] is not None
        assert saved.json()['colors'] == {'unit': {'coal': 'blue', 'gas': 'red'}}, 'and nothing of what stays as it is'
        assert saved.json()['colored'] == {'unit': {'named': {'coal': 'blue', 'gas': 'red'}, 'scale': None}}
        assert dict(drawn()['colors']) == {'coal': 'blue', 'gas': 'red'}
        assert client.get('/api/project').json()['colored'] == {
            'unit': {'named': {'coal': 'blue', 'gas': 'red'}, 'scale': None}
        }
        refused = client.put('/api/colors', json=edit | {'color': 'mauve'})
        assert refused.status_code in (400, 422) and dict(drawn()['colors'])['gas'] == 'red'
        scaled = client.put('/api/scales', json={'column': 'unit', 'scale': 'viridis'})
        assert scaled.status_code == 200 and dict(drawn()['colors']) == {'coal': 'viridis 0/2', 'gas': 'viridis 1/2'}
        assert client.get('/api/project').json()['colored'] == {'unit': {'named': {}, 'scale': 'viridis'}}
        assert client.put('/api/scales', json={'column': 'unit', 'scale': 'viridi'}).status_code in (400, 422)
        assert client.put('/api/scales', json={'column': 'unit', 'scale': None}).json() == {
            'digest': None,
            'colors': {'unit': {'coal': 'blue', 'gas': 'orange'}},
            'colored': {},
        }
        assert drawn()['colors'] == before['colors']


def test_the_page_has_the_colours_and_the_scales_that_the_file_can_have():
    page = Path(__file__).parents[1] / 'page' / 'src'
    text = (page / 'colours.ts').read_text(encoding='utf-8')
    words = lambda start, end: re.findall(r"'([a-z0-9]+)'", text.partition(start)[2].partition(end)[0])  # noqa: E731
    assert words('HUES = [', ']') == [*HUES, GREY], 'all of them, in the order in which they are given out'
    turns = re.findall(r"'(\w* ?)'", text.partition('const COLORS = [')[2].partition(']')[0])
    assert tuple(f'{shade}{hue}' for shade in turns for hue in HUES) == COLORS, 'and their shades'
    assert words('SCALES = {', '\n}') == [*SCALES]
    drawn = re.findall(r'--(\w+): light-dark', (page / 'style.css').read_text(encoding='utf-8'))
    assert {*HUES, GREY} <= {*drawn}, 'each for a light and for a dark page'
    told = (page.parents[1] / 'docs' / 'dashboards.md').read_text(encoding='utf-8')
    assert not [name for name in (*HUES, GREY, DISTINCT, *SCALES) if f'`{name}`' not in told], 'the docs have each'


def test_a_colour_is_a_commit_in_a_draft(home, tmp_path: Path):
    runs = home.root / 'runs'
    with serving(home.root, runs) as client:
        name = client.post('/api/drafts', json={'name': 'red', 'about': '', 'along': False, 'task': ''}).json()['name']
        edit = {'column': 'unit', 'label': 'gas', 'color': 'red', 'chart': 'unit', 'shown': {}}
        assert client.put(f'/drafts/{name}/api/colors', json=edit).status_code == 200
        (draft,) = client.get('/api/drafts').json()['drafts']
    assert [one['message'] for one in draft['commits']] == ['Add colors.yaml']
    assert git(Path(draft['path']), 'show', 'HEAD:./colors.yaml') == 'unit: {coal: blue, gas: red}'
    assert not (home.root / 'colors.yaml').exists(), 'the project has none'
