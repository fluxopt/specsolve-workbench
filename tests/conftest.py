import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import polars as pl
import pytest
import yaml
from fastapi.testclient import TestClient

from workbench import Project, solve
from workbench.runs import own_cases
from workbench.serve import create_app

PATHWAY = Path(__file__).parents[1] / 'projects' / 'pathway'
#: The key of every server that :func:`serving` starts, and the header with it.
KEY = 'open-sesame'
KNOWN = {'authorization': f'Bearer {KEY}'}

#: A project that is one solve rather than a sweep, over the types pathway has none of: a datetime, a mapping, parquet.
DISPATCH = {
    'dashboards/overview.yaml': 'compare: scenario\n',
    'data/scenario.csv': 'scenario,demand\nbase,1.0\nimpossible,2.0\npeak,1.4\n',
    'spec.yaml': """
        dimensions:
          scenario: {dtype: str}
          time: {dtype: datetime, ordered: true}
          unit: {dtype: str}
          site: {dtype: str}
        mappings:
          unit: {located: {dim: site}}
        parameters:
          cost: {dims: [unit]}
          size: {dims: [unit], dtype: int}
          load: {dims: [scenario, time]}
        variables:
          p: {dims: [scenario, time, unit], bounds: {lower: 0, upper: size}}
        constraints:
          balance: {dims: [scenario, time], expression: "sum(p, over=unit) == load"}
        objective: {sense: minimize, expression: sum(p * cost)}
        """,
    'data/units.csv': 'unit,site,cost,size\ncoal,north,20,50\ngas,south,45.5,80\n',
    'data/demand.csv': 'time,mw\n2030-01-01 01:00:00,90\n2030-01-01 00:00:00,40\n',
    'sources/scenario.sql': 'select scenario from raw.scenario order by scenario',
    'sources/time.sql': 'select time from raw.demand order by time',
    'sources/unit.sql': 'select unit from raw.units order by unit',
    'sources/site.sql': 'select distinct site from raw.units order by site',
    'sources/unit.located.sql': 'select unit, site as located from raw.units',
    'sources/cost.sql': 'select unit, cost as value from raw.units',
    'sources/size.sql': 'select unit, size as value from raw.units',
    'sources/load.sql': 'select scenario, time, mw * demand as value from raw.demand cross join raw.scenario',
}


def serving(*about: Any, **more: Any) -> TestClient:
    """The page's server over *about*, as ``create_app`` takes it, and who asks it with the key."""
    return TestClient(create_app(*about, key=KEY, **more), base_url='http://localhost', headers=KNOWN)


def added(sections: str) -> dict[str, str]:
    """The model of ``DISPATCH`` with what *sections* have more, as a file to write over it."""
    model = yaml.safe_load(DISPATCH['spec.yaml'])
    for section, entries in yaml.safe_load(sections).items():
        model.setdefault(section, {}).update(entries)
    return {'spec.yaml': yaml.safe_dump(model, sort_keys=False)}


def write(root: Path, files: dict[str, str | None]) -> Project:
    """The project at *root* with *files* written over it, a file given as ``None`` being removed."""
    for name, text in files.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            file.unlink(missing_ok=True)
        else:
            file.write_text(text, encoding='utf-8')
    return Project(root)


def ask(root: Path, **scenarios: dict[str, Any] | None) -> Project:
    """The project at *root* with what is given in the row of each of *scenarios*, a new one being the first otherwise, and one given as ``None`` gone."""
    file = root / 'data' / 'scenario.csv'
    rows = {row['scenario']: row for row in pl.read_csv(file).to_dicts()}
    first = next(iter(rows.values()))
    for name, given in scenarios.items():
        if given is None:
            del rows[name]
        else:
            last = {'position': len(rows) + 1} if 'position' in first else {}
            rows[name] = rows.get(name, first | {'scenario': name} | last) | given
    pl.DataFrame([*rows.values()], infer_schema_length=None, strict=False).write_csv(file)
    return Project(root)


def taken(archive: Path, root: Path) -> Project:
    """The project at *root* that has the spec and the sources of *archive*, as somebody copies them, and its axis."""
    shutil.copytree(archive / 'sources', root / 'sources')
    shutil.copy(archive / 'spec.yaml', root)
    axis = archive / 'axis.json'
    return write(root, {'solve.yaml': f'over: {axis.read_text()}'} if axis.is_file() else {})


def only(*scenarios: str) -> dict[str, list[str]]:
    """What selects these scenarios and no other."""
    return {'scenario': [*scenarios]}


def git(root: Path, *command: str) -> str:
    """What git prints in *root*, where it has to succeed."""
    who = ['-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false']
    done = subprocess.run(['git', *who, *command], cwd=root, check=True, capture_output=True, encoding='utf-8')
    return done.stdout.strip()


@pytest.fixture(autouse=True)
def machine(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder with the list of projects that were opened, which is not that of whoever runs the tests."""
    place = tmp_path_factory.mktemp('machine')
    monkeypatch.setenv('WORKBENCH_HOME', str(place))
    return place


@pytest.fixture
def pathway(tmp_path: Path) -> Callable[[dict[str, str | None]], Project]:
    """A copy of the pathway project, with some of its files changed."""
    shutil.copytree(PATHWAY, tmp_path / 'pathway', ignore=shutil.ignore_patterns('runs'))
    return lambda files: write(tmp_path / 'pathway', files)


@pytest.fixture
def regions(tmp_path: Path) -> Callable[[dict[str, str | None]], Project]:
    """A copy of the year in ten regions, with some of its files changed."""
    shutil.copytree(PATHWAY.parent / 'regions', tmp_path / 'regions', ignore=shutil.ignore_patterns('runs'))
    return lambda files: write(tmp_path / 'regions', files)


@pytest.fixture
def dispatch(tmp_path: Path) -> Callable[[dict[str, str | None]], Project]:
    """The dispatch project, with some of its files changed."""
    return lambda files: write(tmp_path / 'dispatch', DISPATCH | files)


@pytest.fixture
def home(dispatch, tmp_path: Path) -> Project:
    """The dispatch project, committed in a folder of a repository that has an ``origin``."""
    project = ask(dispatch({'../.gitignore': 'runs/\n*.secret\n'}).root, impossible=None)
    git(tmp_path, 'init', '--bare', '-b', 'main', 'origin.git')
    git(tmp_path, 'init', '-b', 'main')
    git(tmp_path, 'config', 'user.name', 'somebody')
    git(tmp_path, 'config', 'user.email', 'somebody@example.com')
    git(tmp_path, 'add', 'dispatch', '.gitignore')
    git(tmp_path, 'commit', '-m', 'start')
    git(tmp_path, 'remote', 'add', 'origin', str(tmp_path / 'origin.git'))
    git(tmp_path, 'push', 'origin', 'main')
    return project


#: What stands in for GitHub's ``gh``: it writes down what it was asked, and answers as GitHub does.
GH = """#!/bin/sh
printf '%s\\n' "$@" >> "$GH_LOG"
[ -f "$GH_LOG.fails" ] && { echo 'gh: Validation Failed (HTTP 422)' >&2; exit 1; }
case "$2" in
  *state=open*) if [ -f "$GH_LOG.there" ]; then echo '[{"html_url": "https://github.com/o/r/pull/7"}]'; else echo '[]'; fi ;;
  *) touch "$GH_LOG.there"; echo '{"html_url": "https://github.com/o/r/pull/7"}' ;;
esac
"""


#: What a test is marked with that asks something of the system which Windows has another way for, or none.
unix = pytest.mark.skipif(sys.platform == 'win32', reason='Windows has no such thing')


@pytest.fixture
def gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where what ``gh`` was asked is written down, a word a line."""
    if sys.platform == 'win32':
        pytest.skip('the stand-in for gh is a script of a Unix shell')
    (tmp_path / 'bin').mkdir()
    (tmp_path / 'bin' / 'gh').write_text(GH)
    (tmp_path / 'bin' / 'gh').chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path / "bin"}{os.pathsep}{os.environ["PATH"]}')
    monkeypatch.setenv('GH_LOG', str(tmp_path / 'gh.log'))
    return tmp_path / 'gh.log'


@pytest.fixture(scope='session')
def solved(tmp_path_factory: pytest.TempPathFactory) -> tuple[Project, Path]:
    """The pathway project as committed, with every scenario solved once for the whole session."""
    project, runs = Project(PATHWAY), tmp_path_factory.mktemp('runs')
    for select in own_cases(project).values():
        solve(project, select, runs=runs)
    return project, runs
