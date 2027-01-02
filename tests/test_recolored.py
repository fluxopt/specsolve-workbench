"""A click in a legend gives a label another colour in ``colors.yaml``, and no other label a new one that nobody asked for."""

import re
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import ask, git, serving, solve, write

from workbench import Project, ProjectError, check, dashboards, saving
from workbench.palette import Palette
from workbench.project import COLORS, Tile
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
        pytest.param('# ours\ngenerator: {wind: pink}\n', 'generator', 'wind', None, '# ours\n{}\n', id='unless it has a comment'),
        pytest.param('year: {2030: blue, 2045: red}\n', 'year', '2045', 'blue', 'year: {2030: red, 2045: blue', id='a number stays one'),
    ],
)  # fmt: skip
def test_what_the_file_says(pathway, before: str | None, chart: str, label: str, color: str | None, after: str | None):
    project = pathway({'colors.yaml': before})
    found = recolor(project, chart, TECHS if chart == 'generator' else ['2030', '2045'], label, color)
    assert (text(project) or '').startswith(after) if after else text(project) is None
    assert color is None or found[label] == color
    assert check.check(Project(project.root), project.root / 'runs') == []


@pytest.mark.parametrize(
    ('colors', 'label', 'color', 'after', 'said'),
    [
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}', 'wind', 'red', ['red', 'orange', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'red', 'gas': 'teal'}}, id='wind is the wind of the dimension'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}', 'shed', 'red', ['blue', 'red', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'blue', 'gas': 'teal'}, 'source': {'shed': 'red'}}, id='what a view alone has is in its column'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}', 'shed', 'blue', ['orange', 'blue', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'blue', 'gas': 'teal'}, 'source': {'shed': 'blue', 'wind': 'orange'}}, id='and swaps with one of a dimension in this column alone'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}\nsource: {shed: pink}', 'wind', 'pink', ['pink', 'blue', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'pink', 'gas': 'teal'}, 'source': {'shed': 'blue'}}, id='a column of its own gives way'),
        pytest.param('generator: {solar: yellow, wind: blue, gas: teal}\nsource: {wind: pink}', 'wind', 'red', ['red', 'orange', 'teal'], {'generator': {'solar': 'yellow', 'wind': 'blue', 'gas': 'teal'}, 'source': {'wind': 'red', 'shed': 'orange'}}, id='unless the file has it there'),
    ],
)  # fmt: skip
def test_a_label_in_a_column_of_a_view(pathway, colors: str, label: str, color: str, after: list[str], said: dict):
    project = pathway({'colors.yaml': colors})
    assert list(recolor(project, 'source', ['wind', 'shed', 'gas'], label, color).values()) == after
    assert Project(project.root).colors.root == said


def test_a_colour_for_a_grey_label_makes_another_one_grey(regions):
    project = regions({'colors.yaml': None})
    labels = labels_of(project, 'bus')
    before = Palette(project, project.root / 'runs').of('bus', labels)
    after = recolor(project, 'bus', labels, labels[9], 'teal')
    assert after == {**before, labels[2]: None, labels[9]: 'teal'}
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
    'label', ['NO', '2030', '1.5', 'a: b', 'x, {y}', "it's", '#1', '2030-01-01', '2030-02-30', '@home', '{', '']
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


def test_two_labels_of_two_dimensions_change_places(pathway):
    project = pathway({'colors.yaml': 'generator: {solar: yellow, wind: blue, gas: teal}\nday: {winter: pink}\n'})
    assert recolor(project, 'source', ['wind', 'winter'], 'winter', 'blue') == {'wind': 'pink', 'winter': 'blue'}
    assert text(project).startswith('generator: {solar: yellow, wind: pink, gas: teal}\nday: {winter: blue')


def test_a_dimension_loses_no_colour_to_a_label_that_has_none(pathway):
    project = pathway({'colors.yaml': 'generator: {solar: yellow, wind: blue, gas: teal}\n'})
    palette = Palette(project, project.root / 'runs')
    said = palette.recolored('day', 'winter', 'blue', chart='source', shown={'wind': 'blue'})
    assert 'generator' not in said, 'there is no colour to give wind in return'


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
    assert Project(project.root).colors.root['source'] == {'other': 'blue'}, 'shed has one that is free'


def test_any_column_can_be_a_key(pathway):
    project = pathway({'colors.yaml': None})
    assert recolor(project, 'on', ['a', 'b'], 'a', 'red') == {'a': 'red', 'b': 'orange'}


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
        assert client.get('/api/project').json()['colored'] == []
        edit = {'column': before['colored_by']['gas'], 'label': 'gas', 'chart': 'unit', 'shown': dict(before['colors'])}
        saved = client.put('/api/colors', json=edit | {'color': 'red'})
        assert saved.status_code == 200 and saved.json()['digest'] is not None
        assert dict(drawn()['colors']) == {'coal': 'blue', 'gas': 'red'}
        assert client.get('/api/project').json()['colored'] == ['unit']
        refused = client.put('/api/colors', json=edit | {'color': 'mauve'})
        assert refused.status_code in (400, 422) and dict(drawn()['colors'])['gas'] == 'red'
        assert client.put('/api/colors', json=edit | {'color': None}).json() == {'digest': None}
        assert drawn()['colors'] == before['colors']


def test_the_page_offers_the_colours_that_the_file_can_have():
    page = Path(__file__).parents[1] / 'page' / 'src'
    (offered,) = re.findall(r'HUES = \[(.*)\]', (page / 'api.ts').read_text(encoding='utf-8'))
    assert re.findall(r"'(\w+)'", offered) == [*COLORS], 'all of them, in the order in which they are given out'
    drawn = re.findall(r'--(\w+): light-dark', (page / 'style.css').read_text(encoding='utf-8'))
    assert {*COLORS} <= {*drawn}, 'each for a light and for a dark page'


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
