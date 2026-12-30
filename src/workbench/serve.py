"""The page's server: what the command line does, over HTTP.

It holds nothing of its own but the queue, the agents at work, and what it has
drawn for as long as the files behind it are the same. So an edited file shows
at once, and a run that was solved on the command line is there too. It writes
dashboards, new scenarios and the model into the project, as `saving` does, and
nothing else.

    /api/...                 the project
    /api/drafts/...          its drafts: start, commit, propose and drop one, and ask an agent to work in it
    /drafts/<name>/          the same page over a draft, and
    /drafts/<name>/api/...   what the page asks of a project, asked of the draft

Given a secret, it is the server of a team, as `team` has it: everybody has a
name, only drafts change the project, and the project follows its repository.
"""

from __future__ import annotations

import math
import threading
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict
from html import escape
from pathlib import Path
from typing import Annotated, Any, Literal

import mathspec
import polars as pl
import polars.selectors as cs
from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from specsolve.errors import SpecsolveError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Receive, Scope, Send

from workbench import changes, dashboards, drafts, effects, entries, git, places, redrawn, runs, saving, sql, team
from workbench.agents import Agents
from workbench.check import check
from workbench.drafts import Draft
from workbench.jobs import Job, Queue
from workbench.memory import DRAWING, Memory
from workbench.project import Project, ProjectError, Scenario, Tile, Value
from workbench.warehouse import SECONDS, Warehouse

#: Where the built page is, in a checkout and in an installed package alike.
PAGE = Path(__file__).parent / 'page'
#: How many rows a table on the page gets. The command line returns them all.
ROWS = 1_000


#: Where the queue of a team is written down, below the folder of runs.
QUEUE = '.queue'


def _person(request: Request) -> str | None:
    """Who asks, on the server of a team."""
    return getattr(request.state, 'person', None)


Person = Annotated[str | None, Depends(_person)]


class Start(BaseModel):
    """A draft to start, as :func:`workbench.drafts.start` takes it, and what an agent should do in it, if anything."""

    name: str
    about: str = ''
    along: bool = False
    task: str = ''


class Proposal(BaseModel):
    """A pull request to open."""

    title: str
    text: str = ''


class Joining(BaseModel):
    """How to bring a draft up to date, as :func:`workbench.drafts.update` takes it."""

    keep: Literal['draft', 'base'] | None = None


class Words(BaseModel):
    """What to do, or what was done, in words."""

    text: str


class Ask(BaseModel):
    """A scenario to solve, with levers on top of its own."""

    scenario: str
    levers: dict[str, Value] = {}


class Draw(BaseModel):
    """A tile on its own.

    Attributes:
        cases: The runs that ``scenario`` tells apart, by the name each goes by
            on the chart. By default every scenario, with its last run.
    """

    tile: Tile
    cases: dict[str, str] | None = None


class Select(BaseModel):
    """One SELECT, or the name of a view, and the tile it is drawn as, if any."""

    sql: str
    tile: Tile | None = None


def create_app(
    root: Path,
    folder: Path,
    hosts: list[str] | None = None,
    agent: Sequence[str] | None = None,
    secret: str | None = None,
    often: float = team.OFTEN,
) -> FastAPI:
    """The app over one project folder and its drafts.

    Args:
        root: The project folder.
        folder: The folder of runs.
        hosts: The names a browser may reach it by; any by default. Naming
            them keeps a web page elsewhere from reaching a server on this
            machine under a name of its own.
        agent: The command that a task in a draft is handed to, if any.
        secret: What the proxy that a team signs in at proves itself with. Any
            request without it is refused.
        often: How often the project of a team is brought to what its
            repository has, in seconds.
    """
    queue, agents, still = Queue(folder / QUEUE if secret else None), Agents(agent), threading.RLock()
    following = team.Following(root, folder, still, often) if secret else None

    @asynccontextmanager
    async def life(_: FastAPI) -> AsyncIterator[None]:
        yield
        if following:
            following.close()
        agents.close()
        queue.close()

    app = FastAPI(title='workbench', lifespan=life)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts or ['*'])

    @app.middleware('http')
    async def ours(request: Request, answer: Callable[[Request], Awaitable[Response]]) -> Response:
        """Refuse a change that a page of another site asks for, which a browser would send it along to."""
        if request.method != 'GET' and request.headers.get('sec-fetch-site', 'none') not in ('same-origin', 'none'):
            return JSONResponse({'problems': ['A page of another site cannot change anything here']}, status_code=403)
        if secret:
            request.state.person = team.who(request.headers.get('authorization'), secret)
            if request.state.person is None:
                return JSONResponse({'problems': ['Sign in first']}, status_code=401)
        return await answer(request)

    _project(app, root.name, root, folder, queue, fixed=secret is not None)
    _drafts(app, root, folder, queue, agents, still, following)
    _page(app)
    return app


def _drafts(
    app: FastAPI,
    root: Path,
    folder: Path,
    queue: Queue,
    agents: Agents,
    still: threading.RLock,
    following: team.Following | None,
) -> None:
    """The drafts of the project at *root*: the endpoints that are about them, and each as a project of its own.

    *still* is held while git changes the files of any of them, or of the project.
    """
    project = Project(root)
    apps: dict[Path, FastAPI] = {}

    def find(name: str) -> Draft:
        return drafts.find(project, folder, name)

    def idle(name: str) -> Draft:
        """The draft *name*, once no agent is at work in it."""
        draft = find(name)
        if agents.busy(draft):
            raise ProjectError(f"An agent is at work in '{name}'. Stop it, or wait until it is done")
        return draft

    def told(name: str) -> dict[str, Any]:
        """How the draft *name* stands, which nobody can say while git makes or removes its folder file by file.

        The agent is asked first, so that one that is done has its commit in what follows.
        """
        with still:
            draft = find(name)
            at_work = {'busy': agents.busy(draft), 'tasks': [asdict(one) for one in agents.tasks(draft)]}
            return at_work | drafts.state(draft)

    @app.get('/api/drafts')
    def every_draft() -> dict[str, Any]:
        with still:
            kept = drafts.briefly(project)
            return {
                'agent': bool(agents.command),
                'problem': following and following.problem,
                'base': git.asked(project.root, 'symbolic-ref', '--short', 'HEAD'),
                'commit': git.asked(project.root, 'rev-parse', 'HEAD'),
                'files': changes.paths(project.root, 'HEAD'),
                'drafts': [_brief(draft, kept.get(draft.name, {}), agents) for draft in drafts.every(project, folder)],
            }

    @app.post('/api/drafts', status_code=201)
    def start(asked: Start, person: Person) -> dict[str, Any]:
        with still:
            draft = drafts.start(project, folder, asked.name, asked.about, along=asked.along, by=person)
        if asked.task:
            agents.ask(draft, asked.task)
        return told(asked.name)

    @app.get('/api/drafts/{name}')
    def one_draft(name: str) -> dict[str, Any]:
        return told(name)

    @app.delete('/api/drafts/{name}', status_code=204)
    def drop(name: str, person: Person, lost: bool = False) -> None:
        draft = find(name)
        if person and (by := drafts.owner(draft)) and by != person:
            raise ProjectError(f"'{name}' is a draft of {by}, who alone can discard it")
        if not lost:
            drafts.spare(draft)
        agents.forget(draft.root)
        for job in queue.of(draft.root):
            queue.cancel(job.id)
        apps.pop(draft.root, None)
        with still:
            drafts.drop(project, draft, lost=lost)

    @app.post('/api/drafts/{name}/commit')
    def commit(name: str, message: Words, person: Person) -> dict[str, Any]:
        drafts.commit(find(name), message.text, by=person)
        return told(name)

    @app.post('/api/drafts/{name}/update')
    def update(name: str, asked: Joining, person: Person) -> dict[str, Any]:
        """Bring the draft up to date. ``both`` has the files where that takes a word on which lines to keep, and those lines."""
        with still, saving.SAVING:
            draft = idle(name)
            both = drafts.update(draft, asked.keep, by=person)
            return told(name) | {'both': both}

    @app.post('/api/drafts/{name}/propose')
    def propose(name: str, asked: Proposal, person: Person) -> dict[str, Any]:
        return drafts.propose(idle(name), asked.title, asked.text, by=person)

    @app.post('/api/drafts/{name}/agent', status_code=202)
    def ask(name: str, task: Words) -> dict[str, Any]:
        agents.ask(find(name), task.text)
        return told(name)

    @app.delete('/api/drafts/{name}/agent', status_code=204)
    def stop(name: str) -> None:
        agents.stop(find(name).root)

    @app.get('/drafts/{name}', include_in_schema=False)
    def page_of(name: str) -> RedirectResponse:
        return RedirectResponse(f'{name}/')

    async def over(scope: Scope, receive: Receive, send: Send) -> None:
        """The app over one draft, made when it is first asked for."""
        name = scope['path_params']['name']
        try:
            draft = await run_in_threadpool(find, name)
        except ProjectError as error:
            if scope['path'].startswith(f'{scope["root_path"]}/api/'):
                raise
            said = f'<p>{escape(str(error))}. <a href="../../">To the project</a>'
            return await HTMLResponse(said, status_code=404)(scope, receive, send)
        if draft.root not in apps:
            made = FastAPI(title=f'workbench, draft {name}')
            _project(made, project.root.name, draft.root, draft.runs, queue, draft=draft)
            _page(made)
            apps[draft.root] = made
        return await apps[draft.root](scope, receive, send)

    app.mount('/drafts/{name}', over)


def _brief(draft: Draft, kept: dict[str, str], agents: Agents) -> dict[str, Any]:
    """*draft* as a list has it, which asks nothing of git, so that a list of many is there as fast as one of few."""
    return {'name': draft.name, 'about': kept.get('description', ''), 'by': kept.get('by'), 'busy': agents.busy(draft)}


def _project(
    app: FastAPI, name: str, root: Path, folder: Path, queue: Queue, *, draft: Draft | None = None, fixed: bool = False
) -> None:
    """The endpoints over a folder of the project *name*: its own, or that of *draft*, in which a save is a commit.

    Of a project that is *fixed*, no request changes a file.
    """
    checks, drawings = Memory(10), Memory(200)

    def remembered(about: Any, work: Callable[[], Any]) -> Any:
        """What *work* draws of the project and its runs, drawn again only once one of them has changed."""
        return drawings.recall(root, DRAWING, (runs.state(folder), about), work)

    def open_() -> None:
        if fixed:
            raise ProjectError('Everybody here works on this project, so only a draft changes it. Start one first')

    def saved(file: str, person: str | None) -> dict[str, Any]:
        """What tells *file* from what it was before it was written, which is a commit in a draft."""
        found = {'digest': saving.digest(Project(root), file)}
        if draft:
            drafts.saved(draft, file, by=person)
        return found

    @app.exception_handler(ProjectError)
    @app.exception_handler(SpecsolveError)
    def refused(_: Request, error: Exception) -> JSONResponse:
        problems = error.problems if isinstance(error, ProjectError) else [str(error)]
        return JSONResponse({'problems': problems}, status_code=422)

    def gone(request: Request, error: Exception) -> JSONResponse:
        """A draft may be discarded while somebody else looks at it."""
        if root.is_dir():
            raise error
        return refused(request, ProjectError(f"The draft '{draft.name}' is not there any more"))

    if draft:
        app.add_exception_handler(FileNotFoundError, gone)

    @app.get('/api/project')
    def project(person: Person) -> dict[str, Any]:
        found = Project(root)
        return {
            'name': name,
            'person': person,
            'fixed': fixed,
            'levers': {name: lever.model_dump() for name, lever in found.settings.levers.items()},
            'scenarios': {name: scenario.model_dump() for name, scenario in found.scenarios.items()},
            'views': list(found.views),
            'dashboards': {name: one.title for name, one in found.dashboards.items()},
            'colors': found.settings.colors,
        }

    @app.get('/api/check')
    def checked() -> list[dict[str, Any]]:
        found = Project(root)
        problems = checks.recall(root, DRAWING, None, lambda: check(found))
        return [{'problem': problem, 'scenarios': some} for problem, some in problems.items()]

    @app.get('/api/status')
    def status() -> list[dict[str, Any]]:
        return runs.status(Project(root), folder)

    @app.get('/api/runs')
    def every_run() -> list[dict[str, Any]]:
        return [
            {'run': one.run, 'status': one.status, 'conflict': one.conflict, 'asked': asdict(one)['asked']}
            for one in reversed(runs.every(folder))
        ]

    @app.get('/api/jobs')
    def jobs() -> list[dict[str, Any]]:
        return [_job(one, queue) for one in reversed(queue.of(root))]

    @app.post('/api/jobs', status_code=202)
    def submit(asked: Ask, person: Person) -> dict[str, Any]:
        return _job(queue.submit(root, folder, asked.scenario, asked.levers, by=person), queue)

    @app.delete('/api/jobs/{job}', status_code=204)
    def cancel(job: int) -> None:
        queue.cancel(job)

    @app.get('/api/dashboards/{name}')
    def dashboard(name: str, request: Request) -> dict[str, Any]:
        asked = request.query_params.multi_items()

        def work() -> dict[str, Any]:
            found = dashboards.read(Project(root), name, _chosen(asked), runs=folder)
            return found | {
                'tiles': [_drawn(tile) for tile in found['tiles']],
                'digest': saving.digest(Project(root), f'dashboards/{name}.yaml'),
            }

        return remembered(('dashboard', name, *asked), work)

    @app.put('/api/dashboards/{name}', dependencies=[Depends(open_)])
    def save_dashboard(name: str, board: saving.Board, person: Person) -> dict[str, Any]:
        project = Project(root)
        with saving.SAVING:
            saving.dashboard(project, name, board)
            return saved(f'dashboards/{name}.yaml', person)

    @app.put('/api/scenarios/{name}', status_code=204, dependencies=[Depends(open_)])
    def save_scenario(name: str, scenario: Scenario, person: Person) -> None:
        with saving.SAVING:
            saving.scenario(Project(root), name, scenario)
            saved(f'scenarios/{name}.yaml', person)

    @app.post('/api/tile')
    def tile(asked: Draw) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            cases = asked.cases and {name: runs.find(folder, run) for name, run in asked.cases.items()}
            return _drawn(dashboards.draw(Warehouse(Project(root), folder, cases), asked.tile))

        return remembered(('tile', asked.model_dump_json()), work)

    @app.get('/api/entries')
    def model_entries() -> dict[str, Any]:
        return remembered('entries', lambda: entries.read(Project(root), folder))

    @app.get('/api/figures')
    def figures() -> dict[str, Any] | None:
        def work() -> dict[str, Any] | None:
            found = Project(root)
            rows = effects.figures(Warehouse(found, folder))
            view = found.settings.figures
            note = sql.note(found.views[view]) if view else 'The objective of each scenario.'
            return None if rows is None else table(rows) | {'note': note}

        return remembered('figures', work)

    @app.post('/api/query')
    def query(asked: Select) -> dict[str, Any]:
        warehouse, tile = Warehouse(Project(root), folder), asked.tile
        most = dashboards.ROWS if tile else ROWS
        found = warehouse.query(asked.sql, limit=most + 1, seconds=SECONDS)
        problem, placed = dashboards.problem(tile, found) if tile else None, {}
        if tile and not problem:
            try:
                placed = places.drawn(warehouse.project, tile, warehouse.aliases)
            except ProjectError as error:
                problem = str(error)
        labels = dashboards.labels(warehouse, tile, found) if tile and not problem else {}
        shown = found.head(ROWS if problem else most)
        return table(shown) | {'more': found.height > shown.height, 'problem': problem, 'labels': labels} | placed

    @app.get('/api/compare')
    def compare(one: str, other: str) -> dict[str, Any]:
        return remembered(('compare', one, other), lambda: _compared(Project(root), folder, one, other))

    @app.get('/api/differences')
    def differences(case: Annotated[list[str] | None, Query()] = None) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            warehouse = Warehouse(Project(root), folder)
            cases = effects.answered(warehouse, case)
            found = {of: effects.moved(warehouse, cases, of) for of in effects.OF}
            others = {name: {of: moves[name] for of, moves in found.items()} for name in cases[1:]}
            return {'first': cases[0] if cases else None, 'others': others}

        return remembered(('differences', *(case or [])), work)

    @app.get('/api/changes')
    def changed(since: Literal['HEAD', 'main'] = 'HEAD') -> dict[str, Any] | None:
        return changes.read(Project(root), folder, since)

    @app.get('/api/changes/{since}/{name}')
    def changed_board(since: Literal['HEAD', 'main'], name: str, request: Request) -> dict[str, Any]:
        """The dashboard *name* as it was beside what it is, cut by the query as the dashboard itself is."""
        commit = changes.compared(root, since)
        if commit is None:
            raise ProjectError('The project folder is not in a git repository, so there is nothing to compare it with')
        asked = request.query_params.multi_items()

        def work() -> dict[str, Any]:
            found = redrawn.read(Project(root), folder, name, _chosen(asked), commit=commit)
            sides = [{side: one[side] and _drawn(one[side]) for side in ('was', 'now')} for one in found['tiles']]
            return found | {'tiles': [one | drawn for one, drawn in zip(found['tiles'], sides, strict=True)]}

        return remembered(('changed', commit, name, *asked), work)

    @app.get('/api/model')
    def model_file() -> dict[str, str | None]:
        """``model.yaml`` as it stands. The digest is taken first, so a change in between is not saved over."""
        file = Project(root).root / 'model.yaml'
        return {'digest': saving.digest(Project(root), file.name), 'text': file.read_text() if file.is_file() else ''}

    @app.put('/api/model', dependencies=[Depends(open_)])
    def save_model(typed: saving.Text, person: Person) -> dict[str, Any]:
        project = Project(root)
        with saving.SAVING:
            saving.model(project, typed)
            return saved('model.yaml', person)

    @app.get('/api/model/{scenario}')
    def model(scenario: str) -> dict[str, Any]:
        spec = Project(root).case(scenario).spec
        return {'markdown': mathspec.to_markdown(spec), 'yaml': spec.to_yaml(canonical=True)}


def _page(app: FastAPI) -> None:
    """The built page at every path that is left."""
    if (PAGE / 'index.html').is_file():
        app.mount('/', StaticFiles(directory=PAGE, html=True))
    else:

        @app.get('/', response_class=HTMLResponse, include_in_schema=False)
        def unbuilt() -> str:
            return '<p>The page is not built. Run <code>npm ci && npm run build</code> in workbench/page.'


def _chosen(asked: list[tuple[str, str]]) -> dict[str, list[str]]:
    """The labels that a query names of each column."""
    chosen = defaultdict(list)
    for column, label in asked:
        chosen[column].append(label)
    return chosen


def _job(job: Job, queue: Queue) -> dict[str, Any]:
    """*job* as the page is told of it, without the folders of this machine and with how many come before it."""
    return {name: value for name, value in asdict(job).items() if name not in ('root', 'runs')} | {
        'ahead': queue.ahead(job)
    }


def _compared(project: Project, folder: Path, one: str, other: str) -> dict[str, Any]:
    found = runs.compare(folder, one, other)
    sources = {
        name: None if rows is None else table(rows.head(ROWS)) | {'height': rows.height}
        for name, rows in found['sources'].items()
    }
    effect = effects.read(project, folder, one, other)
    figures = effect['figures']
    return found | effect | {
        'sources': sources,
        'objective': table(found['objective']),
        'figures': None if figures is None else table(figures),
    }  # fmt: skip


def _drawn(tile: dict[str, Any]) -> dict[str, Any]:
    if 'rows' not in tile:
        return tile
    crossed = {'crossed': [_drawn(line) for line in tile['crossed']]} if 'crossed' in tile else {}
    return tile | table(tile['rows']) | crossed


def table(rows: pl.DataFrame) -> dict[str, Any]:
    """*rows* as JSON has it: the kind of each column, and one object per row. JSON has no decimals, only floats."""
    rows = rows.with_columns(cs.decimal().cast(pl.Float64))
    kinds = {name: _kind(dtype) for name, dtype in rows.schema.items()}
    return {'columns': kinds, 'rows': [{name: _plain(cell) for name, cell in row.items()} for row in rows.to_dicts()]}


def _kind(dtype: pl.DataType) -> str:
    return 'number' if dtype.is_numeric() else 'time' if dtype.is_temporal() else 'text'


def _plain(cell: Any) -> Any:
    """*cell*, with a number JSON has no word for, such as a cap of infinity, as text, and no minus on a zero."""
    if not isinstance(cell, float):
        return cell
    return cell + 0.0 if math.isfinite(cell) else str(cell)
