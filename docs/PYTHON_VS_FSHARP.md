# Python vs F#: Differences Between the Two Implementations

The Python original lives on the `master` branch (documented in its
`docs/ARCHITECTURE.md` and `docs/MODULE_REFERENCE.md`; a reference copy of
the source is kept in `reference/`). This branch (`experimental_functional_style`)
is a port to F# / .NET 11. This chapter collects the differences between the
two implementations: what changed, why, and what it means for anyone
working on either codebase.

The port preserves the original layered architecture, the D1–D8 lifepath
state machine, the JSON rule tables, the serialized export shape, and the
rule behaviour — the differences are in **how** the same design is
expressed, plus a small number of deliberate improvements and two bug fixes
found during the port.

## At a glance

| Aspect | Python (master) | F# (this branch) |
|---|---|---|
| Runtime | CPython 3.13, `.venv` | .NET 11, `dotnet` CLI |
| Web framework | Flask + Jinja2 + htmx | Giraffe 8 + Giraffe.ViewEngine + htmx on ASP.NET Core |
| Desktop shell | flaskwebgui (Chromium app window) | Kestrel on a free port + Chromium `--app` window (own launcher) |
| PDF export | xhtml2pdf + jinja2 (HTML template) | PDFsharp (purely managed, code-drawn layout) |
| Database | stdlib `sqlite3` | `Microsoft.Data.Sqlite` |
| Character state | Mutable class, methods mutate `self` | Immutable record, pure `Character -> Character` functions |
| Decision steps | Abstract class + capability mixin ABCs, mutable instance state | Immutable record of optional function fields; pending state threaded separately |
| Faction variants | Subclassing + dict registries in `factories.py` | Pattern-match dispatch in `Factories.fs`, record-update composition |
| Faction state | Nine dataclasses with methods writing to a shared `journal` list | Nine immutable records; functions return `(state', journalLines)` |
| Lifepath controller | Mutable object; `undo` pops and mutates | Pure functions `LifepathState -> LifepathState`; undo = drop record + replay |
| LP rollback | `_lp_rollback` context manager (discipline) | Automatic: exceptions produce no new state (construction) |
| Randomness | Module-level `random` functions | Injectable `System.Random` threaded through `DecisionContext` |
| Errors | `DecisionError` exception class | `RuleError` discriminated union + `DecisionException` |
| JSON tables | `src/tables/*.json` via `tables.py` (`lru_cache`) | `data/tables/*.json` (same 95 files) via `Tables.fs` (`ConcurrentDictionary`) |
| HTML rendering | Jinja2 templates in `src/templates/` | F# DSL in `Web/Views.fs`; old templates kept in `data/templates/` unused |
| Tests | pytest (mock-heavy in places) | xUnit, 283 `[<Fact>]` tests |
| Build/packaging | cx_Freeze → Windows .exe folder | `dotnet publish` (cross-platform); no freezer yet |
| Lines of code | ~15k Python (src/) | ~16.9k F# (src/, incl. tests project separately) |

## 1. State management: mutable objects vs immutable records

This is the deepest difference; most others follow from it.

**Python.** `Character` (in `data_model.py`) is a mutable class. Methods
like `train_skill`, `set_status`, `spend_lp` mutate `self` in place. The
nine faction-state dataclasses hang off the character and write their log
lines into a shared `journal` list aliased to the character's `background`.
The `Lifepath` controller is a mutable object: `commit` appends to
`self.history`, `undo` pops from it, `_advance` replaces `self.current`.
Each `Decision` *instance* carries its own mutable `result`, `pending_lp`
and `applied` fields.

**F#.** `Character` (in `Model.fs`) is an immutable record. Every
transformation is a pure function in the `Character` module:
`trainSkill name ranks assign c` returns `int * Character` (ranks applied,
new character). The faction states are immutable records whose functions
return the new state **plus** the journal lines; the `Character`
transformations append those lines to `background` themselves. The
`Lifepath` controller is a module of pure functions over an immutable
`LifepathState` record. The pending step state lives in `DecisionState`,
threaded through `LifepathState.currentState` — the `Decision` values
themselves are immutable and shared.

```mermaid
flowchart LR
    subgraph py["Python — mutation by discipline"]
        PC["character.train_skill(...)"] -->|"mutates self"| PC2["same object, new values"]
        PL["lifepath.commit(data)"] -->|"appends, mutates"| PL2["same object"]
        PL2 -->|"error mid-action?"| RB["_lp_rollback context manager<br/>must remember to use it"]
    end

    subgraph fs["F# — mutation impossible by construction"]
        FC["Character.trainSkill name ranks assign c"] -->|"returns"| FC2["new Character (old one untouched)"]
        FL["Lifepath.commit s input"] -->|"returns"| FL2["new LifepathState"]
        FL2 -->|"error mid-action?"| NR["no new state produced —<br/>rollback is automatic"]
    end
```

**Consequences:**

- *Deterministic replay by construction.* In Python, replay correctness
  depended on the discipline that `apply(character, data)` never read
  mutable decision state or re-rolled. In F#, `apply : Character ->
  DecisionInput -> Character` is pure, so undo/serialization/replay are
  trivially correct — verified by `TestReplayDeterminism.fs`.
- *Rollback is automatic.* The Python `_lp_rollback` context manager had to
  be wrapped around every Life-point-charging action. In F#, `charge`
  commits the cost only in the returned state; if the action raises, no new
  state exists and the caller's state is unchanged. This holds for all
  errors, not just LP charges.
- *Threading is explicit.* Every command signature shows exactly what it
  reads and returns; there are no hidden aliases (the Python `journal`
  aliasing is gone — journal lines are returned values).

## 2. The Decision contract: mixins vs a record of options

**Python.** `Decision` is an abstract base class. Capabilities come from
mixin ABCs — `Rollable`, `Pickable`, `Rerollable`, `ExtraActions`,
`PresentsChoices`, `TakesEntryTest` — each with "not supported" default
methods, so callers never need `isinstance()` checks. A step declares what
it supports by its bases:
`class D6Career(Rollable, Pickable, Rerollable, PresentsChoices, Decision)`.

**F#.** `Decision` is a record whose capability fields are
`(DecisionContext -> ...) option` function fields. `None` means "not
supported"; the `Decision` module helpers (`doRoll`, `doReroll`,
`doRunTest`, …) raise a rule error when the field is `None`. A step is
built with `Decision.baseDecision key title prompt` plus a record
`{ ... with }` expression overriding the fields it supports.

```mermaid
flowchart TB
    subgraph py["Python — inheritance"]
        direction TB
        D["Decision (ABC)"]
        R["Rollable"]
        P["Pickable"]
        RR["Rerollable"]
        PC["PresentsChoices"]
        D6["D6Career(Rollable, Pickable, Rerollable, PresentsChoices, Decision)"]
        R --> D6
        P --> D6
        RR --> D6
        PC --> D6
        D --> D6
    end

    subgraph fs["F# — record composition"]
        direction TB
        BD["Decision.baseDecision key title prompt<br/>(all capabilities = None)"]
        D6F["record update: { baseDecision ... with<br/> canRoll = true<br/> options = Some optionsImpl<br/> roll = Some rollImpl<br/> rerolls = Some ...<br/> choices = Some ...<br/> apply = applyImpl }"]
        BD --> D6F
    end
```

**Consequences:**

- *No inheritance.* Faction variants that subclassed in Python
  (`D3MishimaSocialStatus(D3SocialStatus)`) are separate modules in F#
  that reuse the core module's functions where behaviour matches and
  override the rest via record update. Sharing is by function reuse, not by
  class hierarchy.
- *Capability queries are data.* "Does this step support rerolls?" is
  `decision.rerolls.IsSome` — introspectable, serializable, testable
  without instantiating anything.
- *The pending-pick mechanism is explicit.* Python wrapped `options()`/
  `pick()` with free-method rewrites and pending-pick routing inside the
  base class; F# makes the rewrite a pure function (`Decision.getOptions`)
  and the routing explicit (`Decision.isPendingPick`,
  `Decision.resolvePick`).

## 3. Faction variants: subclass registries vs pattern matching

**Python.** `factories.py` holds four dicts (`D3_VARIANTS`, `D4_VARIANTS`,
`D5_VARIANTS`, `CAREER_VARIANTS`) mapping faction names to classes;
`registry.py` calls them. Variants subclass the core decision classes.

**F#.** `Factories.fs` holds four functions (`d3ForFaction`, `d4ForFaction`,
`d5ForFaction`, `careerForFaction`) that pattern-match on the faction name
and return a `Decision` value. `Registry.builders` calls them for the
`d3`/`d4`/`d5`/`career` keys. Variants are module-level `decision` values.

The table fallback is the same design in both: `<base>_<faction>.json`
variant files, loaded via `tables._load_variant` (Python) /
`Tables.loadVariant` (F#), so most variants are thin data overrides.

## 4. Faction state and the journal

**Python.** Each faction-state dataclass method mutates the state and
appends log lines to a `journal` list passed in (aliased to the character's
`background`). Export is one generic `export_state(state)` function driven
by per-class `_export_prefix` / `_export_renames` / `_export_extra`
declarations.

**F#.** Each state module's functions are pure and return
`(state', journalLines)` (some also return a flag, e.g.
`MishimaState.checkPersecution` returns `state' * bool * lines`). The
`Character` module functions (`addFame`, `takeVow`, `gainGift`, …) call the
state module and append the returned lines to `background`. Each state
module writes its own `export` function as an explicit list of
`(key, JsonNode)` pairs; `Character.toDict` concatenates all nine and
**refuses duplicate keys** rather than letting one faction overwrite
another.

## 5. Web frontend: Flask + Jinja2 vs Giraffe + ViewEngine

| Concern | Python | F# |
|---|---|---|
| Routing | Flask routes in `webapp/app.py` + `/archive` blueprint | Giraffe route table in `Web/Routes.fs` (one `choose` list) |
| Action dispatch | `webapp/actions.py` `HANDLERS` dict | `Web/Actions.fs` `dispatch` pattern match |
| Form reading | `webapp/forms.py` over Werkzeug `MultiDict` | `Web/Forms.fs` over `FormData = Map<string, string list>` (testable without HTTP) |
| HTML | Jinja2 templates (`src/templates/*.html`) | Giraffe.ViewEngine F# DSL (`Web/Views.fs`) — no template engine at runtime |
| Session | `webapp/session.py` module-global singleton | `Session` module: `ConcurrentDictionary` with one well-known key |
| Static assets | Flask static folder | `UseStaticFiles` from `data/assets/` |
| htmx | Same — vendored `htmx.min.js`, `hx-boost` | Same |

The route set is functionally identical (`/`, `/standard_generation`,
`/points_system`, `/free_character`, `/decision/{key}`, `/undo`,
`/character`, `/export`, `/sheet.pdf`, `/archive…`). The F# `data/templates/`
folder still contains the original Jinja2 templates, but nothing reads them
at runtime — they are kept for reference; the views are a direct port into
F# code.

One deliberate improvement: a decision query that hits a data gap is shown
as the page's error while the rest of the step still renders, instead of
returning a 500.

## 6. Desktop shell

**Python.** `desktop_app.py` uses **flaskwebgui** to open the Flask app in a
Chromium window, plus `waitress` as the WSGI server; `--selftest` drives a
full character through the Flask test client. Packaging via **cx_Freeze**
(`build_exe.py`) produces a Windows-only .exe folder (~70 MB).

**F#.** `src/Desktop/Program.fs` has its own small launcher: it starts the
Giraffe app (Kestrel) on a free loopback port, waits for it to respond,
finds an installed Chromium browser (Edge/Chrome/Brave on Windows;
Chromium/Chrome/Brave on Linux; Chrome/Edge/Brave/Chromium on macOS), and
opens it with `--app=URL` and an isolated `--user-data-dir` profile. Closing
the window ends the process. `--selftest` plays a whole character through
the engine directly (no HTTP), which makes it a cheaper full-stack smoke
test. There is no Photino/WebView dependency and no freezer step yet —
`dotnet publish` produces a cross-platform build.

Note: the branch `README.MD` mentions Photino and QuestPDF; the code
actually uses the Chromium-app-window launcher described above and PDFsharp
(see below). The code is the source of truth.

## 7. PDF export: xhtml2pdf vs PDFsharp

**Python.** `pdf_sheet.py` renders `templates/sheet_pdf.html` with jinja2
and converts HTML to PDF with **xhtml2pdf** (which pulls in reportlab and
native dependencies). The layout lives in HTML/CSS.

**F#.** `PdfSheet.fs` draws the sheet directly with **PDFsharp** — A4
landscape, two pages (attributes/derived stats/skills, then background/
talents/traits/belongings/life-path events). PDFsharp is purely managed
code; the alternative (QuestPDF) was rejected to avoid ~60 MB of native
Skia libraries in the published output. Fonts are embedded Liberation Sans
TTFs loaded by `FontResolver.fs`, so rendering is identical on every OS.
The layout is an original design inspired by the official sheet, as in
Python.

**Known gap:** the F# PDF layout is simplified compared to the Python HTML
template — the code-drawn layout is more verbose to adjust than CSS.

## 8. Errors

**Python.** `errors.py` defines `DecisionError(Exception)` and
`not_enough_life_points(...)` which raises it with a fixed wording.

**F#.** `Errors.fs` defines a `RuleError` discriminated union
(`DecisionError of string` | `NotEnoughLifePoints of available * reason`)
carried by `DecisionException`. The union makes the "not enough Life
points" case machine-distinguishable (tests can assert on it), while the
player-facing message is unchanged. Both are deliberate leaf modules.

## 9. Randomness

**Python.** `dice.py` wraps the module-level `random` functions (`d6()`,
`d20()`, `pick(options)`).

**F#.** `Dice.fs` functions take an injectable `System.Random`
(`Dice.d6 rng`); `*Default` variants use `Random.Shared`. The lifepath owns
one `Random` (`LifepathState.rng`) threaded through `DecisionContext`, so
tests can inject a seeded RNG. Replay determinism still comes from recorded
results, not from seeding — same design as Python, but the injection point
is explicit.

## 10. Data and serialization compatibility

- **Same 95 JSON rule tables**, moved from `src/tables/` to `data/tables/`
  (with `data/assets/` and `data/templates/`). The JSON shapes are
  unchanged; both implementations read the same files.
- **Same export shape.** `Character.toDict` / `Lifepath.toDict` emit the
  same snake_case keys (`life_points`, `social_status`, `lp_spent`,
  `history[].input.result`, …) as the Python `to_dict()`, so JSON exports
  and SQLite archives are cross-compatible between the two implementations.
  F# records use camelCase internally; the mapping happens only at the
  serialization boundary.
- **Archive schema.** Same design: one `characters` row per character,
  skills/talents child tables, full lifepath JSON in `characters.json`,
  mirrored searchable columns. F# uses `Microsoft.Data.Sqlite` instead of
  stdlib `sqlite3`; the database file format is identical.

## 11. Testing

**Python.** pytest suite; some tests are mock-heavy (desktop app, downloads)
and exercise the Flask test client.

**F#.** xUnit suite, 283 `[<Fact>]` tests in `src/Tests/`, referencing all
three projects. Because the engine is pure, most tests need no mocks at
all: they call functions and compare immutable values. Highlights:

- `TestReplayDeterminism.fs` — a property the Python suite tested by
  discipline; here it is tested by construction and verified directly.
- `TestHookRegistration.fs` — covers the F#-specific startup-class issue
  (see below).
- `TestLatentBugFixes.fs` — regression tests for the two bugs found during
  the port (see below).
- `TestDesktopApp.fs` — runs the desktop `--selftest` play-through.
- Some Python mock-heavy tests are documented placeholders in F#; their
  behaviour is covered by the desktop self-test and the ported rule tests.

## 12. F#-specific engineering notes

These have no Python equivalent; they are consequences of the CLR/.NET
platform rather than design changes.

### Hook registration via startup classes

The Brotherhood and Heretic modules register their hooks (into
`CareerHooks`, `D5Education`, `EventMech`) in top-level `do` bindings. F#
compiles these into startup classes (`<StartupCode$Engine>.$Heretic`,
`<StartupCode$Engine>.$Brotherhood`) whose static constructors are **not**
triggered by calling module functions — so the hooks would silently never
register. `Lifepath.forceHookModules` runs them explicitly via
`RuntimeHelpers.RunClassConstructor` at lifepath creation (plus a
belt-and-suspenders direct call). Python has no analogous problem: importing
a module always runs its top-level code.

### Compile order as a dependency statement

F# requires `.fs` files to be listed in the `.fsproj` in dependency order.
`Engine.fsproj`'s compile list is therefore a machine-checked statement of
the layer diagram: `Errors.fs` and `Dice.fs` first (leaves), then `Tables`,
then the model, then decisions, then `Lifepath.fs`, then `Archive.fs`. A
cycle or an upward dependency is a compile error, not a convention.

### JsonNode single-parent semantics

`System.Text.Json.Nodes.JsonNode` nodes have a single parent: a node taken
from a cached table row cannot be inserted into an export document without
`DeepClone()`. The F# code deep-copies at every export/serialization
boundary (`JsonBuild.objListNode`, `inputToNode`, `inputOfNode`). Python
dicts alias freely; the F# port makes the copying explicit where it matters
(never aliasing live table rows into an export).

### Nullability and options

Python's `None` becomes `option` types (`string option`,
`JsonObject option`, `(DecisionContext -> ...) option` for capabilities) and
JSON `null` becomes a null `JsonNode` reference at the serialization
boundary. `Option.ofObj` / `Option.defaultValue` handle the interop. The
effect is that "absent" is visible in every type signature instead of being
implicit.

## 13. Bug fixes found during the port

Two latent bugs in the Python original were found while porting and fixed
in **both** implementations. Full details and the Python patch are in
[PYTHON_BUG_FIXES.md](PYTHON_BUG_FIXES.md); regression tests are in
`src/Tests/TestLatentBugFixes.fs`.

1. **Mishima caste-switch item validation**
   (`d3_mishima_social_status.py` / `D3MishimaSocialStatus.fs`): when a
   rolled 6–8 offered a caste choice between disjoint item lists,
   `choices()` offered only the primary status's items while `apply()`
   validated against the *chosen* status's items — a valid-looking pick
   could fail with "Invalid choice for item". Fixed by offering the union
   of all alternatives' items.
2. **Bauhaus standard-Nobility house extras**
   (`d3_bauhaus_social_status.py` / `D3BauhausSocialStatus.fs`): choosing
   "(standard Nobility benefits)" left `result["house"]` as the rolled
   house, so the rolled house's talent/earnings/assets were still applied.
   Fixed by recording the standard choice as the house so the extras guard
   skips correctly.

## 14. What deliberately did not change

- The lifepath graph (D1–D8, hub, iconic, iconic_fail) and its single
  description in one registry module.
- The free method's three mechanisms (free picks, pending picks, no entry
  tests) and its limits.
- The career hub guards, LP costs, and faction constraints (Bauhaus
  lifelong employment, Capitol Criminal Record restrictions, unemployment
  LP refunds, …).
- The event-mech design: text plus machine-readable `"mech"` effects,
  random parts resolved at roll time, ordered effect dispatch.
- The JSON tables, the export shape, and the archive schema (see section
  10).
- The rule behaviour, verified by porting the Python test expectations; the
  two bug fixes above are the only intentional behaviour changes.

## Summary

The port keeps the Python architecture's **shape** (layers, state machine,
registry, data-driven tables, deterministic replay) and changes its
**substance**: every state transformation is now a pure function over
immutable records, capabilities are data instead of inheritance, and
correctness properties that Python maintained by discipline (rollback,
replay purity, no aliasing) are now guaranteed by construction. The
visible behaviour is unchanged except for the two documented bug fixes.
