# Working in a project folder

A project folder is an optimisation model with its data, its scenarios and its charts, all of it
files. Each of them is there only where it is needed: a folder with nothing but `runs/` is a project
too, whose results can be queried and drawn. You change the files, check them, solve what a change
touches, and say what came of it.

## The loop

```bash
workbench check                    # every problem in every file, without a solve; run it after each change
workbench status                   # which scenarios a change has touched: current, changed or unsolved
workbench run cheap_solar          # solve one, or all of them without a name; what is solved is read back
workbench review --branch          # what your change does to each scenario it touches, before and now
workbench compare base cheap_solar # what two scenarios ask differently, and what comes of it
workbench query headline           # a view, or one SELECT in quotes
```

Each prints JSON with `--json`, and exits with 1 and the problems where there are any. Solve what
your change touches before you call it done, and review it. A run can take minutes, so solve the
scenario that shows the effect first.

## The files

| File | What it is | When to change it |
|---|---|---|
| `model.yaml` | the spec, in the language of mathspec | the maths of every scenario changes |
| `patches/<name>.yaml` | a change of the spec, laid over it by the scenarios that name it | one scenario has other maths |
| `scenarios.yaml` | `levers`, `sweep` and `solver`, and under `scenarios` each by its name: `description`, `levers: {name: value}`, `patches: [name]` | another case, or a new lever |
| `data/` | raw tables, csv or parquet | other numbers; say where they are from |
| `bindings/<name>.sql` | the query that makes one input of the spec from `raw.<file>` | an input is new, or is made in another way |
| `places/<dimension>.sql` | where its labels are: the label, `lon`, `lat` | a map |
| `units.yaml` | what each entry is in, and what a label of a scale counts: `{p: MW, hour: h}` | a new quantity |
| `views/<name>.sql` | a query over the runs | a table that no entry and no expression gives |
| `dashboards/<name>.yaml` | a board: `title`, `description`, `filters`, `tiles` | a chart somebody should see |
| `dashboards/overview.yaml` | the board to start on, and for all of them `figures`, the view with the key figures, `colors` and `reference` | another key figure or colour |

`runs/` is what was solved. Never write there. A folder in it that has no `.json` beside it is an
archive that somebody else solved and put there. It is a case by the name of its folder.

- A parameter's binding returns its dimensions and `value`, and a dimension's its labels in order.
  A lever is `$name` in it. `workbench inputs base <name>` prints what a binding returns.
- A number that the entries give, such as `sum(weight * p, over=day)`, is the `show` of a tile. One
  that several charts need belongs in a named expression of `model.yaml`, and not in a view.
- Look at a file of the same kind before you write a new one. Keep its style, and its comments.
- Change as little as does it. The change is read by a person, next to its effect on the results.

## The tables of a query

`scenarios` has a row for each scenario with its `run` and whether that has a solution, as
`answered`, and `solves` one for each solve with its `objective`. An entry of the spec is
`primal.<variable>`, `dual.<constraint>`, `expression.<name>`, `source.<input>`,
`terms.<constraint>` for the terms of an equation, or `maths."<expression>"` for any expression over
them. Each has its dimensions, `value` and `run`, so `join scenarios using (run)` says which scenario
a row is of. A query that names a table there is none of is answered with those there are.

## A change beside the project

Work in a draft, so that the project stays as it is until somebody has looked at the change:

```bash
workbench draft new cheaper_solar --about 'what if solar costs half'   # prints its folder; work there
workbench draft list                                                    # every draft, and how it stands
workbench draft propose --title 'Solar costs half as much' --text '…'   # commit, push, open a pull request
```

Propose a change only if you were asked to. The pull request says by itself what the change does to
the results of each scenario that is solved, so solve them first. The text is for why.

## Tiles

What a tile of a dashboard says, key by key:

