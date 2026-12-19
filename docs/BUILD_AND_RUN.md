# Building and running the character generator

This guide explains, step by step, how to set up the development environment,
run the application in each of its forms, and build the standalone Windows
executable. The main [README](../README.MD) has the short version; this file
has the details.

- [Prerequisites](#prerequisites)
- [First time setup](#first-time-setup)
- [Running the application](#running-the-application)
- [Running the automated self-tests](#running-the-automated-self-tests)
- [Building the Windows executable](#building-the-windows-executable)
- [Distributing the executable](#distributing-the-executable)
- [Project layout](#project-layout)
- [Troubleshooting](#troubleshooting)

## Prerequisites

| Requirement | Notes |
|---|---|
| Windows 10/11 | The .exe build and the browser-detection paths are Windows-specific. |
| Python 3.11+ | 3.15 was used for development; any recent 3.x works. Download from [python.org](https://www.python.org/downloads/) and tick "Add python.exe to PATH" during installation. |
| Edge, Chrome or Brave | Only needed for the desktop application and the .exe: the UI runs in a Chromium browser window. Machine-wide and per-user (`%LOCALAPPDATA%`) installs are both detected automatically. Edge ships with Windows, so normally nothing to install. |
| ~500 MB of disk | The virtual environment (~150 MB) plus the build output (~70 MB per build). |

No other tools are required: `pip` and `venv` come with Python.

## First time setup

Open a terminal (`cmd` or PowerShell) in the repository root, e.g.:

```text
cd C:\Users\<you>\mc3_character_generator
```

**1. Create the virtual environment** (once per checkout; the folder `.venv/`
is not in git):

```text
> python -m venv .venv
```

**2. Install the dependencies into it** — this is the only step you need to
repeat after pulling a change to `requirements.txt`:

```text
> .venv\Scripts\python -m pip install -r requirements.txt
Collecting flask...
  Downloading flask-3.1.3-py3-none-any.whl (...)
...
Successfully installed flask-3.1.3 flaskwebgui-1.1.9 ... xhtml2pdf-0.2.29
```

**3. Optional: activate the environment.** If you prefer typing `python`
instead of `.venv\Scripts\python`:

```text
> .venv\Scripts\activate
(mc3_character_generator) > python src\desktop_app.py
```

In PowerShell, activation may be blocked by the execution policy; either allow
it for the current session only:

```text
PS> Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process
```

or skip activation entirely and always use the full `.venv\Scripts\python`
form, which always works and is what the examples below use.

**Sanity check** — this should print the version and not "ModuleNotFoundError":

```text
> .venv\Scripts\python -c "import flask, flaskwebgui, xhtml2pdf; print('deps OK')"
deps OK
```

## Running the application

Both ways drive the same engine (`src/lifepath.py`) through the same web
frontend and offer the full character creation procedure: dice rolls, Life
point picks, undo, JSON export and PDF export. Pick whichever you like;
neither requires the other to be running.

### Desktop application (recommended)

```text
> .venv\Scripts\python src\desktop_app.py
```

What happens: the Flask server starts on a **random free port** (the number
varies per launch, e.g. `http://127.0.0.1:52341` — do not bookmark it), then
a Chromium window (Edge, Chrome or Brave) opens showing the application,
without address bar or tabs. The browser is located automatically by
`find_browser()` in `src\desktop_app.py`, which checks machine-wide and
per-user (`%LOCALAPPDATA%`) install locations and exits with a clear
message when none is found. Closing that window — or clicking the **Close
application** button on the home page — shuts the server down and ends the
process.

### Webapp in a browser

```text
> cd src
> ..\.venv\Scripts\python flapp.py
 * Running on http://127.0.0.1:5000
```

Open <http://127.0.0.1:5000> in any browser. Unlike the desktop app, the port
is fixed (5000) and the server keeps running until you press `Ctrl+C`. This is
the mode to use for development: Flask reloads templates and code on every
request, so changes are visible with a simple page refresh.

## Running the automated self-tests

The desktop app has a `--selftest` mode that plays a complete character
creation (standard method) through the engine and reports the result,
without opening any window. Use it after pulling changes or before
packaging:

```text
> .venv\Scripts\python src\desktop_app.py --selftest
selftest OK: unnamed, faction Mishima, age 21, careers: Technical (repairman), Corporate worker
```

Anything else in the output (a traceback, `AssertionError`) means something
is broken: fix it before building the .exe.

There is also a unit-test suite (stdlib `unittest`, no extra packages) under
`tests/`, one module per component: the character model and its training rules
(`test_data_model.py`), the faction state objects and their export
(`test_faction_state.py`), the status ladders and the derived sheet
(`test_status.py`, `test_derived_stats.py`), the table gateway
(`test_tables.py`), the dice helpers (`test_dice.py`), the choice specs and the
form/action adapters (`test_choices.py`, `test_webapp_forms.py`,
`test_webapp_errors.py`) and the downloads (`test_downloads.py`), the lifepath
controller (`test_lifepath.py`), the career history and event rules
(`test_career_rules.py`, `test_career_events.py`), the Imperial clan decision
(`test_d3_imperial_clan.py`), the archive store and its pages
(`test_archive.py`, `test_webapp_archive.py`), the PDF sheet
(`test_pdf_sheet.py`), the desktop entry point and its `--selftest`
(`test_desktop_app.py`), and the end-to-end lifepath runs
(`test_career_battery.py`, `test_iconic_career.py`,
`test_replay_determinism.py`). The archive tests point the store at a
temporary database, so `src/archive/archive.db` is never touched. Run it from
the repository root with:

```text
> .venv\Scripts\python -m unittest discover -s tests -v
```

## Building the Windows executable

From the repository root, with the virtual environment installed:

```text
> .venv\Scripts\python build_exe.py build
```

The build takes a minute or two. The output is a self-contained folder:

```text
build\mc3-character-generator-release-0.6-beta\
    MC3CharacterGenerator-release-0.6-beta.exe     <- the application
    python315.dll, lib\...                         <- the Python runtime
    tables\                                        <- lifepath tables (JSON)
    templates\                                     <- HTML pages
    assets\                                        <- CSS and images
```

**Verify the build before distributing:**

```text
> build\mc3-character-generator-release-0.6-beta\MC3CharacterGenerator-release-0.6-beta.exe --selftest
```

A windowed executable has no console, so the result is written to
`build\mc3-character-generator-release-0.6-beta\selftest_result.txt`:

```text
selftest OK: unnamed, faction Bauhaus, age 23, careers: Corporate worker, Police (beat cop)
```

Then launch the .exe once and click through a character interactively, to be
sure the browser window opens (the self-test deliberately opens nothing).

Notes about the build:

- The .exe is **not** a single file: it needs its sibling files. Always
  distribute the whole `mc3-character-generator-release-0.6-beta` folder.
- The build folder is rebuilt in place; if a build seems stale or broken,
  delete `build\` and run the command again.
- `build\` and `.venv\` are gitignored — never commit their contents.

## Distributing the executable

1. Build and verify as above (self-test + one interactive run).
2. Zip the **whole folder** `build\mc3-character-generator-release-0.6-beta\`,
   not just the .exe. The archive is roughly 70 MB uncompressed; the zip is
   smaller.
3. Requirements on the target machine: Windows 10/11 and a Chromium-based
   browser (Edge, preinstalled, is enough). Python does **not** need to be
   installed.
4. Tell your users to unzip it anywhere (not inside a system-protected
   folder like `Program Files`, where writing files next to the .exe may be
   blocked) and run `MC3CharacterGenerator-release-0.6-beta.exe`.

## Project layout

```text
mc3_character_generator\
├── README.MD               short overview (start here)
├── requirements.txt        pinned dependencies, installed into .venv
├── build_exe.py            cx_Freeze build script for the .exe
├── docs\
│   ├── BUILD_AND_RUN.md    this guide
│   ├── ARCHITECTURE.md     layers, state machine, replay, how to extend
│   ├── MODULE_REFERENCE.md every module's public/private interface
│   └── ARCHIVE.md          the SQLite archive schema
└── src\
    ├── flapp.py            entry point: the webapp in a browser
    ├── desktop_app.py      entry point: same webapp in an Edge/Chrome window
    ├── lifepath.py         the decision engine: order, undo, serialization
    ├── webapp\             Flask app, routes, form reading, action dispatch
    ├── decisions\          the eight lifepath decisions, one file per class
    │   ├── base.py         Decision ABC plus the capability mixins
    │   ├── choices.py      option values, budgets, exclusive pairs, talents
    │   ├── career_tables.py  career row/column lookups
    │   ├── event_mech.py   mishap/event effects
    │   ├── prerequisites.py  option requirement rules
    │   ├── registry.py     decision order and the per-decision builders
    │   ├── d1_attributes.py ... d8_final_customisation.py, one per decision
    │   └── factories.py    faction-variant D3/D4/D5/career factories
    ├── errors.py           DecisionError and the shared rule message
    ├── data_model.py       Character state and cross-cutting rules
    ├── faction_state.py    per-faction state (Mishima, Capitol, Bauhaus,
    │                       Cybertronic, Imperial, Whitestar, Brotherhood,
    │                       Cartel, Heretic)
    ├── status.py           status ladders, ranks, nobility and caste
    ├── derived_stats.py    derived values (income, movement, ...)
    ├── talents.py          talent trees, prerequisites and awards
    ├── dice.py             the two dice every table rolls: d6 and d20
    ├── tables.py           loaders for the JSON tables
    ├── pdf_sheet.py        HTML -> PDF character sheet
    ├── archive.py          SQLite character archive (docs/ARCHIVE.md)
    ├── tables\             game data (attributes, careers, events, talents...)
    ├── templates\          HTML pages (shared by webapp and desktop app)
    └── assets\             CSS, images and htmx.min.js
```

Note on `assets\htmx.min.js`: the web UI uses
[htmx](https://htmx.org) (BSD-licensed, version 2.0.4) so that rolls, Life
point picks and undo swap the page in place instead of reloading it. The file
is vendored in the repository on purpose — the application never fetches
anything from a CDN and works fully offline.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ModuleNotFoundError: No module named 'flask'` (or any dependency) | The script ran with the system Python instead of the virtual environment. Use `.venv\Scripts\python ...`, or activate the environment (see setup). If you just pulled changes, re-run `pip install -r requirements.txt`. |
| PowerShell refuses to activate `.venv\Scripts\activate` | Execution policy. Run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process`, or skip activation and use the full `.venv\Scripts\python` path. |
| Desktop app: exits with "No Chromium-based browser found" (the .exe writes `browser_error.txt` next to itself instead) | No Edge/Chrome/Brave found. `src\desktop_app.py` checks the standard machine-wide and per-user (`%LOCALAPPDATA%`) install locations of Edge, Chrome and Brave itself. Install Edge (ships with Windows 10/11) or Chrome, or add another location in `_browser_candidates()` in `src\desktop_app.py`. |
| Desktop app: a browser tab opens instead of a clean window | You are looking at `flapp.py` (browser mode, port 5000). The desktop app is `src\desktop_app.py`. |
| Webapp: `Address already in use` on port 5000 | Another instance is running. Stop it (`Ctrl+C`) or use the desktop app instead, which picks a free port automatically. |
| The process stays alive after closing the window | Rare; press `Ctrl+C` in the terminal. For the .exe, end `MC3CharacterGenerator-release-0.6-beta.exe` in the Task Manager. Always close the app window before shutting down the machine. |
| "Choose exactly 2" pick won't let me tick a third box | Intended behaviour: the UI prevents invalid choices instead of reporting an error afterwards. Untick one first. |
| A build .exe fails the self-test or crashes at startup | Delete the `build\` folder and rebuild: `rmdir /s /q build` then `.venv\Scripts\python build_exe.py build`. |
| Antivirus complains about the .exe | Unsigned Pythons binaries often trigger heuristics. This is a hobby project without code signing; the zip must come from a source you trust. |
| The PDF export link returns an error page | The webapp/desktop app show the exception text; run `--selftest` to reproduce with a traceback, and check that `xhtml2pdf` is installed in the active environment. |
| Page reloads on every roll instead of updating in place, or buttons do nothing | `src\assets\htmx.min.js` is missing or was not served (check the browser console for a 404 on `/assets/htmx.min.js`). It is vendored in the repository; a fresh checkout always has it. |
| Downloading the PDF/JSON opens binary garbage in the page instead of a file | The download links must keep `hx-boost="false"` in `src\templates\character.html` — they deliberately opt out of htmx. |
