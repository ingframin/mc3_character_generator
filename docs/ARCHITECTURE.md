# Architecture of the MC3 character generator

This document describes how the code is organised: the layers, the lifepath
state machine, the deterministic replay that powers undo and JSON export, and
how to extend each part. The module-by-module reference (every public and
private interface) lives in [MODULE_REFERENCE.md](MODULE_REFERENCE.md); build
and run instructions live in [BUILD_AND_RUN.md](BUILD_AND_RUN.md).

## Diagram format

All diagrams below are [Mermaid](https://mermaid.js.org/). Mermaid was chosen
over drawio and inline SVG because GitHub (and most Markdown renderers)
render ```` ```mermaid ```` fenced code blocks natively in `.md` files: drawio diagrams
need the external draw.io viewer or a committed image, and raw `<svg>` blocks
are stripped by Markdown sanitizers. If you edit a diagram, keep it in a
Mermaid code block so it stays renderable without tooling.

## Big picture: one engine, one web frontend

The application is a rules engine with no UI imports, driven by a web
frontend with two entry points (browser and desktop app window). All game
rules live in the engine; the frontend only translates between the player
(HTTP forms) and the `Lifepath` controller.

```mermaid
flowchart TB
    subgraph frontend["Frontend (no rules of its own)"]
        WEB["webapp/ — Flask + htmx<br/>entry points: flapp.py (browser), desktop_app.py (app window)"]
    end

    subgraph engine["Rules engine (src/, imports no UI toolkit)"]
        LP["lifepath.py — Lifepath controller<br/>commands, history, undo, serialization"]
        DEC["decisions/ — D1–D8 state machine<br/>one Decision class per step + capability mixins"]
        MODEL["data_model.py — Character<br/>the single source of truth"]
        SUPPORT["tables.py · dice.py · errors.py · status.py<br/>faction_state.py · talents.py · derived_stats.py<br/>archive.py — SQLite character archive"]
        PDF["pdf_sheet.py — PDF export (xhtml2pdf + jinja2)"]
    end

    subgraph data["Data (never code)"]
        JSON["src/tables/*.json — rule tables,<br/>faction variants as base_faction.json"]
        TPL["src/templates/*.html, src/assets/* — UI only"]
    end

    WEB --> LP
    LP --> DEC
    DEC --> MODEL
    DEC --> SUPPORT
    MODEL --> SUPPORT
    WEB --> PDF
    SUPPORT --> JSON
    WEB --> TPL
```

**Dependency direction is strictly downwards.** `errors` and `dice` are leaf
modules everything may import; `tables` knows about the JSON file layout and
nothing else knows it; `data_model` may raise `DecisionError` but never imports
`decisions`; `decisions` and `lifepath` never import the frontend; the frontend
only imports `lifepath`, `decisions.choices` (spec helpers), `derived_stats`,
`tables` and `pdf_sheet`.

```mermaid
graph LR
    errors["errors.py"]:::leaf
    dice["dice.py"]:::leaf
    tables["tables.py"] --> errors
    status["status.py"]
    talents["talents.py"] --> tables
    faction_state["faction_state.py"]:::leaf
    data_model["data_model.py"] --> errors & tables & status & faction_state
    decisions["decisions/"] --> data_model & tables & dice & errors & status & talents
    lifepath["lifepath.py"] --> data_model & decisions & errors
    webapp["webapp/"] --> lifepath & decisions & derived_stats & tables & pdf_sheet & archive
    derived_stats["derived_stats.py"] --> tables & data_model
    archive["archive.py"] --> tables & errors
    pdf_sheet["pdf_sheet.py"] --> tables & derived_stats
    classDef leaf fill:#d9a441,color:#1b1b1b
```

## The lifepath state machine

Character creation is the ordered lifepath of the Mutant Chronicles 3e core
book, Decisions 1–8. Each step is one `Decision` object with a string `key`.
The whole graph — order, construction, and what follows what — is described
in exactly one place, `decisions/registry.py` (`BUILDERS`, `SUCCESSORS`,
`HUB_TARGETS`, `build()`, `next_key()`), so the controller and the replay path
can never drift apart.

```mermaid
stateDiagram-v2
    [*] --> d1: Lifepath(life_points)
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
        per faction by factories.py variants
        (Mishima, Capitol, Bauhaus, Imperial,
        Cybertronic, Whitestar)
    end note
```

`hub` is the routing step between career phases: at least two career phases
are required, at most four, at most one iconic career. The Brotherhood can
also be joined from the hub (or as an Apprentice replacing the education
result); the Cartel and the Heretic cults hook in at career/education time.
The full phase-by-phase procedure is diagrammed in
[Career progression](#career-progression).

## Career progression

The diagram below details the hub loop of the state machine above: what each
career phase does and how the Iconic Career entry test branches. It describes
rolled play; the free-method differences are listed underneath.

```mermaid
flowchart TD
    subgraph hub["Career Hub (key: hub) — after Education and after every career phase"]
        H{"Career Hub<br/>2–4 careers in total, at most one Iconic<br/>a Primary Career may be repeated"}
    end

    EDU["Decision 5: Education applied"] --> H

    subgraph sub_pc["Primary Career phase (D6Career)"]
        PC["Take a Primary Career phase"] --> COL{"Roll or buy a pick?"}
        COL -->|"free"| R1["Roll 1d6 on Column A"]
        COL -->|"1 Life point"| R2["Pick from Column A or B,<br/>or roll on Column C or D"]
        COL -->|"2 Life points"| R3["Pick from Column C or D"]
        R1 --> VAR["Resolve sub-career variants (faction tables,<br/>then affiliation handlers); age +1d6 years"]
        R2 --> VAR
        R3 --> VAR
        VAR --> EV["Career event: roll 2d20 on the<br/>event faction's Career Event Table<br/>(rerolled if the event was already had)"]
        EV -->|"1 Life point"| RER["Re-roll the career event"]
        RER --> EV
        EV --> CH["Choices: skill training, talents,<br/>signature skill, Aspect of the Art"]
        CH --> APP["Apply career benefits and event effects"]
    end

    subgraph sub_ic["Iconic Career (D7IconicCareer) — at most one per character"]
        IC["Attempt an Iconic Career"] --> ELI["Pick an eligible Iconic Career<br/>(prerequisites checked)"]
        ELI --> PREP["Entry test: choose the test skill, spend 0–3 Life points<br/>(each lowers the difficulty by one);<br/>Bauhaus Promotions buy extra dice"]
        PREP --> ROLL["Roll 2d20 against TN = attribute + expertise:<br/>a die at or under TN scores a success,<br/>a die at or under Focus scores an extra one"]
        ROLL --> OK{"Enough successes<br/>for the difficulty?"}
        OK -->|"passed"| EV2["Roll the career event (2d20); age +1d6 years"]
        EV2 --> ICEV["Choices: elective skills, talents, signature skill,<br/>Aspect choice for single-Aspect careers"]
        ICEV --> ICAPP["Apply the Iconic Career and its event"]
        OK -->|"failed"| FAIL["iconic_fail: Life points spent on the test<br/>are lost; enter a Primary Career instead"]
    end

    BH["Join the Brotherhood<br/>(Book of Law, Brother talent, vow of poverty)"]
    FIN["Finish character"]
    BACK["Back to the Career Hub"]
    D8["Decision 8: Final Customisation<br/>2 Chronicle points, Life-point conversion,<br/>attribute, skill and talent increases,<br/>optional relationship roll"]
    SHEET["Character sheet<br/>JSON / PDF export, archive"]

    H -->|"fewer than 4 careers"| PC
    H -->|"no Iconic yet, 1–3 careers done"| IC
    H -->|"at least 2 careers done"| FIN
    H -->|"eligible, not yet affiliated"| BH
    APP --> BACK
    ICAPP --> BACK
    FAIL --> BACK
    BH --> BACK
    BACK --> H
    FIN --> D8
    D8 --> SHEET
```

- **Hub guards** (`career_hub.py`): a Primary Career phase is offered while
  fewer than four careers are done, an Iconic Career only when none has been
  taken yet and one to three careers are done, Finish once at least two are
  done, and the Brotherhood joining while the character is eligible and not
  yet affiliated.
- **Free method:** every roll above becomes a free pick from the full table,
  no Life points are spent, and the Iconic entry test is skipped — the career
  is granted once its prerequisites are met and its event is picked.
- **Faction constraints:** Bauhaus lifelong employment locks later phases to
  continuing the current Primary Career (gaining a Promotion) or a single
  Unemployment phase; a Capitol Criminal Record on the first career restricts
  picks to Columns A/B; education can grant free careers in the first two
  phases; being Unemployed regains one Life point the first two times.

## Faction bifurcation

After Decision 2 picks the birth faction, `decisions/factories.py` swaps the
Decision 3/4/5/career classes for the faction's variant. Adding a variant is one
import plus one dict entry; the registry is untouched. The variant classes
subclass the core ones (`D3MishimaSocialStatus(D3SocialStatus)`, …), and the
underlying table lookups fall back to `<base>_<faction>.json` files in
`src/tables/` (`tables._load_variant`), so most variants are thin.

```mermaid
flowchart LR
    d2["Decision 2 sets character.faction"] --> reg["registry.BUILDERS<br/>d3 / d4 / d5 / career"]
    reg --> fac["factories.py<br/>D3_VARIANTS · D4_VARIANTS · D5_VARIANTS · CAREER_VARIANTS"]
    fac -->|"no variant"| core["core decision class<br/>D3SocialStatus / D4Environment / D5Education / D6Career"]
    fac -->|"variant"| var["faction decision class<br/>D3MishimaSocialStatus, D5CapitolEducation, D6WhitestarCareer, …"]
    core --> tbl["tables.py: core JSON"]
    var --> tblvar["tables.py: base_faction.json variant files"]
```

Organisations a character *joins* (Brotherhood, Cartel, Heretic cult) are not
birth factions: they set `character.affiliation`, and
`Character.event_faction` then routes event tables to the organisation while
the birth faction keeps supplying status/education/career tables.
`CareerVariants.resolve` runs the birth faction's handler before the
affiliation's.

The Brotherhood's Art rules hang off the same state mechanism. A Brother with
the Mystic talent draws his Mysticism talents from the seven Aspects of the
Art (`src/tables/aspects.json`, one talent tree per Aspect):
`talents.art_talents()` computes what is available, and `talents.gain()`
locks the character to the Aspect of the first Aspect talent he learns.
Iconic careers whose `special` text says "single Aspect" (Inquisitor,
Mortificator) and the "A Natural Gift" event (the `art_aspect` effect in
`event_mech.EFFECTS`) set the same lock; the lock and the chosen Aspect live
on `BrotherhoodState` (`aspect_locked`, `aspect`), and the D7/D8 forms offer
the choice through `brotherhood.aspect_choice_spec()`. The Mystic iconic
career is never locked (`talents._mystic_iconic`).

## The Decision contract and its capability mixins

One lifepath step = one `Decision`. A step produces a `result` (by rolling or
by buying a pick with Life points), optionally asks the player for `choices`,
and then `apply(character, data)` writes both to the shared `Character`.
Because `apply` is a pure function of the recorded input `data`, the
controller can replay history deterministically (see below).

What a step supports is declared by mixing in capability interfaces from
`decisions/base.py` — each capability is its own small ABC, and the base
class provides "not supported" defaults, so callers never need `isinstance()`
checks:

```mermaid
classDiagram
    class Decision {
        <<abstract>>
        +str key
        +str title
        +str prompt
        +dict result
        +bool applied
        +int pending_lp
        +apply(character, data)*
        +can_roll() bool
        +roll(character)
        +roll_target(character, target)
        +options(character) list
        +pick(character, option_id)
        +rerolls(character) list
        +reroll(character, reroll_id)
        +extra_actions(character) list
        +run_extra(character, extra_id)
        +choices(character) list
        +run_test(character, choices) dict
        +record(choices, values) dict
        +result_lines() list
    }
    class Rollable { <<capability>> +can_roll() +roll()* }
    class Pickable { <<capability>> +options()* +pick()* }
    class Rerollable { <<capability>> +rerolls()* +reroll()* }
    class ExtraActions { <<capability>> +extra_actions()* +run_extra()* }
    class PresentsChoices { <<capability>> +choices()* }
    class TakesEntryTest { <<capability>> +run_test()* }
    class D6Career
    class D7IconicCareer
    Decision <|-- D6Career
    Rollable <|-- D6Career
    Pickable <|-- D6Career
    Rerollable <|-- D6Career
    PresentsChoices <|-- D6Career
    Decision <|-- D7IconicCareer
    Pickable <|-- D7IconicCareer
    PresentsChoices <|-- D7IconicCareer
    TakesEntryTest <|-- D7IconicCareer
```

Example: `D6Career(Rollable, Pickable, Rerollable, PresentsChoices, Decision)` —
it can be rolled, bought with LP, have its career event re-rolled, and asks
form questions. `CareerHub(Pickable, Decision)` only offers picks.
`D1Attributes(Decision)` only applies recorded attribute values
(`answers_attributes = True`, `needs_result = False`).

Option/reroll/choice payloads are plain dicts with a fixed shape, so the
frontend renders them generically:

| Query | Shape | Meaning |
|---|---|---|
| `options()` | `{id, label, lp, action: "pick"\|"roll", note}` | LP-purchasable results |
| `rerolls()` | `{id, label, lp}` | re-rolls of an existing result |
| `extra_actions()` | `{id, label, lp}` | decision-specific pre-apply actions |
| `choices()` | `{name, label, kind: select\|multi\|number\|text, count, options, min, max}` + optional `distinct_from`, `budget` | form fields for `apply` |

## Life points and the controller

`Lifepath` (src/lifepath.py) is the command surface the frontend drives:

```
roll_current() · claim_option(id) · reroll_result(id) · run_extra_action(id)
run_entry_test(choices) · apply_current(choices, values) · commit(data)
undo() · rebuild() · lp_available() · to_dict()/to_json() · from_dict()
```

Life-point accounting is centralised here: the player pays into
`decision.pending_lp` while interacting with a step (`_charge` rolls the LP
back if the action raises), and `apply()` charges `data["lp_spent"]` exactly
once. A failed iconic entry test is recorded as its own `iconic_fail` history
entry so the LP spent on it stay spent.

## Deterministic replay: undo and serialization

The controller never mutates state outside `commit`. Each committed step is
one history record `{"key": ..., "input": {"result": ..., "choices": ...,
"lp_spent": ...}}` holding the *full* input — rolls already resolved, random
parts of events already rolled in (see `event_mech.resolve_mech_random`).
Undo pops the last record; `rebuild()` (also used by `from_dict`) replays all
records onto a fresh `Character` by rebuilding each decision with
`build(key)` and calling `apply(character, input)`. Because `apply` is pure
in the recorded input, the replayed state is exactly the live state — this is
what makes undo, JSON export/import, and the self-tests sound.

```mermaid
flowchart LR
    subgraph live["Live session"]
        P[player answers] --> C["commit(): decision.apply(character, input)"]
        C --> H["history.append({key, input})"]
        H --> N["_advance(): build(next_key(...))"]
    end

    subgraph replay["undo() / Lifepath.from_dict()"]
        U[pop last record] --> R["rebuild(): new Character()"]
        R --> L["for each record:<br/>build(key) → set result → apply(character, input)"]
        L --> S[same current step + same character]
    end

    H -. "same records" .-> L
```

## The free method

The home page offers three ways to start a character: the standard method
(5 Life points, roll-driven), the 12-Life-point point buy, and the **free
method** (`GET /free_character` → `Lifepath(life_points=0, free=True)`). The
free method is a deterministic build: every table result is *picked*, none is
rolled, and no Life points exist. Decision 1 keeps its own rules (attributes
4–6, total exactly 40); everything else is free choice, and the constraints
that are not about rolling keep applying (iconic prerequisites, the career
count limits, Bauhaus lifelong employment, training caps, …).

The flag lives on `Character.free` (serialized in `Lifepath.to_dict()`, so
archived free characters replay exactly). Three mechanisms implement it:

1. **Free picks.** `Decision.options()` is a public wrapper over the
   overridable `_options()` hook: in the free method it zeroes every option's
   LP cost and filters out `action: "roll"` options. `Lifepath.roll_current()`
   refuses outright. `Decision.pick()` likewise wraps `_pick()`.
2. **Pending picks (life events).** A step whose result carries a life event
   (D2's faction event, D5's adolescent event, the career event of D6/D7, the
   Imperial family table, the Whitestar region) produces it in two stages: the
   step's own result first (marked `result["stage"]`), then the event picked
   from its full table. While the second stage is open, `pending_pick()` is
   true: the controller offers `pending_options()` and refuses to commit;
   `pick_pending()` resolves the choice into the result. Residual dice (age,
   event mech parts, Mishima persecution) still roll at pick time and are
   recorded in the result, so replay stays exact. A free-mode `rerolls()`
   entry re-opens the pick ("Choose a different … event").
3. **No entry tests.** Iconic careers keep their prerequisite filter but
   bypass the 2d20 entry test: picking grants the career, then its event is
   picked. Careers with a difficulty choice record the highest difficulty
   (with no test it grants the most Gifts/talents); the Heretic career offers
   one option per patron Apostle.

Known limits: the Heretic overlay's own event tables (parity check,
recruitment, positive/negative) still roll automatically in the free method,
and Life points granted by events or unemployment accumulate without spends.

## The per-year career-event rule

The books conflict on career events: one rule says one event per career,
another says one event per year spent in the career (which lasts 1+1d6
years). The home page's checkbox chooses which rule a lifepath uses; the
choice rides on the method URLs (`?event_per_year=1`) and lives on
`Character.event_per_year` (default off, serialized in `Lifepath.to_dict()`
so archives replay exactly; archives without the key load with the rule off).

Under the rule a career rolls **one full event per year spent**: the count
is the career's years (the rolled 1+1d6, the unemployment variant's fixed 2,
or an iconic career's `age_override`), snapshotted before the events' own
age effects mutate it. The result keeps its flat event keys for the **first**
event; the later events go to `result["additional_events"]` (a list of the
same-shaped dicts), so old archives and all single-event consumers keep
working unchanged. Further mechanics:

- The no-repeat rule spans the whole career: one shared used-set across the
  career's events, seeded from `Character.used_career_events`.
- The Mishima persecution check rolls per event; the Heretic parity check
  rolls once per career (with the first event) — it belongs to the phase.
- Event choice mechs (trial outcome, Reserve duty) get one spec per event:
  the first keeps the plain choices name, later ones are suffixed
  (`trial_outcome_2`, …) via `event_choice_name()`.
- The free method picks one event per year (`result["event_count"]`); the
  pending pick stays open until the set is complete, and "choose a different
  event" clears the whole set for a re-pick.
- The 1-LP re-roll re-rolls the **first** event only; the career's other
  events join the used-set so the re-roll cannot repeat them.

`career_rolling.event_views(result)` is the shared reader that returns all
of a result's events as flat-key dicts; the apply paths (`career_apply`,
`d7`) and the choice specs loop over it.

## Request flow in the web frontend

The Flask routes in `webapp/app.py` only translate HTTP ↔ controller:
`webapp/forms.py` reads the posted answers generically from the choice specs,
`webapp/actions.py` dispatches the posted `action` to one handler in
`HANDLERS`, and the route builds the template context from the decision's
generic queries. Adding a player action means one handler plus one `HANDLERS`
entry; the route does not grow. Pages use htmx (`hx-boost`) so interactions
swap fragments without full reloads; templates live in `src/templates/`.

```mermaid
sequenceDiagram
    participant B as Browser (htmx)
    participant R as webapp/app.py route decision/key
    participant A as webapp/actions.py dispatch()
    participant F as webapp/forms.py read_answers()
    participant L as Lifepath controller
    participant D as current Decision
    participant C as Character

    B->>R: POST action=roll | option | reroll | extra | test | apply
    R->>A: dispatch(lifepath, action, form)
    opt action == apply or test
        A->>F: choices_for / attribute_values
    end
    A->>L: roll_current / claim_option / reroll_result /<br/>run_extra_action / run_entry_test / apply_current
    L->>D: roll / pick / reroll / run_extra / run_test / apply
    D->>C: mutate (skills, status, LP, log, faction state…)
    L-->>A: True = step committed, False = same page re-render
    A-->>R: advanced?
    R-->>B: 302 redirect to next step / sheet, or re-rendered page with result
    R->>B: GET /character, /export (JSON), /sheet.pdf, /undo
```

The desktop app (`desktop_app.py`) shows the same webapp in a Chromium
window via flaskwebgui; its `--selftest` mode plays a whole character
through the Flask test client without opening a window (used to verify the
frozen .exe).

## The character archive

`archive.py` persists finished (or in-progress) characters into a SQLite
database in the dedicated `archive/` folder (`archive.db`, created on first
use; gitignored). One row per character in `characters`, skills and talents in
child tables, and the full `Lifepath.to_dict()` export in `characters.json`
so any archived character can be rebuilt exactly with `Lifepath.from_dict`
("Load into editor"). The searchable columns mirror the JSON so listing never
parses JSON; `update()` writes edits back into both. The web frontend exposes
the store as the `/archive` blueprint (`webapp/archive_views.py`): list +
search (`GET /archive/`), save from the sheet (`GET /archive/save`), detail
with edit form (`/archive/<id>`), delete/load/export (POST/GET), and CSS bar
charts of the whole archive (`GET /archive/stats`). The schema and example
queries are documented in [ARCHIVE.md](ARCHIVE.md).

## Event tables: text plus machine-readable effects

Faction event tables in `src/tables/*.json` carry both human-readable text and
a small `"mech"` dict of effects, e.g.
`{"fame": 1, "wounds_delta": {"serious": -1}, "status_change": "promote"}`.
`decisions/event_mech.py` resolves the random parts at roll time
(`resolve_mech_random`, so replay stays exact) and dispatches the `mech`
through the ordered `EFFECTS` tuple (`apply_event_mech`); Mishima persecution
checks go through `apply_persecution`. Adding an effect = one `Effect` entry
in `EFFECTS` plus the key in the JSON row.

## Cross-cutting modules

| Module | Role |
|---|---|
| `errors.py` | The one rule error (`DecisionError`, message shown to the player) + `not_enough_life_points`. Deliberately a leaf so the model and frontend can share it. |
| `dice.py` | `d6()`, `d20()`, `pick(options)` — the only randomness in the engine. `pick` is the uniform choice: never `options[die() % len(options)]`. |
| `tables.py` | Single gateway to `src/tables/*.json`: cached loads, roll/band lookups, faction-variant files `<base>_<faction>.json`, frozen-app path via `app_dir()`. The rules engine never touches the filesystem. |
| `data_model.py` | `Character` (single source of truth) + `Skill`. Cross-cutting book rules live here: training caps (3, or 5 for signature skills), max 3 signature skills, earnings floor, LP spending, status ladders delegation. |
| `faction_state.py` | Nine per-faction state dataclasses (`MishimaState`, `CapitolState`, `BauhausState`, `CybertronicState`, `WhitestarState`, `BrotherhoodState`, `HereticState`, `CartelState`, `ImperialState`) hanging off `Character`, with a shared `journal` (the character's log) and one `export_state()` that flattens a state for `Character.to_dict()`, namespacing or renaming the few keys that would collide. |
| `status.py` | Social-status ladders per faction + rank lookups, caste derivation, ladder shifts. Ranks are only compared within one faction's ladder. |
| `talents.py` | Talent trees: eligibility, prerequisites, duplicate-award upgrade rule, parsing talent counts from block text; the Brotherhood's Aspects of the Art (per-Aspect trees, the single-Aspect lock). |
| `derived_stats.py` | Sheet-time derivation: damage bonuses, wound tracks, influence, assets, Fame — from the finished `Character`. |
| `pdf_sheet.py` | Renders `templates/sheet_pdf.html` with jinja2 and converts with xhtml2pdf; works without Flask (the web frontend uses it). |
| `archive.py` | SQLite archive of generated characters (stdlib `sqlite3`, no new dependency): store, search, edit, delete, statistics. The database lives in the dedicated `archive/` folder next to the app data; schema documented in [ARCHIVE.md](ARCHIVE.md). Engine-side, no UI imports. The web frontend exposes it as the `/archive` blueprint (`webapp/archive_views.py`). |

## Conventions

- **Public vs private:** Python convention — names without a leading
  underscore are the module's public interface; `_name` is private to the
  module and safe to refactor. The meaningful private surfaces are listed per
  module in [MODULE_REFERENCE.md](MODULE_REFERENCE.md) (e.g. `tables._load`,
  `lifepath._charge`, `webapp.app._decision_context`, `event_mech._*` handlers).
- **No state in decisions:** a `Decision` instance only holds the pending
  `result`/`pending_lp` of the step being played; all durable state is on
  `Character` (or its faction-state objects). This is what makes replay work.
- **Plain-dict payloads:** options, rerolls, choice specs, results and history
  records are plain dicts, so the web frontend and the JSON export speak the
  same shapes.
- **Errors:** rule violations raise `DecisionError`; the frontend catches it and
  shows the message. Never raise bare `Exception` for a rule problem.
- **Data over code:** new factions, careers, events, prerequisites and effects
  are JSON rows plus one registry entry, not new Python logic.

## How to extend

1. **Add a lifepath step:** new module in `decisions/` with a `Decision`
   subclass (+ capability mixins); add its `key` to `BUILDERS` and `SUCCESSORS`
   in `registry.py` (or to `HUB_TARGETS` if the hub routes to it).
2. **Add a faction variant of a step:** subclass the core decision in its own
   `d3_/d4_/d5_/d6_*.py` module, add one entry to the matching dict in
   `factories.py`, and drop `<table>_<faction>.json` files in `src/tables/`.
3. **Add a career sub-table / event effect / prerequisite form:** add the JSON
   rows; register an `Effect` in `event_mech.EFFECTS` or a `Rule` in
   `prerequisites.RULES` only if a new *kind* of effect/prerequisite appears.
4. **Add a frontend action:** one handler in `webapp/actions.py` +
   `HANDLERS` entry.
