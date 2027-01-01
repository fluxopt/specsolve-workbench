# Work on the workbench

## Words

Each concept has one word, in the files, the commands, the page and the code.

| Word | Is |
|---|---|
| project | a folder with a model, its data and its dashboards |
| entry | a variable, constraint, expression or parameter of the spec |
| balance | a constraint whose two sides are equal, drawn by its *terms* |
| math | the formulas of an entry |
| run | the answer to one question, as an archive of specsolve |
| imported | of an archive that was not solved here |
| case | what a chart compares: a label of the compared dimension, or a run |
| reference | the case that the others are compared with, `against` in a tile |
| differences | what makes a case differ from the reference, and by how much |
| axis | the dimension that a model is solved along, `over` in `solve.yaml` |
| aggregation | how the numbers of many labels become one: sum, mean, max or min |
| dashboard, tile | the charts of a file in `dashboards/`, and one of them |
| key figures | the numbers that sum up a case |
| draft | a copy of the project on a git branch, to change something in |
| edit | a change in the page that is not saved yet |
| key | what the server answers nobody without |

## The page

Run `npm run dev` in `page/` beside a server, and open the address it prints with the `#key=…` of
that server.

## The tests

```bash
uv run pytest              # the package, and the same numbers as a plain loop over the archives
npm --prefix page test     # the built page in a browser, over a copy of each project
npm --prefix desktop test  # the app, from its start to its end
```

## The pictures

```bash
npm --prefix page run build
npm --prefix page run images
```

The second line copies the examples, solves them, and writes the pictures and the clip of the
README to `docs/images/`. It needs `uv`, `git` and `ffmpeg`, and takes two minutes.

## Not here yet

Users, an index for thousands of runs, an MCP server for agents that have no shell, and a
way to bring a draft up to date once its branch has moved on. Merge that branch into the
draft with git until then. Two processes that solve at once are safe for different questions,
and the last one to finish wins where they ask the same.
