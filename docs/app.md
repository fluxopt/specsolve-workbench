# The app

[`desktop/`](../desktop) is the same page in a window of its own, for Linux, macOS and Windows.
It brings its own Python with specsolve and the solver, so whoever installs it needs neither
Python nor Node. It starts on the projects of the machine, *Choose…* opens the system's own
window for a folder, and a dashboard is printed to a PDF of its own size. The server starts
and ends with the window.

```bash
npm --prefix page ci && npm --prefix page run build
cd desktop
npm ci
npm start               # over this repository, to work on it
npm run runtime         # the Python that is packed with it
npm run dist            # the installer for this system, in dist/
```

- *Settings…* in the first menu opens a file with the command for an [agent](drafts.md#agents). It is
  read when the app starts.
- Data that Python makes has the packages of the app and no others. A project that needs more
  is served from the command line, by a Python that has them.
- The app is about 880 MB on disk and its installer 250 MB, most of which is Python and what it
  needs. On Debian and Ubuntu, `sudo apt install ./dist/*.deb` installs it.
- The [workflow](../.github/workflows/desktop.yml) packs and tests it on each system. It signs the
  app if the repository has the secrets `MAC_CERTIFICATE` and `WINDOWS_CERTIFICATE`, each with its
  `_PASSWORD`, and Apple notarizes it with `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD` and
  `APPLE_TEAM_ID`. Unsigned, macOS and Windows warn whoever opens it.
