# The project folder

A project folder is one call of specsolve, with a file for each argument:

```text
sps.solve_over(spec, sources, over, solver_name=…, solver_options=…, start=…, archive=…)
               │     │        └──────────────── solve.yaml ────────────────┘  └─ runs/
               │     └─ sources/   a table, or a query that makes it, for each name in the spec
               └─ spec.yaml
```

So you can go on from any archive: copy its `spec.yaml` and its `sources/` into a folder,
change them, and solve. If it was solved along an axis, its `axis.json` is what `solve.yaml` has under `over`.
A folder that has no spec is described in [Archives from elsewhere](runs.md#archives-from-elsewhere).

[`projects/pathway`](../projects/pathway) is the planner of
[specsolve-showcase](https://github.com/fluxopt/specsolve-showcase), as a folder.
[`projects/regions`](../projects/regions) is another model for the same tool, at real
size: a year of 8,760 hours in ten regions with batteries.
[`projects/trade`](../projects/trade) is a third: nine zones that trade power over 15 lines, a
year in steps of three hours, with invented numbers. It is made of files alone, and so is
every chart on its dashboards.

```text
runs/              the archives, outside git

spec.yaml          the spec, in mathspec's language
sources/           a file per name the spec declares: a table, or a query that makes it
data/              raw tables, for those queries to read
solve.yaml         the other arguments of the solve, if it is not one by HiGHS

dashboards/        entries of the spec, expressions and views, as tables and charts
units.yaml         what each entry is in
colors.yaml        what labels are drawn in
places/            where the labels of a dimension are, for a map
views/             queries over the runs
```

Only `runs/` is needed to look at results. The second group is the call that solves it,
and the third says how results are drawn. Leave out any file that you have no use for.

## Sources

Each name that the spec declares has its source in a file of that name. `sources/cost.csv` or
`sources/cost.parquet` is the table as specsolve takes it, and an archive has it too. Where raw
tables have to be joined first, the file is a query. `sources/load.sql` is the whole of `load`:

```sql
select scenario, year, day, hour, round(peak_mw * factor * share, 3) as value
from raw.load_shape
join raw.typical_day using (day)
join raw.demand_outlook on true
join raw.scenario on demand_outlook = outlook
```

- `raw.<table>` is a file under `data/`.
- A parameter's source has the dimensions the spec declares and `value`, and no other column.
- A dimension's source has its labels, and a query of them needs an `order by`: the order of
  the rows is the order of the labels.
- A mapping has a source by its subject and its own name: `sources/unit.site.sql`
  returns `unit` and `site`. As a polars function it is called `unit_site`.
- A dimension with members, such as `link: {over: [from_site, to_site]}`, is one
  column per member, in a source, a query and a tile alike.
- An alias has no source: it takes the labels of its dimension.
- A parameter's rows may come in any order. A missing row, a repeated one and a
  label the spec does not know are each refused, by name.

SQL reads `data/` and nothing else. Where SQL gets awkward, a source is made by a polars
function instead, such as [`avail.py`](../projects/pathway/sources/avail.py). Python
can do anything a program can, so run only functions you have read.

## Scenarios

The workbench knows nothing of scenarios. A model that has some declares them as a dimension
like any other, and its data fills it:

```text
position,scenario,demand_outlook,solar_cost,co2_policy
1,base,reference,1.0,none
2,carbon_cap,reference,1.0,tightening
3,cheap_solar,reference,0.6,none
```

- **To add one**, add its row.
- **To let one more number differ**, give that parameter the dimension in `spec.yaml`, and
  the column in its source.
- **To let a rule differ**, write it with a `where`, as in
  `where: scenario == 'no_new_gas' and generator == 'gas'`.

`compare: scenario` in `dashboards/overview.yaml` puts its labels beside each other: each is a
case then, with a colour, a row in the key figures, and a tick on the left. Compare another
dimension the same way, such as `compare: region`. Without `compare`, each run is a case.

## Solving

```bash
uv run workbench solve                                      # all of the sources, in one call
uv run workbench solve year=2030,2035                       # two of the years
uv run workbench solve scenario=base year=2030              # a part of two dimensions
uv run workbench solve snapshot=2030-01-01..2030-01-07      # a week, by its first and its last day
```

These select from the sources, and every dimension is alike there. Two labels with `..` between
them are all from the one to the other. How the model is solved is a
fact of the project. `solve.yaml` has it, as the other arguments of `specsolve.solve_over` by
their own names. Leave the file out for one solve by HiGHS:

```yaml
over: {each: label, dim: year, carry: {existing: total}}
solver_name: highs
solver_options: {time_limit: 600}
start: previous
```

*Solve…* in the page writes this file for you. It begins with the dimensions whose labels the model
ties in no way, as a part of them has the same answers that it has among all. mathspec reads that
from the spec, so no name is special. Those with an order come next, and the others are folded. A
dimension has these ways to be solved, and the page offers only those that the model allows:

| In the page | Is | For |
|---|---|---|
| *Together* | one solve | any dimension |
| *One by one* | `over: {each: label, dim: …}`, an `EachLabel` | one that the model does not tie together, such as `scenario` or `year` |
| *In windows* | `over: {each: window, dim: …, horizon: 168, lookahead: 24}`, an `EachWindow` | the same, if it is `ordered` |

- **Together** takes one start and one place on disk. If one label has no solution, then none has.
- **One by one** solves a smaller model for each label, all into one archive. A label without a
  solution leaves the others solved, unless they take something over from it. A solve goes along
  one dimension, so any other is solved together in each of them.
- **A change to the data** asks for the whole solve again, however it is cut. To solve one label
  alone, select it: `workbench solve scenario=base` has an archive of its own, which a change to
  another scenario leaves as it is. The button at the top right solves the cases that have changed.
- **`carry`** hands a variable of one solve to a parameter of the next. Here each year starts with
  the plants that the one before it left standing. Both have the same dimensions, but for the one
  that is cut, which only the variable may have. The page lists the pairs that fit. Without an
  order there is no solve before, so a dimension like `scenario` has nothing to carry.
- **Together or one by one** is a choice for the years of `pathway`. Together, each year is
  planned with the later ones in view. One by one, it has only what came before.
- **`start`** is where the solver begins each solve after the first: at the answer before it, or
  with `null` anew.

`check` holds all of this to the model before anything is solved.

## Places

A query under `places/` says where the labels of a dimension are, in degrees.
`places/bus.sql` is all that a map of regions needs:

```sql
select bus, lon, lat from raw.region
```

No solve reads it, so a place that is corrected leaves every run as it is. `check` refuses
a label that is in two places, and a number that is no longitude or latitude, such as the
metres of a projected grid. A label that has no place is named under the map, and is in
its table. Another name for the labels of a dimension, such as `origin: {alias: bus}`, has
the places of that dimension. The borders are those of
[Natural Earth](https://www.naturalearthdata.com), which draws them as they are held rather
than as they are claimed.

## Where a calculation goes

| The calculation | Where |
|---|---|
| is part of the optimisation, or several charts need it | a named expression in `spec.yaml` |
| follows from the entries, for one chart | the `show` of a tile |
| joins, converts a unit, resamples, picks the top ten | the query of a source, or a view |
| downloads or cleans a source | a script of your own that writes to `data/` |
