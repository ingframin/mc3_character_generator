# Mutant Chronicles Character creation tool #
This repository is for the design and development of a character creation tool for 
the Mutant Chronicles 3rd edition RPG.
The game is designed by Modiphius which holds the copyright on it and the 2d20 systems.
MUTANT CHRONICLES and related logos, characters, names, and distinctive likenesses thereof are trademarks or registered trademarks of Mutant Chronicles International Inc. All rights reserved.
This software is provided as-is with GPLv3 license (see license file).
This software is a fan made program: I have no relation with Modiphius nor the copyright holders of the Mutant Chronicles franchise.

## Dependencies
All dependencies are listed in `requirements.txt` (Flask and PyWebView for the
webapp, xhtml2pdf and jinja2 for the PDF export, cx-freeze to build the
Windows .exe).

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
There are two user interfaces driving the same character creation engine.

Webapp (Flask, then open http://127.0.0.1:5000 in a browser):
```
cd src
.venv\Scripts\python flapp.py
```

Native GUI (tkinter, no browser needed):
```
.venv\Scripts\python src\gui_app.py
```
Both offer the full lifepath: rolls, Life point picks, undo, JSON export and
PDF export.

## Building the Windows .exe
The native GUI can be frozen into a standalone Windows executable with
cx_Freeze:
```
.venv\Scripts\python build_exe.py build
```
The result is the folder `build\mc3-character-generator\` containing
`MC3CharacterGenerator.exe` plus its runtime files (about 70 MB). Distribute
the whole folder (e.g. as a zip); the .exe needs its sibling files and will
not run on its own. A quick check of a built copy:
```
build\mc3-character-generator\MC3CharacterGenerator.exe --selftest
```
runs the complete character creation once without a window and reports the
result (in a file `selftest_result.txt` next to the .exe, since the windowed
executable has no console).

## PDF export
The character sheet PDF is generated from our own HTML template
(`src/templates/sheet_pdf.html`) via xhtml2pdf, so no external PDF files are
needed: everything the program requires is in this repository. The layout is
an original design inspired by the official sheet, to avoid distributing
Modiphius' copyrighted material.