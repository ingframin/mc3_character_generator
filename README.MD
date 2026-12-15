# Mutant Chronicles Character creation tool #
This repository is for the design and development of a character creation tool for 
the Mutant Chronicles 3rd edition RPG.
The game is designed by Modiphius which holds the copyright on it and the 2d20 systems.
MUTANT CHRONICLES and related logos, characters, names, and distinctive likenesses thereof are trademarks or registered trademarks of Mutant Chronicles International Inc. All rights reserved.
This software is provided as-is with GPLv3 license (see license file).
This software is a fan made program: I have no relation with Modiphius nor the copyright holders of the Mutant Chronicles franchise.

## Dependencies
- Flask
- PyWebView
- xhtml2pdf

## Running
```
cd src
python flapp.py
```
Then open http://127.0.0.1:5000 in a browser.

## PDF export
The character sheet PDF is generated from our own HTML template
(`src/templates/sheet_pdf.html`) via xhtml2pdf, so no external PDF files are
needed: everything the program requires is in this repository. The layout is
an original design inspired by the official sheet, to avoid distributing
Modiphius' copyrighted material.