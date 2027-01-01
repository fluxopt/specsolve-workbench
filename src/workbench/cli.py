"""The command line over a project folder: what specsolve does, by the same names, and what to do with the answers.

workbench check                              every source, view and dashboard held to the spec, nothing solved
workbench solve                              the spec with its sources, all of them in one call
workbench solve scenario=base                one label of a dimension, or several as scenario=base,high
workbench evaluate "sum(p, over=hour)"       an expression at the solution of every case
workbench sources cost scenario=base         a source, as a solve gets it
workbench status                             which cases have changed since they were solved
workbench query headline                     a view, or one SELECT in quotes
workbench compare base cheap_solar           what two cases are given otherwise, and what comes of it
workbench review                             what has changed since the last commit, and what it does to the results
workbench draft new cheaper                  a copy of the project on a branch of its own, to change something in
workbench draft propose --title "…"          a pull request of it, with what it does to the results
workbench serve                              the page, at http://localhost:8000 with a key behind it
workbench new my-study                       a project to begin with, as a copy of an example
workbench guide                              what an agent has to know to work in a project folder
"""

from __future__ import annotations

import argparse
import errno
import inspect
import json
import os
import secrets
import shlex
import socket
import sys
import tempfile
import threading
import webbrowser
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext, suppress
from pathlib import Path
from typing import Any
from urllib.parse import quote

import polars as pl
import uvicorn
from specsolve.errors import SpecsolveError

from workbench import changes, drafts, effects, maths, projects, runs, sql, warehouse
from workbench.check import check
from workbench.project import Project, ProjectError, Tile
from workbench.serve import create_app

#: The environment variable with the key of the server, in place of a new one each time it starts.
KEY = 'WORKBENCH_KEY'


def main(argv: list[str] | None = None) -> None:
    """Run one command. Exits 1 on a problem, after printing each on a line of its own."""
    args = _parser().parse_args(argv)
    try:
        found = args.command(*_folders(args), args)
    except (ProjectError, SpecsolveError) as error:
        sys.exit(str(error))
    if args.json:
        print(json.dumps(_plain(found), default=str))
    if isinstance(found, dict) and found.get('ok') is False:
        sys.exit(1)


def _folders(args: argparse.Namespace) -> tuple[Project | None, Path | None]:
    """The project and its folder of runs, or neither for a command that can do without one."""
    project = Project(args.project or Path())
    folder = (args.runs or project.root / 'runs').resolve()
    anywhere = args.command is _serve and not args.project and not projects.there(project.root, folder)
    if args.command is _new or anywhere:
        return None, None
    if args.command is not _guide:
        projects.held(project.root, folder)
    return project, folder


def _parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument('--project', type=Path, help='the project folder; this folder by default')
    shared.add_argument('--runs', type=Path, help="the folder of runs; the project's runs/ by default")
    shared.add_argument('--json', action='store_true', help='print the result as JSON, for a program to read')
    parser = argparse.ArgumentParser(prog='workbench', description='Run a specsolve model from a project folder.')
    commands = parser.add_subparsers(required=True, metavar='command')

    def command(name: str, does: Any, text: str, among: Any = commands) -> argparse.ArgumentParser:
        added = among.add_parser(name, help=text, description=text, parents=[shared])
        added.set_defaults(command=does)
        return added

    command('check', _check, 'hold every source, view and dashboard to the spec, and solve nothing')
    command('status', _status, 'say which cases have changed since they were solved')
    solve = command('solve', _solve, 'solve the spec with its sources, or read back the run that already answers it')
    sources = command('sources', _sources, 'print a source, as a solve gets it')
    sources.add_argument('name', help='a parameter, a dimension or a mapping of the spec')
    text = 'only these labels of a dimension, or those from one to another as first..last; all by default'
    for added in (solve, sources):
        added.add_argument('select', nargs='*', metavar='dimension=label,…', help=text)
    evaluate = command('evaluate', _evaluate, 'print what an expression comes to at the solution of every case')
    evaluate.add_argument('expression', help='any that the spec could have, such as "sum(p * cost, over=[day, hour])"')
    query = command('query', _query, 'select from the cases')
    query.add_argument('sql', help='one SELECT, or the name of a view under views/')
    compare = command('compare', _compare, 'print what two cases are given otherwise, and what comes of it')
    compare.add_argument('one', help='a case that has run, or a run')
    compare.add_argument('other', help='a case that has run, or a run')
    review = command('review', _review, 'print what a change of the files does to the results, before and now')
    review.add_argument('--branch', action='store_true', help='since this branch began, and not since the last commit')
    text = 'change something beside the project, on a branch of its own that ends in a pull request'
    draft = commands.add_parser('draft', help=text, description=text).add_subparsers(required=True, metavar='command')
    command('list', _drafts, 'print the drafts, and how each stands', draft)
    new = command('new', _draft, 'start a draft from the last commit, and print its folder', draft)
    new.add_argument('name', help='what to call it; its branch is draft/<name>')
    new.add_argument('--about', default='', help='what it is for')
    new.add_argument('--along', action='store_true', help='take along what has changed since the last commit')
    propose = command('propose', _propose, 'commit what is left, push the branch and open a pull request', draft)
    propose.add_argument('name', nargs='?', help='which draft; by default the one whose folder this is')
    propose.add_argument('--title', required=True, help='what the change does')
    propose.add_argument('--text', default='', help='what it is for, in Markdown, above what it does to the results')
    drop = command('drop', _drop, 'remove a draft, its branch and its runs', draft)
    drop.add_argument('name')
    drop.add_argument('--lost', action='store_true', help='even where it has work that is nowhere else')
    new = command('new', _new, 'make a project as a copy of an example, and print its folder')
    new.add_argument('folder', type=Path, help='where; a folder that is not there yet, or an empty one')
    new.add_argument('--example', default='pathway', help=f'which: {", ".join(projects.examples())}')
    serve = command('serve', _serve, 'serve the page of the project, or where this folder is none, of any project')
    serve.add_argument('--host', default='localhost', help='who can reach it: localhost, or 0.0.0.0 for the network')
    serve.add_argument('--port', type=int, default=8000, help='where; 0 takes one that is free')
    serve.add_argument('--open', action='store_true', help='open the page in the browser')
    serve.add_argument(
        '--stop-with-stdin', action='store_true', help='stop once the standard input closes, for a program that runs it'
    )
    serve.add_argument(
        '--agent', help="a command that works on a task it reads, such as 'claude -p'; this machine only"
    )
    command('guide', _guide, 'print what an agent has to know to work in a project folder')
    return parser


def _check(project: Project, folder: Path, args: argparse.Namespace) -> dict[str, Any]:
    problems = check(project, folder)
    if not args.json:
        for problem in problems:
            print(problem, file=sys.stderr)
        if not problems:
            print(f'{len(project.views)} views and {len(project.dashboards)} dashboards hold to the spec')
    return {'ok': not problems, 'problems': problems}


def _status(project: Project, folder: Path, args: argparse.Namespace) -> list[dict[str, Any]]:
    found = runs.status(project, folder)
    if not args.json:
        wide = {name: max((len(one[name] or '') for one in found), default=0) for name in ('case', 'run', 'status')}
        for one in found:
            print('  '.join([*((one[name] or '-').ljust(wide[name]) for name in wide), one['state']]))
            for problem in one.get('problems', []):
                print(f'    {problem}')
    return found


def _review(project: Project, folder: Path, args: argparse.Namespace) -> dict[str, Any] | None:
    since = 'main' if args.branch else 'HEAD'
    found = changes.read(project, folder, since)
    if not args.json:
        for file in found['files'] if found else []:
            print(f'{file["state"]:<8} {file["path"]}')
        print(drafts.report(project, folder, since) or 'Nothing has changed.')
    return found


def _drafts(project: Project, folder: Path, args: argparse.Namespace) -> list[dict[str, Any]]:
    found = [drafts.state(draft) for draft in drafts.every(project, folder)]
    if not args.json:
        for one in found:
            commits, files = (
                drafts.counted(*one) for one in ((len(one['commits']), 'commit'), (len(one['files']), 'file'))
            )
            print(f'{one["name"]:<20} {commits}, {files} not committed  {one["pull"] or ""}'.rstrip())
            print(f'    {one["path"]}')
    return found


def _draft(project: Project, folder: Path, args: argparse.Namespace) -> dict[str, Any]:
    found = drafts.state(drafts.start(project, folder, args.name, args.about, along=args.along))
    if not args.json:
        print(found['path'])
    return found


def _propose(project: Project, folder: Path, args: argparse.Namespace) -> dict[str, Any]:
    found = drafts.propose(drafts.find(project, folder, args.name), args.title, args.text)
    if not args.json:
        print(
            found['pull']
            or f'{found["problem"]}\nThe branch is pushed.{found["link"] and f" Open one at {found['link']}"}'
        )
    return found


def _drop(project: Project, folder: Path, args: argparse.Namespace) -> None:
    drafts.drop(project, drafts.find(project, folder, args.name), lost=args.lost)


def _new(_: None, __: None, args: argparse.Namespace) -> dict[str, str]:
    root = projects.new(args.folder, args.example).root
    if not args.json:
        print(root)
    return {'path': str(root)}


def _serve(project: Project | None, folder: Path | None, args: argparse.Namespace) -> None:
    """Serve the page to whoever has the key, which is in the address that is printed, behind the ``#``.

    Bound to this machine, it answers to this machine's names alone, and opens other projects too.
    """
    here = args.host in ('localhost', '127.0.0.1')
    if args.agent and not here:
        raise ProjectError(
            'An agent may do on this machine whatever its command allows, and there are no users to tell who asks. '
            'So --agent goes with --host localhost alone'
        )
    if project is None and not here:
        raise ProjectError(
            'This folder is no project, and whoever reaches this machine is not to choose which project it runs. '
            'Name one with --project'
        )
    agent = _words(args.agent, windows=os.name == 'nt') if args.agent else None
    hosts = ['localhost', '127.0.0.1'] if here else None
    sockets = _listening(args.host, args.port)
    key = os.environ.get(KEY) or secrets.token_hex(16)
    app = create_app(project and project.root, folder, hosts, agent, key=key, others=here)
    host = f'[{args.host}]' if ':' in args.host else args.host
    address = f'http://{host}:{sockets[0].getsockname()[1]}/#key={quote(key, safe="")}'
    server = uvicorn.Server(uvicorn.Config(app, log_level='warning', timeout_graceful_shutdown=5))
    if args.stop_with_stdin:
        threading.Thread(target=_stopping, args=(server,), daemon=True).start()
    print(address, flush=True)
    with _opened(address) if args.open else nullcontext(), suppress(KeyboardInterrupt):
        server.run(sockets)


@contextmanager
def _opened(address: str) -> Iterator[None]:
    """Open *address* in the browser, by way of a file that leads there, which is gone in the end.

    Everybody on a machine can read how a program was started, so the key would be
    known to all of them from the command line of the browser. The file is for this user alone.
    """
    handle, name = tempfile.mkstemp(prefix='workbench-', suffix='.html')
    file = Path(name)
    try:
        with open(handle, 'w', encoding='utf-8') as page:
            page.write(f'<!doctype html><meta http-equiv="refresh" content="0; url={address}"><title>workbench</title>')
        webbrowser.open(file.as_uri())
        yield
    finally:
        file.unlink(missing_ok=True)


def _words(command: str, *, windows: bool) -> list[str]:
    """The words of *command*, as a shell tells them apart. On Windows, a backslash is part of a path and no escape."""
    words = shlex.shlex(command, posix=True, punctuation_chars=False)
    words.whitespace_split, words.commenters = True, ''
    if windows:
        words.escape = ''
    return list(words)


def _listening(host: str, port: int) -> list[socket.socket]:
    """A socket for each address of *host*, all of them at one port, which is a free one where *port* is 0.

    They take connections from here on, so the page can be asked for before the server has started.

    Raises:
        ProjectError: Something else is at that port, or there is no such host.
    """
    found: list[socket.socket] = []
    problem = None
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise ProjectError(f"There is no host '{host}': {error.strerror}") from error
    # A name that is in the file of hosts twice has the same address twice.
    for family, kind, _, _, address in dict.fromkeys(addresses):
        try:
            found.append(_bound(family, kind, (address[0], port, *address[2:])))
            port = found[0].getsockname()[1]
        except OSError as error:
            # A name may have an address of a kind that this machine has turned off, such as ::1.
            if error.errno not in (errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT):
                problem = error
    if problem or not found:
        for one in found:
            one.close()
        said = problem.strerror if problem else 'this machine has no such address'
        raise ProjectError(
            f'Nothing can be served at {host}:{port}: {said}. '
            'Choose another port with --port, or 0 for one that is free'
        )
    return found


def _bound(family: int, kind: int, address: tuple[Any, ...]) -> socket.socket:
    one = socket.socket(family, kind)
    try:
        if os.name == 'posix':
            one.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            one.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        one.bind(address)
        one.listen()
    except OSError:
        one.close()
        raise
    return one


def _stopping(server: uvicorn.Server) -> None:
    """Stop *server* once whoever started it closes its input, which they also do by ending."""
    while os.read(0, 4096):
        pass
    server.should_exit = True


def _guide(project: Project, _: Path, args: argparse.Namespace) -> str:
    """The guide, with what a tile is as the class that reads one says it."""
    text = f'{Path(__file__).with_name("guide.md").read_text(encoding="utf-8")}{inspect.getdoc(Tile)}'
    if not args.json:
        print(text)
    return text


def _solve(project: Project, folder: Path, args: argparse.Namespace) -> dict[str, Any]:
    select = runs.selected(args.select)
    run, solved = runs.solve(project, select, runs=folder)
    if not args.json:
        print(f'{runs.said(select)}  {run.run}  {run.status}{"" if solved else "  (already solved)"}')
        for line in (run.conflict or '').splitlines()[:8]:
            print(f'    {line}')
    found = {'select': select, 'run': run.run, 'status': run.status, 'solved': solved}
    return found | ({'conflict': run.conflict} if run.conflict else {})


def _sources(project: Project, _: Path, args: argparse.Namespace) -> pl.DataFrame:
    sources = runs.ask(project, runs.selected(args.select)).sources
    if args.name not in sources:
        raise ProjectError(f"spec.yaml declares no '{args.name}'. It declares: {', '.join(sources)}")
    return _shown(sources[args.name], args)


def _evaluate(project: Project, folder: Path, args: argparse.Namespace) -> pl.DataFrame:
    here, table = warehouse.Warehouse(project, folder), f'{maths.MATHS}.{args.expression}'
    found = _shown(here.query(f'from {sql.table(table)}'), args)
    if together := here.alike(table, here.cases):
        print(together, file=sys.stderr)
    return found


def _query(project: Project, folder: Path, args: argparse.Namespace) -> pl.DataFrame:
    return _shown(warehouse.query(project, args.sql, runs=folder), args)


def _compare(project: Project, folder: Path, args: argparse.Namespace) -> dict[str, Any]:
    found = runs.compare(project, folder, args.one, args.other) | effects.read(project, folder, args.one, args.other)
    if not args.json:
        print(f'{args.one} is run {found["runs"][0]}, {args.other} is run {found["runs"][1]}')
        for line in found['spec']:
            print(line)
        for name, rows in found['sources'].items():
            print(f'source {name}: ' + ('only one of them has it' if rows is None else f'{rows.height} rows differ'))
            if rows is not None:
                _shown(rows.head(5), args)
        _shown(found['records'], args)
        if found['figures'] is not None:
            _shown(found['figures'], args)
        for of in effects.OF:
            print(f'{of} that move most:' if found[of] else f'no {of} move')
            for move in found[of][:8]:
                print(f'  {effects.said(move)}')
    return found


def _shown(table: pl.DataFrame, args: argparse.Namespace) -> pl.DataFrame:
    if not args.json:
        with pl.Config(tbl_rows=40, tbl_cols=-1, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True,
                       tbl_formatting='ASCII_MARKDOWN', fmt_str_lengths=60, float_precision=2):  # fmt: skip
            print(table)
        if table.height > 40:
            print(f'{table.height} rows. --json prints them all')
    return table


def _plain(found: Any) -> Any:
    """*found* with every table as a list of rows, and every move as a file would have it."""
    if isinstance(found, pl.DataFrame):
        return found.to_dicts()
    if isinstance(found, dict):
        return {key: _plain(value) for key, value in found.items()}
    if isinstance(found, list):
        return [_plain(one) for one in found]
    if isinstance(found, effects.Move):
        return vars(found) | {'tile': found.tile.model_dump(exclude_defaults=True)}
    return found


if __name__ == '__main__':
    main()
