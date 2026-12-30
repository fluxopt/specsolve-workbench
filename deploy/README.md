# A workbench for a team

One server that everybody opens in the browser. They sign in with GitHub, and whoever works on the project's repository there is let in. The workbench has no passwords.

You need:

- a Linux machine with [Docker](https://docs.docker.com/engine/install/), and 4 GB of memory for a model like `projects/regions`
- an address that points to it, such as `workbench.example.com`, with ports 80 and 443 open to the internet
- a project on GitHub, as a repository or a folder in one, whose `.gitignore` has `runs/`
- somebody who may change the settings of that repository

It takes about half an hour, most of it on GitHub's pages.

## Set it up

1. **The sign-in.** On GitHub, under *Settings, Developer settings, OAuth Apps* of your account or your organisation, register an app. Its callback address is `https://workbench.example.com/oauth2/callback`, with your own address. Make a client secret, and keep both for step 3.

2. **The key.** The server fetches the project and opens pull requests with a key of its own. Under *Settings, Developer settings, Fine-grained tokens*, make one for that repository alone, which can read and write *Contents* and *Pull requests*. An organisation may have to approve it. Everything the server pushes is by whoever has made the key, so an account that is nobody's is best.

3. **The settings.** On the machine:

   ```bash
   git clone https://github.com/fluxopt/specsolve-workbench
   ```

   ```bash
   cd specsolve-workbench/deploy && cp .env.example .env && chmod 600 .env
   ```

   Fill in `.env`. It says what each line is.

4. **Start it.**

   ```bash
   docker compose up --detach --wait
   ```

   Open the address, sign in, and your name is at the top right.

## What is different from the workbench on your own machine

- **The project changes on GitHub alone.** A save there asks for a draft first. The server looks for what is merged once a minute.
- **Everybody sees every draft**, and can work in it. Only whoever started a draft can discard it.
- **A commit is by whoever made it.** A pull request is opened by the key, and its text says who proposed it.
- **One solve at a time**, in the order they were asked for. The queue outlives a restart.
- **No agents.** One could read the key.

## Look after it

- **Back up once a day.** What is in a draft and not yet proposed is on this machine alone.

  ```bash
  docker compose exec -T workbench tar -cz -C /data project > "workbench-$(date +%F).tar.gz"
  ```

  Keep it on another machine. To put it back on a new one, do this between steps 3 and 4, while there is nothing there yet:

  ```bash
  docker compose run --rm --no-deps -T workbench tar -xz -C /data < workbench-2027-01-31.tar.gz
  ```

- **Update** the workbench:

  ```bash
  git pull && docker compose up --detach --build --wait
  ```

- **Discard the draft of somebody who has left**, here `old-draft`. What is in it and nowhere else goes with it.

  ```bash
  docker compose exec workbench sh -c '/app/.venv/bin/workbench draft drop old-draft --lost --project "/data/project/$FOLDER"'
  ```

- **Free some space.** `runs/.kept/` in the project has what discarded drafts have solved, so that nobody solves it again. It can go at any time.

## What to know about safety

- **Whoever can merge into the project can run a program on this machine**, because a binding may be Python. Have nothing else on it, and protect the branch on GitHub.
- **Somebody can approve their own change.** The key has opened the pull request, so GitHub does not know that it is theirs. The text of the pull request says so.
- **Somebody who loses access to the repository** is out after 12 hours at the latest. To have everybody sign in again now, change `COOKIE_SECRET` and start it again.
- **Only `web` can be reached from outside.** The workbench refuses every request that does not come through the sign-in, and it believes no name that a browser sends.

## Where something does not work

`docker compose logs workbench` and `docker compose logs sign-in` say why.

| You see | It is |
| --- | --- |
| *500 Internal Server Error* after signing in | Somebody who does not work on the repository, or a key that cannot see it. `sign-in` says which. |
| `workbench` starts again and again | The key cannot read `REPOSITORY`, or `FOLDER` has no `project.yaml`. |
| *The project here does not follow its repository* | Somebody has changed the project on the machine, or the key has run out. |

## Try it without GitHub

`sh deploy/test/run.sh` starts all of it on your own machine with a stand-in for GitHub, and has two people work there in a browser. It needs the packages of `page/`.
