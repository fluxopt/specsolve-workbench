# Working in a project folder

A project folder is an optimisation model with its data and its charts, all of it files. Each of
them is there only where it is needed: a folder with nothing but `runs/` is a project too, whose
results can be queried and drawn. You change the files, check them, solve what a change touches,
and say what came of it.

## The loop

```bash
workbench check                    # every problem in every file, without a solve; run it after each change
workbench status                   # which cases a change has touched: current, changed or unsolved
workbench solve                    # solve the spec with its sources in one call; what is solved is read back
workbench solve scenario=base      # only this label of a dimension, or several as scenario=base,cheap_solar
workbench solve snapshot=2030-01-01..2030-01-07 # all from one label to another; a day is all of its times
workbench review --branch          # what your change does to each case it touches, before and now
workbench compare base cheap_solar # what makes two cases differ, and what comes of it
workbench evaluate "sum(p, over=hour)" # an expression at the solution of every case; without over= it adds up the cases too
workbench query headline           # a view, or one SELECT in quotes
```

Each prints JSON with `--json`, and exits with 1 and the problems where there are any. Solve what
your change touches before you call it done, and review it. A run can take minutes, so solve the
one label that shows the effect first.

## Cases

What is put beside another is a case. `dashboards/overview.yaml` says what they are, as `compare`,
with the name of a dimension, such as `compare: scenario`. Every label of it is a case then, whether
it was solved with the others or alone. Without `compare`, each run is a case of its own.

A scenario is therefore nothing but a label of a dimension that the model declares and the data
fills. To add one, add its rows to the tables under `data/` that have a column for it. To have it
differ in one more number, give that parameter the dimension in `spec.yaml` and in its source. To
have it differ by a rule, write the rule with a `where`, as `where: scenario == 'no_new_gas'`. Any
other dimension can be compared the same way.

## The files

A solve is one call, `specsolve.solve_over(spec, sources, over, …)`, and the first four rows are its
arguments. The others say what is drawn.

| File | What it is | When to change it |
|---|---|---|
| `spec.yaml` | the spec, in the language of mathspec | the math changes |
| `sources/<name>` | one for each name that the spec declares: a table, `.csv` or `.parquet`, or `.sql` or `.py`, which makes it from `raw.<file>` | an input is new, has other numbers, or is made in another way |
| `data/` | raw tables, csv or parquet, for `sources/` to read | other numbers, or one more scenario; say where they are from |
| `solve.yaml` | the other arguments, by their own names, where the model is not one solve by highs: `over`, `solver_name`, `solver_options`, `start` | another axis, another carry, a solver option |
| `places/<dimension>.sql` | where its labels are: the label, `lon`, `lat` | a map |
| `units.yaml` | what each entry is in, and what a label of a scale counts: `{p: MW, hour: h}` | a new quantity |
| `colors.yaml` | what the labels of a dimension, or of a column of a view, are drawn in: `{generator: {wind: blue}}`. The colours are blue, orange, teal, yellow, pink, green, purple and red | a label that should have a colour of its own |
| `views/<name>.sql` | a query over the runs | a table that no entry and no expression gives |
| `dashboards/<name>.yaml` | a dashboard: `title`, `description`, `filters`, `tiles` | a chart somebody should see |
| `dashboards/overview.yaml` | the dashboard to start on, and for all of them `compare`, the dimension whose labels are the cases, `figures`, the view with the key figures, and `reference`, the case that the others are compared with | another key figure |

`runs/` is what was solved. Never write there. A folder in it that has no `.json` beside it is an
archive that somebody else solved and put there. It is a case by the name of its folder, or has one
for each label of what is compared.

- A parameter's source has its dimensions and `value`, and a dimension's its labels in order.
  `workbench sources <name> scenario=base` prints one as a solve gets it.
- A number that the entries give, such as `sum(weight * p, over=day)`, is the `show` of a tile. One
  that several charts need belongs in a named expression of `spec.yaml`, and not in a view.
- Look at a file of the same kind before you write a new one. Keep its style, and its comments.
- Change as little as does it. The change is read by a person, next to its effect on the results.

## The tables of a query

Every table has the case it is of in its first column, which is called as what is compared:
`scenario` with `compare: scenario`, and `run` without. `cases` has a row for each with its
`archive`, whether it has a solution, as `answered`, and how many were solved `together`. `records`
has one for each solve with its `objective`, which is null where several cases were solved as one.
An entry of the spec is `primal.<variable>`, `dual.<constraint>`, `expression.<name>`,
`source.<name>`, `terms.<constraint>` for the terms of a balance, or `evaluate."<expression>"`
for any expression over them. Each has its dimensions and `value`, so two are joined by the case
and what else they share, as `using (scenario, year)`. A query that names a table there is none of is answered with those there are.

## A change beside the project

Work in a draft, so that the project stays as it is until somebody has looked at the change:

```bash
workbench draft new cheaper_solar --about 'what if solar costs half'   # prints its folder; work there
workbench draft list                                                    # every draft, and how it stands
workbench draft propose --title 'Solar costs half as much' --text '…'   # commit, push, open a pull request
```

Propose a change only if you were asked to. The pull request says by itself what the change does to
the results of each case that is solved, so solve them first. The text is for why.

## Tiles

What a tile of a dashboard says, key by key:

