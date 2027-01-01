# Drafts and agents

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
   says what the change does to the cost and to the quantities that differ most.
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
know, and [`projects/AGENTS.md`](../projects/AGENTS.md) points it there. So any agent that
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
