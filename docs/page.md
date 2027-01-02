# The page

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

- **Dashboards** are charts that are kept, and the page starts on the first of
  them, the overview. It has the key figures of every case side by side. Then, for
  each case, it lists the sources that differ from the reference, and the quantities
  and prices that differ most. Each of these is a link to its chart.
  *Add to dashboard* puts a chart of yours on one.
- **Explore** draws any parameter, variable, expression or dual of the spec, without SQL
  and without a file. Each of its columns is a card, and what a chart has to show
  them with are the blue features: the X axis, colour and panels. Drag a feature to
  another column, and the two change places. The cards say what comes of it before
  you let go, and no other column changes. A click on a card asks up to three things:
  which of its *Values* are drawn, *As* what, and how to *Aggregate* them. One value
  alone leaves nothing else to ask, and what has a colour or a panel each is not
  aggregated. A line under the chart says what was done to the numbers. Beside it are
  the entry's math, what it is made from, and for a parameter the query that made its source.
  *Shown* takes an expression as well, such as `sum(weight * p, over=day)`, and draws it
  from the answers there are, without another solve.
- **Review** puts what a change writes beside what it does: the files that differ
  from the last commit or from `main`, and for each case they touch, the
  results before and after. Of a dashboard it draws each tile that has changed, or whose
  view has, before and now. Two cases compare the same way.
- **More** has the *Model*, which is the spec as math and as YAML, and *SQL*, a query over
  every run for what one entry cannot say. *Files* on the Model page changes `spec.yaml`,
  `solve.yaml`, `colors.yaml` and the CSV files under `sources/` and `data/`.

## Change a dashboard

A dashboard is changed where it stands. Drag a tile by its head and resize it by its
corner, or do both from the keyboard: on the grip of a tile, the arrow keys move it
and with Shift they resize it. A chart takes the size of its tile. *Add* puts a text
in Markdown, the key figures or the differences on the dashboard. The menu of a tile
duplicates, describes or removes it, and sets the ends of its axis, its unit, and whether
the largest comes first. *Undo* takes back every step, *Redo* does it again, and nothing
is in the file until it is saved. A phone has the tiles under each other, in the order of the file.

The same menu gives the numbers of a tile as CSV, with every digit they have, the
tile as a PNG for a slide, and [the code of its chart](#a-figure-for-a-paper). *Export* on
Explore gives the same three of a chart that is on no dashboard. *Show YAML* has the lines of
the file that the tile is, with the line they start on, to copy to another dashboard or to
hand to an agent. Of a tile that is not saved yet it has what a save would write. The menu of
the dashboard prints all of it on one sheet, which the browser also saves as a PDF.

## Solve

*Solve…* is the call of specsolve as a form, with a line for each dimension: which of its labels,
and how they are [solved](project.md#solving). What few need is folded, and so is the solver. *Python* shows
the call that it comes to. The answers join the cases. To try something else, add a row to a table
in *Files*. The address of the page has all that is on screen, so a link shows the same view to
somebody else who has the key.

## A year of hours

A year of hours is drawn in steps that fit the screen, such as the average of each
day, and the chart says which. Drag over a part of it to look closer, or type its first and
last day in the menu of its card, and the steps get finer. As a *Duration curve* it is every hour from the highest to the lowest, and
the pointer says for how many hours a price is at least so high. *Hour by day* has the
hours of a day down and the days across, so a noon in summer and an evening in winter are
each in one corner. A line over the *Hour of the day* is the average day.

## Balances

*Balances* on the left are constraints whose two sides are equal. Each opens as a chart of its
terms: what supplies a region is above zero, and what takes from it is below. The chart
comes from the constraint, so there is nothing to set up, and both sides are equal at
every hour. A technology has the colour that it has everywhere else.

## Change from the reference

*Change from base* draws how far each number is from that of the reference, the first case you ticked.
It works on every kind of chart, and what is alike in both cases disappears. So the hours
in which dear gas moves the price are seen without comparing two pictures by eye.

## Maps and flows

Regions with [places](project.md#places) go on a *Map*. A circle is as large as its number, and has
the technologies as slices. Prices do not add up, so they have a shade and all one size.
The borders come with the page, so a map asks no other server for anything.

What runs from one region to another is an arrow on that map, by a click on *Flows*. It is as
wide as its number, and keeps to the right of its way, so both directions are seen. How full
a line is, or what more of it would be worth, does not add up. Those arrows have a shade
and all one width. *Sankey* draws the same as ribbons, and also what has no place on a map,
such as which technology supplies which region. On both, a column is *From* one end or *To*
the other.

## A figure for a paper

*Chart as TypeScript* gives a chart as one file, which has its numbers in it. It is the code
that the page draws it with, for [TanStack Charts](https://tanstack.com/charts/v1/docs/reference/chart-spec),
and it draws the same chart. It needs [uv](https://docs.astral.sh/uv/) and nothing else, not the
workbench either:

```bash
uvx deno run --allow-write=. standing-capacity.ts
```

That writes `standing-capacity.svg` beside the file. What a journal asks for is at the top, and is
changed there:

```ts
const [WIDTH, HEIGHT] = [974, 233]
const MARGIN = { top: 9.75, right: 4, bottom: 21.8, left: 49.59 }
const COLORS = new Map([['solar', '#f2a600'], ['wind', '#257de0'], ['gas', '#00b894']])
const AXIS = {
  line: { strokeOpacity: 0.28, strokeWidth: 1 },
  ticks: { size: 4, padding: 4, line: { strokeOpacity: 0.28, strokeWidth: 1 } },
  tickLabels: { fontSize: 11, fontWeight: 400, opacity: 0.68, rotate: 0 },
}
```

The marks and scales follow, and each takes every option that the library has:

```ts
defineChart({
  marks: [
    barY(some, { key, x: (row) => String(row.year), y: 'value', color: 'generator', z: 'generator', maxThickness: 40, radius: { end: 4, stack: 'outer' } }),
    ruleY([0], { stroke: FIELD }),
  ],
  // ...
})
```

The room around the chart and the place of its legend are numbers from the page. With larger letters,
take a side out of `MARGIN` and the `offset` out of a label, and the library finds the room itself.

The first lines of the file say where the numbers are from: the project, what is shown, how it was
aggregated, and the run of each case. The packages have a fixed version, so a later one does not
change the figure. The colours are the light ones, also from a dark page.

The file of a map has where each place is, and where its name stands beside it, so that you can move
a name by hand. Deno fetches the land and its borders with the packages.

The file is a copy. A later solve does not change it, and it changes no dashboard. Keep it out of the
folder of a JavaScript project, where Deno looks for the packages in that project.

## What it writes

The page writes `dashboards/<name>.yaml`, `colors.yaml`, `spec.yaml`, `solve.yaml` and the CSV
files under `sources/` and `data/`, and nothing else in the project. They are the files a person would
write: each keeps its comments, and its difference to the last commit is
the change that was made. If somebody else has changed the file in the meantime,
the page does not write over it. A [colour](dashboards.md#colours) is the exception: it is saved
at once, into the file as it is by then. Queries and Parquet files are edited outside it.

The model is edited in [mathspec-editor](https://github.com/fluxopt/mathspec-editor),
which colours, completes and explains what the file declares. A text that mathspec
refuses is not written. It stays in the editor, with the refusal on its line. The
editor and the solver both read mathspec 0.5.0a2. The version of the editor is a
commit in [`page/package.json`](../page/package.json).

An edited file shows at once. What the server has drawn it remembers for as long
as the project's files and the runs are as they were, so a second visit to a
dashboard is answered at once. A restart loses nothing but the queue of solves. A solve is a
`workbench solve` in a process of its own, one at a time.

## When something breaks

What breaks stays small. A tile that cannot be drawn says so in its own place, and
the others stay. While the server is away the page says that too, keeps what is on
screen, and reads everything again once the server is back.

## The key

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
