# Architecture of the MC3 character generator

This document describes how the code is organised: the layers, the lifepath
state machine, the deterministic replay that powers undo and JSON export, the
three character-creation methods, and how to extend each part. The
module-by-module reference (every public and private interface) lives in
[MODULE_REFERENCE.md](MODULE_REFERENCE.md); build and run instructions live in
[BUILD_AND_RUN.md](BUILD_AND_RUN.md); the archive schema lives in
[ARCHIVE.md](ARCHIVE.md).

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
        WEB["webapp/ — Flask + htmx<br/>app.py (routes) · actions.py (dispatch)<br/>forms.py (answer reading) · session.py (one lifepath)<br/>archive_views.py (/archive blueprint) · downloads.py (JSON/PDF)<br/>entry points: flapp.py (browser), desktop_app.py (app window)"]
    end

    subgraph engine["Rules engine (src/, imports no UI toolkit)"]
        LP["lifepath.py — Lifepath controller<br/>commands, history, undo, serialization"]
        DEC["decisions/ — D1–D8 state machine<br/>one Decision class per step + capability mixins<br/>registry.py (graph) · factories.py (faction variants)<br/>base.py (contract) · choices.py (spec validation)<br/>event_mech.py (event effects) · prerequisites.py (iconic gates)<br/>career_*.py (career helpers) · brotherhood.py · heretic.py"]
        MODEL["data_model.py — Character<br/>the single source of truth"]
        SUPPORT["tables.py · dice.py · errors.py · status.py<br/>faction_state.py · talents.py · derived_stats.py<br/>archive.py — SQLite character archive"]
        PDF["pdf_sheet.py — PDF export (xhtml2pdf + jinja2)"]
    end

    subgraph data["Data (never code)"]
        JSON["src/tables/*.json — rule tables,<br/>faction variants as &lt;base&gt;_&lt;faction&gt;.json"]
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
`tables`, `pdf_sheet` and `archive`.

```mermaid
graph LR
    errors["errors.py"]:::leaf
    dice["dice.py"]:::leaf
    tables["tables.py"] --> errors
    status["status.py"]:::leaf
    talents["talents.py"] --> tables
    faction_state["faction_state.py"]:::leaf
    data_model["data_model.py"] --> errors & tables & status & faction_state
    dec_base["decisions/base.py"] --> errors
    dec_choices["decisions/choices.py"] --> errors & talents
    dec_mech["decisions/event_mech.py"] --> tables & dice & errors
    dec_prereq["decisions/prerequisites.py"] --> tables & status & errors
    dec_career["decisions/career_*.py"] --> tables & dice & dec_mech & dec_prereq
    dec_brother["decisions/brotherhood.py"] --> tables & talents & dec_mech
    dec_heretic["decisions/heretic.py"] --> tables & talents & dec_mech & dec_prereq
    dec_registry["decisions/registry.py + factories.py"] --> dec_base & data_model
    lifepath["lifepath.py"] --> data_model & dec_registry & errors
    derived_stats["derived_stats.py"] --> tables & data_model
    archive["archive.py"] --> tables & errors
    pdf_sheet["pdf_sheet.py"] --> tables & derived_stats
    webapp["webapp/"] --> lifepath & dec_choices & derived_stats & tables & pdf_sheet & archive
    classDef leaf fill:#d9a441,color:#1b1b1b
```

## The three creation methods

The home page offers three ways to start a character, all driving the same
lifepath state machine with different flags on `Lifepath`/`Character`:

| Method | Route | Flags | Life points | Rolling |
|---|---|---|---|---|
| **Standard** | `GET /standard_generation` | none | 5 | Free; LP buys picks, premium column rolls, re-rolls |
| **Point buy** | `GET /points_system` | `point_buy=True` | 12 | Costs 1 LP per roll; LP buys picks; leftovers lost at D8 |
| **Free** | `GET /free_character` | `free=True` | 0 | Disabled; every result is picked, nothing costs LP |

All three share the optional **per-year career-event rule** (a home-page
checkbox, riding on the method URLs as `?event_per_year=1`, stored on
`Character.event_per_year`).

### Standard method (5 Life points)

The roll-driven method of the core book. Rolling on a step's default column
is free; Life points buy specific picks, rolls on better columns (B/C/D),
re-rolls of events, and difficulty reduction on iconic entry tests. At
Decision 8, leftover Life points convert to Chronicle points (max 2, at 2 CP
each), assets, or skill increases.

### Point buy (12 Life points)

The point-buy method of the core book. Every action costs at least one Life
point: the basic roll costs 1 LP (`Lifepath.roll_current()` charges through
`_charge` when `point_buy` is set; `Lifepath.roll_cost()` reports the cost to
the UI, which renders it on the Roll button and disables it when
unaffordable). Picks, premium column rolls and re-rolls keep their standard
costs. At Decision 8, leftover Life points are **lost** — they may not be
traded for assets, skills or Chronicle points (`D8FinalCustomisation.
_life_point_specs` shows a note instead of the conversion fields).

### Free method (0 Life points)

A deterministic build: every table result is *picked*, none is rolled, and no
Life points exist. Decision 1 keeps its own rules (attributes 4–6, total
exactly 40); everything else is free choice, and the constraints that are not
about rolling keep applying (iconic prerequisites, career count limits,
Bauhaus lifelong employment, training caps, …). See
[The free method](#the-free-method) below for the three mechanisms that
implement it.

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

The steps in detail:

| Key | Class | Role |
|---|---|---|
| `d1` | `D1Attributes` | Starting attributes (answered, not rolled; `answers_attributes=True`, `needs_result=False`) |
| `d2` | `D2FactionHeritage` | Birth faction + heritage + faction event |
| `d3` | `D3SocialStatus` + faction variants | Social status (or Imperial clan, Cybertronic pillar) |
| `d4` | `D4Environment` + faction variants | Environment |
| `d5` | `D5Education` + faction variants | Education + adolescent event |
| `hub` | `CareerHub` | Routing between career phases, iconic career and finish |
| `career` | `D6Career` + faction variants | One primary-career phase (built per phase number) |
| `iconic` | `D7IconicCareer` | Iconic career with entry test |
| `iconic_fail` | `D7IconicFail` | Records LP lost on a failed iconic entry test |
| `d8` | `D8FinalCustomisation` | Final customisation (answered, not rolled; `needs_result=False`) |

`hub` is the routing step between career phases: at least two career phases
are required, at most four, at most one iconic career. The Brotherhood can
also be joined from the hub (or as an Apprentice replacing the education
result); the Cartel and the Heretic cults hook in at career/education time.
The full phase-by-phase procedure is diagrammed in
[Career progression](#career-progression).

### Decision 1: starting attributes

`D1Attributes` is the one step answered with numbers instead of a roll or
pick. All attributes start at 5; the player lowers some to 4 to raise others,
and may spend Life points to raise attributes above the base total of 40 (one
LP per point above 40, no attribute above 6). The allowed total is
`40 + initial_lp` (`max_total`); after applying, `character.life_points` is
set to `initial_lp - (total - 40)` (`life_points_for`). In the free method
the total must be exactly 40 (no Life points exist to spend).

### Decision 8: final customisation

`D8FinalCustomisation(ExtraActions, PresentsChoices, Decision)` is the other
step without a rolled result (`needs_result=False`). It grants two Chronicle
points and offers, as choice specs:

- **Attribute increases** — one attribute +2 or two attributes +1 each
  (the two must differ; `distinct_from` constraint).
- **Skill increases** — two skills from 0 to 1, each in Expertise or Focus
  (only completely untrained skills are offered; the two must differ).
- **One talent** for any trained skill (Art talents included where eligible).
- **Life point conversions** — standard method only: up to 2 LP to Chronicle
  points (2 CP each), LP to assets, LP to skill increases (one distinct skill
  each). Point buy shows a "leftover points are lost" note; the free method
  shows nothing. The conversions share one `budget: "lp"` group so the
  browser enforces the total.
- **Bauhaus Promotions** — Earnings Rating increases (each costs the current
  rating) and Expertise 1 / Focus 1 in any skill (one Promotion each).
- **Cartel settlement** — property, services, site security and micro-corp
  registration priced from `tables/cartel_settlement.json`, paid out of the
  character's asset notes (`d8_cartel_settlement.CartelSettlement`).
- **Identity** — character name and traits (free text).
- **Relationship** — an optional extra action rolling (or, in the free
  method, picking) on the relationship table.

After the player's choices are applied, derived stats are computed and logged
(`derived_stats.derive`).

## Career progression

The diagram below details the hub loop of the state machine above: what each
career phase does and how the Iconic Career entry test branches. It describes
standard rolled play; the point-buy and free-method differences are listed
underneath.

```mermaid
flowchart TD
    subgraph hub["Career Hub (key: hub) — after Education and after every career phase"]
        H{"Career Hub<br/>2–4 careers in total, at most one Iconic<br/>a Primary Career may be repeated"}
    end

    EDU["Decision 5: Education applied"] --> H

    subgraph sub_pc["Primary Career phase (D6Career)"]
        PC["Take a Primary Career phase"] --> COL{"Roll or buy a pick?"}
        COL -->|"free (standard)<br/>1 LP (point buy)"| R1["Roll 1d6 on Column A"]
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
  yet affiliated. The first two career phases cost no extra LP to enter; a
  third or fourth costs one extra Life point (`phase_lp`), however the phase
  is reached.
- **Point buy (12 Life points):** the basic roll costs one Life point (see
  [The three creation methods](#the-three-creation-methods)); picks, premium
  column rolls and re-rolls keep the costs shown above.
- **Free method:** every roll above becomes a free pick from the full table,
  no Life points are spent, and the Iconic entry test is skipped — the career
  is granted once its prerequisites are met and its event is picked.
- **Faction constraints:** Bauhaus lifelong employment locks later phases to
  continuing the current Primary Career (gaining a Promotion) or a single
  Unemployment phase; a Capitol Criminal Record on the first career restricts
  picks to Columns A/B; education can grant free careers in the first two
  phases; being Unemployed regains one Life point the first two times.

### The career phase modules

`D6Career` itself is orchestration only; the work is split across sibling
modules:

| Module | Role |
|---|---|
| `career_tables.py` | Column/row lookups (`career_rows`, `career_row`, `roll_column`), meta-row detection, free-career name expansion |
| `career_rolling.py` | `CareerRoller` — builds the result dict: age dice, sub-career variant resolution, the 2d20 career event (with the no-repeat rule), Mishima persecution, Heretic parity check; also the free-method event-pick helpers (`career_event_options`, `event_views`, `pick_career_event`, `clear_picked_events`, `event_choice_name`) |
| `career_variants.py` | `CareerVariants.resolve` — runs the birth faction's sub-career handler, then the affiliation's; Cartel and Luna replacement offers |
| `career_options.py` | `CareerOptions` — the option list before a career is rolled/picked (column roll options, table pick options with per-column LP costs, free education careers, Bauhaus locked/fired options, Criminal Record restrictions, dishonoured-career pricing) |
| `career_choices.py` | `CareerChoiceSpecs` — the form specs a career phase asks (sub-career pick, skill/talent/signature choices, event choice mechs) |
| `career_apply.py` | `CareerApplier` — applies a result + choices to the character stage by stage (row resolution, attribute bonuses, skills, talents/signatures, career record, event outcomes) |
| `career_rules.py` | `BauhausEmployment` — lifelong employment locks, `last_primary` helper |
| `career_cartel.py` / `career_luna.py` | Cartel and Luna & Freelancers career replacements and continuation options |
| `career_whitestar.py` | `D6WhitestarCareer` — the Whitestar primary-career variant |

### The iconic career entry test

`D7IconicCareer(Pickable, PresentsChoices, TakesEntryTest, Decision)` picks
an eligible iconic career (prerequisites checked through
`prerequisites.prereq_met`), then takes a 2d20 entry test: the target number
is attribute + expertise in the chosen skill, dice within Focus score an
extra success, and the difficulty is the number of successes needed. The
player may spend 0–3 Life points before rolling, each lowering the
difficulty by one (to a minimum of 1); Bauhaus Promotions buy extra dice.
A failed test is recorded as its own `iconic_fail` history entry
(`Lifepath.commit_iconic_fail`) so the LP spent on it stay spent, and the
player enters a Primary Career instead. A passed test rolls the career event
and opens the post-test choices (elective skills, sequential talent
dropdowns, signature skill, Aspect choice for single-Aspect careers, Dark
Gifts for Heretic careers).

The post-test talent dropdowns are **sequential**: each dropdown offers what
the earlier picks and the chosen elective skills unlock, so the page
re-renders its form through `choices_with_answers(character, answers)` as
the player answers (the `refresh` POST action re-renders without applying,
charging or advancing). The dropdown field names (`talents_1..N`) do not
depend on the answers, so the posted form is read the same way whatever the
player has picked so far; `apply` validates each answer against the options
its position offered given the earlier picks.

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

The variants currently registered in `factories.py`:

| Step | Factions with a variant |
|---|---|
| Decision 3 (social status) | Mishima, Capitol, Bauhaus, Cybertronic, Imperial (clan table), Whitestar |
| Decision 4 (environment) | Imperial, Whitestar |
| Decision 5 (education) | Mishima, Capitol, Bauhaus, Cybertronic, Imperial, Whitestar |
| Primary career | Cybertronic, Imperial, Whitestar |

Organisations a character *joins* (Brotherhood, Cartel, Heretic cult) are not
birth factions: they set `character.affiliation`, and
`Character.event_faction` then routes event tables to the organisation while
the birth faction keeps supplying status/education/career tables.
`CareerVariants.resolve` runs the birth faction's handler before the
affiliation's, so a Whitestar Brother still rolls Whitestar sub-career
tables.

### The Brotherhood and the Aspects of the Art

The Brotherhood's rules hang off the same state mechanism
(`decisions/brotherhood.py`). A character joins as an Apprentice (replacing
the education result) or at the start of a career phase / from the hub; the
Book of Law replaces the Citizen talent, assets and earnings are refused, and
the Brotherhood event tables are rolled. A Brother with the Mystic talent
draws his Mysticism talents from the seven **Aspects of the Art**
(`src/tables/aspects.json`, one talent tree per Aspect): `talents.art_talents()`
computes what is available, and `talents.gain()` locks the character to the
Aspect of the first Aspect talent he learns. Iconic careers whose `special`
text says "single Aspect" (Inquisitor, Mortificator) and the "A Natural Gift"
event (the `art_aspect` effect in `event_mech.EFFECTS`) set the same lock;
the lock and the chosen Aspect live on `BrotherhoodState` (`aspect_locked`,
`aspect`), and the D7/D8 forms offer the choice through
`brotherhood.aspect_choice_spec()`. The Mystic iconic career is never locked
(`talents._mystic_iconic`).

### The Heretic rules (Dark Soul book)

`decisions/heretic.py` implements the Dark Soul book's Heretic rules: a
character of any birth faction may become a Heretic at the start of his
Education or of any Career phase (with the GM's permission), keeping his
faction and careers, recording the cult in `Character.affiliation`, and
gaining Secret Kohort, an Ally, one Dark Gift and an extra Elective skill
option from his cult. Every such phase also checks the two event dice — both
odd on the Negative Heretic Events Table, both even on the Positive one.
Heretic Ranks above the first, Gifts, Endowments, Stigmata, Degeneration and
Discovery are campaign play: creation only enters Rank 1, moves the Rank for
the Chosen and Failure events and for the Heretic iconic careers, and records
what the tables grant. The module hooks into the shared steps through
`extra_actions`/`run_extra` (joining), `career_options` (the Sacristan and
cult careers), `choice_specs`/`apply_overlay` (cult choices at education and
career time) and `career_events` (the parity check).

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
        +bool needs_result
        +bool answers_attributes
        +apply(character, data)*
        +can_roll() bool
        +roll(character)
        +roll_target(character, target)
        +options(character) list
        +_options(character) list
        +pick(character, option_id)
        +_pick(character, option_id)
        +pending_pick(character) bool
        +pending_options(character) list
        +pick_pending(character, option_id)
        +rerolls(character) list
        +reroll(character, reroll_id)
        +extra_actions(character) list
        +run_extra(character, extra_id)
        +choices(character) list
        +choices_with_answers(character, answers) list
        +run_test(character, choices) dict
        +record(choices, values) dict
        +result_lines() list
        +require_result() dict
    }
    class Rollable { <<capability>> +can_roll() +roll()* }
    class Pickable { <<capability>> +_options()* +_pick()* }
    class Rerollable { <<capability>> +rerolls()* +reroll()* }
    class ExtraActions { <<capability>> +extra_actions()* +run_extra()* }
    class PresentsChoices { <<capability>> +choices()* }
    class TakesEntryTest { <<capability>> +run_test()* }
    class D6Career
    class D7IconicCareer
    class CareerHub
    class D1Attributes
    Decision <|-- D6Career
    Rollable <|-- D6Career
    Pickable <|-- D6Career
    Rerollable <|-- D6Career
    PresentsChoices <|-- D6Career
    Decision <|-- D7IconicCareer
    Pickable <|-- D7IconicCareer
    PresentsChoices <|-- D7IconicCareer
    TakesEntryTest <|-- D7IconicCareer
    Decision <|-- CareerHub
    Pickable <|-- CareerHub
    Decision <|-- D1Attributes
```

Examples: `D6Career(Rollable, Pickable, Rerollable, PresentsChoices, Decision)`
— it can be rolled, bought with LP, have its career event re-rolled, and asks
form questions. `CareerHub(Pickable, Decision)` only offers picks.
`D1Attributes(Decision)` only applies recorded attribute values
(`answers_attributes = True`, `needs_result = False`).
`D8FinalCustomisation(ExtraActions, PresentsChoices, Decision)` offers the
relationship roll as an extra action and the customisation form as choices.

The public wrappers over the overridable hooks matter:

- `options()` wraps `_options()`: in the free method it zeroes every option's
  LP cost and filters out `action: "roll"` options; while a pending pick is
  open it returns `pending_options()` instead.
- `pick()` wraps `_pick()`: while a pending pick is open it routes to
  `pick_pending()`.
- `choices_with_answers()` wraps `choices()`: the default ignores the
  answers; the iconic career overrides it so the sequential talent dropdowns
  offer what the earlier picks unlock.

Option/reroll/choice payloads are plain dicts with a fixed shape, so the
frontend renders them generically:

| Query | Shape | Meaning |
|---|---|---|
| `options()` | `{id, label, lp, action: "pick"\|"roll", note, logo}` | LP-purchasable results |
| `rerolls()` | `{id, label, lp}` | re-rolls of an existing result |
| `extra_actions()` | `{id, label, lp}` | decision-specific pre-apply actions |
| `choices()` | `{name, label, kind: select\|multi\|number\|text\|note, count, options, min, max}` + optional `distinct_from`, `budget`, `show_if`, `refresh_on_change`, `empty_hint` | form fields for `apply`; a `note` spec is informational only — rendered as a message with no input, never read as an answer (Decision 8's point-buy "leftover points are lost" note) |

### Choice spec validation (`decisions/choices.py`)

Validation is deliberately separate from the decisions: it only knows about
specs and answers, so every step validates its choices the same way.
`choice_value` reads a single answer (missing or out-of-options answers
raise `DecisionError`); `multi_values` reads a multi-select (exact count,
no duplicates, all values in options). Two spec-declared constraints are
rendered by the browser so wrong answers cannot be sent: `distinct_from`
(pairs that must not receive the same answer — Decision 8's two attributes
and two skills) via `exclusive_pairs()`, and `budget` (specs sharing one
pool of points — Decision 8's Life point conversions) via `budget_groups()`.
`talents_for(character, skills)` computes every talent eligible through the
given skills.

### Iconic career prerequisites (`decisions/prerequisites.py`)

Prerequisites are written as text in the career tables ("Samurai (Low
Shareholder)", "Fame 3+", "Resolve Expertise 2", "Any of Pilgrim, Criminal
Record", "Clan Sterlings", "AEM TIFF", …). `prereq_met(character, prereq)`
matches them in order against the `RULES` tuple: the first rule whose pattern
matches decides the answer, and the last-resort rules are deliberately at the
bottom (an unmatched prerequisite passes). Adding a prerequisite form means
adding one `Rule` to `RULES`; the order in the tuple is the matching order.

## Life points and the controller

`Lifepath` (src/lifepath.py) is the command surface the frontend drives:

```
roll_current() · roll_cost() · claim_option(id) · reroll_result(id)
run_extra_action(id) · run_entry_test(choices) · apply_current(choices, values)
commit(data) · commit_iconic_fail(result) · pop_notice()
undo() · rebuild() · lp_available() · to_dict()/to_json() · from_dict()
```

Life-point accounting is centralised here: the player pays into
`decision.pending_lp` while interacting with a step (`_charge` checks
affordability against `character.life_points - decision.pending_lp` and rolls
the LP back if the action raises, via the `_lp_rollback` context manager),
and `apply()` charges `data["lp_spent"]` exactly once. `lp_available()`
reports `character.life_points - current.pending_lp`. A failed iconic entry
test is recorded as its own `iconic_fail` history entry so the LP spent on it
stay spent; the player-facing notice is built from the recorded result
(`d7_iconic_fail.fail_notice`) and shown once via `pop_notice()`.

`roll_current()` charges one Life point in the point-buy method (through
`_charge`, so a failed roll keeps no charge and an unaffordable roll is
refused); the standard method rolls for free. `roll_cost()` reports the cost
(1 in point buy, 0 otherwise) so the UI can render it on the Roll button.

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

`Lifepath.to_dict()` serializes `initial_lp`, `point_buy`, `free`,
`event_per_year`, `done`, the full `history` and the `character` dict;
`from_dict()` restores all of them, so archived characters replay exactly.

## The free method

The free method (`GET /free_character` → `Lifepath(life_points=0, free=True)`)
is a deterministic build: every table result is *picked*, none is rolled, and
no Life points exist. Decision 1 keeps its own rules (attributes 4–6, total
exactly 40); everything else is free choice, and the constraints that are not
about rolling keep applying (iconic prerequisites, the career count limits,
Bauhaus lifelong employment, training caps, …).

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

The no-repeat rule itself (one career event never happens twice in one
lifepath, independent of the per-year option) lives in
`CareerRoller.roll_event`: a roll whose event text is already in
`Character.used_career_events` is rerolled (bounded at 100 attempts) until a
fresh event comes up. Events are compared by text, so the same number on a
different faction's table stays allowed.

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

    B->>R: POST action=roll | option | reroll | extra | test | apply | refresh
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

The POST `action` values and their handlers in `webapp/actions.py`:

| Action | Handler | Controller call | Advances? |
|---|---|---|---|
| `roll` | `roll()` | `roll_current()` | No (re-renders with the result) |
| `option` | `option()` | `claim_option(option_id)` | No |
| `reroll` | `reroll()` | `reroll_result(reroll_id)` | No |
| `extra` | `extra()` | `run_extra_action(extra_id)` | No |
| `test` | `test()` | `run_entry_test(choices)` | Only on failure (commits `iconic_fail`) |
| `apply` | `apply()` | `apply_current(choices, values)` | Yes |
| `refresh` | (route-local) | none — re-renders with posted answers as `saved` | No |

The webapp modules:

| Module | Role |
|---|---|
| `app.py` | Flask app, routes (`home`, `standard_generation`, `points_system`, `free_character`, `decision_page`, `undo`, `character_sheet`, `export`, `sheet_pdf`), template context builders (`_decision_context`, `_attributes_context`, `_form_rules`) |
| `actions.py` | `HANDLERS` dict + `dispatch()` — one handler per POST action |
| `forms.py` | `choices_for`, `attribute_values`, `read_answers` — generic form reading from choice specs |
| `session.py` | `SessionStore` (single active lifepath; this is a single-user desktop tool) + `sessions` singleton |
| `archive_views.py` | The `/archive` blueprint (list, search, detail, edit, save, delete, load, stats) |
| `downloads.py` | `json_download` and `pdf_download` — shared by the lifepath pages and the archive pages; sanitises download names, turns PDF rendering failures into an error page |

The desktop app (`desktop_app.py`) shows the same webapp in a Chromium
window via flaskwebgui; its `--selftest` mode plays a whole character
through the Flask test client without opening a window (used to verify the
frozen .exe; the result is written to `selftest_result.txt` next to the .exe
in the frozen build, since the windowed executable has no console).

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
(`resolve_mech_random` — assets dice, age dice, sect picks — so replay stays
exact) and dispatches the `mech` through the ordered `EFFECTS` tuple
(`apply_event_mech`); Mishima persecution checks go through
`apply_persecution`. Adding an effect = one `Effect` entry in `EFFECTS` plus
the key in the JSON row; the order of the tuple is the order effects apply in.

The `EFFECTS` tuple currently covers (in order): Life points, earnings,
Capitol fame / criminal record / corruption soak / wounds, status changes
(the named `STATUS_CHANGES` handlers: faceless_or_ronin, demote, promote,
promote_career, disgrace, bauhaus_demote), Mishima persecution / immunity /
free career / mental wounds / martial-arts school / find-master / ki /
dishonoured, traits, Bauhaus promotions / fired / reserves, assets,
equipment, Whitestar Federation Commendations / criminal record / fired,
Chronicle points, Brotherhood sect / Art available / Art aspect lock / Art
forbidden / Art power discount, corruption soak set, the Heretic counters
(gifts, endowments, stigmata, degeneration, transfiguration, discovery,
black hunger, debt) and boons / free columns / contacts / arrogance /
psychopathy / rank / gift lost, and the Imperial social standing / switched
at birth / criminal record effects.

## Cross-cutting modules

| Module | Role |
|---|---|
| `errors.py` | The one rule error (`DecisionError`, message shown to the player) + `not_enough_life_points`. Deliberately a leaf so the model and frontend can share it. |
| `dice.py` | `d6()`, `d20()`, `pick(options)` — the only randomness in the engine. `pick` is the uniform choice: never `options[die() % len(options)]`. |
| `tables.py` | Single gateway to `src/tables/*.json`: cached loads (`lru_cache`), roll/band lookups (`find_row`, `_lookup`, `_bounded_lookup`), faction-variant files `<base>_<faction>.json` (`_load_variant`), frozen-app path via `app_dir()`. The rules engine never touches the filesystem. |
| `data_model.py` | `Character` (single source of truth) + `Skill`. Cross-cutting book rules live here: training caps (3, or 5 for signature skills), max 3 signature skills, earnings floor, LP spending, status ladders delegation, the no-repeat career-event memory (`used_career_events` / `record_career_event`). |
| `faction_state.py` | Nine per-faction state dataclasses (`MishimaState`, `CapitolState`, `BauhausState`, `CybertronicState`, `WhitestarState`, `BrotherhoodState`, `HereticState`, `CartelState`, `ImperialState`) hanging off `Character`, with a shared `journal` (the character's log). `export_state()` flattens a state for `Character.to_dict()`: `_export_prefix` namespaces a whole state's keys, `_export_renames` renames single colliding fields, `_export_skip` drops fields (the journal); `Character.to_dict()` refuses a duplicate key rather than letting one faction overwrite another. |
| `status.py` | Social-status ladders per faction + rank lookups (`STATUS_RANK`, `MISHIMA_STATUS_RANK`, `CAPITOL_STATUS_RANK`, …), caste derivation, ladder shifts, Bauhaus demotion. Ranks are only compared within one faction's ladder. |
| `talents.py` | Talent trees: eligibility, prerequisites, duplicate-award upgrade rule, parsing talent counts from block text; the Brotherhood's Aspects of the Art (per-Aspect trees, the single-Aspect lock, `art_talents`, `_mystic_iconic`). |
| `derived_stats.py` | Sheet-time derivation: damage bonuses, wound tracks, influence, assets, Fame, corruption soak — from the finished `Character` (`derive()`). |
| `pdf_sheet.py` | Renders `templates/sheet_pdf.html` with jinja2 and converts with xhtml2pdf; works without Flask (the web frontend uses it via `webapp/downloads.py`). |
| `archive.py` | SQLite archive of generated characters (stdlib `sqlite3`, no new dependency): store, search, edit, delete, statistics. The database lives in the dedicated `archive/` folder next to the app data; schema documented in [ARCHIVE.md](ARCHIVE.md). Engine-side, no UI imports. The web frontend exposes it as the `/archive` blueprint (`webapp/archive_views.py`). |
| `flapp.py` | Browser entry point: runs the webapp with `app.run(debug=True)` on http://127.0.0.1:5000. |
| `desktop_app.py` | Desktop entry point: the same webapp in a Chromium window via flaskwebgui, adds `GET /close`, and provides `--selftest` (a full character creation through the Flask test client, no window). |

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
- **Deterministic replay:** every random value is rolled at decision time and
  stored in the result dict, never re-rolled during `apply` — this is what
  makes undo and archive restores exact.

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
5. **Add a creation method:** a route in `webapp/app.py` calling
   `sessions.start(...)` with the right flags, a button on `home.html`, and
   (if the method changes costs or availability) the corresponding branches
   in `Lifepath`/`Decision.options()`/`D8FinalCustomisation` — the existing
   `point_buy` and `free` flags are the models to follow.
