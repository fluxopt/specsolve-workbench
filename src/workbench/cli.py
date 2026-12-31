"""The command line over a project folder: what specsolve does, by the same names, and what to do with the answers.

workbench check                              every source, view and dashboard held to the spec, nothing solved
workbench solve                              the spec with its sources, all of them in one call
workbench solve scenario=base                one label of a dimension, or several as scenario=base,high
workbench solve --each scenario              every label of a dimension in a call of its own
workbench evaluate "sum(p, over=hour)"       an expression at the solution of every case
workbench sources cost scenario=base         a source, as a solve gets it
workbench status                             which cases have changed since they were solved
workbench query headline                     a view, or one SELECT in quotes
workbench compare base cheap_solar           what two cases are given otherwise, and what comes of it
workbench review                             what has changed since the last commit, and what it does to the results
workbench draft new cheaper                  a copy of the project on a branch of its own, to change something in
workbench draft propose --title "…"          a pull request of it, with what it does to the results
workbench serve                              the page, at http://localhost:8000
workbench guide                              what an agent has to know to work in a project folder
"""

from __future__ import annotations

import argparse
import inspect
import json
import shlex
import sys
from collections.abc import Sequence
from itertools import product
from pathlib import Path
from typing import Any

import polars as pl
import uvicorn
from specsolve.errors import SpecsolveError

from workbench import changes, drafts, effects, maths, runs, source, sql, warehouse
from workbench.check import check
from workbench.project import Project, ProjectError, Tile
from workbench.serve import create_app


def main(argv: list[str] | None = None) -> None:
    """Run one command. Exits 1 on a problem, after printing each on a line of its own."""
    args = _parser().parse_args(argv)
    try:
        project = Project(args.project)
        folder = (args.runs or project.root / 'runs').resolve()
        if args.command is not _guide and not ((project.root / 'spec.yaml').is_file() or folder.is_dir()):
            raise ProjectError(f'{project.root} has no spec.yaml to solve, and {folder} is no folder of runs')
        found = args.command(project, folder, args)
    except (ProjectError, SpecsolveError) as error:
        sys.exit(str(error))
    if args.json:
        print(json.dumps(_plain(found), default=str))
    if isinstance(found, dict) and found.get('ok') is False:
        sys.exit(1)


def _parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument('--project', type=Path, default=Path(), help='the project folder; this folder by default')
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
    solve.add_argument(
        '--each',
        metavar='dimension',
        action='append',
        default=[],
        help='solve every label of a dimension, or those selected, in a call of its own. Again for a second dimension',
    )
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
    serve = command('serve', _serve, 'serve the page')
    serve.add_argument('--host', default='localhost', help='who can reach it: localhost, or 0.0.0.0 for the network')
    serve.add_argument('--port', type=int, default=8000)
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


def _serve(project: Project, folder: Path, args: argparse.Namespace) -> None:
    """Serve the page. Bound to this machine, it answers to this machine's names alone."""
    here = ['localhost', '127.0.0.1']
    if args.agent and args.host not in here:
        raise ProjectError(
            'An agent may do on this machine whatever its command allows, and there are no users to tell who asks. '
            'So --agent goes with --host localhost alone'
        )
    agent = shlex.split(args.agent) if args.agent else None
    app = create_app(project.root, folder, here if args.host in here else None, agent)
    print(f'http://{args.host}:{args.port}')
    uvicorn.run(app, host=args.host, port=args.port, log_level='warning')


def _guide(project: Project, _: Path, args: argparse.Namespace) -> str:
    """The guide, with what a tile is as the class that reads one says it."""
    text = f'{Path(__file__).with_name("guide.md").read_text()}{inspect.getdoc(Tile)}'
    if not args.json:
        print(text)
    return text


def _solve(project: Project, folder: Path, args: argparse.Namespace) -> list[dict[str, Any]]:
    select, done = runs.selected(args.select), []
    each = {dim: _labels(project, dim, select.get(dim)) for dim in args.each}
    for labels in product(*each.values()):
        asked = select | {dim: [label] for dim, label in zip(each, labels, strict=True)}
        run, solved = runs.solve(project, asked, runs=folder)
        done.append({'select': asked, 'run': run.run, 'status': run.status, 'solved': solved})
        if not args.json:
            print(f'{runs.said(asked):<20} {run.run}  {run.status}{"" if solved else "  (already solved)"}')
            for line in (run.conflict or '').splitlines()[:8]:
                print(f'    {line}')
        done[-1] |= {'conflict': run.conflict} if run.conflict else {}
    return done


def _labels(project: Project, dim: str, some: Sequence[str] | None) -> list[str]:
    """The labels of *dim* that *some* name, and every one that the sources have by default."""
    spec, sources = project.spec, runs.sources_of(project)
    if some:
        return source.picked(spec, sources, dim, some)
    labels = source.order(spec, sources, dim)
    if labels is None:
        raise ProjectError(f"There is no dimension '{dim}'. There are: {', '.join(project.spec.dimensions)}")
    return labels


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
