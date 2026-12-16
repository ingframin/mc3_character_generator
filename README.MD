# Mutant Chronicles Character creation tool #
This repository is for the design and development of a character creation tool for 
the Mutant Chronicles 3rd edition RPG.
The game is designed by Modiphius which holds the copyright on it and the 2d20 systems.
MUTANT CHRONICLES and related logos, characters, names, and distinctive likenesses thereof are trademarks or registered trademarks of Mutant Chronicles International Inc. All rights reserved.
This software is provided as-is with GPLv3 license (see license file).
This software is a fan made program: I have no relation with Modiphius nor the copyright holders of the Mutant Chronicles franchise.

## Dependencies
All dependencies are listed in `requirements.txt` and installed into the
virtual environment: Flask (webapp), flaskwebgui + waitress + psutil (desktop
application window), xhtml2pdf + jinja2 (PDF export), pywebview (optional
webview window), and cx-freeze to build the Windows .exe.

**A step-by-step guide with examples and a troubleshooting table lives in
[docs/BUILD_AND_RUN.md](docs/BUILD_AND_RUN.md).** The sections below are the
short version.

## Virtual environment
The dependencies are installed in a Python virtual environment so they do not
mix with your system Python. The environment lives in `.venv/` and is NOT
pushed to GitHub (it is machine-specific); only `requirements.txt` is.

To recreate it on a new checkout (Windows):
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```
Afterwards, run every command below with `.venv\Scripts\python` instead of
`python`.

## Running
There are several ways to run the same character creation engine.

Desktop application (the web UI in an Edge/Chrome window, via flaskwebgui —
closing the window or pressing "Close application" quits the program):
```
.venv\Scripts\python src\desktop_app.py
```

Webapp in your browser (Flask, then open http://127.0.0.1:5000):
```
cd src
.venv\Scripts\python flapp.py
```

Native GUI (tkinter, kept as a browserless fallback):
```
.venv\Scripts\python src\gui_app.py
```
All offer the full lifepath: rolls, Life point picks, undo, JSON export and
PDF export. The web UI uses [htmx](https://htmx.org) (vendored at
`src/assets/htmx.min.js`, no CDN or internet access needed) so rolls, picks
and undo happen without full page reloads. Both main frontends also have a
self-test mode that plays a whole character creation without opening a window:
```
.venv\Scripts\python src\desktop_app.py --selftest
.venv\Scripts\python src\gui_app.py --selftest
```

## Faction variants
Some factions replace parts of the lifepath with their own tables from their
faction source book. The bifurcation happens automatically after Decision 2
picks the faction. Currently implemented:

- **Mishima** — its own 2d6 Social Status table with a commoner/samurai caste
  choice on a 6-8, caste-based education tables (Faceless characters always get
  "Grew Up On The Streets"), the Mishiman Adolescent and Career Event tables
  (with Persecution checks, the Dishonoured rule and status changes),
  caste-dependent career variants (Salaryman/Junior Manager, Ashigaru/Bushi,
  Watchmen/Magistrate) and ten Mishima iconic careers (Demon Hunter, Void Wasp,
  Noble, Hatamoto, Guild Master, Ronin, Model Worker, Inspector-Magistrate,
  Martial Artist, Shadow Walker Cultist).
- **Capitol** — its own 2d6 Social Status table with a **Fame** score and
  assets, the Capitol Education Table (new Streetwise sub-table and Athletic
  Scholarship), the Capitol Adolescent and Career Event tables (Fame changes,
  Criminal Record, trial outcome), expanded sub-careers for Corporate worker,
  Athlete (+1 Fame), Military, Police and Media (+1 Fame), the Criminal Record
  career restrictions, and 13 Capitol iconic careers (Body Double, Chauffeur, Free
  Marine, Heavy Infantry, K-9 Handler, Martian Banshee, Producer, Reformed
  Convict, Sea Lion, Special Agent, Star Athlete, Sunset Striker, Top Gun), plus
  the Fame rules for the Celebrity and Politician iconic careers.
- **Bauhaus** — its own 2d6 Social Status table (Thrall … Noble: Electoral
  House) with a d20 **Noble House** roll per noble tier (house attribute
  bonuses, skill, items, talents, earnings/corruption effects), the Bauhaus
  Adolescent and Career Event tables (Criminal Record sidebox with
  Disgrace/Transportation, Fired, Promotions, Reserve duty), the core education
  table with "Grew Up On The Streets" banned for non-Thralls and a Reserves
  skill, **lifelong employment** (later career phases may only continue the
  current Primary Career, with a **Promotions** resource), the **Unemployment
  Table** replacing Unemployed (Student careers + Pilgrim, with entry
  restrictions, +2 years only, one LP regained on the first two phases, never
  more than one phase unemployed), sub-career variants for Technical, Rural
  and Military (with officer elective skills), Signature Skill replacement on
  the 3rd/4th phase (2 Promotions), Promotions spent on extra career-event and
  iconic-entry dice, on Earnings Rating increases (cost = current rating) and
  on Expertise 1/Focus 1 in any skill at final customisation, and 14 Bauhaus
  iconic careers (incl. Heretic and the Mounted Hussar variants) with Bauhaus
  prerequisites, the Study the Art option (Mystic talent) and extra
  equipment.

## Building the Windows .exe
The desktop application can be frozen into a standalone Windows executable
with cx_Freeze:
```
.venv\Scripts\python build_exe.py build
```
The result is the folder `build\mc3-character-generator\` containing
`MC3CharacterGenerator.exe` plus its runtime files (about 70 MB). Distribute
the whole folder (e.g. as a zip); the .exe needs its sibling files and will
not run on its own. The executable opens the web UI in an Edge/Chrome
application window, so a Chromium-based browser must be installed on the
target machine (Edge ships with Windows 10/11). A quick check of a built
copy:
```
build\mc3-character-generator\MC3CharacterGenerator.exe --selftest
```
runs the complete character creation once through the webapp without
opening a window and reports the result (in a file `selftest_result.txt`
next to the .exe, since the windowed executable has no console).
See [docs/BUILD_AND_RUN.md](docs/BUILD_AND_RUN.md) for the full build and
distribution walkthrough.

## PDF export
The character sheet PDF is generated from our own HTML template
(`src/templates/sheet_pdf.html`) via xhtml2pdf, so no external PDF files are
needed: everything the program requires is in this repository. The layout is
an original design inspired by the official sheet, to avoid distributing
Modiphius' copyrighted material.