# Dashboards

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

`workbench guide` prints every key of a tile. These are the choices behind them:

- **`show`** takes an entry as a query does, such as `p` or `dual.balance`, or any expression
  that mathspec would take in the model, such as `sum(p) / sum(avail * total)`. specsolve works an
  expression out from the answer of each run, so nothing is solved again. A quotient has no value
  where its divisor is zero.
- **Every dimension has its place**: on a channel, held by `at`, or aggregated by `over`, as a
  `sum`, `mean`, `max` or `min`. One that is nowhere is refused, by name. So are the rows of a view
  that no column tells apart, because five scenarios stacked into one bar look like one that costs
  five times as much.
- **`show: terms.balance`** takes the constraint `balance` by its terms. All of them come to
  nothing together, so adding them up is refused, and so are the terms of a limit.
- **`against: base`** draws the change of what the tile makes of the numbers. With
  `over: {hour: max}` it is how far the peak moves. An amount that only one case has counts as zero
  in the other, and a price that only one has is left out.
- **Time** has two forms. `every: {snapshot: day}` draws a scale in steps, each the average of
  what is in it unless `over` says otherwise. `x: snapshot.hour` is the average day. With
  `mark: cells`, `every: {snapshot: day}` and `y: snapshot.hour`, each hour of each day is a cell.
- **`duration: [hour, day]`** with `lasts: weight` sorts the hours of typical days into a year.
- **What does not add up has no total.** A pie of cases, prices or peaks is refused, and so is a
  ribbon of them. Give each a map of its own with `facet`.
- **An arrow** of a flow below zero runs the other way. A change keeps its direction, and has a
  colour for more and one for less.
- **A `sankey`** of a view can chain steps, from fuel to region to use, with a row per ribbon. Rows
  that run in a circle are refused. Of more than 40 names the page draws the largest and says so.
- **A line in another unit** is refused, because two axes can be made to say anything. The page
  has nothing to make a line with. It draws those of the file, and keeps them when the tile changes.
- **`axis: [null, 40000]`** sets one end alone, and the page says how many numbers are beyond it.
  Bars and areas start at 0, so an axis that cuts them off there is refused.
- **`place: {left: 6, width: 4, height: 12}`** is on 12 columns, in rows of 20 pixels. Without it,
  a tile stands beside the one before it where there is room, as high as its content. Each goes
  up as far as those before it in the file let it. So moving a tile moves its lines in the file.
- **A filter** narrows every tile that has its column, to `one` label or to `many`.
- **A label keeps its colour** whatever a filter hides, and has it on every page. The labels are
  in the order of their source. [`colors.yaml`](#colours) sets the colour of one.
- **`pattern: scenario`** dashes a line, and gives an area or a bar a texture. Beside `color`, one
  chart has the technologies in colour and the scenarios in dashes. On the same column as `color`,
  the chart can be read without its colours. There are five dashes and eight textures. With more
  labels than that they start again, and the legend says so where some look alike. Cases in a pattern
  on a stacked `bar` or an `area` are refused, because they do not add up. Put the bars side by side
  with `mark: grouped`.

A project has a dashboard `overview` before anybody writes one, with both summaries on
it. Change it in the page, or write `dashboards/overview.yaml`, and it is yours.

`dashboards/overview.yaml` also says what holds on every page. `compare: scenario` names the
dimension whose labels are the cases. `figures: headline` names the view with the key figures,
one row per case. The page puts them beside each case. Without it, the figure is the
objective. `reference: base` names the case that the others are compared with. It comes first
everywhere, and without it the first label does.

`check` finds a dashboard that names an entry, a view or a column there is none of. What a
chart looks like is the page's affair, so another front end can draw the same
files from the same server. Its endpoints are listed at `/docs`, and ask for the key.

## Colours

`colors.yaml` says what labels are drawn in, on every chart of the project:

```yaml
generator: {solar: yellow, wind: blue, gas: '#7a5230'}
year: viridis
scenario: {base: grey, else: purples}
```

Each line is about a dimension of the spec, or a column of a view. It has a colour for some
labels, a scale for all of them, or both. Then `else` is the scale of the others.

Nobody has to write it. A click on a colour in the legend of a chart opens a panel. There the
label gets another colour, or all labels of its dimension get another scale. If another label
has that colour, the two change places. The file then has every label of the dimension as it is
on the page, unless the others are in a scale. *automatic* takes the dimension out of the file
again. The panel also says which labels are hard to tell apart, for everybody or for people who
are colour-blind. To type the file, open it in *Files* on the Model page.

- **A colour** is `blue`, `orange`, `teal`, `yellow`, `pink`, `green`, `purple`, `red` or `grey`,
  each also as `light blue` or `dark blue`. Each looks a little different on a light and on a
  dark page. Or it is a code of your own such as `'#7a5230'`, in quotes. A dark page draws one
  lighter that is too dark for it.
- **A scale** is `distinct`, which has a colour for each of 24 labels, or one of the list below.
- **A dimension with an order** goes from light to dark by itself, in `blues`, unless its labels are
  the cases. So do the steps of a time and of a number. An order is `ordered: true` in the spec.
  `year: distinct` gives each year a colour of its own.
- **Any other label that is not in the file** has the colour of its place in the dimension: the
  first is blue, the second orange. Where the file gives that colour to another label, it has the
  next that is free. After the first eight come their dark shades and then their light ones, so that
  24 labels have a colour of their own. No colour comes twice: any label after that is grey, and the
  legend says how many are.
- **A case** has a colour that the file uses for nothing else, as long as there is one. The first
  is pink, so that it does not look like the first label of a dimension. A case whose colour the
  file gives to something else has the next that is free, and the others keep theirs.
- **A label in a column of a view** has the colour that it has in its dimension, unless another
  label of that column has it. So `wind` under `source` is as blue as `wind` under `generator`,
  and a click that changes one changes both.
- **`check` refuses** a column that no chart has, a label that is not in the data, and one colour
  but grey for two labels of a column. What only a view makes is not in the data, so its labels are
  not checked.

*all of generator* in that panel has the scales. *Common* has the few that most charts need, and
*Ordered*, *Two-sided*, *Round* and *Distinct* have all others. The search looks through every kind,
by a name, by what a scale is for, or by a colour: `blue` finds `bugn` and `rdylbu` too.

The scales are those of [d3-scale-chromatic](https://d3js.org/d3-scale-chromatic), where each has a
picture. A page leaves out the ends that could not be seen on it.

| For labels that | Scales |
| --- | --- |
| have an order, in one colour | `blues`, `greens`, `greys`, `oranges`, `purples`, `reds` |
| have an order, in two or three | `bugn`, `bupu`, `gnbu`, `orrd`, `pubu`, `pubugn`, `purd`, `rdpu`, `ylgn`, `ylgnbu`, `ylorbr`, `ylorrd` |
| have an order, in many, which tell more labels apart | `viridis`, `cividis`, `magma`, `inferno`, `plasma`, `turbo`, `cubehelix`, `warm`, `cool` |
| are on two sides of a middle | `brbg`, `prgn`, `piyg`, `puor`, `rdbu`, `rdgy`, `rdylbu`, `rdylgn`, `spectral` |
| start again after the last, as hours do | `rainbow`, `sinebow` |
| have no order, and are few: eight to twelve, and as many again in dark shades | `accent`, `category10`, `dark2`, `observable10`, `paired`, `pastel1`, `pastel2`, `set1`, `set2`, `set3`, `tableau10` |

## How numbers are aggregated

A total is only as good as what it counts. A chart aggregates the numbers of what it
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
- **Duration.** A curve is sorted after everything else is aggregated. With
  `lasts: weight`, 24 hours of three typical days come to 8,760. The page gets
  the points that a chart can tell apart, at most 800 a curve, and each of them is exact.
- **Units.** Added up over hours, MW become MWh, and EUR/h become EUR. Regions beside
  each other add up to more MW. Where `units.yaml` says too little, the number has no unit,
  and a line says what is missing. Nothing is converted.
- **Gaps.** A row that a parameter's data leaves to `missing:` counts as the model
  counts it. A decision that does not exist somewhere is no zero: an average leaves it
  out, and says so.
- **What is usual.** The page reads from the math what makes sense to add up. It
  averages a price, a rate or a ratio, and the content of a battery over time. Another
  choice is drawn as well, with a line that says why it is doubtful. Where the math
  says nothing, nothing is aggregated until you choose.
- **Whole numbers.** A solver may leave a `binary` or `integer` variable at 0.9999999. A
  value that is within a millionth of a whole number is drawn as that number.
- **Never.** The labels of the dimension under `compare` are alternatives, and are not added up.

## What makes the difference

The overview, the review and `workbench compare` name what differs between two cases,
and rank it.

- Each entry is aggregated as its math says, each label counted by what the model
  multiplies it by, and the labels of an axis are averaged. So the number is the one its own
  chart has.
- An entry is named at one label, such as `opex` of gas, where that label has nine tenths
  of the change, or where changes cancel out. Otherwise it is named whole. An entry is
  never named at a label that the model multiplies by a weight, such as a typical day.
- What differs most comes first. How far something differs is measured against the largest
  entry in the same unit, so a trifle that doubles does not come before a large one that
  gains a tenth. An entry without a unit in `units.yaml` is measured against itself.
- A price of zero that becomes one is named too, and so is a constraint that only one of
  the two has.
