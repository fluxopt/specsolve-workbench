"""The page's server: what the command line does, over HTTP.

It holds nothing of its own but the queue, the agents at work, and what it has
drawn for as long as the files behind it are the same. So an edited file shows
at once, and a run that was solved on the command line is there too. It writes
dashboards, the model and its raw tables into the project, as `saving` does, and
nothing else.

    /api/...                 the project
    /api/drafts/...          its drafts: start, commit, propose and drop one, and ask an agent to work in it
    /drafts/<name>/          the same page over a draft, and
    /drafts/<name>/api/...   what the page asks of a project, asked of the draft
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
from fastapi import FastAPI, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from mathspec.spec import Spec
from pydantic import BaseModel, ConfigDict
from specsolve.errors import SpecsolveError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Receive, Scope, Send

from workbench import changes, dashboards, drafts, effects, entries, git, places, redrawn, runs, saving, sql
from workbench.agents import Agents
from workbench.check import check
from workbench.drafts import Draft
from workbench.jobs import Job, Queue
from workbench.memory import DRAWING, Memory
from workbench.project import Project, ProjectError, Tile
from workbench.solving import choices
from workbench.warehouse import SECONDS, Warehouse

#: Where the built page is, in a checkout and in an installed package alike.
PAGE = Path(__file__).parent / 'page'
#: How many rows a table on the page gets. The command line returns them all.
ROWS = 1_000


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


class Words(BaseModel):
    """What to do, or what was done, in words."""

    text: str


class Ask(BaseModel):
    """What to solve: the labels to keep of a dimension, and all of any other."""

    model_config = ConfigDict(extra='forbid')

    select: dict[str, list[str]] = {}


class Draw(BaseModel):
    """A tile on its own.

    Attributes:
        cases: The cases to draw, each as :func:`workbench.runs.find` takes
            it, by the name it goes by on the chart. By default every one there is.
    """

    tile: Tile
    cases: dict[str, str] | None = None


class Select(BaseModel):
    """One SELECT, or the name of a view, and the tile it is drawn as, if any."""

    sql: str
    tile: Tile | None = None


def create_app(root: Path, folder: Path, hosts: list[str] | None = None, agent: Sequence[str] | None = None) -> FastAPI:
    """The app over one project folder and its drafts.

    Args:
        root: The project folder.
        folder: The folder of runs.
        hosts: The names a browser may reach it by; any by default. Naming
            them keeps a web page elsewhere from reaching a server on this
            machine under a name of its own.
        agent: The command that a task in a draft is handed to, if any.
    """
    queue, agents = Queue(), Agents(agent)

    @asynccontextmanager
    async def life(_: FastAPI) -> AsyncIterator[None]:
        yield
        agents.close()
        queue.close()

    app = FastAPI(title='workbench', lifespan=life)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts or ['*'])

    @app.middleware('http')
    async def ours(request: Request, answer: Callable[[Request], Awaitable[Response]]) -> Response:
        """Refuse a change that a page of another site asks for, which a browser would send it along to."""
        if request.method != 'GET' and request.headers.get('sec-fetch-site', 'none') not in ('same-origin', 'none'):
            return JSONResponse({'problems': ['A page of another site cannot change anything here']}, status_code=403)
        return await answer(request)

    _project(app, root.name, root, folder, queue)
    _drafts(app, Project(root), folder, queue, agents)
    _page(app)
    return app


def _drafts(app: FastAPI, project: Project, folder: Path, queue: Queue, agents: Agents) -> None:
    """The drafts of *project*: the endpoints that are about them, and each as a project of its own."""
    apps: dict[Path, FastAPI] = {}
    whole = threading.RLock()

    def find(name: str) -> Draft:
        return drafts.find(project, folder, name)

    def told(name: str) -> dict[str, Any]:
        """How the draft *name* stands, which nobody can say while git makes or removes its folder file by file.

        The agent is asked first, so that one that is done has its commit in what follows.
        """
        with whole:
            draft = find(name)
            at_work = {'busy': agents.busy(draft), 'tasks': [asdict(one) for one in agents.tasks(draft)]}
            return at_work | drafts.state(draft)

    @app.get('/api/drafts')
    def every_draft() -> dict[str, Any]:
        with whole:
            return {
                'agent': bool(agents.command),
                'base': git.asked(project.root, 'symbolic-ref', '--short', 'HEAD'),
                'files': changes.paths(project.root, 'HEAD'),
                'drafts': [told(draft.name) for draft in drafts.every(project, folder)],
            }

    @app.post('/api/drafts', status_code=201)
    def start(asked: Start) -> dict[str, Any]:
        with whole:
            draft = drafts.start(project, folder, asked.name, asked.about, along=asked.along)
        if asked.task:
            agents.ask(draft, asked.task)
        return told(asked.name)

    @app.get('/api/drafts/{name}')
    def one_draft(name: str) -> dict[str, Any]:
        return told(name)

    @app.delete('/api/drafts/{name}', status_code=204)
    def drop(name: str, lost: bool = False) -> None:
        draft = find(name)
        if not lost:
            drafts.spare(draft)
        agents.forget(draft.root)
        for job in queue.of(draft.root):
            queue.cancel(job.id)
        apps.pop(draft.root, None)
        with whole:
            drafts.drop(project, draft, lost=lost)

    @app.post('/api/drafts/{name}/commit')
    def commit(name: str, message: Words) -> dict[str, Any]:
        drafts.commit(find(name), message.text)
        return told(name)

    @app.post('/api/drafts/{name}/propose')
    def propose(name: str, asked: Proposal) -> dict[str, Any]:
        draft = find(name)
        if agents.busy(draft):
            raise ProjectError(f"An agent is at work in '{name}'. Stop it, or wait until it is done")
        return drafts.propose(draft, asked.title, asked.text)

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
            _project(made, project.root.name, draft.root, draft.runs, queue, draft)
            _page(made)
            apps[draft.root] = made
        return await apps[draft.root](scope, receive, send)

    app.mount('/drafts/{name}', over)


def _project(app: FastAPI, name: str, root: Path, folder: Path, queue: Queue, draft: Draft | None = None) -> None:
    """The endpoints over a folder of the project *name*: its own, or that of *draft*, in which a save is a commit."""
    checks, drawings = Memory(10), Memory(200)

    def remembered(about: Any, work: Callable[[], Any]) -> Any:
        """What *work* draws of the project and its runs, drawn again only once one of them has changed."""
        return drawings.recall(root, DRAWING, (runs.state(folder), about), work)

    def saved(file: str) -> dict[str, Any]:
        """What tells *file* from what it was before it was written, which is a commit in a draft."""
        found = {'digest': saving.digest(Project(root), file)}
        if draft:
            drafts.saved(draft, file)
        return found

    @app.exception_handler(ProjectError)
    @app.exception_handler(SpecsolveError)
    def refused(_: Request, error: Exception) -> JSONResponse:
        problems = error.problems if isinstance(error, ProjectError) else [str(error)]
        return JSONResponse({'problems': problems}, status_code=422)

    @app.get('/api/project')
    def project() -> dict[str, Any]:
        found = Project(root)
        return {
            'name': name,
            'by': found.by,
            'solves': found.solves,
            'views': list(found.views),
            'dashboards': {name: one.title for name, one in found.dashboards.items()},
            'colors': found.overview.colors,
            'reference': found.overview.reference,
        }

    @app.get('/api/check')
    def checked() -> list[str]:
        return checks.recall(root, DRAWING, runs.state(folder), lambda: check(Project(root), folder))

    @app.get('/api/solving')
    def solving() -> dict[str, Any]:
        """The arguments of a solve as ``solve.yaml`` has them, and each dimension that one can be of a part of, or go along."""
        project, digest = Project(root), saving.digest(Project(root), 'solve.yaml')
        return {'digest': digest, 'arguments': project.solving.model_dump(), 'dimensions': choices(project)}

    @app.put('/api/solving')
    def save_solving(asked: saving.Arguments) -> dict[str, Any]:
        with saving.SAVING:
            saving.solving(Project(root), asked)
            return saved('solve.yaml')

    @app.get('/api/status')
    def status() -> list[dict[str, Any]]:
        return runs.status(Project(root), folder)

    @app.get('/api/cases')
    def cases() -> list[dict[str, Any]]:
        """Every case, before anybody has asked whether its run is still the answer, which takes longer."""
        return runs.listed(Project(root), folder)

    @app.get('/api/jobs')
    def jobs() -> list[dict[str, Any]]:
        return [_job(one) for one in reversed(queue.of(root))]

    @app.post('/api/jobs', status_code=202)
    def submit(asked: Ask) -> dict[str, Any]:
        return _job(queue.submit(root, folder, asked.select))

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

    @app.put('/api/dashboards/{name}')
    def save_dashboard(name: str, board: saving.Board) -> dict[str, Any]:
        project = Project(root)
        with saving.SAVING:
            saving.dashboard(project, name, board)
            return saved(f'dashboards/{name}.yaml')

    @app.post('/api/dashboards/{name}/text')
    def text_of_dashboard(name: str, board: saving.Board) -> dict[str, Any]:
        """The text of each tile of *board*, which nothing writes."""
        return saving.shown(Project(root), name, board)

    @app.post('/api/tile')
    def tile(asked: Draw) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            project = Project(root)
            cases = asked.cases and {name: runs.find(project, folder, one) for name, one in asked.cases.items()}
            return _drawn(dashboards.draw(Warehouse(project, folder, cases), asked.tile))

        return remembered(('tile', asked.model_dump_json()), work)

    @app.get('/api/entries')
    def model_entries() -> dict[str, Any]:
        return remembered('entries', lambda: entries.read(Project(root), folder))

    @app.get('/api/expression')
    def expression(text: str) -> Any:
        """What an expression over the entries is as an entry itself."""
        return remembered(('expression', text), lambda: entries.expression(Project(root), folder, text))

    @app.get('/api/figures')
    def figures() -> dict[str, Any] | None:
        def work() -> dict[str, Any] | None:
            found = Project(root)
            rows = effects.figures(Warehouse(found, folder))
            view = found.overview.figures
            note = sql.note(found.views[view]) if view else f'The objective of each {found.by}.'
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
            found['inputs'] = effects.given(warehouse, cases)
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

    @app.get('/api/files')
    def files() -> list[str]:
        return saving.files(Project(root))

    @app.get('/api/files/{name:path}')
    def file(name: str) -> dict[str, str | None]:
        return saving.text(Project(root), name)

    @app.put('/api/files/{name:path}')
    def save_file(name: str, typed: saving.Text) -> dict[str, Any]:
        project = Project(root)
        with saving.SAVING:
            saving.write(project, name, typed)
            return saved(name)

    @app.get('/api/model')
    def model() -> dict[str, Any]:
        return _shown(Project(root).spec)

    @app.get('/api/model/{case:path}')
    def model_of(case: str) -> dict[str, Any]:
        """The model that a case was solved by."""
        return _shown(runs.Model.of(folder / runs.find(Project(root), folder, case).run.run).spec)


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


def _shown(spec: Spec) -> dict[str, str]:
    """*spec* as maths, and as its YAML."""
    return {'markdown': mathspec.to_markdown(spec), 'yaml': spec.to_yaml(canonical=True)}


def _job(job: Job) -> dict[str, Any]:
    """*job* as the page is told of it, without the folders of this machine."""
    return {name: value for name, value in asdict(job).items() if name not in ('root', 'runs')}


def _compared(project: Project, folder: Path, one: str, other: str) -> dict[str, Any]:
    found = runs.compare(project, folder, one, other)
    sources = {
        name: None if rows is None else table(rows.head(ROWS)) | {'height': rows.height}
        for name, rows in found['sources'].items()
    }
    effect = effects.read(project, folder, one, other)
    figures = effect['figures']
    return found | effect | {
        'sources': sources,
        'records': table(found['records']),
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
