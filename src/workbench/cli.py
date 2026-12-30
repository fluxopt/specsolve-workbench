"""The command line over a project folder.

workbench check                              every scenario, binding and view held to the spec, nothing solved
workbench run                                every scenario
workbench status                             which scenarios have changed since they were solved
workbench run base --set solar_cost=0.7      one, with a lever moved
workbench inputs base cost                   what a binding returns
workbench query headline                     a view, or one SELECT in quotes
workbench compare base cheap_solar           what two runs ask differently, and what comes of it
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
import os
import shlex
import sys
from pathlib import Path
from typing import Any

import polars as pl
import uvicorn
import yaml
from specsolve.errors import SpecsolveError

from workbench import bindings, changes, drafts, effects, runs, team, warehouse
from workbench.check import check
from workbench.project import Project, ProjectError, Tile, Value
from workbench.serve import create_app


def main(argv: list[str] | None = None) -> None:
    """Run one command. Exits 1 on a problem, after printing each on a line of its own."""
    args = _parser().parse_args(argv)
    try:
        project = Project(args.project)
        found = args.command(project, (args.runs or project.root / 'runs').resolve(), args)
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

    command('check', _check, 'hold every scenario, binding, view and dashboard to the spec, and solve nothing')
    command('status', _status, 'say which scenarios have changed since they were solved')
    run = command('run', _run, 'solve scenarios, or read back the runs that already answer them')
    run.add_argument('scenarios', nargs='*', help='which to run; all by default')
    inputs = command('inputs', _inputs, 'print what the bindings of one scenario return')
    inputs.add_argument('scenario')
    inputs.add_argument('name', help='a parameter, a dimension or a relation of the spec')
    for added in (run, inputs):
        added.add_argument('--set', action='append', default=[], metavar='lever=value', help='move a lever; repeatable')
    query = command('query', _query, 'select from the runs')
    query.add_argument('sql', help='one SELECT, or the name of a view under views/')
    compare = command('compare', _compare, 'print what two runs ask differently, and what comes of it')
    compare.add_argument('one', help='a scenario that has run, or a run')
    compare.add_argument('other', help='a scenario that has run, or a run')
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
    update = command('update', _update, 'take in what the branch of the project has got since', draft)
    update.add_argument('name', nargs='?', help='which draft; by default the one whose folder this is')
    update.add_argument('--keep', choices=['draft', 'base'], help='whose lines stay where both have changed the same')
    drop.add_argument('--lost', action='store_true', help='even where it has work that is nowhere else')
    serve = command('serve', _serve, 'serve the page')
    serve.add_argument('--host', default='localhost', help='who can reach it: localhost, or 0.0.0.0 for the network')
    serve.add_argument('--port', type=int, default=8000)
    serve.add_argument(
        '--agent', help="a command that works on a task it reads, such as 'claude -p'; this machine only"
    )
    serve.add_argument(
        '--team', action='store_true', help=f'for a proxy that people sign in at, which shares {team.SECRET} with this'
    )
    command('guide', _guide, 'print what an agent has to know to work in a project folder')
    return parser


def _check(project: Project, _: Path, args: argparse.Namespace) -> dict[str, Any]:
    problems = check(project)
    if not args.json:
        for problem, scenarios in problems.items():
            some = f' (in {", ".join(scenarios)})' if scenarios else ''
            print(f'{problem}{some}', file=sys.stderr)
        if not problems:
            print(
                f'{len(project.scenarios)} scenarios, {len(project.views)} views and {len(project.dashboards)} dashboards hold to the spec'
            )
    return {'ok': not problems, 'problems': [{'problem': p, 'scenarios': s} for p, s in problems.items()]}


def _status(project: Project, folder: Path, args: argparse.Namespace) -> list[dict[str, Any]]:
    found = runs.status(project, folder)
    if not args.json:
        for one in found:
            print(f'{one["scenario"]:<20} {one["run"] or "-":<12}  {one["status"] or "-":<10}  {one["state"]}')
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


def _update(project: Project, folder: Path, args: argparse.Namespace) -> dict[str, Any]:
    draft = drafts.find(project, folder, args.name)
    if both := drafts.update(draft, args.keep):
        lines = '\n'.join('\n'.join((name, *clash)) for name, clash in both.items())
        raise ProjectError(
            f'Both have changed the same lines of {", ".join(both)}. Say whose stay: --keep draft for those after a +, '
            f'or --keep base for those after a -\n{lines}'
        )
    return drafts.state(draft)


def _serve(project: Project, folder: Path, args: argparse.Namespace) -> None:
    """Serve the page. Bound to this machine, it answers to this machine's names alone."""
    here = ['localhost', '127.0.0.1']
    if args.agent and args.host not in here:
        raise ProjectError(
            'An agent may do on this machine whatever its command allows, and there are no users to tell who asks. '
            'So --agent goes with --host localhost alone'
        )
    # Out of the environment, so that no solve and no git hook that this starts gets it as well.
    secret = os.environ.pop(team.SECRET, '') if args.team else None
    if secret is not None and args.agent:
        raise ProjectError('An agent could read what a server of a team signs in to GitHub with. Leave out --agent')
    if secret is not None and len(secret) < team.LONG:
        raise ProjectError(
            f'--team needs a secret of {team.LONG} characters or more in {team.SECRET}, which the proxy has too'
        )
    agent = shlex.split(args.agent) if args.agent else None
    app = create_app(project.root, folder, here if args.host in here else None, agent, secret)
    print(f'http://{args.host}:{args.port}')
    uvicorn.run(app, host=args.host, port=args.port, log_level='warning')


def _guide(project: Project, _: Path, args: argparse.Namespace) -> str:
    """The guide, with what a tile is as the class that reads one says it."""
    text = f'{Path(__file__).with_name("guide.md").read_text()}{inspect.getdoc(Tile)}'
    if not args.json:
        print(text)
    return text


def _run(project: Project, folder: Path, args: argparse.Namespace) -> list[dict[str, Any]]:
    done = []
    for scenario in args.scenarios or project.scenarios:
        run, solved = runs.run(project, scenario, _changes(args), runs=folder)
        done.append({'scenario': scenario, 'run': run.run, 'status': run.status, 'solved': solved})
        if not args.json:
            print(f'{scenario:<20} {run.run}  {run.status}{"" if solved else "  (already solved)"}')
            for line in (run.conflict or '').splitlines()[:8]:
                print(f'    {line}')
        done[-1] |= {'conflict': run.conflict} if run.conflict else {}
    return done


def _inputs(project: Project, _: Path, args: argparse.Namespace) -> pl.DataFrame:
    sources = bindings.Bindings(project, project.case(args.scenario, _changes(args))).resolve()
    if args.name not in sources:
        raise ProjectError(f"model.yaml declares no '{args.name}'. It declares: {', '.join(sources)}")
    return _shown(sources[args.name], args)


def _query(project: Project, folder: Path, args: argparse.Namespace) -> pl.DataFrame:
    return _shown(warehouse.query(project, args.sql, runs=folder), args)


def _compare(project: Project, folder: Path, args: argparse.Namespace) -> dict[str, Any]:
    found = runs.compare(folder, args.one, args.other) | effects.read(project, folder, args.one, args.other)
    if not args.json:
        print(f'{args.one} is run {found["runs"][0]}, {args.other} is run {found["runs"][1]}')
        for name, (one, other) in found['levers'].items():
            print(f'lever {name}: {one} -> {other}')
        for line in found['spec']:
            print(line)
        for name, rows in found['sources'].items():
            print(f'source {name}: ' + ('only one of them has it' if rows is None else f'{rows.height} rows differ'))
            if rows is not None:
                _shown(rows.head(5), args)
        _shown(found['objective'], args)
        if found['figures'] is not None:
            _shown(found['figures'], args)
        for of in effects.OF:
            print(f'{of} that move most:' if found[of] else f'no {of} move')
            for move in found[of][:8]:
                print(f'  {effects.said(move)}')
    return found


def _changes(args: argparse.Namespace) -> dict[str, Value]:
    """``--set lever=value``, each value read as JSON where it is JSON, and as YAML reads it otherwise."""
    changes = {}
    for text in args.set:
        name, equals, value = text.partition('=')
        if not equals:
            raise ProjectError(f"--set {text} has no '='. Write --set lever=value")
        try:
            changes[name] = json.loads(value)
        except json.JSONDecodeError:
            changes[name] = yaml.safe_load(value)
    return changes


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
