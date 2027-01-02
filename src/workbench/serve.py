"""The page's server: what the command line does, over HTTP.

It holds nothing of its own but the queue, the agents at work, and what it has
drawn for as long as the files behind it are the same. So an edited file shows
at once, and a run that was solved on the command line is there too.

    /api/...                 the project
    /api/drafts/...          its drafts: start, commit, propose and drop one, and ask an agent to work in it
    /drafts/<name>/          the same page over a draft, and
    /drafts/<name>/api/...   what the page asks of a project, asked of the draft

One that opens other projects as well has them below an address of their own:

    /projects/               the page to choose one on, to open a folder and to make a new one
    /projects/<key>/...      all of the above, of the project that ``projects.key`` calls so
    /api/projects            those that were opened on this machine: list, open, make and forget them

All of it asks for the key of the server, as ``Authorization: Bearer <key>``,
but for the page itself, which has nothing of the project in it.
"""

from __future__ import annotations

import math
import re
import threading
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from html import escape
from pathlib import Path
from secrets import compare_digest
from typing import Annotated, Any, Literal

import mathspec
import polars as pl
import polars.selectors as cs
from fastapi import FastAPI, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from mathspec.spec import Spec
from pydantic import BaseModel, ConfigDict
from specsolve.errors import SpecsolveError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Receive, Scope, Send

from workbench import (
    changes,
    dashboards,
    differences,
    drafts,
    entries,
    git,
    places,
    projects,
    redrawn,
    runs,
    saving,
    sql,
)
from workbench.agents import Agents
from workbench.check import check
from workbench.drafts import Draft
from workbench.jobs import Job, Queue
from workbench.memory import DRAWING, Memory
from workbench.model import Model
from workbench.project import Project, ProjectError, Tile
from workbench.solving import choices
from workbench.warehouse import SECONDS, Warehouse

#: Where the built page is, in a checkout and in an installed package alike.
PAGE = Path(__file__).parent / 'page'
#: How many rows a table on the page gets. The command line returns them all.
ROWS = 1_000
#: What is asked of a project, of one of its drafts, or of either in another project, and not for the page over it.
_ASKED = re.compile(r'(/projects/[^/]+)?(/drafts/[^/]+)?/api(/|$)')


class StartDraft(BaseModel):
    """A draft to start, as :func:`workbench.drafts.start` takes it, and what an agent should do in it, if anything."""

    name: str
    about: str = ''
    along: bool = False
    task: str = ''


class Proposal(BaseModel):
    """A pull request to open."""

    title: str
    text: str = ''


class Folder(BaseModel):
    """A folder on this machine: a project to open, or where to make one as a copy of *example*."""

    path: str
    example: str | None = None


class Message(BaseModel):
    """What to do, or what was done, in words."""

    text: str


class Solve(BaseModel):
    """What to solve: the labels to keep of a dimension, and all of any other."""

    model_config = ConfigDict(extra='forbid')

    select: dict[str, list[str]] = {}


class DrawTile(BaseModel):
    """A tile on its own.

    Attributes:
        cases: The cases to draw, each as :func:`workbench.runs.find` takes
            it, by the name it goes by on the chart. By default every one there is.
    """

    tile: Tile
    cases: dict[str, str] | None = None


class RunQuery(BaseModel):
    """One SELECT, or the name of a view, and the tile it is drawn as, if any."""

    sql: str
    tile: Tile | None = None


def create_app(
    root: Path | None,
    folder: Path | None,
    hosts: list[str] | None = None,
    agent: Sequence[str] | None = None,
    *,
    key: str,
    others: bool = False,
) -> FastAPI:
    """The app over one project folder and its drafts, and over the other projects of this machine.

    Args:
        root: The project folder. Without one, the page starts on the list of the others.
        folder: The folder of runs.
        hosts: The names a browser may reach it by; any by default. Naming
            them keeps a web page elsewhere from reaching a server on this
            machine under a name of its own.
        agent: The command that a task in a draft is handed to, if any.
        key: What whoever asks for anything but the page has to know. Everybody
            on a machine can reach a server on it, and a solve runs the Python
            of the project.
        others: Whether whoever reaches it may open and make other projects,
            which run as the user that started it.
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
    async def same_site(request: Request, answer: Callable[[Request], Awaitable[Response]]) -> Response:
        """Refuse a change that a page of another site asks for, which a browser would send it along to."""
        if request.method != 'GET' and request.headers.get('sec-fetch-site', 'none') not in ('same-origin', 'none'):
            return JSONResponse({'problems': ['A page of another site cannot change anything here']}, status_code=403)
        return await answer(request)

    @app.middleware('http')
    async def known(request: Request, answer: Callable[[Request], Awaitable[Response]]) -> Response:
        """Refuse whoever does not have the key all but a look at the page."""
        said = request.headers.get('authorization', '')
        for_the_page = request.method in ('GET', 'HEAD') and not _ASKED.match(request.scope['path'])
        if for_the_page or compare_digest(said.encode(), f'Bearer {key}'.encode()):
            return await answer(request)
        problem = 'This asks for the key of the server, which is in the address that `workbench serve` has printed'
        return JSONResponse({'problems': [problem]}, status_code=401, headers={'www-authenticate': 'Bearer'})

    _refusals(app)
    if others:
        _projects(app, root, queue, agents)
    if root:
        _serve_project(app, root, folder, queue, agents, others=others)
    else:
        app.add_api_route('/', lambda: RedirectResponse('projects/'), include_in_schema=False)
    return app


def _serve_project(app: FastAPI, root: Path, folder: Path, queue: Queue, agents: Agents, *, others: bool) -> None:
    """All of one project: itself, its drafts and the page."""
    _project(app, root.name, root, folder, queue)
    _drafts(app, Project(root), folder, queue, agents, others=others)
    _page(app)


def _refusals(app: FastAPI) -> None:
    """Answer what the project or specsolve refuses with the problems, as the command line prints them."""

    @app.exception_handler(ProjectError)
    @app.exception_handler(SpecsolveError)
    def refused(_: Request, error: Exception) -> JSONResponse:
        problems = error.problems if isinstance(error, ProjectError) else [str(error)]
        return JSONResponse({'problems': problems}, status_code=422)


def _projects(app: FastAPI, first: Path | None, queue: Queue, agents: Agents) -> None:
    """The projects of this machine, each at an address of its own, but for the *first*, which has that of the server."""

    def at(root: Path) -> str:
        """The way to the page of *root* from where the server starts."""
        return './' if root == first else f'projects/{projects.key(root)}/'

    def as_json(root: Path) -> dict[str, str]:
        return {'name': root.name, 'path': str(root), 'at': at(root), 'key': projects.key(root)}

    if first:
        with suppress(ProjectError):  # a home that cannot be written to is no reason not to serve
            projects.remember(first)

    @app.get('/api/projects')
    def every_project() -> dict[str, Any]:
        return {
            'projects': [as_json(root) for root in projects.known()],
            'examples': projects.examples(),
            'folder': str(Path.home() / 'workbench'),
        }

    @app.post('/api/projects', status_code=201)
    def open_one(asked: Folder) -> dict[str, str]:
        folder = Path(asked.path.strip()).expanduser()
        if not folder.is_absolute():
            raise ProjectError(f"'{asked.path}' is no whole path. Write one that starts at the top, or at ~")
        if asked.example is None:
            root = Project(folder).root
            projects.require(root, root / 'runs')
            projects.require_ours(root)
        else:
            root = projects.new(folder, asked.example).root
        projects.remember(root)
        return as_json(root)

    @app.delete('/api/projects/{key}', status_code=204)
    def forget(key: str) -> None:
        projects.forget(projects.find(key))

    if (PAGE / 'index.html').is_file():
        app.mount('/projects/assets', StaticFiles(directory=PAGE / 'assets'))
        app.add_api_route('/projects/', lambda: FileResponse(PAGE / 'index.html'), include_in_schema=False)

    def allowed(key: str, visited: bool) -> Path:
        """The folder of the project *key*, which somebody else may have put another in the place of since it was opened.

        Whoever comes to its page has *visited* it, and it is then the last one that was opened.
        """
        root = projects.find(key)
        projects.require_ours(root)
        if visited:
            with suppress(ProjectError):
                projects.remember(root)
        return root

    def serve(made: FastAPI, root: Path) -> None:
        _serve_project(made, root, root / 'runs', queue, agents, others=True)

    _mount(app, '/projects/{name}', allowed, serve, '<a href="../">To the projects</a>')


def _mount[T](
    app: FastAPI, path: str, find: Callable[[str, bool], T], serve: Callable[[FastAPI, T], None], back: str
) -> dict[T, FastAPI]:
    """Serve, at the *path* of its name, each one that *find* has, by an app that is made when it is first asked for.

    Nothing is at the name of any other, which is a problem to a script, and to
    a reader a page with a link *back*.

    Args:
        app: The app to serve them below.
        path: Where, with ``{name}`` in it.
        find: The one of a name, also told whether its page is asked for. It raises a ProjectError where there is none.
        serve: What adds the endpoints of one to its app.
        back: A link, as HTML.

    Returns:
        The apps made so far.
    """
    apps: dict[T, FastAPI] = {}

    async def answer(scope: Scope, receive: Receive, send: Send) -> None:
        name, start = scope['path_params']['name'], scope['root_path']
        try:
            one = await run_in_threadpool(find, name, scope['path'] == f'{start}/')
        except ProjectError as error:
            if scope['path'].startswith(f'{start}/api/'):
                raise
            return await HTMLResponse(f'<p>{escape(str(error))}. {back}', status_code=404)(scope, receive, send)
        if one not in apps:
            made = FastAPI(title=f'workbench, {name}')
            _refusals(made)
            serve(made, one)
            apps[one] = made
        return await apps[one](scope, receive, send)

    app.mount(path, answer)
    return apps


def _drafts(app: FastAPI, project: Project, folder: Path, queue: Queue, agents: Agents, *, others: bool) -> None:
    """The drafts of *project*: the endpoints that are about them, and each as a project of its own."""
    settled = threading.RLock()

    def find(name: str) -> Draft:
        return drafts.find(project, folder, name)

    def state(name: str) -> dict[str, Any]:
        """How the draft *name* stands, which nobody can say while git makes or removes its folder file by file.

        The agent is asked first, so that one that is done has its commit in what follows.
        """
        with settled:
            draft = find(name)
            at_work = {'busy': agents.busy(draft), 'tasks': [asdict(one) for one in agents.tasks(draft)]}
            return at_work | drafts.state(draft)

    @app.get('/api/drafts')
    def every_draft() -> dict[str, Any]:
        with settled:
            return {
                'agent': bool(agents.command),
                'git': git.is_installed(),
                'others': others,
                'base': git.output(project.root, 'symbolic-ref', '--short', 'HEAD'),
                'files': changes.paths(project.root, 'HEAD'),
                'drafts': [state(draft.name) for draft in drafts.every(project, folder)],
            }

    @app.post('/api/drafts', status_code=201)
    def start(asked: StartDraft) -> dict[str, Any]:
        with settled:
            draft = drafts.start(project, folder, asked.name, asked.about, along=asked.along)
        if asked.task:
            agents.start(draft, asked.task)
        return state(asked.name)

    @app.get('/api/drafts/{name}')
    def one_draft(name: str) -> dict[str, Any]:
        return state(name)

    @app.delete('/api/drafts/{name}', status_code=204)
    def drop(name: str, lost: bool = False) -> None:
        draft = find(name)
        if not lost:
            drafts.require_proposed(draft)
        agents.forget(draft.root)
        for job in queue.of(draft.root):
            queue.cancel(job.id)
        apps.pop(draft, None)
        with settled:
            drafts.drop(project, draft, lost=lost)

    @app.post('/api/drafts/{name}/commit')
    def commit(name: str, message: Message) -> dict[str, Any]:
        drafts.commit(find(name), message.text)
        return state(name)

    @app.post('/api/drafts/{name}/propose')
    def propose(name: str, asked: Proposal) -> dict[str, Any]:
        draft = find(name)
        if agents.busy(draft):
            raise ProjectError(f"An agent is at work in '{name}'. Stop it, or wait until it is done")
        return drafts.propose(draft, asked.title, asked.text)

    @app.post('/api/drafts/{name}/agent', status_code=202)
    def start_agent(name: str, task: Message) -> dict[str, Any]:
        agents.start(find(name), task.text)
        return state(name)

    @app.delete('/api/drafts/{name}/agent', status_code=204)
    def stop_agent(name: str) -> None:
        agents.stop(find(name).root)

    @app.get('/drafts/{name}', include_in_schema=False)
    def page_of(name: str) -> RedirectResponse:
        return RedirectResponse(f'{name}/')

    def serve(made: FastAPI, draft: Draft) -> None:
        _project(made, project.root.name, draft.root, draft.runs, queue, draft)
        _page(made)

    apps = _mount(app, '/drafts/{name}', lambda name, _: find(name), serve, '<a href="../../">To the project</a>')


def _colored(project: Project) -> dict[str, Any]:
    """What ``colors.yaml`` has of each column that is in it."""
    return {column: {'named': one.named, 'scale': one.scale} for column, one in project.colors.root.items()}


def _project(app: FastAPI, name: str, root: Path, folder: Path, queue: Queue, draft: Draft | None = None) -> None:
    """The endpoints over a folder of the project *name*: its own, or that of *draft*, in which a save is a commit."""
    checks, drawings = Memory(10), Memory(200)

    def remembered(about: Any, work: Callable[[], Any]) -> Any:
        """What *work* draws of the project and its runs, drawn again only once one of them has changed."""
        return drawings.recall(root, DRAWING, (runs.fingerprint(folder), about), work)

    def saved(file: str) -> dict[str, Any]:
        """What tells *file* from what it was before it was written, which is a commit in a draft."""
        found = {'digest': saving.digest(Project(root), file)}
        if draft:
            drafts.commit_saved(draft, file)
        return found

    @app.get('/api/project')
    def project() -> dict[str, Any]:
        found = Project(root)
        return {
            'name': name,
            'compared': found.compared,
            'solves': found.solves,
            'views': list(found.views),
            'dashboards': {name: one.title for name, one in found.dashboards.items()},
            'reference': found.overview.reference,
            'colored': _colored(found),
        }

    @app.get('/api/check')
    def checked() -> list[str]:
        return checks.recall(root, DRAWING, runs.fingerprint(folder), lambda: check(Project(root), folder))

    @app.get('/api/solving')
    def solving() -> dict[str, Any]:
        """The arguments of a solve as ``solve.yaml`` has them, and each dimension that one can be of a part of, or go along."""
        project, digest = Project(root), saving.digest(Project(root), 'solve.yaml')
        return {'digest': digest, 'arguments': project.solving.model_dump(), 'dimensions': choices(project)}

    @app.put('/api/solving')
    def save_solving(edited: saving.Arguments) -> dict[str, Any]:
        with saving.SAVING:
            saving.arguments(Project(root), edited)
            return saved('solve.yaml')

    def recolored(edited: saving.Recolored | saving.Rescaled) -> dict[str, Any]:
        """What the page draws the new colours by at once, before it reads its charts again."""
        with saving.SAVING:
            colors = saving.color(Project(root), folder, edited)
            return saved('colors.yaml') | {'colors': colors, 'colored': _colored(Project(root))}

    @app.put('/api/colors')
    def save_color(edited: saving.Recolored) -> dict[str, Any]:
        return recolored(edited)

    @app.put('/api/scales')
    def save_scale(edited: saving.Rescaled) -> dict[str, Any]:
        return recolored(edited)

    @app.get('/api/status')
    def status() -> list[dict[str, Any]]:
        return runs.states(Project(root), folder)

    @app.get('/api/cases')
    def cases() -> list[dict[str, Any]]:
        """Every case, before anybody has asked whether its run is still the answer, which takes longer."""
        return runs.listed(Project(root), folder)

    @app.get('/api/jobs')
    def jobs() -> list[dict[str, Any]]:
        return [_job_json(one) for one in reversed(queue.of(root))]

    @app.post('/api/jobs', status_code=202)
    def submit(asked: Solve) -> dict[str, Any]:
        return _job_json(queue.submit(root, folder, asked.select))

    @app.delete('/api/jobs/{job}', status_code=204)
    def cancel(job: int) -> None:
        queue.cancel(job)

    @app.get('/api/dashboards/{name}')
    def dashboard(name: str, request: Request) -> dict[str, Any]:
        asked = request.query_params.multi_items()

        def work() -> dict[str, Any]:
            found = dashboards.read(Project(root), name, _chosen(asked), runs=folder)
            return found | {
                'tiles': [_tile_json(tile) for tile in found['tiles']],
                'digest': saving.digest(Project(root), f'dashboards/{name}.yaml'),
            }

        return remembered(('dashboard', name, *asked), work)

    @app.put('/api/dashboards/{name}')
    def save_dashboard(name: str, edited: saving.SavedDashboard) -> dict[str, Any]:
        project = Project(root)
        with saving.SAVING:
            saving.dashboard(project, name, edited)
            return saved(f'dashboards/{name}.yaml')

    @app.post('/api/dashboards/{name}/text')
    def tile_texts(name: str, edited: saving.SavedDashboard) -> dict[str, Any]:
        return saving.tile_texts(Project(root), name, edited)

    @app.post('/api/tile')
    def tile(asked: DrawTile) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            project = Project(root)
            cases = asked.cases and {name: runs.find(project, folder, one) for name, one in asked.cases.items()}
            return _tile_json(dashboards.draw(Warehouse(project, folder, cases), asked.tile))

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
            rows = differences.figures(Warehouse(found, folder))
            view = found.overview.figures
            note = sql.note(found.views[view]) if view else f'The objective of each {found.compared}.'
            return None if rows is None else table(rows) | {'note': note}

        return remembered('figures', work)

    @app.post('/api/query')
    def query(asked: RunQuery) -> dict[str, Any]:
        warehouse, tile = Warehouse(Project(root), folder), asked.tile
        most = dashboards.ROWS if tile else ROWS
        found = warehouse.query(asked.sql, limit=most + 1, seconds=SECONDS)
        problem, place = dashboards.problem(tile, found) if tile else None, {}
        if tile and not problem:
            try:
                place = places.of_tile(warehouse.project, tile, warehouse.aliases)
            except ProjectError as error:
                problem = str(error)
        labels = dashboards.labels(warehouse, tile, found) if tile and not problem else {}
        colors = warehouse.palette.of_tile(tile, labels, found) if tile and not problem else []
        shown = found.head(ROWS if problem else most)
        more = found.height > shown.height
        return table(shown) | {'more': more, 'problem': problem, 'labels': labels, 'colors': colors} | place

    @app.get('/api/compare')
    def compare(one: str, other: str) -> dict[str, Any]:
        return remembered(('compare', one, other), lambda: _comparison_json(Project(root), folder, one, other))

    @app.get('/api/differences')
    def differences_of(case: Annotated[list[str] | None, Query()] = None) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            warehouse = Warehouse(Project(root), folder)
            cases = differences.answered(warehouse, case)
            found = {kind: differences.entries(warehouse, cases, kind) for kind in differences.KINDS}
            found['inputs'] = differences.inputs(warehouse, cases)
            others = {name: {kind: some[name] for kind, some in found.items()} for name in cases[1:]}
            return {'reference': cases[0] if cases else None, 'others': others}

        return remembered(('differences', *(case or [])), work)

    @app.get('/api/changes')
    def changed(since: Literal['HEAD', 'main'] = 'HEAD') -> dict[str, Any] | None:
        return changes.read(Project(root), folder, since)

    @app.get('/api/changes/{since}/{name}')
    def changed_dashboard(since: Literal['HEAD', 'main'], name: str, request: Request) -> dict[str, Any]:
        """The dashboard *name* as it was beside what it is, cut by the query as the dashboard itself is."""
        commit = changes.commit_of(root, since)
        if commit is None:
            raise ProjectError('The project folder is not in a git repository, so there is nothing to compare it with')
        asked = request.query_params.multi_items()

        def work() -> dict[str, Any]:
            found = redrawn.read(Project(root), folder, name, _chosen(asked), commit=commit)
            for one in found['tiles']:
                one |= {side: one[side] and _tile_json(one[side]) for side in ('before', 'now')}
            return found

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
        return _model_json(Project(root).spec)

    @app.get('/api/model/{case:path}')
    def model_of(case: str) -> dict[str, Any]:
        """The model that a case was solved by."""
        return _model_json(Model.of_archive(folder / runs.find(Project(root), folder, case).run.run).spec)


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


def _model_json(spec: Spec) -> dict[str, str]:
    """*spec* as math, and as its YAML."""
    return {'markdown': mathspec.to_markdown(spec), 'yaml': spec.to_yaml(canonical=True)}


def _job_json(job: Job) -> dict[str, Any]:
    """*job* as the page is told of it, without the folders of this machine."""
    return {name: value for name, value in asdict(job).items() if name not in ('root', 'runs')}


def _comparison_json(project: Project, folder: Path, one: str, other: str) -> dict[str, Any]:
    found = differences.compare(project, folder, one, other)
    sources = {
        name: None if rows is None else table(rows.head(ROWS)) | {'height': rows.height}
        for name, rows in found['sources'].items()
    }
    figures = None if found['figures'] is None else table(found['figures'])
    return found | {'sources': sources, 'records': table(found['records']), 'figures': figures}


def _tile_json(tile: dict[str, Any]) -> dict[str, Any]:
    if 'rows' not in tile:
        return tile
    lines = {'drawn_lines': [_tile_json(line) for line in tile['drawn_lines']]} if 'drawn_lines' in tile else {}
    return tile | table(tile['rows']) | lines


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
