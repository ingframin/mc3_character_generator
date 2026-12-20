# Architecture of the MC3 Character Generator (F# / .NET 11)

This document describes how the F# port is organised: the solution layout, the
layers, the lifepath state machine, the deterministic replay that powers undo
and JSON export, and how to extend each part. Data flows between the layers
are diagrammed in [DATA_FLOWS.md](DATA_FLOWS.md); the differences from the
Python original on `master` are collected in
[PYTHON_VS_FSHARP.md](PYTHON_VS_FSHARP.md).

## Diagram format

All diagrams are [Mermaid](https://mermaid.js.org/). GitHub and most Markdown
renderers render ` ```mermaid ` fenced blocks natively, so the diagrams stay
editable text and render without tooling. If you edit a diagram, keep it in a
Mermaid code block.

## Solution layout

```
MC3CharacterGenerator.slnx          (XML solution file, .NET 11)
├── src/Engine/Engine.fsproj        rules engine — no UI dependencies
├── src/Web/Web.fsproj              Giraffe + htmx web frontend (ASP.NET Core)
├── src/Desktop/Desktop.fsproj      desktop shell (Kestrel + Chromium app window)
├── src/Tests/Tests.fsproj          xUnit test suite (283 tests)
├── data/                           JSON rule tables, HTML templates, static assets
├── reference/                      the Python original, kept for comparison
└── docs/                           this documentation
```

Project dependency direction is strictly acyclic and downwards:

```mermaid
flowchart TB
    TESTS["src/Tests (xUnit, 283 tests)"] --> WEB
    TESTS --> DESKTOP
    TESTS --> ENGINE
    DESKTOP["src/Desktop (shell)"] --> WEB
    DESKTOP --> ENGINE
    WEB["src/Web (Giraffe)"] --> ENGINE
    ENGINE["src/Engine (rules)"] --> DATA["data/tables/*.json (95 files)"]
    WEB --> ASSETS["data/assets/* (css, htmx, logos)"]
```

`Engine` references only NuGet packages (`Microsoft.Data.Sqlite`, `PDFsharp`)
and the .NET base library — it never references `Web` or `Desktop`. `Web`
references `Engine` and `Giraffe`. `Desktop` references both and adds no rules
of its own. `Tests` references all three.

## Big picture: one engine, two shells

The application is a rules engine with no UI imports, driven by a web
frontend with two entry points (browser and desktop app window). All game
rules live in the engine; the frontend only translates between the player
(HTTP forms) and the `Lifepath` controller.

```mermaid
flowchart TB
    subgraph shells["Shells (no rules of their own)"]
        WEB["src/Web — Giraffe on ASP.NET Core<br/>Program.fs: standalone Kestrel (browser)"]
        DESK["src/Desktop — Program.fs<br/>Kestrel on a free port + Chromium --app window<br/>--selftest: headless full play-through"]
    end

    subgraph engine["Rules engine (src/Engine, imports no UI toolkit)"]
        LP["Lifepath.fs — controller<br/>commands, history, undo, serialization"]
        DEC["Decisions/ — D1–D8 state machine<br/>one module per step, Decision record of optional functions"]
        MODEL["Model.fs — Character<br/>immutable record, single source of truth"]
        SUPPORT["Tables.fs · Dice.fs · Errors.fs · Status.fs<br/>FactionState.fs · Talents.fs · DerivedStats.fs<br/>Prerequisites.fs · Archive.fs (SQLite)"]
        PDF["PdfSheet.fs — PDF export (PDFsharp)"]
    end

    subgraph data["Data (never code)"]
        JSON["data/tables/*.json — 95 rule tables,<br/>faction variants as base_faction.json"]
        TPL["data/templates/*.html — legacy Jinja2 templates<br/>(kept for reference; views are F# code)"]
        ASSETS2["data/assets/* — style.css, htmx.min.js, logos"]
    end

    WEB --> LP
    DESK --> WEB
    LP --> DEC
    DEC --> MODEL
    DEC --> SUPPORT
    MODEL --> SUPPORT
    WEB --> PDF
    SUPPORT --> JSON
    WEB --> ASSETS2
```

**Dependency direction is strictly downwards.** `Errors` and `Dice` are leaf
modules everything may use; `Tables` knows the JSON file layout and nothing
else knows it; `Model` may raise `DecisionError` but never imports
`Decisions`; `Decisions` and `Lifepath` never import the frontend; the
frontend only imports `Lifepath`, `Decisions` (spec types), `DerivedStats`,
`Tables` and `PdfSheet`.

```mermaid
flowchart LR
    ERR["Errors.fs"]:::leaf
    DICE["Dice.fs"]:::leaf
    TABLES["Tables.fs"] --> ERR
    STATUS["Status.fs"]:::leaf
    FS["FactionState.fs"] --> ERR
    MODEL["Model.fs"] --> ERR & TABLES & STATUS & FS
    TALENTS["Talents.fs"] --> TABLES & MODEL
    DERIVED["DerivedStats.fs"] --> TABLES & MODEL & STATUS
    PREREQ["Prerequisites.fs"] --> MODEL
    PDF["PdfSheet.fs"] --> TABLES & DERIVED & MODEL
    DEC["Decisions/"] --> MODEL & TABLES & DICE & ERR & STATUS & TALENTS & PREREQ
    LP["Lifepath.fs"] --> MODEL & DEC & ERR
    ARCHIVE["Archive.fs"] --> TABLES & ERR & LP
    WEB["Web/"] --> LP & DEC & DERIVED & TABLES & PDF & ARCHIVE
    classDef leaf fill:#d9a441,color:#1b1b1b
```

The compile order in `Engine.fsproj` encodes this layering: F# requires
files to be listed after their dependencies, so the `.fsproj` compile list
is itself a machine-checked statement of the dependency graph.

## The lifepath state machine

Character creation is the ordered lifepath of the Mutant Chronicles 3e core
book, Decisions 1–8. Each step is one `Decision` value with a string `key`.
The whole graph — order, construction, and what follows what — is described
in exactly one place, `Decisions/Registry.fs` (`builders`, `successors`,
`hubTargets`, `build()`, `nextKey()`), so the controller and the replay path
can never drift apart.

```mermaid
stateDiagram-v2
    [*] --> d1: Lifepath.create(lifePoints, pointBuy, free)
    d1 --> d2: Decision 1: attributes
    d2 --> d3: Decision 2: faction + heritage
    d3 --> d4: Decision 3: social status / clan
    d4 --> d5: Decision 4: environment
    d5 --> hub: Decision 5: education
    hub --> career: hub picks Primary Career phase
    hub --> iconic: hub picks Iconic Career
    career --> hub: phase applied
    iconic --> hub: entry test passed
    iconic --> iconic_fail: entry test failed (LP lost)
    iconic_fail --> hub
    hub --> d8: hub picks Finish, 2–4 careers done
    d8 --> [*]: Decision 8: final customisation

    note right of d3
        d3/d4/d5 and career are replaced
        per faction by Factories.fs variants
        (Mishima, Capitol, Bauhaus, Imperial,
        Cybertronic, Whitestar)
    end note
```

`hub` is the routing step between career phases: at least two career phases
are required, at most four, at most one iconic career. The Brotherhood can
also be joined from the hub (or as an Apprentice replacing the education
result); the Cartel and the Heretic cults hook in at career/education time.

### The Registry: one description of the graph

```mermaid
flowchart LR
    subgraph Registry.fs
        B["builders : Map&lt;string, Character -&gt; int -&gt; Decision&gt;<br/>d1 · d2 · d3 · d4 · d5 · hub · career · iconic · iconic_fail · d8"]
        S["successors : Map&lt;string, string&gt;<br/>d1→d2→d3→d4→d5→hub, career→hub, iconic→hub, iconic_fail→hub"]
        H["hubTargets = [ career; iconic; d8 ]"]
    end
    REQ["Lifepath.advance / rebuild"] -->|"build key"| B
    REQ -->|"nextKey record character"| S
    S -->|"hub reads result.target"| H
    B -->|"d3/d4/d5/career dispatch on character.faction"| FACT["Factories.fs"]
```

`nextKey` reads the hub's recorded `result["target"]` to decide where the hub
routes; any other step follows `successors`; `d8` (the last step) returns
`None`, which marks the lifepath done.

## Faction bifurcation

After Decision 2 picks the birth faction, `Decisions/Factories.fs` swaps the
Decision 3/4/5/career values for the faction's variant. Adding a variant is
one pattern-match case plus one module reference; the registry is untouched.
The underlying table lookups fall back to `<base>_<faction>.json` files in
`data/tables/` (`Tables.loadVariant`), so most variants are thin.

```mermaid
flowchart LR
    d2["Decision 2 sets character.faction"] --> reg["Registry.builders<br/>d3 / d4 / d5 / career"]
    reg --> fac["Factories.fs<br/>d3ForFaction · d4ForFaction<br/>d5ForFaction · careerForFaction"]
    fac -->|"no variant"| core["core decision value<br/>D3SocialStatus / D4Environment / D5Education / D6Career"]
    fac -->|"variant"| var["faction decision value<br/>D3MishimaSocialStatus, D5CapitolEducation, D6CybertronicCareer, …"]
    core --> tbl["Tables.fs: core JSON"]
    var --> tblvar["Tables.fs: base_faction.json variant files"]
```

Where Python used subclassing (`class D3MishimaSocialStatus(D3SocialStatus)`),
the F# port uses **module-level `decision` values** composed by record
update: each variant module builds its `Decision` from
`Decision.baseDecision` (or from the core module's value) with `{ ... with }`
record expressions, overriding only the capability functions that differ.
There is no inheritance; sharing is by function reuse.

Organisations a character *joins* (Brotherhood, Cartel, Heretic cult) are not
birth factions: they set `character.affiliation`, and `Character.eventFaction`
then routes event tables to the organisation while the birth faction keeps
supplying status/education/career tables. `CareerVariants.resolve` runs the
birth faction's handler before the affiliation's.

## The Decision contract: a record of optional functions

One lifepath step = one `Decision`. A step produces a `result` (by rolling or
by buying a pick with Life points), optionally asks the player for `choices`,
and then `apply character input` writes both to the shared `Character`.
Because `apply` is a pure function of the recorded input, the controller can
replay history deterministically.

The Python original expressed this as an abstract class with capability
mixins (`Rollable`, `Pickable`, `Rerollable`, …). The F# port replaces the
class hierarchy with a **record of optional function fields** — each
capability is an `option` field, and `None` means "not supported":

```mermaid
classDiagram
    class Decision {
        <<record>>
        +string key
        +string title
        +string prompt
        +bool needsResult
        +bool answersAttributes
        +string pendingPrompt
        +bool canRoll
        +capability-query fields (option): options, rerolls, extraActions, choices, pendingPick, pendingOptions
        +capability-command fields (option): roll, rollTarget, pick, pickPending, reroll, runExtra, runTest
        +apply: Character -> DecisionInput -> Character
    }
    class DecisionContext {
        <<record>>
        +Character character
        +DecisionState state
        +Random rng
        +int initialLp
    }
    class DecisionState {
        <<record>>
        +JsonObject option result
        +int pendingLp
        +bool applied
    }
    class DecisionInput {
        <<record>>
        +JsonObject option result
        +Map choices
        +int lpSpent
        +Map option values
    }
    Decision ..> DecisionContext : capability functions receive
    DecisionState --o DecisionContext : threaded through
    Decision ..> DecisionInput : apply consumes
    Decision ..> Character : apply transforms
```

Example: `D6Career.decision phase` sets `canRoll`, `options`, `rerolls`,
`choices`, `roll`, `pick`, `reroll` and `apply`. `CareerHub.decision` sets
only `options`, `pick` and `apply` (Pickable only). `D1Attributes` sets
`answersAttributes = true`, `needsResult = false` and only `apply`.

Option/reroll/choice payloads are immutable records with a fixed shape, so
the frontend renders them generically:

| Query | Type | Meaning |
|---|---|---|
| `options` | `OptionItem { id, label, lp, action, note }` | LP-purchasable results (`action` = `"pick"` or `"roll"`) |
| `rerolls` | `RerollItem { id, label, lp }` | re-rolls of an existing result |
| `extraActions` | `ExtraActionItem { id, label, lp }` | decision-specific pre-apply actions |
| `choices` | `ChoiceSpec { name, label, kind, count, options, minValue, maxValue, distinctFrom, budget }` | form fields for `apply` (`kind` = `Select`/`Multi`/`Number`/`Text`) |

The pending step state (result so far, Life points charged but not yet
committed) lives in `DecisionState`, threaded through `LifepathState` — the
`Decision` values themselves are immutable and shared. This is the
fundamental difference from Python, where each `Decision` *instance* carried
mutable `result`/`pending_lp`/`applied` fields.

## Life points and the controller

`Lifepath` (`Lifepath.fs`) is the command surface the frontend drives. Every
command is a pure function `LifepathState -> LifepathState` (a few also
return a value alongside):

```
create lifePoints pointBuy free     rollCurrent s
claimOption s optionId              rerollResult s rerollId
runExtraAction s extraId            runEntryTest s choices
applyCurrent s choices values       commit s input
commitIconicFail s result           undo s
rebuild s                           lpAvailable s
toDict s                            fromDict json
popNotice s
```

Life-point accounting is centralised here: the player pays into
`currentState.pendingLp` while interacting with a step (`charge` commits the
cost only in the returned state; if the action raises, no new state is
produced and the caller's `pendingLp` is unchanged — the immutable
equivalent of the Python `_lp_rollback` context manager), and `apply`
charges `input.lpSpent` exactly once. A failed iconic entry test is recorded
as its own `iconic_fail` history entry so the LP spent on it stay spent.

```mermaid
flowchart TB
    subgraph controller["Lifepath module — pure state transitions"]
        R["rollCurrent"] --> CS
        CO["claimOption"] --> CH["charge (LP committed only in returned state)"]
        CH --> CS
        RR["rerollResult"] --> CH
        EA["runExtraAction"] --> CS
        ET["runEntryTest"] -->|"passed"| CS
        ET -->|"failed"| CIF["commitIconicFail (own history record)"]
        AC["applyCurrent"] --> CM["commit"]
        CM --> CS["currentState := DecisionState.initial<br/>currentDecision := build (nextKey ...)"]
    end
    CS -->|"history grown by one record"| H["history : HistoryRecord list"]
```

## Deterministic replay: undo and serialization

The controller never mutates state outside `commit`. Each committed step is
one history record `{ key, input }` holding the *full* input — rolls already
resolved, random parts of events already rolled in (see
`EventMech.resolveMechRandom`). Undo drops the last record; `rebuild()`
(also used by `fromDict`) replays all records onto a fresh `Character` by
rebuilding each decision with `Registry.build key` and calling
`apply c record.input`. Because `apply` is pure in the recorded input, the
replayed state is exactly the live state — this is what makes undo, JSON
export/import, and the self-tests sound.

```mermaid
flowchart LR
    subgraph live["Live session"]
        P["player answers"] --> C["commit: decision.apply character input"]
        C --> H["history := history @ [ { key; input } ]"]
        H --> N["advance: build (nextKey ...)"]
    end

    subgraph replay["undo() / Lifepath.fromDict()"]
        U["drop last record"] --> R["rebuild: Character.init ..."]
        R --> L["List.fold over history:<br/>Registry.build key c → decision.apply c record.input"]
        L --> S["same current step + same character"]
    end

    H -. "same records" .-> L
```

Randomness flows through `rng` (a shared `System.Random`, which is mutable);
the `Character` and history transformations are pure. Replay determinism
comes from the recorded results, not from re-rolling. This is verified by
`TestReplayDeterminism.fs`.

## The Character model

`Model.fs` defines `Character` as a single immutable record — the single
source of truth for everything the lifepath builds up. Every transformation
is a pure function `Character -> Character` in the `Character` module.

```mermaid
classDiagram
    class Character {
        <<record>>
        +string name
        +int lifePoints
        +bool pointBuy
        +bool free
        +int chroniclePoints
        +Map attributes (string -> int)
        +Map skills (string -> Skill)
        +string list talents
        +string list languages
        +string list equipment
        +string list assetNotes
        +string list traits
        +string list background
        +string list notes
        +int earningsRating
        +string option socialStatus
        +string option faction
        +string option affiliation
        +string option heritage
        +string option education
        +string option environment
        +int age
        +string list freeCareers
        +string list careers
        +int unemployedPhases
        +string option iconicCareer
        +string option relationship
        +MishimaState mishima
        +CapitolState capitol
        +BauhausState bauhaus
        +CybertronicState cybertronic
        +WhitestarState whitestar
        +BrotherhoodState brotherhood
        +HereticState heretic
        +CartelState cartel
        +ImperialState imperial
    }
    class Skill {
        <<record>>
        +string name
        +int expertise
        +int focus
        +bool signature
    }
    Character *-- Skill : skills
    Character *-- MishimaState
    Character *-- CapitolState
    Character *-- BauhausState
    Character *-- CybertronicState
    Character *-- WhitestarState
    Character *-- BrotherhoodState
    Character *-- HereticState
    Character *-- CartelState
    Character *-- ImperialState
```

Core state (attributes, skills, talents, career record) lives directly on the
record; faction-specific state lives in nine faction-state records (see
`FactionState.fs`). Each faction-state module's functions are pure and return
the new state plus the journal lines its Python method wrote; the
`Character` transformations append those lines to `background`, so the sheet
shows one timeline.

Cross-cutting book rules live in the `Character` module: training caps (3,
or 5 for signature skills), max 3 signature skills, earnings floor, LP
spending, status ladders delegation.

### Serialization

`Character.toDict` renders the character as flat JSON keys (snake_case,
matching the Python export shape): the core fields plus every faction
state's `export`. A duplicate key across faction states is a programming
error and is refused rather than letting one faction overwrite another.
`Lifepath.toDict` adds the setup (`initial_lp`, `point_buy`, `free`, `done`)
and the `history` array; `Lifepath.fromDict` rebuilds by replaying the
history onto a fresh character.

## The free method

The home page offers three ways to start a character: the standard method
(5 Life points, roll-driven), the 12-Life-point point buy, and the **free
method** (`GET /free_character` → `Lifepath.create 0 false true`). The free
method is a deterministic build: every table result is *picked*, none is
rolled, and no Life points exist. Decision 1 keeps its own rules (attributes
4–6, total exactly 40); everything else is free choice, and the constraints
that are not about rolling keep applying (iconic prerequisites, the career
count limits, Bauhaus lifelong employment, training caps, …).

The flag lives on `Character.free` (serialized in `Lifepath.toDict`, so
archived free characters replay exactly). Three mechanisms implement it:

1. **Free picks.** `Decision.getOptions` applies the free-method rewrite: in
   the free method it zeroes every option's LP cost and filters out
   `action = "roll"` options. `Lifepath.rollCurrent` refuses outright.
   `Decision.resolvePick` routes to `pickPending` while a pending pick is
   open.
2. **Pending picks (life events).** A step whose result carries a life event
   (D2's faction event, D5's adolescent event, the career event of D6/D7,
   the Imperial family table, the Whitestar region) produces it in two
   stages: the step's own result first, then the event picked from its full
   table. While the second stage is open, `Decision.isPendingPick` is true:
   the controller offers the pending options and refuses to commit.
   Residual dice (age, event mech parts, Mishima persecution) still roll at
   pick time and are recorded in the result, so replay stays exact.
3. **No entry tests.** Iconic careers keep their prerequisite filter but
   bypass the 2d20 entry test: picking grants the career, then its event is
   picked.

## Cross-cutting modules

| Module | Role |
|---|---|
| `Errors.fs` | The one rule error: `RuleError` discriminated union (`DecisionError` / `NotEnoughLifePoints`) + `DecisionException`. Deliberately a leaf so the model and frontend can share it. |
| `Dice.fs` | `d6`, `d20`, `d20x2`, `d6x2`, `pick` — the only randomness in the engine. All take an injectable `System.Random`; `*Default` variants use `Random.Shared`. `pick` is the uniform choice. |
| `Tables.fs` | Single gateway to `data/tables/*.json`: cached loads (`ConcurrentDictionary`), roll/band lookups, faction-variant files `<base>_<faction>.json`. The rules engine never touches the filesystem directly. |
| `Model.fs` | `Character` (single source of truth) + `Skill` + the `Character` transformation module. |
| `FactionState.fs` | Nine per-faction state records with pure transition functions returning `(state', journalLines)`, plus `export` for `Character.toDict`. |
| `Status.fs` | Social-status ladders per faction + rank lookups, caste derivation, ladder shifts. Ranks are only compared within one faction's ladder. |
| `Talents.fs` | Talent trees: eligibility, prerequisites, duplicate-award upgrade rule, parsing talent counts from block text; the Brotherhood's Aspects of the Art (per-Aspect trees, the single-Aspect lock). |
| `DerivedStats.fs` | Sheet-time derivation: damage bonuses, wound tracks, influence, assets, Fame — a pure read of the finished `Character`. |
| `Prerequisites.fs` | Iconic-career prerequisite registry: ordered rules matching prerequisite text against the character. |
| `PdfSheet.fs` | Renders the character sheet as a two-page A4-landscape PDF with PDFsharp (purely managed code, embedded Liberation Sans fonts via `FontResolver.fs`). |
| `Archive.fs` | SQLite archive of generated characters (`Microsoft.Data.Sqlite`): store, search, edit, delete, statistics. Engine-side, no UI imports. |
| `FontResolver.fs` | Loads the embedded Liberation Sans TTFs so PDF text renders identically on every OS. |

## Event tables: text plus machine-readable effects

Faction event tables in `data/tables/*.json` carry both human-readable text
and a small `"mech"` object of effects, e.g.
`{"fame": 1, "wounds_delta": {"serious": -1}, "status_change": "promote"}`.
`Decisions/EventMech.fs` resolves the random parts at roll time
(`resolveMechRandom`, so replay stays exact) and dispatches the `mech`
through the ordered `effects` list (`applyEventMech`); Mishima persecution
checks go through `applyPersecution`. Each effect is a pair of
`(active predicate, handler)` — adding an effect means appending one entry
to the list; the order of the list is the order effects apply in.

## The web frontend

The Giraffe routes in `Web/Routes.fs` only translate HTTP ↔ controller:
`Web/Forms.fs` reads the posted answers generically from the choice specs,
`Web/Actions.fs` dispatches the posted `action` to one handler, and the route
builds the page context from the decision's generic queries. Adding a player
action means one case in `Actions.dispatch`; the route does not grow.

HTML is rendered with **Giraffe.ViewEngine** (an F# DSL) in `Web/Views.fs` —
there is no template engine at runtime. The `data/templates/*.html` files are
the original Jinja2 templates, kept for reference; nothing reads them at
runtime. Pages use htmx (`hx-boost`) so interactions swap fragments without
full reloads; static assets (`style.css`, `htmx.min.js`, logos) are served
from `data/assets/` via `UseStaticFiles`.

```mermaid
flowchart LR
    subgraph Web
        R["Routes.fs<br/>route table + handlers"]
        A["Actions.fs<br/>dispatch action form"]
        F["Forms.fs<br/>readAnswers / choicesFor"]
        V["Views.fs<br/>Giraffe.ViewEngine HTML"]
        S["Session<br/>single LifepathState store"]
    end
    R --> A
    R --> F
    R --> V
    R --> S
    A --> LP["Lifepath (Engine)"]
    F --> LP
    S --> LP
```

The session store (`Session` module in `Routes.fs`) holds a single
`LifepathState` in a `ConcurrentDictionary` under one well-known key — this
is a single-user desktop tool (one window, one character at a time), so the
state is explicit and replaceable instead of a module-level global.

### Routes

| Route | Handler | Purpose |
|---|---|---|
| `GET /` | `homeHandler` | Home page: three creation methods, archive link |
| `GET /standard_generation` | `startHandler 5 false false` | Standard method (5 LP) |
| `GET /points_system` | `startHandler 12 true false` | Point buy (12 LP) |
| `GET /free_character` | `startHandler 0 false true` | Free method |
| `GET/POST /decision/%s` | `decisionHandler` | The lifepath step page |
| `GET /undo` | `undoHandler` | Drop the last history record |
| `GET /character` | `characterHandler` | The character sheet |
| `GET /export` | `exportHandler` | JSON download |
| `GET /sheet.pdf` | `pdfHandler` | PDF download |
| `GET /archive[...]` | archive handlers | List, save, stats, detail, edit, delete, load, export |
| `GET /close` | (desktop mode only) | Close button for the desktop shell |

## The desktop shell

`src/Desktop/Program.fs` starts the same Giraffe app on a free loopback port
and opens it in a Chromium-based browser in app mode (`--app=URL`, no
address bar) — Edge, Chrome or Brave on Windows; Chromium/Chrome/Brave on
Linux; Chrome/Edge/Brave/Chromium on macOS. Closing the window shuts the
application down. If no Chromium browser is found it falls back to the OS
default browser.

`--selftest` drives a complete character through the engine (the same
commands the web routes issue) without opening any window — the cheapest
full-stack smoke test, also used to check a published build:

```
dotnet run --project src/Desktop -- --selftest
```

## The character archive

`Archive.fs` persists finished (or in-progress) characters into a SQLite
database in the dedicated `archive/` folder (`archive.db`, created on first
use; gitignored). One row per character in `characters`, skills and talents
in child tables, and the full `Lifepath.toDict` export in `characters.json`
so any archived character can be rebuilt exactly with `Lifepath.fromDict`
("Load into editor"). The searchable columns mirror the JSON so listing never
parses JSON; `update()` writes edits back into both. The web frontend exposes
the store as the `/archive` routes: list + search, save from the sheet,
detail with edit form, delete/load/export, and CSS bar charts of the whole
archive.

## The test suite

`src/Tests/` is an xUnit suite (283 `[<Fact>]` tests) referencing all three
projects. Notable suites:

| File | Covers |
|---|---|
| `TestReplayDeterminism.fs` | undo/rebuild/fromDict reproduce the live state exactly |
| `TestLifepath.fs` | controller commands, LP accounting, history |
| `TestFreeMethod.fs` | free-method picks, pending picks, no entry tests |
| `TestCareerBattery.fs` | every career table row across all factions |
| `TestHookRegistration.fs` | the startup-class hook registration fix |
| `TestLatentBugFixes.fs` | regression tests for the two bugs in `PYTHON_BUG_FIXES.md` |
| `TestWebAppForms.fs` / `TestWebAppErrors.fs` / `TestWebAppArchive.fs` | form reading, error pages, archive routes |
| `TestDesktopApp.fs` | the desktop self-test play-through |

## How to extend

1. **Add a lifepath step:** new module in `src/Engine/Decisions/` building a
   `Decision` value; add its `key` to `builders` and `successors` in
   `Registry.fs` (or to `hubTargets` if the hub routes to it); add the file
   to `Engine.fsproj` before `Registry.fs`.
2. **Add a faction variant of a step:** build a variant `Decision` value in
   its own `D3_/D4_/D5_/D6_*.fs` module (reuse the core module's functions
   where they match), add one case to the matching function in
   `Factories.fs`, and drop `<table>_<faction>.json` files in
   `data/tables/`.
3. **Add a career sub-table / event effect / prerequisite form:** add the
   JSON rows; register an effect in `EventMech.effects` or a rule in
   `Prerequisites.rules` only if a new *kind* of effect/prerequisite appears.
4. **Add a frontend action:** one case in `Web/Actions.fs` `dispatch`; the
   route does not grow.

## Conventions

- **Immutability:** `Character`, `LifepathState`, `DecisionState`,
  `Decision` and all faction states are immutable records. Transformations
  return new values; nothing mutates. The only mutable state is the `rng`
  (`System.Random`) and the web `Session` store.
- **Capabilities as options:** a `Decision` record field that is `None`
  means the step does not support that capability; callers use the `Decision`
  module helpers (`doRoll`, `doReroll`, …) which raise a rule error when the
  capability is absent — no `isinstance` checks anywhere.
- **Plain-data payloads:** options, rerolls, choice specs, results and
  history records are records or `JsonObject`s, so the web frontend and the
  JSON export speak the same shapes.
- **Errors:** rule violations raise `DecisionException` carrying a
  `RuleError`; the frontend catches it and shows the message. Never raise a
  bare `Exception` for a rule problem.
- **Data over code:** new factions, careers, events, prerequisites and
  effects are JSON rows plus one registry entry, not new F# logic.
- **snake_case JSON, camelCase F#:** the JSON export keeps the Python
  snake_case keys (`life_points`, `social_status`, …) for compatibility with
  archived Python exports; the F# records use camelCase.
