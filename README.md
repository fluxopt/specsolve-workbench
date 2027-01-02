# specsolve-workbench

[![CI](https://github.com/fluxopt/specsolve-workbench/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/fluxopt/specsolve-workbench/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**See what an optimisation model has answered, and why it answers differently.**
The workbench opens the results of [specsolve](https://github.com/fluxopt/specsolve) in the browser.
It compares scenarios, draws any part of the model without code, and keeps every chart as a few
lines of YAML beside the model.

![The overview of a model of nine zones: a table with the cost, the emissions and the price of four scenarios, and two maps with an arrow for what each zone sends to another](docs/images/overview.webp)

## From a result to a dashboard

Drag a feature to another column to turn the chart. Draw only what differs from the reference, drag
over a few days to look closer, and put the chart on a dashboard.
For a paper, take it as [the code that draws it](docs/page.md#a-figure-for-a-paper), with its numbers, and change any of it.

![A clip of the page: the output of four technologies over a year is turned, drawn as the change that more batteries make, looked at closer, and put on a new dashboard](docs/images/explore.webp)

## What makes the difference

For each case, the workbench finds the data that differs from the reference. Then it ranks the
quantities and the prices that have changed most, each with a link to its chart.

![Two cases beside each other: a cap on carbon makes the pathway 1.3 % dearer, cheap solar makes it 5.6 % cheaper, each with the entries that change most](docs/images/differences.webp)

## Charts that know the model

The workbench reads the math of the model, so it knows that an amount adds up and a price does not.
A flow is an arrow on a map. A balance opens with its supply above zero and its demand below.

| | |
|---|---|
| ![A map of Europe with an arrow for each direction of a line, darker the fuller it is](docs/images/flows.webp) | ![Ribbons from eight sources to nine zones to the load and the exports](docs/images/sankey.webp) |
| ![A week in June: solar, wind, hydro, gas and batteries above zero, the load below](docs/images/balance.webp) | ![The price of each hour of the day over the weeks of a year, near zero at noon in summer](docs/images/prices.webp) |

## Review a change by what it does

A model, its data and its dashboards are files in git. *Review* puts the lines that a change writes
beside what it does to the results and the charts. A draft is a change on a branch of its own, and
ends in a pull request.

![One line of data has changed, the price of solar from 0.6 to 0.4. Beside it, the cost falls by 5.1 % and the solar capacity grows by 35.7 %](docs/images/review.webp)

## Start

[Download the app](https://github.com/fluxopt/specsolve-workbench/releases) for Windows, for Debian and
Ubuntu, or for a Mac with an Apple chip. It needs neither Python nor Node. It is not signed, so Windows
and macOS warn you, and [The app](docs/app.md#open-it) has the way past that.

Or run it from a clone, in the browser. You need [uv](https://docs.astral.sh/uv/), Git, and Node 22 or later for the first build of the page.

```bash
git clone https://github.com/fluxopt/specsolve-workbench
cd specsolve-workbench
npm --prefix page ci && npm --prefix page run build

uv run workbench new ../my-study --example trade
uv run workbench solve --project ../my-study
uv run workbench serve --project ../my-study --open
```

There are three examples. `trade` has nine zones with 15 lines between them, and invented numbers.
`regions` has ten regions with batteries, over the 8,760 hours of a year. `pathway` plans which plants
to build in 2030, 2035, 2040 and 2045.

## Open your own results

An archive that specsolve wrote needs nothing else. Write it into `runs/`, and serve the folder above it:

```python
specsolve.solve(spec, sources, archive='mine/runs/base')
```

```bash
uv run workbench serve --project mine --open
```

To solve in the workbench too, add the model and its data. Leave out any file that you have no use for:

```text
spec.yaml          the model, in mathspec's language
sources/           a table, or a query that makes it, for each name in the spec
data/              raw tables, for those queries to read
solve.yaml         how it is solved
dashboards/        charts and tables of the results
runs/              the results, outside git
```

## Use it from a script, or give it to an agent

Every command but `serve` prints JSON with `--json`, so a script or an agent uses the same commands
as a person.

```bash
cd projects/pathway

uv run workbench check                               # hold every file to the spec, solve nothing
uv run workbench solve                               # the spec with all of its sources
uv run workbench solve scenario=base                 # only that label of a dimension
uv run workbench status                              # which cases a changed file has outdated
uv run workbench sources load                        # a source, as a solve gets it
uv run workbench evaluate "sum(p, over=[day, hour])" # an expression at the solution of every case
uv run workbench query headline                      # a view or a query over the answers
uv run workbench compare base cheap_solar            # what makes two cases differ
uv run workbench review                              # what the changes since the last commit do
uv run workbench draft new cheaper_wind              # change something on a branch of its own
uv run workbench guide                               # all that an agent has to know
```

An agent can also get its task in the page, work in a draft, and leave the result for you to
review. [Agents](docs/drafts.md#agents) has the command.

## Documentation

| | |
|---|---|
| [The page](docs/page.md) | explore, compare, edit, and who can open it |
| [The project folder](docs/project.md) | the sources, scenarios, the solve and the places |
| [Dashboards](docs/dashboards.md) | the tiles, how numbers are aggregated, and how differences are ranked |
| [Runs](docs/runs.md) | archives from elsewhere, and queries over all results |
| [Drafts and agents](docs/drafts.md) | a change on a branch, until it is a pull request |
| [The app](docs/app.md) | the page in a window of its own |
| [Work on the workbench](docs/develop.md) | its words, its tests, and what is not here yet |
