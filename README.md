# specsolve-workbench

Look at what [specsolve](https://github.com/fluxopt/specsolve) has solved. Put its
archives into a folder, and a page in the browser draws any part of each model, compares
the answers, and keeps a chart as a few lines of a dashboard file in the same folder.

```bash
uv sync
mkdir -p mine/runs && cp -r path/to/archive mine/runs/base   # as solve(…, archive=…) writes it
uv run workbench serve --project mine
```

The workbench solves too, if the folder has a spec. The folder is then one call of specsolve,
with a file for each argument:

```text
sps.solve_over(spec, sources, over, solver_name=…, solver_options=…, start=…, archive=…)
               │     │        └──────────────── solve.yaml ────────────────┘  └─ runs/
               │     └─ sources/   a table, or a query that makes it, for each name in the spec
               └─ spec.yaml
```

So you can go on from any archive: copy its `spec.yaml` and its `sources/` into a folder,
change them, and solve. If it is a sweep, its `axis.json` is what `solve.yaml` has under `over`.
A scenario is a label of a dimension that the model declares, and you add one as rows of data.
The rest of this page is about such a folder, and
[Archives from elsewhere](#archives-from-elsewhere) about one that has none.

The commands have the names of specsolve where it has one. Each prints JSON with `--json`, so a
script or an agent uses the same ones as a person.

```bash
cd projects/pathway

uv run workbench check                              # hold everything to the spec, solve nothing
uv run workbench solve                              # the spec with all of its sources
uv run workbench solve scenario=base                # only that label of a dimension
uv run workbench evaluate "sum(p, over=[day, hour])" # an expression at the solution of every case
uv run workbench query headline                     # a view over the answers
uv run workbench compare base cheap_solar           # what two cases ask differently, and what comes of it
uv run workbench status                             # which cases a changed file has outdated
uv run workbench review                             # what has changed since the last commit, and what it does
uv run workbench draft new cheaper_wind             # change something beside the project, see Drafts
```

`headline` prints one row per scenario:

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

## The page

Build it once, with Node 22 or later, and serve the project folder:

```bash
npm --prefix page ci
npm --prefix page run build
uv run workbench serve --project projects/pathway
```

It prints its address, which is `http://localhost:8000/#key=` with a key behind it. Open that,
or have `--open` do it. *Other projects* in the menu at the top left has
the projects that were opened on this machine. There you open any other folder that has a
`spec.yaml`, or archives in `runs/`, or make a new project as a copy of an example. `workbench
serve` in a folder without a project starts there, and `workbench new my-study` makes one from
the command line. To open a project is to run it, because its sources may be Python, so open
what you trust.
A server that other machines reach, with `--host`, has the project it was started with alone.

The cases and everything the model is made
of are on the left. Tick two cases, and every chart compares them.

- **Boards** are the dashboards of the project, and the page starts on the first of
  them, the overview. It has the key figures of every case side by side. Then, for
  each case, it says which sources differ from those of the first, and which quantities
  and prices that moves most. Each of these is a link to its chart.
  *Add to board* puts a chart of yours on a board.
- **Explore** draws any parameter, variable, expression or dual of the spec, without SQL
  and without a file. Each of its columns is a card, and what a chart has to show
  them with are the blue features: the X axis, colour and panels. Drag a feature to
  another column, and the two change places. The cards say what comes of it before
  you let go, and no other column changes. A click on a card asks up to three things:
  which of its *Values* are drawn, *As* what, and how to *Aggregate* them. One value
  alone leaves nothing else to ask, and what has a colour or a panel each is not
  aggregated. A line under the chart says what was done to the numbers. Beside it are
  the entry's maths, what it is made from, and for a parameter the query that made its source.
  *Shown* takes an expression as well, such as `sum(weight * p, over=day)`, and draws it
  from the answers there are, without another solve.
- **Review** puts what a change writes beside what it does: the files that differ
  from the last commit or from `main`, and for each case they touch, the
  results before and after. Of a board it draws each chart that is written otherwise,
  or whose view is, as it was beside what it is. Two cases compare the same way.
- **More** has the *Model*, which is the spec as maths and as YAML, and *SQL*, a query over
  every run for what one entry cannot say. *Files* on the Model page changes `spec.yaml`,
  `solve.yaml` and the CSV files under `sources/` and `data/`.

A board is shaped where it stands. Drag a tile by its head and resize it by its
corner, or do both from the keyboard: on the grip of a tile, the arrow keys move it
and with Shift they resize it. A chart takes the size of its tile. *Add* puts a text
in Markdown, the key figures or the differences on the board. The menu of a tile
doubles, describes or removes it, and sets the ends of its axis, its unit, and whether
the largest comes first. *Undo* takes back every step, and nothing is in the file until
it is saved. A phone has the tiles under each other, in the order of the file.

The same menu gives the numbers of a tile as CSV, with every digit they have, and the
tile as a PNG for a slide. *Show YAML* has the lines of the file that the tile is, with
the line they start on, to copy to another board or to hand to an agent. Of a tile that is
not saved yet it has what a save would write. The menu of the board prints all of it on one
sheet, which the browser also saves as a PDF.

*Solve…* is the call of specsolve as a form, with a line for each dimension: which of its labels,
and how they are [solved](#solving). What few need is folded, and so is the solver. *Python* shows
the call that it comes to. The answers join the cases. To try something else, add a row to a table
in *Files*. The address of the page has all that is on screen, so a link shows the same view to
somebody else who has the key.

A year of hours is drawn in steps that fit the screen, such as the average of each
day, and the chart says which. Drag over a part of it to look closer, or type its first and
last day in the menu of its card, and the steps get finer. As a *Duration curve* it is every hour from the highest to the lowest, and
the pointer says for how many hours a price is at least so high. *Hour by day* has the
hours of a day down and the days across, so a noon in summer and an evening in winter are
each in one corner. A line over the *Hour of the day* is the average day.

*Equations* on the left are constraints whose two sides are equal. Each opens as a chart of its
terms: what supplies a region is above zero, and what takes from it is below. The chart
comes from the constraint, so there is nothing to set up, and both sides are equal at
every hour. A technology has the colour that it has everywhere else.

*Change from base* draws how far each number is from that of the first case you ticked.
It works on every kind of chart, and what is alike in both cases disappears. So the hours
in which dear gas moves the price are seen without comparing two pictures by eye.

Regions with [places](#places) go on a *Map*. A circle is as large as its number, and has
the technologies as slices. Prices do not add up, so they have a shade and all one size.
The borders come with the page, so a map asks no other server for anything.

What runs from one region to another is an arrow on that map, by a click on *Flows*. It is as
wide as its number, and keeps to the right of its way, so both directions are seen. How full
a line is, or what more of it would be worth, does not add up. Those arrows have a shade
and all one width. *Sankey* draws the same as ribbons, and also what has no place on a map,
such as which technology supplies which region. On both, a column is *From* one end or *To*
the other.

What breaks stays small. A tile that cannot be drawn says so in its own place, and
the others stay. While the server is away the page says that too, keeps what is on
screen, and reads everything again once the server is back.

The page writes `dashboards/<name>.yaml`, `spec.yaml`, `solve.yaml` and the CSV files under
`sources/` and `data/`, and nothing else in the project. They are the files a person would
write: each keeps its comments, and its difference to the last commit is
the change that was made. If somebody else has changed the file in the meantime,
the page does not write over it. Queries and Parquet files are edited outside it.

The model is edited in [mathspec-editor](https://github.com/fluxopt/mathspec-editor),
which colours, completes and explains what the file declares. A text that mathspec
refuses is not written. It stays in the editor, with the refusal on its line. The
editor and the solver both read mathspec 0.5.0a2. The version of the editor is a
commit in [`page/package.json`](page/package.json).

An edited file shows at once. What the server has drawn it remembers for as long
as the project's files and the runs are as they were, so a second visit to a board
is answered at once. A restart loses nothing but the queue of solves. A solve is a
`workbench solve` in a process of its own, one at a time. To work on the page itself,
run `npm run dev` in `page/` beside the server, and open its address with the same `#key=…`.

Nobody gets an answer without the key, and so no other user of a shared computer does:

- The key is a new one each time the server starts. The browser keeps it, so a second tab needs
  only `http://localhost:8000`. A page that is open when the server starts again keeps what is on
  it, and goes on once the new address is open in any tab.
- `WORKBENCH_KEY` in the environment is the key instead, where it has to stay the same. It is not
  an option of the command, because everybody on a computer can read how a program was started.
- For the same reason `--open` opens a file that leads to the address and that only you can read.
  Some browsers may not read it either, such as a Firefox from snap. Open the printed address then.
- A program says the key in a header: `Authorization: Bearer <key>`.

There are no users. `serve` answers this machine alone unless `--host` says otherwise,
and then everyone who has the key can solve, query, save dashboards, data and the model,
and push a draft to `origin` as you. Over a network the key and all else is sent as it is,
without encryption. A page of another site that is open in the same browser can change nothing.

## The app

[`desktop/`](desktop) is the same page in a window of its own, for Linux, macOS and Windows.
It brings its own Python with specsolve and the solver, so whoever installs it needs neither
Python nor Node. It starts on the projects of the machine, *Choose…* opens the system's own
window for a folder, and a board is printed to a PDF as large as the board. The server starts
and ends with the window.

```bash
npm --prefix page ci && npm --prefix page run build
cd desktop
npm ci
npm start               # over this repository, to work on it
npm run runtime         # the Python that is packed with it
npm run dist            # the installer for this system, in dist/
```

- *Settings…* in the first menu opens a file with the command for an [agent](#agents). It is
  read when the app starts.
- Data that Python makes has the packages of the app and no others. A project that needs more
  is served from the command line, by a Python that has them.
- The app is about 880 MB on disk and its installer 250 MB, most of which is Python and what it
  needs. On Debian and Ubuntu, `sudo apt install ./dist/*.deb` installs it.
- The [workflow](.github/workflows/desktop.yml) packs and tests it on each system. It signs the
  app if the repository has the secrets `MAC_CERTIFICATE` and `WINDOWS_CERTIFICATE`, each with its
  `_PASSWORD`, and Apple notarizes it with `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD` and
  `APPLE_TEAM_ID`. Unsigned, macOS and Windows warn whoever opens it.

## Drafts

A draft is a change beside the project. It has a copy of every file on a git branch of its
own, so the project stays as it is until somebody accepts the change. It needs git on the
machine, and all the rest works without.

1. *New draft* in the menu at the top left starts one from the last commit. It may take
   along what you have changed since then.
2. The page over a draft is the page of the project, with a blue line on top. Every save
   there is a commit, so people who do not use git still get the whole history.
3. *Review* has all that the draft changes, what that does to the results of each
   case it touches, and the charts it changes, before and now.
4. *Propose* pushes the branch to `origin` and opens a pull request. Below your text it
   says what the change does to the cost and to the quantities that move most.
   *Discard* removes the draft, and first says what is nowhere else.

What is solved already is not solved again. A draft starts with the runs of the project,
and finds the runs of the other drafts when it asks the same question. All of them share
one queue, so one solve runs at a time.

The command line does the same. A draft is a folder like any other project folder, so
every command works in it without a flag:

```bash
uv run workbench draft new cheaper_wind --about 'what if wind costs a third less'
cd runs/.drafts/cheaper_wind/projects/pathway       # new prints this folder
uv run workbench solve
uv run workbench review --branch                    # what this draft does to the results
uv run workbench draft propose --title 'Wind costs a third less'
```

`propose` opens the pull request with GitHub's [`gh`](https://cli.github.com), as whoever
is signed in there. Without it the branch is pushed all the same, and you get the address
to open the pull request at. Files under `sources/` and `data/` that git ignores are copied into a draft,
but no pull request has them.

## Agents

An agent changes the same files as you do, checks them with the same commands, and works
in a draft, where a person looks at the result. `workbench guide` tells it all it has to
know, and [`projects/AGENTS.md`](projects/AGENTS.md) points it there. So any agent that
has a shell can work here: start it in the folder of a draft, which *Review* names.

Or give it its task in the page. `serve` takes the command to start, and *Review* then has
a box to write the task in:

```bash
uv run workbench serve --project projects/pathway \
  --agent 'claude -p --permission-mode acceptEdits --allowedTools "Bash(workbench *)"'
```

- The command reads the task from its input, works in the folder of the draft, and prints
  what it has to say. The page follows it while it works, and *Stop* ends it with all that
  it has started.
- When it ends, what it changed is a commit with the task and its last words. It proposes
  nothing on its own. The next task gets the one before it and its answer.
- What an agent may do on your machine is up to its command alone. The draft is no fence.
  So `--agent` goes with `--host localhost` only, because there are no users to tell who asks.

## The project folder

[`projects/pathway`](projects/pathway) is the planner of
[specsolve-showcase](https://github.com/fluxopt/specsolve-showcase), as a folder.
[`projects/regions`](projects/regions) is another model for the same tool, at real
size: a year of 8,760 hours in ten regions with batteries.
[`projects/trade`](projects/trade) is a third: nine zones that trade power over 15 lines, a
year in steps of three hours, with invented numbers. It is made of files alone, and so is
every chart on its boards.

```text
runs/              the archives, outside git

spec.yaml          the spec, in mathspec's language
sources/           a file per name the spec declares: a table, or a query that makes it
data/              raw tables, for those queries to read
solve.yaml         the other arguments of the solve, if it is not one by HiGHS

dashboards/        entries of the spec, expressions and views, as tables and charts
units.yaml         what each entry is in
places/            where the labels of a dimension are, for a map
views/             queries over the runs
```

Only `runs/` is needed to look at results. The second group is the call that solves it,
and the third says how results are drawn. Leave out any file that you have no use for.

### Sources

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
function instead, such as [`avail.py`](projects/pathway/sources/avail.py). Python
can do anything a program can, so run only functions you have read.

### Scenarios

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

### Solving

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

### Places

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

### Dashboards

A tile shows an entry of the spec, an expression over the entries, or a view:

```yaml
# dashboards/pathway.yaml, in part
title: Pathway
filters: {scenario: many}
tiles:
  - {title: Emissions, show: emissions, mark: line, x: year, color: scenario, unit: tonnes a year}
  - {title: Energy, show: "sum(weight * p, over=[day, hour])", mark: area, x: year, color: generator, facet: scenario}
  - {title: Cost over the pathway, view: headline, mark: bar, x: cost, y: scenario}
```

- `show` takes a name as a query does: `p`, `emissions`, `dual.balance`. Its
  number is what is drawn, so a tile does not name it. Every dimension it has is
  on a channel, held by `at: {day: winter}`, or put together by `over: {hour: sum}`,
  which may also be `mean`, `max` or `min`. One that is nowhere is refused, by name.
- `show` also takes any expression that mathspec would take in the model, such as
  `weight * p`, `dual(balance) / weight` or `sum(p) / sum(avail * total)`. specsolve works
  it out from the answer of each run, so nothing is solved again. A quotient has no value
  where its divisor is zero.
- `show: terms.balance` takes the constraint `balance` apart. It has the dimensions of the
  constraint and `term`, which goes on a channel, as in `color: term`. All the terms come
  to nothing together, so putting them together is refused, and so are the terms of a limit.
- `against: base` draws the change from the case `base`, which is not drawn itself. It
  is the change of what the tile makes of the numbers, so with `over: {hour: max}` it is
  how far the peak moves. An amount that only one case has counts as zero in the other.
  A price that only one has is left out.
- `range: {snapshot: [2030-06-01, 2030-06-30]}` keeps a stretch of a scale, both ends
  and all of the last day included. `every: {snapshot: day}` draws a scale in steps,
  or `every: {hour: 6}` where its labels are numbers. A step is the average of what is
  in it, unless `over` says otherwise.
- A channel may name a part of a time: `x: snapshot.hour` is the average day, and there
  are `snapshot.weekday` and `snapshot.month`. With `mark: cells`, `x: snapshot`,
  `every: {snapshot: day}` and `y: snapshot.hour`, each hour of each day is a cell.
- `duration: [snapshot]` in place of `x` makes a `line` a duration curve. It sorts every
  number of the dimensions it lists from the highest, over how long each lasts.
  `lasts: weight` says how long that is, as an entry or an expression. So
  `duration: [hour, day]` sorts the hours of typical days into a year.
- `view` is a query under `views/`, for what one entry cannot say. The tile names
  the columns to draw.
- `summary` is a tile the page lays out on its own: `figures`, the key figures of each
  case, or `differences`, what makes each of them differ from the first.
- `text` is a tile of its own words, in Markdown, with maths as `` $`x^2`$ ``. It needs
  no title.
- `place: {left: 6, width: 4, height: 12}` puts a tile of any kind on a board of 12
  columns. Each part may be left out. The tile then stands beside the one before it
  where there is room, half as wide as the board or all of it for a table or a facet,
  and as high as its content. A row is 20 pixels. Each tile goes up as far as the ones
  before it in the file let it. So a tile that is moved is a few lines that are moved,
  and one that is resized is one line that is changed.
- `mark` is `table`, `bar`, `grouped`, `line`, `area`, `cells`, `map` or `sankey`. `bar`
  stacks what `color` tells apart, and `grouped` puts it side by side.
- `mark: map` has a circle at the place of each `x`, and `color` cuts it into slices. A pie
  of what does not add up is refused, such as one of cases, prices or peaks. Give each
  a map of its own with `facet`.
- `mark: map` with a `to` has arrows, from the place of each `x` to that of its `to`, such
  as `x: origin, to: bus`. A flow below zero runs the other way. A change keeps its
  direction and has a colour for more and one for less.
- `mark: sankey` has a ribbon from each `x` to its `to`, as wide as its number. All panels
  of a `facet` share one scale. It is refused for what does not add up, such as prices, and
  for a change. A view can chain steps, from fuel to region to use, with a row per ribbon.
  Rows that run in a circle are refused, with the names on it. Of more than 40 names the
  page draws the largest and says so.
- `lines: [load]` draws up to three other entries as lines over a bar, a line or an area,
  on the same axis. A line in another unit is refused, because two axes can be made to say
  anything, and the chart stays without it. A line is made as the chart is: of the same labels, in the same steps, put
  together the same way. Where it needs something else it says so, with `over`, `at` and
  a `title`: over output by technology, `{show: capacity, over: {tech: sum}}` is a level
  line at all there is. Over bars that each have a name, a line is a piece at each of them.
  The page has nothing to make a line with. It draws them, keeps them when the tile
  changes, and can take them away.
- `axis: [0, 40000]` sets where the axis of the number starts and ends, or the colours of
  `cells`, and `axis: [null, 40000]` one end alone. The page says how many numbers are
  beyond it. Bars and areas start at 0, so an axis that cuts them off there is refused.
- `order: size` puts the names of bars and cells from the largest to the smallest.
- `color` tells series apart, and `facet` repeats the chart per label. In
  `cells`, `color` is the number.
- A filter narrows every tile that has its column, to `one` label or to `many`.
- Rows that no column tells apart are refused, because five scenarios stacked
  into one bar look like one that costs five times as much.
- A label keeps its colour whatever a filter hides. A dimension's labels come in
  the order of its source, and `colors` in `dashboards/overview.yaml` gives a label a
  colour of its own: `colors: {generator: {wind: blue}}`.

A project has a dashboard `overview` before anybody writes one, with both summaries on
it. Change it in the page, or write `dashboards/overview.yaml`, and it is yours.

`dashboards/overview.yaml` also says what holds on every page. `compare: scenario` names the
dimension whose labels are the cases. `figures: headline` names the view with the key figures,
one row per case. The page puts them beside each case. Without it, the figure is the
objective. `reference: base` names the case that the others are held against. It comes first
everywhere, and without it the first label does.

`check` finds a dashboard that names an entry, a view or a column there is none of. What a
chart looks like is the page's affair, so another front end can draw the same
files from the same server. Its endpoints are listed at `/docs`, and ask for the key.

### What is put together, and how

A total is only as good as what it counts. A chart puts together the numbers of what it
shows and nothing else, so what a number counts for is part of the expression. `units.yaml`
says what mathspec has no place for yet:

```yaml
p: MW
weight: 1
hour: h      # what one label of a scale counts
```

- **What the model counts.** A typical day that stands for 120 real ones counts once in the
  sum of `p`, and 120 times in that of `weight * p`. The model says which it is: where its
  objective or an expression multiplies `p` by `weight`, *Explore* says so beside a sum that
  leaves it out, and one click draws the other. The price of an hour is
  `dual(balance) / weight`.
- **Order.** What is added up comes first, then averages, then the highest and the
  lowest. So the peak of a region's output is the peak of its plants together, and not
  the sum of peaks at different hours.
- **Duration.** A curve is sorted after everything else is put together. With
  `lasts: weight`, 24 hours of three typical days come to 8,760. The page gets
  the points that a chart can tell apart, at most 800 a curve, and each of them is exact.
- **Units.** Added up over hours, MW become MWh, and EUR/h become EUR. Regions beside
  each other add up to more MW. Where `units.yaml` says too little, the number has no unit,
  and a line says what is missing. Nothing is converted.
- **Gaps.** A row that a parameter's data leaves to `missing:` counts as the model
  counts it. A decision that does not exist somewhere is no zero: an average leaves it
  out, and says so.
- **What is usual.** The page reads from the maths what makes sense to add up. It
  averages a price, a rate or a ratio, and the content of a battery over time. Another
  choice is drawn as well, with a line that says why it is doubtful. Where the maths
  says nothing, nothing is put together until you choose.
- **Whole numbers.** A solver may leave a `binary` or `integer` variable at 0.9999999. A
  value that is within a millionth of a whole number is drawn as that number.
- **Never.** The labels of the dimension under `compare` are alternatives, and are not added up.

### What makes the difference

The overview, the review and `workbench compare` name what moves between two cases,
and rank it.

- Each entry is put together as its maths says, each label counted by what the model
  multiplies it by, and the years of a sweep are averaged. So the number is the one its own
  chart has.
- An entry is named at one label, such as `opex` of gas, where that label has nine tenths
  of the change, or where changes cancel out. Otherwise it is named whole. An entry is
  never named at a label that the model multiplies by a weight, such as a typical day.
- What moves most comes first. How far something moves is measured against the largest
  entry in the same unit, so a trifle that doubles does not come before a large one that
  gains a tenth. An entry without a unit in `units.yaml` is measured against itself.
- A price of zero that becomes one is named too, and so is a constraint that only one of
  the two has.

### Where a calculation goes

| The calculation | Where |
|---|---|
| is part of the optimisation, or several charts need it | a named expression in `spec.yaml` |
| follows from the entries, for one chart | the `show` of a tile |
| joins, converts a unit, resamples, picks the top ten | the query of a source, or a view |
| downloads or cleans a source | a script of your own that writes to `data/` |

## Runs

A run is named by its question: the spec, every row of data it was given, the sweep and
the solver. Asking the same question again reads the run back. So once every label is
picked, `scenario=…` is the run of the whole model.

```text
runs/afd3bce2b5e3/         the archive, as specsolve writes it
runs/afd3bce2b5e3.json     a digest of each source, the queries that made them, who asked and at which commit
runs/theirs/               an archive from elsewhere, by the name you gave its folder
runs/.terms-1/             the terms of its equations, once a chart has asked for them
runs/.maths-1/             the expressions that a chart has shown
runs/.drafts/<name>/       a draft, which is a git worktree with its own runs in it
```

specsolve works out the terms of an equation from an archive. That takes about 1.5 seconds
for a year of hours in 30 regions, once per run, and then they are read from the file.
`runs/.terms-1/` and `runs/.maths-1/` can be deleted at any time. A draft goes with
`workbench draft drop`. Its runs are links to the archives of the project, so they take no
room twice.

An infeasible solve is a run too. It keeps the constraints and bounds that
exclude each other, and `workbench solve` prints them. A solve that a limit stopped is
drawn if it has a solution, and the page marks the case and says how it ended.

### Archives from elsewhere

An archive that specsolve wrote anywhere is a case as soon as its folder is in `runs/`:

```python
specsolve.solve(spec, sources, archive='mine/runs/base')
specsolve.solve_over(spec, sources, sweep, archive='mine/runs/by_year')
```

- The case has the name of the folder. A link to a folder does as well as a copy.
- The page draws, compares and queries it as any other, and a server that is running shows
  it once you reload the page. The archive has its spec, its data and its answer, so there
  is nothing to set up.
- Archives of one solve, of a sweep and of a rolling horizon go beside each other, and so do
  those of different models. A chart then has the cases that know what it shows.
- A folder without `spec.yaml` offers nothing that would need one: no solve, and no file to
  edit. `check` holds its boards and views to the archives instead, and
  names only what fits none of them.
- With `compare`, an archive has a case for each label of that dimension. One without the
  dimension is a case by the name of its folder. `status` calls it `given`, as nobody knows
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
| `terms.<constraint>` | coordinate and term of an equation, by its name in the column `term`, with `value` |
| `evaluate."<expression>"` | coordinate of an expression over the entries, with `value` |
| `source.<name>` | row of a source, as it was solved |
| a view, by its file's name | whatever it selects |

`total` alone finds `primal.total`; a dual and the terms of an equation need their schema. A query is one
`SELECT`. It reads `runs/`, writes nothing, and has no network. A query of a table that
does not exist is answered with the names of those that do.

`check` holds each view to the spec as well, over empty tables, so a view that
names a column the model no longer has is found before anything is solved.

## What the tests hold

`uv run pytest`:

- 134 mistakes in a project folder are each named by their file, before a solve;
- what a tile puts together is what a plain loop over the archive's rows makes of it,
  for 320 tiles drawn at random over eight entries, and for 100 duration curves; some of
  the tiles are the change from another case;
- an expression has the numbers that specsolve itself works out, and what leaves out what
  the model counts by says so;
- a folder of archives is drawn, compared, queried and checked without another file, whichever
  way each was solved, and one that cannot be read leaves the others alone;
- a line over a chart has the numbers that a tile of its own would, and leaves the chart as it is;
- the terms of an equation come to nothing together at every coordinate it has, and nowhere
  else is there a term;
- what moves between two cases is the number that its own chart draws;
- the same question is one run, and another question is another; labels that are solved as one
  have the numbers that each has alone;
- any dimension is compared as well as `scenario`, and none is as well;
- a part of a dimension has one name, however it is typed;
- a query cannot write, read outside `runs/`, or reach the network;
- the server remembers no answer beyond a change of the files or the runs behind it;
- a draft leaves every file of the project as it is, its runs are found and not solved again,
  and it is not dropped with work that is nowhere else unless you say so;
- an agent that fails, is stopped, or leaves something running ends with all it has started,
  and what it did is a commit;
- requests at the same time do not read each other's answers, a cancelled solve
  leaves nothing behind, and a query that takes too long is stopped;
- every example is a project without a problem once it is copied, no folder of another user
  is opened and none that they have put Python in, and a server that other machines reach opens none;
- no endpoint answers without the key, which is on no command line.

`npm run test`, in `page/`, drives the built page in a browser, over a copy of each
project:

- without the key the page shows nothing and says where it is, the address with it opens every
  page, and what is not saved outlasts a server that starts again with another key;
- the page opens on what each case costs and why, and each number there opens as its chart;
- a label that is picked is solved and compared, any dimension is solved label by label, one with
  an order from one label to another, and one that nothing ties together in windows; the call that
  the page shows is what `solve.yaml` then says; a row that is added to a data file is one more case; a chart goes on a new board, and the
  review shows the file; a changed case is beside what it was, and so is a changed chart,
  each over the results of its time;
- wherever a dimension is moved, every dimension is in one place, and the server
  draws a sample of 120 of the charts that this leads to; two that trade places move no
  third one, and what leaves the chart is put together where its maths says how;
- a change of the model is saved as it was typed, and what mathspec refuses is marked on
  its line and not written;
- an expression is typed, drawn, put on a board and changed there, and one that is refused
  says why;
- a folder of archives opens as cases, and nothing on the page asks for the model it lacks;
- a line that a file has over a chart is on the axis of that chart, and no change of its tile
  in the page loses it;
- a board is dragged, resized and written on, by pointer and by keyboard, and its file
  puts every tile where it was dropped, on 3,000 boards drawn at random; every step is
  taken back; every tile of every board is as high as its content on three screens;
- a year of hours opens in steps, a drag looks closer, and what is on screen goes on a
  board; what the pointer says of a duration curve, and of an hour of a day, is true of
  the prices behind it;
- a balance has its supply above zero and its use below, in the colours that both have
  elsewhere, and a change is on its own side of zero in every hour;
- a circle on a map is as large as its number and stands where its place is, anywhere on the
  globe, and the page asks no other server for the borders;
- an arrow starts and ends at its zones, is as wide as its number in every panel, and covers
  nothing of the way back; a ribbon is worth the same in every panel; the pointer names the
  one that it is on;
- a draft is started, changed, pushed and discarded, and an agent in it is followed, stopped
  and asked again;
- a broken answer takes its own tile alone, and the page gets over a server that is away;
- a new project is made and another folder opened, and each leads back to the list;
- no page logs an error, or is wider than a phone.

`npm test`, in `desktop/`, drives the app from its start to its end: it makes a project, solves
it, prints a board, saves numbers, asks before what is not saved is lost, and leaves no server
behind when it is killed.

## Not here yet

Users, an index for thousands of runs, an MCP server for agents that have no shell, and a
way to bring a draft up to date once its branch has moved on. Merge that branch into the
draft with git until then. Two processes that solve at once are safe for different questions,
and the last one to finish wins where they ask the same.
