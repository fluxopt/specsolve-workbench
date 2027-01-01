# Runs

A run is named by its question: the spec, every row of its sources, the axis and
the solver. Asking the same question again reads the run back. So once every label is
picked, `scenario=…` is the run of the whole model.

```text
runs/afd3bce2b5e3/         the archive, as specsolve writes it
runs/afd3bce2b5e3.json     a digest of each source, the queries that made them, who asked and at which commit
runs/theirs/               an imported archive, by the name you gave its folder
runs/.computed-1/          the terms of balances and the expressions that a chart has shown
runs/.drafts/<name>/       a draft, which is a git worktree with its own runs in it
```

specsolve works out the terms of a balance from an archive. That takes about 1.5 seconds
for a year of hours in 30 regions, once per run, and then they are read from the file.
`runs/.computed-1/` can be deleted at any time. A draft goes with
`workbench draft drop`. Its runs are links to the archives of the project, so they take no
room twice.

An infeasible solve is a run too. It keeps the constraints and bounds that
exclude each other, and `workbench solve` prints them. A solve that a limit stopped is
drawn if it has a solution, and the page marks the case and says how it ended.

## Archives from elsewhere

An archive that specsolve wrote anywhere is a case as soon as its folder is in `runs/`:

```python
specsolve.solve(spec, sources, archive='mine/runs/base')
specsolve.solve_over(spec, sources, over, archive='mine/runs/by_year')
```

- The case has the name of the folder. A link to a folder does as well as a copy.
- The page draws, compares and queries it as any other, and a server that is running shows
  it once you reload the page. The archive has its spec, its data and its answer, so there
  is nothing to set up.
- Archives of one solve, of an axis and of a rolling horizon go beside each other, and so do
  those of different models. A chart then has the cases that know what it shows.
- A folder without `spec.yaml` offers nothing that would need one: no solve, and no file to
  edit. `check` holds its dashboards and views to the archives instead, and
  names only what fits none of them.
- With `compare`, an archive has a case for each label of that dimension. One without the
  dimension is a case by the name of its folder. `status` calls it `imported`, as nobody knows
  whether it answers what the files ask now.
- An archive in another layout than specsolve now reads is left out, and `status` and the
  page say so. So is one of a model with a dimension named `run`, because every table has a
  column of that name.

## Queries

Each table has the case as its first column, by the name of the dimension that is compared. Here
that is `scenario`, and without `compare` it is `run`. Join on it with `using (scenario)`.

| Table | One row per |
|---|---|
| `cases` | case, for the run that answered it last: `archive`, `status`, `answered` for whether it has a solution, `together` for how many cases it answered as one, `select`, `commit`, `asked_at` |
| `records` | solve, so one per period here: `termination_condition`, `objective`, `solved_at`. Of cases solved as one, nobody knows the objective of each, so it is null |
| `primal.<variable>`, `dual.<constraint>`, `expression.<name>` | coordinate, with `value` |
| `terms.<constraint>` | coordinate and term of a balance, by its name in the column `term`, with `value` |
| `evaluate."<expression>"` | coordinate of an expression over the entries, with `value` |
| `source.<name>` | row of a source, as it was solved |
| a view, by its file's name | whatever it selects |

`total` alone finds `primal.total`; a dual and the terms of a balance need their schema. A query is one
`SELECT`. It reads `runs/`, writes nothing, and has no network. A query of a table that
does not exist is answered with the names of those that do.

`headline` is a view of `projects/pathway`, and `workbench query headline` prints a row per scenario:

```text
| scenario    | cost         | first_emissions | last_emissions | last_carbon_price |
|-------------|--------------|-----------------|----------------|-------------------|
| cheap_solar | 82747877.32  | 35304.66        | 22450.31       | 0.00              |
| base        | 87618565.43  | 37461.49        | 21416.66       | 0.00              |
| no_new_gas  | 87998207.63  | 37461.49        | 17897.62       | 0.00              |
| carbon_cap  | 88737774.89  | 37461.49        | 10000.00       | 217.27            |
| high_demand | 105128694.78 | 37461.49        | 28109.66       | 0.00              |
```

`cost` counts a plant in every year it stands. The model's own `capex` counts it
only in the year it is built, so a sum of the four objectives is no cost of the
pathway: by that sum, forbidding new gas would look cheaper than `base`.

`check` holds each view to the spec as well, over empty tables, so a view that
names a column the model no longer has is found before anything is solved.
