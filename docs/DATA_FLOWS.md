# Data Flows in the F# Application

This document traces how data moves through the F# port: from JSON rule
tables into the engine, from the player's HTTP forms into the lifepath
controller, through the immutable state transformations, and back out as
HTML, JSON and PDF. The layer and module structure is described in
[ARCHITECTURE.md](ARCHITECTURE.md); the differences from the Python data
flows are in [PYTHON_VS_FSHARP.md](PYTHON_VS_FSHARP.md).

All diagrams are Mermaid.

## Notation

- **Solid arrows** — data or control flow at runtime.
- **Dashed arrows** — serialized/persisted forms of the same data.
- Every state transformation in the engine has the shape
  `State -> Input -> State`: a pure function taking the old state and an
  input, returning the new state. Nothing mutates in place.

## End-to-end: one player action

The whole application in one picture — a player action enters at the
browser, flows through the web layer into the engine, transforms immutable
state, and flows back out as HTML:

```mermaid
flowchart TB
    B["Browser (htmx)"] -->|"POST /decision/d6<br/>action=roll|option|reroll|extra|test|apply"| R["Routes.fs handler"]
    R -->|"readForm"| F["Forms.fs<br/>FormData = Map&lt;string, string list&gt;"]
    R --> A["Actions.fs dispatch"]
    F -->|"ChoiceMap / values"| A
    A -->|"LifepathState -> LifepathState"| LP["Lifepath.fs controller"]
    LP -->|"DecisionContext"| D["current Decision value"]
    D -->|"apply : Character -> DecisionInput -> Character"| C["Character (immutable)"]
    D -->|"queries: options/choices/rerolls"| TABLES["Tables.fs"]
    TABLES -->|"JsonNode (cached)"| JSON[("data/tables/*.json")]
    LP -->|"new LifepathState"| S[("Session store")]
    S -->|"LifepathState"| V["Views.fs (Giraffe.ViewEngine)"]
    C --> V
    V -->|"HTML fragment / 302 redirect"| B
```

## Flow 1: rule tables into the engine

All game data lives in 95 JSON files under `data/tables/`. `Tables.fs` is
the only module that knows their file names and layout; the rest of the
engine asks in domain terms and never touches the filesystem.

```mermaid
flowchart LR
    subgraph files["data/tables/*.json (95 files)"]
        CORE["core tables<br/>attributes · skills · talents · social_status<br/>environment · education · career_events …"]
        VAR["faction variants<br/>&lt;base&gt;_&lt;faction&gt;.json<br/>social_status_mishima · education_capitol<br/>iconic_careers_bauhaus · …"]
    end

    subgraph gateway["Tables.fs (single gateway)"]
        LOAD["load name<br/>ConcurrentDictionary cache"]
        LV["loadVariant base faction<br/>Some json | None"]
        LOOK["lookup / findRow / boundedLookup<br/>coversRoll (roll may be a list)"]
        ACC["domain accessors<br/>attributes() · careerEventTable f<br/>statusTable f · education column …"]
    end

    CORE -->|"File.ReadAllText + JsonNode.Parse<br/>(first use only)"| LOAD
    VAR --> LV
    LOAD --> LOOK
    LV --> LOOK
    LOOK --> ACC
    ACC -->|"JsonObject rows"| ENG["Decisions / Model / Talents /…"]
```

Key properties of this flow:

- **Load once, cache forever.** `Tables.load` caches parsed `JsonNode`s in a
  `ConcurrentDictionary`; the files are read at most once per process.
- **Variant fallback.** `Tables.loadVariant base faction` looks for
  `<base>_<faction>.json` (lowercased) and returns `None` when the file does
  not exist, so callers fall back to the core table. This is how faction
  source-book tables override core tables without code changes.
- **Rows are `JsonObject`s.** The engine reads rows with
  `Tables.getString` / `getInt` / `getBool` helpers, mirroring the Python
  dict-access patterns — the JSON shape is the contract.
- **Copy on the way out.** Export paths (`JsonBuild.objListNode`,
  `DecisionInput` serialization) `DeepClone` nodes taken from table rows,
  because `JsonNode` has single-parent semantics and an export must never
  alias a live cached table row.

## Flow 2: starting a character

```mermaid
sequenceDiagram
    participant B as Browser
    participant R as Routes.fs
    participant S as Session
    participant L as Lifepath
    participant REG as Registry
    participant F as Factories
    participant C as Character

    B->>R: GET /standard_generation | /points_system | /free_character
    R->>S: Session.start(lifePoints, pointBuy, free)
    S->>L: Lifepath.create lifePoints pointBuy free
    L->>C: Character.init lifePoints pointBuy free
    C->>C: attributes := Map from Tables.attributes()
    L->>L: forceHookModules (run Brotherhood/Heretic startup classes)
    L->>REG: Registry.build "d1" character initialLp
    REG->>F: (d1 builder: D1Attributes.create initialLp)
    L-->>S: LifepathState { character, history=[], currentDecision=Some d1, … }
    S-->>R: state
    R-->>B: 302 redirect to /decision/d1
```

The three creation methods differ only in the arguments to `Lifepath.create`:

| Route | lifePoints | pointBuy | free | Meaning |
|---|---|---|---|---|
| `/standard_generation` | 5 | false | false | Standard roll-driven method |
| `/points_system` | 12 | true | false | Point buy |
| `/free_character` | 0 | false | true | Free method: everything picked, nothing rolled |

`forceHookModules` is an F#-specific step: the Brotherhood and Heretic
modules register their hooks in top-level `do` bindings, which F# compiles
into startup classes whose static constructors are **not** triggered by
calling module functions. `Lifepath.create` runs them explicitly via
`RuntimeHelpers.RunClassConstructor` so the hooks exist before any decision
uses them.

## Flow 3: playing a step (roll / pick / reroll / extra / test)

While a step is open, the player's interactions never commit history — they
only update the pending `DecisionState` inside the `LifepathState`. Each
command is a pure function; the web layer replaces the session store's state
with the returned one.

```mermaid
flowchart TB
    subgraph input["Player input (POST form)"]
        ACT["action = roll | option | reroll | extra | test"]
        ID["option_id / reroll_id / extra_id"]
    end

    subgraph controller["Lifepath.fs — pure commands"]
        RC["rollCurrent s<br/>refused when free or already rolled"]
        CO["claimOption s optionId<br/>charge LP, then pick or rollTarget"]
        RR["rerollResult s rerollId<br/>charge LP, then reroll"]
        EA["runExtraAction s extraId<br/>no LP cost"]
        ET["runEntryTest s choices<br/>2d20 test; fail → commitIconicFail"]
    end

    subgraph decision["Decision capability functions (DecisionContext)"]
        ROLL["roll ctx → JsonObject"]
        PICK["pick ctx id → JsonObject"]
        RERT["rollTarget ctx id → JsonObject"]
        RER["reroll ctx id → JsonObject"]
        EXTRA["runExtra ctx id → JsonObject option"]
        TEST["runTest ctx choices → TestResult"]
    end

    ACT --> RC & CO & RR & EA & ET
    ID --> CO & RR & EA
    RC --> ROLL
    CO --> PICK & RERT
    RR --> RER
    EA --> EXTRA
    ET --> TEST
    ROLL & PICK & RERT & RER & EXTRA & TEST -->|"new result JsonObject"| CS["currentState := { result := Some r; pendingLp := pendingLp + cost }"]
    CS --> STORE[("Session store := new LifepathState")]
    STORE -->|"re-render same page with result lines, choices, rerolls"| PAGE["decision.html view"]
```

Life-point charging (`charge` in `Lifepath.fs`) commits the cost **only in
the returned state**: if the action raises a `DecisionException`, no new
state is produced and the caller's `pendingLp` is unchanged. This is the
immutable equivalent of the Python `_lp_rollback` context manager — rollback
is automatic because nothing was ever mutated.

### The DecisionContext

Every capability function receives the same context record:

```mermaid
flowchart LR
    subgraph ctx["DecisionContext (built fresh per call)"]
        C["character : Character<br/>the character as it stands"]
        ST["state : DecisionState<br/>result so far + pendingLp"]
        RNG["rng : Random<br/>the shared mutable RNG"]
        ILP["initialLp : int<br/>for Decision 1 attribute rules"]
    end
    CTX -->|"queries read character + tables"| Q["options / rerolls / extraActions / choices"]
    CTX -->|"commands roll dice via rng"| CMD["roll / pick / reroll / runExtra / runTest"]
```

## Flow 4: committing a step (apply)

Committing is the only operation that grows the history. The player's form
answers are validated against the choice specs, packed into a
`DecisionInput`, and applied to the character in one pure step.

```mermaid
flowchart TB
    subgraph form["POST /decision/{key} — action=apply"]
        FORM["posted form fields"]
    end

    subgraph read["Forms.fs — generic reading"]
        READ["readAnswers decision ctx form"]
        VAL["validate each answer against its ChoiceSpec<br/>select ∈ options · multi count · number min/max<br/>distinctFrom · budget groups"]
    end

    subgraph record["Decision.record"]
        REC["DecisionInput {<br/> result := currentState.result<br/> choices := Map&lt;string, JsonNode&gt;<br/> lpSpent := currentState.pendingLp<br/> values := attribute values (D1 only)<br/>}"]
    end

    subgraph commit["Lifepath.commit"]
        AP["decision.apply character input → Character"]
        H["history := history @ [ { key; input } ]"]
        ADV["advance: currentDecision := Registry.build (Registry.nextKey lastRecord character)"]
    end

    FORM --> READ --> VAL --> REC --> AP --> H --> ADV
    ADV -->|"next step"| NEXT["302 redirect to /decision/{next}"]
    ADV -->|"nextKey = None"| DONE["isDone := true → 302 to /character"]
```

The `DecisionInput` is the **complete** record of what happened at the step:
the rolled result (with all random parts already resolved), every player
choice, and the Life points spent. This completeness is what makes replay
exact — see Flow 6.

## Flow 5: the career hub loop

The career phase is the most complex data flow: the hub routes, the career
step rolls on faction tables, resolves variants, rolls a career event, and
asks for choices before applying.

```mermaid
flowchart TD
    HUB["CareerHub decision<br/>options: career / iconic / d8 / brotherhood-join"] -->|"pick target"| RES{"result.target"}
    RES -->|"career"| D6["D6Career decision (phase = careers+1)<br/>factories pick faction variant"]
    RES -->|"iconic"| D7["D7IconicCareer decision"]
    RES -->|"d8"| D8["D8FinalCustomisation decision"]

    subgraph career["Primary Career phase"]
        D6 --> COL{"roll or buy a pick?"}
        COL -->|"free roll"| R1["roll 1d6 on Column A"]
        COL -->|"1 LP"| R2["pick from Column A/B, or roll on C/D"]
        COL -->|"2 LP"| R3["pick from Column C/D"]
        R1 & R2 & R3 --> VAR["CareerVariants.resolve<br/>birth-faction handler, then affiliation handler<br/>age += 1d6"]
        VAR --> EV["CareerRolling.rollEvent<br/>2d20 on the event faction's Career Event Table"]
        EV -->|"1 LP"| RER["reroll the career event"]
        RER --> EV
        EV --> MECH["EventMech.applyEventMech<br/>fame / wounds / status_change / persecution / …"]
        MECH --> CH["CareerChoices specs<br/>skill training · talents · signature · Aspect"]
        CH --> APP["CareerApply.apply<br/>benefits + event effects → Character"]
    end

    subgraph iconic["Iconic Career (at most one)"]
        D7 --> ELI["pick an eligible iconic career<br/>Prerequisites.rules filter"]
        ELI --> PREP["entry test setup: choose test skill,<br/>spend 0–3 LP (each lowers difficulty)"]
        PREP --> ROLL["runTest: 2d20 vs TN = attribute + expertise"]
        ROLL --> OK{"enough successes?"}
        OK -->|"passed"| EV2["career event 2d20; age += 1d6"]
        EV2 --> ICEV["choices: electives · talents · signature · Aspect"]
        ICEV --> ICAPP["apply iconic career + event"]
        OK -->|"failed"| FAIL["iconic_fail record<br/>LP spent on the test are lost"]
    end

    APP --> HUB
    ICAPP --> HUB
    FAIL --> HUB
    D8 --> SHEET["character sheet"]
```

Hub guards (in `CareerHub.optionsImpl`): a Primary Career phase is offered
while fewer than four careers are done; an Iconic Career only when none has
been taken and one to three careers are done; Finish once at least two are
done; the Brotherhood joining while eligible and not yet affiliated. The
first two career phases are free; a third or fourth costs one extra Life
point.

## Flow 6: deterministic replay (undo, rebuild, load)

The history list is the single source of truth for "where the character is".
Undo, JSON import, and archive loading all work by replaying it.

```mermaid
flowchart LR
    subgraph live["Live session"]
        direction TB
        C1["commit d1"] --> C2["commit d2"] --> C3["commit d3"] --> NOW["current state"]
    end

    subgraph history["history : HistoryRecord list"]
        direction TB
        R1["{ key=d1; input }"]
        R2["{ key=d2; input }"]
        R3["{ key=d3; input }"]
    end

    subgraph replay["Lifepath.rebuild"]
        direction TB
        FRESH["Character.init initialLp pointBuy free"]
        FOLD["List.fold over history:<br/>c := (Registry.build record.key c initialLp).apply c record.input"]
        ADV["advance → rebuild current step"]
        FRESH --> FOLD --> ADV
    end

    C1 -.-> R1
    C2 -.-> R2
    C3 -.-> R3
    R1 & R2 & R3 --> FOLD

    UNDO["undo s"] -->|"drop last record"| history
    UNDO --> replay
    LOAD["fromDict json"] -->|"parse history array"| history
    LOAD --> replay
    ADV --> SAME["state identical to live session"]
```

Why replay is exact:

1. **`apply` is pure in the recorded input.** `apply : Character ->
   DecisionInput -> Character` reads everything it needs from the
   `DecisionInput` (result, choices, lpSpent, values) — never from the RNG
   or the current time.
2. **Random parts are resolved at roll time.** `EventMech.resolveMechRandom`
   resolves `assets_random`/`assets_dice`/age dice when the event is rolled,
   and the resolved values are stored in the result JSON. Replay never
   re-rolls.
3. **Decisions are rebuilt for the character as it stands.**
   `Registry.build key c initialLp` constructs the decision against the
   replayed character, so faction variants and phase numbers resolve exactly
   as they did live.

`TestReplayDeterminism.fs` verifies this property directly: play a random
character, serialize, reload, and compare; undo N times and compare against
a fresh replay of the first N records.

## Flow 7: serialization and persistence

```mermaid
flowchart TB
    subgraph engine["Engine state"]
        LS["LifepathState"]
        CH["Character"]
        LS --> CH
    end

    subgraph json["JSON export (snake_case keys)"]
        LD["Lifepath.toDict<br/>initial_lp · point_buy · free · done<br/>history: [ { key, input: { result, choices, lp_spent, values } } ]<br/>character: Character.toDict"]
        CD["Character.toDict<br/>core fields + 9 faction-state exports<br/>(duplicate keys refused)"]
        LD --> CD
    end

    subgraph persist["Persistence"]
        FILE["GET /export → JSON download"]
        DB[("archive/archive.db (SQLite)")]
        LD --> FILE
        LD -->|"characters.json column"| DB
        CH -->|"mirrored searchable columns<br/>+ skills/talents child tables"| DB
    end

    subgraph load["Loading"]
        FD["Lifepath.fromDict<br/>create fresh → parse history → rebuild"]
        AL["archive load → fromDict → Session.set"]
        FILE -.->|"import"| FD
        DB -->|"characters.json"| AL --> FD
    end
```

The JSON shape deliberately keeps the Python `snake_case` keys
(`life_points`, `social_status`, `lp_spent`, …) so archives and exports are
cross-compatible between the two implementations. Inside F#, all records use
camelCase; the mapping happens only at the serialization boundary
(`JsonBuild` helpers and `Tables.get*` readers).

## Flow 8: rendering the character sheet and PDF

```mermaid
flowchart LR
    subgraph sheet["GET /character"]
        C["Character"] --> DS["DerivedStats.derive c<br/>damage bonuses · wound tracks<br/>influence · assets · fame"]
        DS --> V["Views.fs characterView<br/>Giraffe.ViewEngine HTML"]
        V --> HTML["text/html"]
    end

    subgraph pdf["GET /sheet.pdf"]
        C2["Character"] --> SC["PdfSheet.sheetContext c<br/>attributes+skills · talents+parents · derived"]
        SC --> PD["PdfSheet.render<br/>PDFsharp: A4 landscape, 2 pages<br/>embedded Liberation Sans (FontResolver)"]
        PD --> BYTES["application/pdf bytes"]
    end

    subgraph archive["Archive stats"]
        DB[("archive.db")] --> Q["Archive.stats<br/>SQL aggregates, no JSON parsing"]
        Q --> CHARTS["Views.fs archiveStatsView<br/>CSS bar charts"]
    end
```

`DerivedStats.derive` is a pure read: deriving never changes the character.
The faction modifiers (Mishima's wound-row shift and Mental Wounds, Capitol's
per-row wound deltas) are applied here, and the wound track may never go
below zero.

## Flow 9: error handling

Rule violations flow as exceptions, not return codes, and the web layer
converts them to player-facing messages:

```mermaid
flowchart TB
    subgraph engine["Engine"]
        RULE["rule check fails"] --> RAISE["decisionError msg<br/>or notEnoughLifePoints available reason"]
        RAISE --> EX["DecisionException (carries RuleError)"]
    end

    subgraph web["Web layer"]
        EX --> CATCH{"caught where?"}
        CATCH -->|"action dispatch"| PAGE["re-render the decision page<br/>with the error message shown"]
        CATCH -->|"page context query (data gap)"| GAP["page renders with the error<br/>as the page's error — no 500"]
    end

    subgraph pure["Purity property"]
        EX -.->|"no new state produced"| NOP["caller's LifepathState unchanged<br/>pendingLp unchanged — automatic rollback"]
    end
```

Because every command is pure, an exception mid-command leaves no partial
state behind: the session store still holds the previous `LifepathState`.
This is the immutable equivalent of the Python `_lp_rollback` context
manager, and it holds for *all* errors, not just Life-point charges.

## Summary: state ownership at each layer

| Layer | Owns | Mutable? |
|---|---|---|
| `Tables.fs` | Parsed JSON cache (`ConcurrentDictionary`) | Yes (cache only; values immutable by convention) |
| `LifepathState` | Character, history, current step, pending state, rng | Record is immutable; `rng` inside is mutable |
| `Character` + faction states | All durable game state | Never |
| `Decision` values | Static step definitions | Never |
| `DecisionState` | Pending result + LP of the open step | Never (replaced wholesale) |
| `Session` (Web) | The one active `LifepathState` | Yes (store swap per request) |
| `Archive.fs` | SQLite database on disk | Yes (external store) |

The design rule: **mutability lives at the edges** (RNG, session store,
database, JSON cache); **the entire game state flows through pure
functions**.
