"""What the page writes is a file a person would have written, and nothing but the change."""

import difflib
from pathlib import Path

import pytest

from workbench import Project, ProjectError, saving
from workbench.check import check
from workbench.project import Place, Solving, Tile
from workbench.runs import own_cases

DASHBOARD = """\
# What the dashboard meeting looks at.
title: Mine
filters: {scenario: many}   # every case that is ticked
tiles:
  # The first question anyone asks.
  - {title: Cost, view: headline, mark: bar, x: cost, y: scenario}

  - title: Emissions   # tonnes
    show: emissions
    mark: line
    x: year
    color: scenario
"""
NEW = Tile(title='Winter: noon', show='p', mark='bar', x='generator', facet='scenario',
           at={'year': 2045, 'day': 'winter', 'hour': 12})  # fmt: skip


@pytest.fixture
def mine(pathway) -> Path:
    return pathway({'dashboards/mine.yaml': DASHBOARD}).root


def save(root: Path, tiles, *, title: str = 'Mine', name: str = 'mine', digest: str | None = 'read', **more) -> None:
    project = Project(root)
    digest = saving.digest(project, f'dashboards/{name}.yaml') if digest == 'read' else digest
    saving.dashboard(project, name, saving.SavedDashboard(digest=digest, title=title, tiles=tiles, **more))


def kept(root: Path) -> list[saving.SavedTile]:
    return [saving.SavedTile(was=at, tile=tile) for at, tile in enumerate(Project(root).dashboards['mine'].tiles)]


def changed(root: Path) -> list[str]:
    now = (root / 'dashboards' / 'mine.yaml').read_text()
    return [line for line in difflib.ndiff(DASHBOARD.splitlines(), now.splitlines()) if line[0] in '+-']


def test_a_dashboard_saved_as_it_was_is_the_same_file(mine):
    save(mine, kept(mine))
    assert (mine / 'dashboards' / 'mine.yaml').read_text() == DASHBOARD


def test_a_new_tile_is_all_that_changes(mine):
    save(mine, [*kept(mine), saving.SavedTile(tile=NEW)])
    assert changed(mine) == [
        "+   - title: 'Winter: noon'",
        '+     show: p',
        '+     mark: bar',
        '+     x: generator',
        '+     facet: scenario',
        '+     at: {year: 2045, day: winter, hour: 12}',
    ], 'one key a line, and the comments stay'
    assert Project(mine).dashboards['mine'].tiles[-1] == NEW


def test_a_renamed_tile_keeps_its_comment(mine):
    cost, emissions = kept(mine)
    renamed = emissions.tile.model_copy(update={'title': 'CO2'})
    save(mine, [cost, saving.SavedTile(was=1, tile=renamed)])
    assert {line.split('#')[0].rstrip() for line in changed(mine)} == {'-   - title: Emissions', '+   - title: CO2'}
    assert '# tonnes' in (mine / 'dashboards' / 'mine.yaml').read_text()


def test_tiles_trade_places_and_one_goes(mine):
    cost, emissions = kept(mine)
    save(mine, [emissions, cost])
    assert [tile.title for tile in Project(mine).dashboards['mine'].tiles] == ['Emissions', 'Cost']
    save(mine, kept(mine)[:1])
    assert [tile.title for tile in Project(mine).dashboards['mine'].tiles] == ['Emissions']


def test_a_key_a_tile_no_longer_needs_goes(mine):
    cost, _ = kept(mine)
    save(mine, [cost, saving.SavedTile(was=1, tile=Tile(title='Emissions', show='emissions', mark='table'))])
    assert Project(mine).dashboards['mine'].tiles[1] == Tile(title='Emissions', show='emissions')


def test_a_tile_that_is_moved_or_made_larger_changes_a_line_of_its_own(mine):
    cost, emissions = kept(mine)
    save(
        mine, [cost, saving.SavedTile(was=1, tile=emissions.tile.model_copy(update={'place': Place(left=2, height=9)}))]
    )
    assert changed(mine) == ['+     place: {left: 2, height: 9}'], 'only what is said of its place is written'
    save(mine, [cost, emissions])
    assert changed(mine) == [], 'where it was before, the line is gone'


def test_an_axis_and_an_order_are_written_as_somebody_would(mine):
    cost, emissions = kept(mine)
    look = {'mark': 'grouped', 'axis': [None, 40_000], 'order': 'size'}
    save(mine, [cost, saving.SavedTile(was=1, tile=emissions.tile.model_copy(update=look))])
    assert changed(mine)[-2:] == ['+     axis: [null, 40000]', '+     order: size']
    assert kept(mine)[1].tile.axis == [None, 40_000]


LINED = """\
title: Mine
tiles:
  - title: What runs
    show: p
    mark: area
    x: hour
    color: generator
    at: {scenario: base, year: 2045, day: winter}
    lines: [load, {show: load, title: highest, over: {hour: max}}]   # what it has to meet
"""


def test_the_lines_of_a_tile_stay_as_they_were_written(mine):
    """The page has nothing to make one with, so whatever it saves, it must not lose or rewrite one."""
    file = mine / 'dashboards' / 'mine.yaml'
    file.write_text(LINED)
    (tile,) = Project(mine).dashboards['mine'].tiles
    save(mine, [saving.SavedTile(was=0, tile=Tile.model_validate(tile.model_dump(mode='json')))])
    assert file.read_text() == LINED
    save(mine, [saving.SavedTile(was=0, tile=tile.model_copy(update={'title': 'Winter'}))])
    assert file.read_text() == LINED.replace('What runs', 'Winter')
    save(mine, [saving.SavedTile(was=0, tile=tile), saving.SavedTile(tile=tile)])
    written = Project(mine).dashboards['mine'].tiles
    assert [one.lines for one in written] == [tile.lines, tile.lines], 'a copy has them too'
    save(mine, [saving.SavedTile(was=0, tile=tile.model_copy(update={'lines': []}))])
    assert 'lines' not in file.read_text()


def test_a_duration_curve_is_written_in_a_line(mine):
    curve = Tile(title='Load', show='load', mark='line', duration=['hour', 'day'], color='scenario', at={'year': 2030})
    save(mine, [*kept(mine), saving.SavedTile(tile=curve)])
    assert '+     duration: [hour, day]' in changed(mine)
    assert kept(mine)[-1].tile == curve


WRITTEN = [
    pytest.param('One line', '+   - text: One line', id='one line'),
    pytest.param('# Why\n\nA *cap* binds: 10 t.\n- so what\n', '+   - text: |', id='several lines'),
    pytest.param('  ahead\nand not\n\n\n', None, id='a line that starts with spaces'),
    pytest.param('ends in spaces  \nand a tab\t\n', None, id='spaces at the end of a line'),
    pytest.param('- {a: 1}\n# no comment', None, id='what looks like YAML'),
]


@pytest.mark.parametrize(('text', 'line'), WRITTEN)
def test_a_text_is_read_back_as_it_was_typed(mine, text: str, line: str | None):
    save(mine, [*kept(mine), saving.SavedTile(tile=Tile(text=text))])
    assert kept(mine)[-1].tile == Tile(text=text)
    assert line is None or line in changed(mine), 'as somebody would write it'
    again = saving.SavedTile(was=2, tile=Tile(text=f'More.\n{text}'))
    save(mine, [*kept(mine)[:2], again])
    assert kept(mine)[-1].tile == again.tile


DATED = Tile(title='2030-06-01', show='load', mark='line', x='snapshot', every={'snapshot': 'day'}, over={'snapshot': 'max'},
             range={'snapshot': ['2030-06-01', '2030-06-30T12:00:00']}, at={'bus': '2030-99-99'})  # fmt: skip


@pytest.mark.parametrize('label', ['NO', 'on', 'yes', '12:30', '010', '1e3', '2030', 'true', 'null', 2030, 1.5, True])
def test_a_label_is_read_back_as_what_it_was(mine, label):
    """``NO`` came back as false, and ``12:30`` as 750."""
    tile = NEW.model_copy(update={'at': {'generator': label, 'hour': [label]}})
    save(mine, [saving.SavedTile(tile=tile)])
    at = Project(mine).dashboards['mine'].tiles[0].at
    assert at == tile.at
    assert type(at['generator']) is type(label), '1 is no True'


def test_a_country_that_somebody_has_written_is_a_text(mine):
    file = mine / 'dashboards' / 'mine.yaml'
    file.write_text(DASHBOARD + '    at: {country: NO}\n')
    assert Project(mine).dashboards['mine'].tiles[1].at == {'country': 'NO'}


def test_a_key_that_is_there_twice_is_refused_without_advice_for_a_programmer(mine):
    (mine / 'dashboards' / 'mine.yaml').write_text(DASHBOARD + '    show: capex\n')
    with pytest.raises(ProjectError, match=r'mine\.yaml is not YAML') as refused:
        _ = Project(mine).dashboards
    assert 'duplicate key "show"' in str(refused.value)
    assert 'suppress' not in str(refused.value), 'how ruamel is told to take it is of no use to who wrote the file'


def test_a_date_is_written_without_quotes(mine):
    save(mine, [*kept(mine), saving.SavedTile(tile=DATED)])
    assert changed(mine) == [
        "+   - title: '2030-06-01'",
        '+     show: load',
        '+     mark: line',
        '+     x: snapshot',
        "+     at: {bus: '2030-99-99'}",
        '+     range: {snapshot: [2030-06-01, 2030-06-30 12:00:00]}',
        '+     every: {snapshot: day}',
        '+     over: {snapshot: max}',
    ], 'the keys come in the order of the fields, and what is no date of a dimension stays text'
    assert kept(mine)[-1].tile == DATED, 'the file is read back as what was saved'


@pytest.mark.parametrize(
    'dates', ['[2030-06-01, 2030-06-30]', '[\'2030-06-01\', "2030-06-30"]'], ids=['plain', 'quoted']
)
def test_a_date_stays_as_it_was_written(mine, dates: str):
    file = mine / 'dashboards' / 'mine.yaml'
    before = f'{DASHBOARD}    range: {{snapshot: {dates}}}\n'
    file.write_text(before)
    save(mine, kept(mine))
    assert file.read_text() == before


def shown(root: Path, tiles, *, name: str = 'mine', title: str = 'Mine') -> dict:
    """The text of *tiles*, which is that of the file once they are saved."""
    project = Project(root)
    dashboard = saving.SavedDashboard(
        digest=saving.digest(project, f'dashboards/{name}.yaml'), title=title, tiles=tiles
    )
    return saving.tile_texts(project, name, dashboard)


def test_the_text_of_a_tile_is_what_the_file_has_with_its_comments(mine):
    found = shown(mine, kept(mine))
    assert (found['there'], found['saved']) == (True, True)
    cost, emissions = found['tiles']
    assert cost == {
        'line': 5,
        'text': '  # The first question anyone asks.\n'
        '  - {title: Cost, view: headline, mark: bar, x: cost, y: scenario}',
    }
    assert (emissions['line'], emissions['text']) == (8, DASHBOARD[DASHBOARD.index('  - title: Emissions') :].rstrip())


def test_the_text_of_a_changed_tile_is_what_a_save_writes(mine):
    cost, emissions = kept(mine)
    tiles = [saving.SavedTile(tile=NEW), emissions, cost]
    found = shown(mine, tiles)
    assert (mine / 'dashboards' / 'mine.yaml').read_text() == DASHBOARD, 'nothing is written'
    assert (found['there'], found['saved']) == (True, False)
    save(mine, tiles)
    lines = (mine / 'dashboards' / 'mine.yaml').read_text().splitlines()
    for tile in found['tiles']:
        text = tile['text'].splitlines()
        assert lines[tile['line'] - 1 :][: len(text)] == text
    assert [tile['text'].count('title: ') for tile in found['tiles']] == [1, 1, 1]
    with pytest.raises(ProjectError, match='has changed since'):
        saving.tile_texts(Project(mine), 'mine', saving.SavedDashboard(digest='another', title='Mine', tiles=tiles))


@pytest.mark.parametrize(
    ('text', 'lines'),
    [
        pytest.param('title: M\ntiles:\n- text: a\n# of b\n- text: b\n# of the filters\nfilters: {}\n', [(3, '- text: a'), (4, '# of b\n- text: b')], id='no indent, and a key after'),
        pytest.param('title: M\ntiles:\n  -\n    text: a\n    # inside\n\n  - text: b\n# the end\n', [(3, '  -\n    text: a\n    # inside'), (7, '  - text: b')], id='a dash alone'),
        pytest.param('title: M\ntiles: [{text: a},\n  {text: b}]\n', [(2, 'tiles: [{text: a},'), (3, '  {text: b}]')], id='in brackets'),
        pytest.param('title: M\ntiles: [{text: a}, {text: b}]\n', [(2, 'tiles: [{text: a}, {text: b}]')] * 2, id='on one line'),
        pytest.param('title: M\ntiles:\n  - text: |\n      # a heading\n\n      and more\n  - text: b\n', [(3, '  - text: |\n      # a heading\n\n      and more'), (7, '  - text: b')], id='a text of its own lines'),
    ],
)  # fmt: skip
def test_the_text_of_a_tile_is_found_however_a_file_is_written(mine, text: str, lines: list):
    (mine / 'dashboards' / 'mine.yaml').write_text(text)
    assert [(one['line'], one['text']) for one in shown(mine, kept(mine), title='M')['tiles']] == lines


def test_a_new_dashboard_is_a_new_file(mine):
    save(mine, [saving.SavedTile(tile=NEW)], name='winter', title='Winter', digest=None, filters={'scenario': 'many'})
    found = Project(mine).dashboards['winter']
    assert (found.title, found.filters, found.tiles) == ('Winter', {'scenario': 'many'}, [NEW])


def test_the_overview_of_a_project_without_one_becomes_a_file_once_it_is_changed(dispatch):
    root = dispatch({'dashboards/overview.yaml': None}).root
    given = Project(root).dashboards['overview']
    assert saving.digest(Project(root), 'dashboards/overview.yaml') is None, 'there is no file yet'
    tiles = [saving.SavedTile(was=at, tile=tile) for at, tile in enumerate(given.tiles)]
    found = shown(root, tiles, name='overview')
    assert (found['there'], found['saved']) == (False, False)
    assert found['tiles'][0]['text'] == '  - title: Key figures\n    summary: figures'
    save(root, tiles[::-1], name='overview', title='Ours', digest=None, filters=given.filters)
    assert (root / 'dashboards' / 'overview.yaml').read_text().startswith('title: Ours\nfilters: {run: many}\n')
    assert Project(root).dashboards['overview'].tiles == given.tiles[::-1]


@pytest.mark.parametrize(
    ('asked', 'message'),
    [
        pytest.param({'digest': 'old'}, 'has changed since this page read it', id='a file edited in between'),
        pytest.param({'digest': None}, 'exists already', id='a new dashboard over an old one'),
        pytest.param({'name': 'gone', 'digest': 'old'}, 'is not there any more', id='a file deleted in between'),
        pytest.param({'name': '../project', 'digest': None}, 'cannot be the name of a file', id='a path for a name'),
        pytest.param({'tiles': []}, 'at least 1 item', id='a dashboard of nothing'),
        pytest.param({'name': 'new', 'digest': None, 'filters': {'year': 'some'}}, "'one' or 'many'", id='a filter there is none of'),
    ],
)  # fmt: skip
def test_what_is_refused_leaves_every_file_as_it_was(mine, asked: dict, message: str):
    before = {file: file.read_bytes() for file in mine.rglob('*') if file.is_file()}
    with pytest.raises(ProjectError, match=message):
        save(mine, asked.pop('tiles', kept(mine)), **asked)
    assert {file: file.read_bytes() for file in mine.rglob('*') if file.is_file()} == before


def rewrite(root: Path, text: str, digest: str | None = 'read', file: str = 'spec.yaml') -> None:
    project = Project(root)
    digest = saving.digest(project, file) if digest == 'read' else digest
    saving.write(project, file, saving.Text(digest=digest, text=text))


def test_a_model_is_written_as_it_was_typed(mine):
    before = (mine / 'spec.yaml').read_text()
    typed = before.replace('p <= total * avail', 'p <= 0.9 * total * avail   # an outage').rstrip()
    rewrite(mine, typed)
    assert (mine / 'spec.yaml').read_text() == typed + '\n', 'every comment and space, and a last line that ends'
    assert '0.9' in str(Project(mine).spec.constraints['capacity'].expression)


def test_the_colours_are_written_as_they_were_typed_once_they_can_be_read(mine):
    typed = "# ours\ngenerator: {wind: '#1F5FA8', else: greys}  # the sea\n"
    rewrite(mine, typed, file='colors.yaml')
    assert (mine / 'colors.yaml').read_text() == typed
    with pytest.raises(ProjectError, match=r"^colors\.yaml: generator\.wind: 'blu' is no colour"):
        rewrite(mine, 'generator: {wind: blu}', file='colors.yaml')
    assert (mine / 'colors.yaml').read_text() == typed


@pytest.mark.parametrize(
    ('change', 'digest', 'message'),
    [
        pytest.param(
            ('p <= total * avail', 'p <= totl * avail'), 'read', "spec.yaml: Constraint 'capacity':", id='no such name'
        ),
        pytest.param(('version: 0', 'version: ['), 'read', 'spec.yaml: this is not YAML:', id='no YAML'),
        pytest.param(('version: 0', 'version: 0'), 'other', 'spec.yaml has changed since', id='another file by now'),
        pytest.param(('version: 0', 'version: 0'), None, 'spec.yaml has changed since', id='a file by now'),
    ],
)
def test_a_model_that_is_refused_leaves_the_file_alone(mine, change: tuple, digest: str | None, message: str):
    before = (mine / 'spec.yaml').read_text()
    assert change[0] in before, 'the text that is changed is there'
    with pytest.raises(ProjectError) as refused:
        rewrite(mine, before.replace(*change), digest)
    assert message in str(refused.value)
    assert (mine / 'spec.yaml').read_text() == before


def resolved(root: Path, **arguments) -> None:
    project = Project(root)
    now = project.solving.model_dump() | arguments
    saving.arguments(project, saving.Arguments(digest=saving.digest(project, 'solve.yaml'), arguments=now))


def test_an_argument_is_all_that_changes(mine):
    before = (mine / 'solve.yaml').read_text()
    resolved(mine)
    assert (mine / 'solve.yaml').read_text() == before, 'what says so already stays as it is'
    resolved(mine, start=None, solver_options={'time_limit': 60})
    assert (mine / 'solve.yaml').read_text() == before + 'solver_options: {time_limit: 60}\nstart:\n', 'comments too'
    resolved(mine, start='previous', solver_options=None)
    assert (mine / 'solve.yaml').read_text() == before, 'what specsolve does by default is not said'


def test_a_model_is_solved_in_windows_and_as_one_again(dispatch):
    root = dispatch({}).root
    window = {'each': 'window', 'dim': 'time', 'horizon': 1, 'lookahead': 0}
    resolved(root, over=window)
    assert (root / 'solve.yaml').read_text() == 'over: {each: window, dim: time, horizon: 1, lookahead: 0}\n'
    resolved(root, over=window | {'horizon': [1, 1]})
    assert Project(root).solving.over['horizon'] == [1, 1]
    resolved(root, over=None)
    assert Project(root).solving == Solving()


@pytest.mark.parametrize(
    ('over', 'message'),
    [
        pytest.param({'each': 'window', 'dim': 'time', 'horizon': 0, 'lookahead': 0}, 'solve.yaml: over: every window must keep at least one label', id='no axis'),
        pytest.param({'each': 'window', 'dim': 'unit', 'horizon': 1, 'lookahead': 0}, "solve.yaml: over: each: window cannot cut 'unit'", id='one that does not fit the model'),
    ],
)  # fmt: skip
def test_an_axis_that_is_refused_is_not_written(dispatch, over: dict, message: str):
    root = dispatch({}).root
    with pytest.raises(ProjectError) as refused:
        resolved(root, over=over)
    assert message in str(refused.value)
    assert not (root / 'solve.yaml').exists()


def test_a_path_is_no_model(mine):
    """mathspec reads a text of one line as the path of a file."""
    with pytest.raises(ProjectError, match='not a mapping of sections'):
        rewrite(mine, str(mine / 'spec.yaml'))


def test_a_model_may_leave_the_rest_of_the_project_behind(mine):
    """A change of a name goes through every file that has it, and the model is the first."""
    before = (mine / 'spec.yaml').read_text()
    rewrite(mine, before.replace('emissions', 'co2'))
    assert any('emissions' in problem for problem in check(Project(mine), mine / 'runs')), (
        'the files that still have the old name'
    )


def test_a_table_is_written_as_it_was_typed(mine):
    before = (mine / 'data' / 'scenario.csv').read_text()
    rewrite(mine, before + '6,mine,high,0.6,none', file='data/scenario.csv')
    assert (mine / 'data' / 'scenario.csv').read_text() == before + '6,mine,high,0.6,none\n'
    assert list(own_cases(Project(mine)))[-1] == 'mine', 'and is one more scenario'


@pytest.mark.parametrize(
    ('file', 'text', 'message'),
    [
        pytest.param('data/scenario.csv', 'position,scenario\n1,base,2\n', 'data/scenario.csv: line 2 has 3 cells, and the first has 2', id='a cell too many'),
        pytest.param('data/scenario.csv', '', 'data/scenario.csv: the first line has to name the columns, and it is empty', id='nothing'),
        pytest.param('solve.yaml', 'solvers: {}', 'solve.yaml: solvers: Extra inputs are not permitted', id='no such key'),
        pytest.param('data/new.csv', 'a\n1\n', "'data/new.csv' is no file to write here", id='no such file'),
        pytest.param('../secret.csv', 'a\n1\n', "'../secret.csv' is no file to write here", id='a file elsewhere'),
        pytest.param('sources/avail.py', 'import os', "'sources/avail.py' is no file to write here", id='a program'),
    ],
)  # fmt: skip
def test_a_file_that_is_refused_is_left_alone(mine, file: str, text: str, message: str):
    before = {one: one.read_bytes() for one in mine.rglob('*') if one.is_file()}
    with pytest.raises(ProjectError) as refused:
        rewrite(mine, text, file=file)
    assert message in str(refused.value)
    assert {one: one.read_bytes() for one in mine.rglob('*') if one.is_file()} == before
