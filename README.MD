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
application window), xhtml2pdf + jinja2 (PDF export), and cx-freeze to build
the Windows .exe.

**A step-by-step guide with examples and a troubleshooting table lives in
[docs/BUILD_AND_RUN.md](docs/BUILD_AND_RUN.md).** The sections below are the
short version.

**The architecture of the code — layers, the D1–D8 lifepath state machine,
deterministic replay, and how to extend it — is documented with diagrams in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md); every module's public and private
interface is listed in [docs/MODULE_REFERENCE.md](docs/MODULE_REFERENCE.md).**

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
There are two ways to run the same character creation engine.

Desktop application (the web UI in a Chromium window — Edge, Chrome or
Brave, detected automatically, machine-wide or per-user — via flaskwebgui;
closing the window or pressing "Close application" quits the program):
```
.venv\Scripts\python src\desktop_app.py
```

Webapp in your browser (Flask, then open http://127.0.0.1:5000):
```
cd src
.venv\Scripts\python flapp.py
```
Both offer the full lifepath: rolls, Life point picks, undo, JSON export and
PDF export. The home page offers three creation methods: the standard method
(5 Life points, roll-driven), the 12-Life-point point buy, and the free
method (every table result and life event is picked freely, nothing is
rolled, no Life points; the starting attributes keep their own rules). The
web UI uses [htmx](https://htmx.org) (vendored at
`src/assets/htmx.min.js`, no CDN or internet access needed) so rolls, picks
and undo happen without full page reloads. The desktop app also has a
self-test mode that plays a whole character creation without opening a window:
```
.venv\Scripts\python src\desktop_app.py --selftest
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
- **Imperial** — Decisions 3 and 4 become the **Clan Table**: a d20 across
  nineteen clans, each with its family table (core and affiliated families),
  Social Standing 1-6 and Earnings, attribute and skill bonuses, trappings,
  assets, regiment, rune magic, talent, clan enemy, family business and its
  own d6 Education and Adolescent Event tables; the Social Standing Table
  supplies apparel and Urban/Rural/Asteroid lodgings, the twelve Imperial
  schools (six fields, Standard and Elite) and the clan colleges replace
  education, Military and Academic sub-tables extend the careers, and the
  Imperial Adolescent and Career Event tables, the ten Imperial iconic careers,
  the Wolfbane Commando and the eleven Clan Special Forces regiments carry
  clan-name prerequisites.
- **Cybertronic** — no social castes: a 1d6 **Pillar Table** (AEM/RDM/SWI by
  VAC/TIFF) replaces the social status, with the rolled Earnings Rating, the
  Cybertronic Starting Equipment Table, the Citizen talent and the XLR8 issue
  (Mark 1 for VACs, Mark 2 with subreal receptors and a cell link for TIFFs);
  the Cybertronic Education Table per Pillar (Brotherhood schools refused,
  Career entries ignored), VACs rolling the core Adolescent Event Table and
  TIFFs their own 2d20 table, careers rolled per Pillar and Division with a
  VAC and a TIFF career each (the Intelligence Gathering division is never
  offered), the Cybertronic Career Event Table and twelve Cybertronic iconic
  careers. Cuirassiers and Neoclones stay GM-only and off the random tables.
- **Whitestar** — its own 2d6 Status Table (Those Who Gather … Those Who
  Counsel) with the Tovarich talent, starting equipment and the household
  advantage, its own Environment and Heritage tables with fifteen regions and
  their stat blocks, the State Sponsored Education Program (Stronghold Defence
  Volunteer Cadre, the Nameless rule, Criminal Record), a Primary Career Table
  with Organisation/Renewal/Gathering/Preservation sub-tables and the Whitestar
  unemployment and **Federation Commendation** rules, the Whitestar Adolescent
  and Career Event tables and ten Whitestar iconic careers.
- **Brotherhood**, **Cartel** and **Dark Soul (Heretics)** are organisations a
  character *joins*, not birth factions, so they hook into the steps where that
  happens and keep the birth faction's tables otherwise. The **Brotherhood**
  can be joined as an Apprentice (which replaces the education result) or in
  later life, swaps the Citizen talent for the Book of Law, refuses assets and
  earnings, adds Disciple (in place of Unemployed) and Qualifier (the Police
  career of a Mystic) with its own 2d20 Adolescence and Career Event tables and
  the rules for the Art. A Brother with the Mystic talent draws his Mysticism
  talents from the seven **Aspects of the Art** (Kinetics, Mentalism, Exorcism,
  Manipulation, Changeling, Elements, Premonition — each with its own talent
  tree in `src/tables/aspects.json`): the first Aspect talent he takes fixes
  his Aspect for the rest of his life, the Inquisitor and Mortificator iconic
  careers and the "A Natural Gift" event lock him to a single Aspect (chosen
  on the spot), and the Mystic iconic career stays free to study every Aspect.
  The Brotherhood source book also adds its own primary-career variants
  (Pilgrim Protector/Scholar/Machinist, Brotherhood Trooper, Paladin,
  Archangel, Valkyrie, Scribe, Archivist, Preacher and more, replacing the
  core Corporate worker, Technical, Military, Police, Academic, Corporate
  Executive and Intelligence results) and 31 source-book iconic careers
  (Messenger, Hunter, Student of the Art, the five Mystic careers, Sacred
  Warrior, Archon, Vestal, …). The **Cartel** replaces four core careers with
  its own (Investigator, Consultant, Lobbyist, Bodyguard), adds its two iconic
  careers and the property, service, site-security and micro-corp purchases
  with their monthly Maintenance at final customisation. The **Dark Soul** book
  makes a
  character a **Heretic** of one of the five cults during education or a career,
  with the Secret Kohort talent, a first Dark Gift, Ranks 1-10+, Gifts,
  Endowments, Stigmata and Degeneration, the Positive/Negative/Recruitment
  Heretic Event Tables, the Sacristan primary career and the twelve Heretic
  iconic careers: Seeker, Master of Rites and the ten cult-specific careers
  of the Apostles' chapters (Void Weaver, Frozen Soul, Destroyer,
  Technomancer, Strain Weaver, Dark Carrier, Engineers of Corruption,
  Reaper, Eater of Souls, Dread Shadow), each restricted to its own cult.
- **Dark Eden** — the Dark Eden source book adds eight setting-specific iconic
  careers tied to the corporations' covert operations on Earth: **Seeker (Dark
  Eden)** and **Watchman** (Brotherhood; the Seeker locks to a single Aspect of
  the Art, the Watchman may study all Aspects), **Earthwatch Sentinel**
  (Capitol, requires a Military career), **Stosszahn Rider** (Bauhaus, requires
  a Military or Rural career), **Conquistador Corsair** (Imperial), **Void
  Walker** (Mishima, excludes martial-arts students), **Kameleon** (Cybertronic,
  SWI pillar only) and **Crescentian Prophet** (gated behind GM's Permission,
  since the character generator tracks no Dark Eden regional origin). The book
  provides no full lifepath system of its own (its p. 9 notes space constraints
  precluded one).
- **Luna & Freelancers** — the Luna book adds four iconic careers available to
  any faction (Badlander and Sewerjack with no prerequisites, Badlands Ranger
  and Internal Affairs with skill prerequisites) and primary-career
  replacements offered when the matching core career is rolled: **Cabbie** for
  Corporate worker, **Engineer** for Medical (first responder), **Archaeologist**
  and **Media (PR Officer)** for Media (reporter), and the four **Luna PD**
  careers (Criminal Intelligence, Fire and Rescue, Riot, Tactical Services
  officers) for Police (beat cop). Unlike the Cartel, taking a Luna replacement
  sets no affiliation. Two Luna PD careers grant two talents in the book; the
  primary-career system grants one (noted in the data).
- **Mutants & Heretics** — this book's mutant rules (Guardian DNA activation,
  the Physical Mutation Table, Corruption Soak increases) are a campaign-play
  system, not a character-creation lifepath: mutations manifest during play as
  Guardian DNA percentage rises, not during lifepath generation. Its Heretics
  chapter is lore and roleplaying guidance (Apostates and other heretic types);
  the Dark Soul book already covers Heretic character creation. No new iconic
  careers or lifepath tables are added from this book.

Joining an organisation records a `Character.affiliation`; `event_faction`
then rolls that organisation's event tables while the birth faction keeps
supplying status, education and career tables, and `CareerVariants.resolve`
runs the birth faction's career handler before the affiliation's, so a
Whitestar Brother still rolls Whitestar sub-career tables.

## Download the release-0.7-beta desktop app
Pre-built Windows package of this branch: **
[Download MC3CharacterGenerator-release-0.7-beta.zip](https://github.com/ingframin/mc3_character_generator/raw/release-0.7-beta/MC3CharacterGenerator-release-0.7-beta.zip)**.
Extract the whole zip and run `MC3CharacterGenerator-release-0.7-beta.exe`
(a Chromium-based browser — Edge, Chrome or Brave — must be installed;
Edge ships with Windows 10/11).

## Building the Windows .exe
The desktop application can be frozen into a standalone Windows executable
with cx_Freeze:
```
.venv\Scripts\python build_exe.py build
```
The result is the folder `build\mc3-character-generator-release-0.7-beta\`
containing `MC3CharacterGenerator-release-0.7-beta.exe` plus its runtime
files (about 70 MB). Distribute
the whole folder (e.g. as a zip); the .exe needs its sibling files and will
not run on its own. The executable opens the web UI in an Edge/Chrome
application window, so a Chromium-based browser (Edge, Chrome or Brave,
machine-wide or per-user) must be installed on the target machine (Edge
ships with Windows 10/11). A quick check of a built
copy:
```
build\mc3-character-generator-release-0.7-beta\MC3CharacterGenerator-release-0.7-beta.exe --selftest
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

## Character archive
Generated characters can be stored in a local SQLite database (stdlib `sqlite3`,
no extra dependency) and kept across sessions: on the character sheet use
**Archive this character**, and open **Character archive** from the home page
to browse, search (name, faction, skills, talents, tags, notes...), edit the
descriptive fields, load a character back into the editor, export it as JSON,
delete it, and view statistics charts of the whole archive. The archive lives
in a dedicated `archive/` folder next to the app data (`src/archive/archive.db`
in a source checkout, beside the .exe in the frozen build) and is gitignored.
The full database schema is documented in
[docs/ARCHIVE.md](docs/ARCHIVE.md).