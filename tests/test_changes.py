"""A change is its files and the cases it reaches."""

from pathlib import Path

import pytest
from conftest import ask, git, only

from workbench import Project, changes, run


@pytest.fixture
def committed(pathway) -> Path:
    """The pathway project in a folder of a repository of its own, all of it committed."""
    root = pathway({}).root
    git(root.parent, 'init', '-b', 'main')
    git(root.parent, 'add', 'pathway')
    git(root.parent, 'commit', '-m', 'start')
    return root


def test_nothing_changed(committed, tmp_path: Path):
    found = changes.read(Project(committed), tmp_path / 'runs')
    assert (found['files'], found['cases'], found['branch']) == ([], [], False)


def test_a_folder_outside_git_has_no_changes_to_tell(pathway, tmp_path: Path):
    assert changes.read(pathway({}), tmp_path / 'runs') is None


def test_a_number_that_one_scenario_has_reaches_it_alone(committed, tmp_path: Path):
    runs = tmp_path / 'runs'
    before, _ = run(Project(committed), only('cheap_solar'), runs=runs)
    ask(committed, cheap_solar={'solar_cost': 0.5}, new={'solar_cost': 0.9}, high_demand=None)
    found = changes.read(Project(committed), runs)
    assert [(file['path'], file['state']) for file in found['files']] == [('data/scenario.csv', 'changed')]
    assert '+3,cheap_solar,reference,0.5,none' in found['files'][0]['diff']
    states = {one['case']: one for one in found['cases']}
    assert {name: one['state'] for name, one in states.items()} == {
        'cheap_solar': 'changed', 'new': 'added', 'high_demand': 'removed',
    }  # fmt: skip
    assert states['cheap_solar']['before'] == {'run': f'{before.run}/cheap_solar'}
    assert states['cheap_solar']['now'] == {'run': None}, 'nobody has solved it yet'
    now, _ = run(Project(committed), only('cheap_solar'), runs=runs)
    found = changes.read(Project(committed), runs)
    assert found['cases'][0]['now'] == {'run': f'{now.run}/cheap_solar'}, 'the run that answers it is the one it names'


def test_what_only_draws_reaches_no_case(committed, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """And no binding runs to find that out, which would take a second."""
    monkeypatch.setattr(changes, 'named', None)
    (committed / 'views' / 'headline.sql').write_text('select scenario from cases')
    found = changes.read(Project(committed), tmp_path / 'runs')
    assert ([file['path'] for file in found['files']], found['cases']) == (['views/headline.sql'], [])


def test_a_model_that_no_longer_loads_says_why(committed, tmp_path: Path):
    before, _ = run(Project(committed), only('base'), runs=tmp_path / 'runs')
    (committed / 'bindings' / 'cap.sql').unlink()
    found = changes.read(Project(committed), tmp_path / 'runs')['cases']
    assert {one['now']['problems'][0] for one in found} == {
        "bindings/cap.sql does not exist, and model.yaml declares 'cap'"
    }
    assert next(one['before'] for one in found if one['case'] == 'base') == {'run': f'{before.run}/base'}


def test_a_branch_is_compared_with_where_it_left_main(committed, tmp_path: Path):
    git(committed, 'checkout', '-b', 'mine')
    ask(committed, new={'solar_cost': 0.9})
    git(committed, 'add', '.')
    git(committed, 'commit', '-m', 'one more')
    project = Project(committed)
    assert changes.read(project, tmp_path / 'runs')['files'] == [], 'all of it is committed'
    found = changes.read(project, tmp_path / 'runs', 'main')
    assert ([file['path'] for file in found['files']], found['branch']) == (['data/scenario.csv'], True)
