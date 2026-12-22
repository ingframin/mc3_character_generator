# Module reference

Every module of the application, its responsibility, its **public** interface
(names without a leading underscore — safe to import and call) and its
**private** surface (`_name` — internal to the module, safe to refactor).
Architecture and diagrams: [ARCHITECTURE.md](ARCHITECTURE.md).

Layout:

```
src/
├── flapp.py · desktop_app.py                entry points (web / desktop window)
├── lifepath.py                              controller: commands, history, undo, JSON
├── data_model.py                            Character + Skill (single source of truth)
├── decisions/                               D1–D8 state machine (one module per decision + helpers)
├── webapp/                                  Flask + htmx frontend
├── tables.py · dice.py · errors.py         data gateway · randomness · rule errors
├── status.py · faction_state.py              status ladders · per-faction state
├── talents.py · derived_stats.py            talent trees · sheet-time derived stats
├── pdf_sheet.py                             PDF export
├── archive.py                               SQLite character archive (docs/ARCHIVE.md)
├── tables/*.json                            all rule tables (data, not code)
├── templates/*.html · assets/*              UI only (jinja2 + htmx + css)
└── build_exe.py (repo root)                 cx_Freeze build of the desktop app
```

## Entry points

| File | Role | Public | Private |
|---|---|---|---|
| `src/flapp.py` | Run the webapp in a browser (`app.run(debug=True)`), http://127.0.0.1:5000 | `webapp.app.app` (imported) | — |
| `src/desktop_app.py` | Same webapp in an Edge/Chrome window via flaskwebgui; adds `GET /close`; `--selftest` drives a full character through the Flask test client | `main()`, `close_window()` (Flask route), `find_browser()` | `_selftest()`, `_browser_candidates()` |
| `build_exe.py` (root) | cx_Freeze build → `build/mc3-character-generator-release-0.5-beta/MC3CharacterGenerator-release-0.5-beta.exe` + `tables/`, `templates/`, `assets/` beside it | `setup()` call | — |

## Rules engine core

### `src/lifepath.py` — the controller

Owns the `Character` and the `history` list of committed records. This is the
command surface the frontend calls.

- **Public:** `Lifepath(life_points, point_buy, free, event_per_year)`,
  `.character`, `.history`,
  `.current`, `.done`, `.initial_lp`, `.free`, `.event_per_year`,
  `.point_buy`,
  `lp_available()`, `roll_current()`, `roll_cost()`,
  `claim_option(option_id)`, `reroll_result(reroll_id)`,
  `run_extra_action(extra_id)`, `run_entry_test(choices)`,
  `apply_current(choices, values)`, `commit(data)`, `commit_iconic_fail()`,
  `pop_notice()`,
  `undo()`, `rebuild()`, `to_dict()`, `to_json()`, `Lifepath.from_dict(data)`.
  `free` selects the free method (see ARCHITECTURE.md): rolling is refused,
  a claim is allowed while a decision's pending pick is open, and committing
  while one is open is refused. `point_buy` selects the 12-Life-point point
  buy: `roll_current()` charges one Life point per roll (reported by
  `roll_cost()`), and leftover points are lost at Decision 8.
  `event_per_year` selects the optional
  one-career-event-per-year rule (see ARCHITECTURE.md); all flags are
  serialized and replayed.
- **Private:** `_decision()`, `_charge(cost, action)`, `_lp_rollback(decision)`
  (context manager), `_run_option(decision, option)`, `_advance()`.

### `src/data_model.py` — character state

- **Public:** `Skill` (dataclass: `name, expertise, focus, signature`);
  `Character(life_points, point_buy, free, event_per_year)` with constants `MAX_RANK = 3`,
  `SIGNATURE_MAX_RANK = 5`,
  `MAX_SIGNATURE_SKILLS = 3` and methods `attr()`, `raise_attribute()`,
  `skill()`, `train_skill(name, ranks, assign)`, `bump_skill_from_zero()`,
  `signature_skills()`, `nominate_signature()`, `earnings_floor()`,
  `add_language()`, `add_equipment()`, `add_assets()`, `add_trait()`,
  `log()`, `spend_lp()`, `adjust_earnings()`, `cap_earnings()`,
  `status_rank()`, `is_noble()`, `set_status()`, `shift_status()`,
  `demote_status()`, `adopt_affiliation()`, `record_career_event()` (marks a
  career event as had — a career event never happens twice in one lifepath,
  so later event rolls reroll it; kept as event texts in
  `used_career_events` so the same number on another faction's table stays
  allowed), the `event_per_year` flag (the optional one-event-per-year
  career-event rule, chosen on the home page), properties `clan`, `caste`,
  `event_faction`, `to_dict()`. Faction state objects hang off the instance:
  `.mishima .capitol .bauhaus .cybertronic .whitestar .brotherhood .heretic
  .cartel .imperial`.
- **Private:** `_cap(skill)`.

### `src/errors.py`, `src/dice.py`

- **Public:** `DecisionError` (message shown to the player),
  `not_enough_life_points(available, reason)`; `d6()`, `d20()`,
  `pick(options)` (uniform index pick — use it instead of `d6() % len`).
- **Private:** none. Both are deliberate leaf modules.

### `src/tables.py` — the data gateway

The only module that knows file names/layout of `src/tables/*.json` (cached via
`lru_cache`; `app_dir()` handles the frozen .exe). Rules ask in domain terms;
variant files are `<base>_<faction>.json`.

- **Public:** `app_dir()`, `TABLE_DIR`, `attributes()`, `skills()`,
  `skill_names()`, `talents()`, `aspects()`, `aspect_names()`,
  `aspect_by_name(name)` (the Brotherhood's Aspects of the Art,
  `aspects.json`), `damage_bonus()`, `starting_wounds()`,
  `relationships()`, `damage_bonus_for(value)`, `wounds_for(p+s)`,
  `covers_roll(row, roll)`, `find_row(rows, roll)` (the one "a row's `roll`
  may be a list" rule), `factions()`,
  `faction_by_name(name)`, `heritage_factions()`, `faction_events()`,
  `faction_event_for(faction, roll)`, `social_status()`, `status_table(faction)`,
  `social_status_equipment()`, `status_equipment_table(faction)`,
  `environment()`, `environment_for(roll)`, `region()`, `regional_equipment()`,
  `environment_whitestar()`, `heritage_whitestar()`, `regions_whitestar()`,
  `education_names()`, `education(column)`, `education_for(column, roll)`,
  `education_by_name(name)`, `education_names_capitol()`,
  `education_capitol_blocks()`, `education_mishima_blocks()`,
  `education_mishima_table(caste)`, `education_cybertronic_table(pillar)`,
  `adolescent_events()`, `adolescent_event_table(faction)`,
  `adolescent_event_for(faction, roll)`,
  `adolescent_event_tiff_table()`, `adolescent_event_tiff(roll)`,
  `career_events()`, `career_event_table(faction)`,
  `career_event_for(roll, faction)`,
  `primary_careers(column)`, `career_table(faction, column)`,
  `career_variants_*()` (mishima/capitol/bauhaus/cybertronic/imperial/whitestar/
  brotherhood/cartel), `cartel_settlement()`, `imperial_clans()`,
  `imperial_clan(name)`, `imperial_education_blocks()`,
  `imperial_education_field(name)`, `unemployment_bauhaus()`, `iconic_careers()`,
  `noble_houses_bauhaus()`, `heretic_cults()`, `heretic_ranks()`,
  `heretic_events()`, `heretic_careers()`, `iconic_careers_heretic()`,
  `dark_gifts()`, `dark_gift_pattern(apostle)`.
  `skill_names()` is the one set among them: `lru_cache`d and frozen, since the
  skill checks read it per skill. It has no ordering — sort it for display.
- **Private:** `_load(name)`, `_load_variant(base, faction)`,
  `_lookup(rows, roll, what)` (exact or list `roll`),
  `_bounded_lookup(rows, value, what)` (`min`/`max` bands), `_iconic_files()`.

### `src/status.py`, `src/faction_state.py`, `src/talents.py`, `src/derived_stats.py`

- **status.py — public:** rank dicts `STATUS_RANK`, `MISHIMA_*`,
  `CAPITOL_STATUS_RANK`, `BAUHAUS_STATUS_RANK`/`BAUHAUS_LADDER`,
  `NOBLE_STATUSES`, `CYBERTRONIC_STATUS_RANK`, `WHITESTAR_STATUS_RANK`,
  `IMPERIAL_STATUS_RANK`/`IMPERIAL_LADDER`, `ALL_STATUS_RANK`;
  `rank_of(faction, status)`, `is_noble(status)`, `caste_of(status)`,
  `mishima_ladder_for(status)`, `shifted(status, ladder, steps)`,
  `demoted(status)`. **Private:** `_FACTION_RANKS`.
- **faction_state.py — public:** the nine dataclasses `MishimaState`,
  `CapitolState`, `BauhausState`, `CybertronicState`, `WhitestarState`,
  `BrotherhoodState`, `HereticState`, `CartelState`, `ImperialState`, each with
  domain methods (e.g. `CapitolState.add_fame/gain_criminal_record`,
  `BrotherhoodState.take_vow/choose_aspect`,
  `HereticState.join/gain_gift/safe_limit`, `CartelState.add_property/monthly_maintenance`);
  each takes `journal=` (the character's log list) where it logs. Export is one
  function, `export_state(state)`: a key per dataclass field, minus the journal,
  honouring `_export_prefix` (whole-state namespacing), `_export_renames` (the
  single field that would collide, e.g. `HereticState.rank` → `heretic_rank`) and
  `_export_extra` (derived keys, e.g. `cartel_maintenance`); `STATE_CLASSES` lists
  the nine classes `Character.to_dict()` folds in, and it raises on a duplicate
  key instead of overwriting. **Private:** `_export_*` declarations.
- **talents.py — public:** `tree_of(name)`, `prereq_met(character, prereq)`,
  `eligible(character, skill_name)`, `gain(character, name)` (duplicate →
  next talent in tree), `as_text(value)`, `talent_awards(text)`, plus the
  Aspects of the Art (Brotherhood): `aspect_tree(aspect_name)`,
  `aspect_of_talent(name)`, `all_aspect_talent_names()` and
  `art_talents(character)` — the Aspect talents available now (Mystic talent
  required, a single-Aspect lock honoured, Mystic iconic careers exempt).
  **Private:** `_mystic_iconic()`, `_aspect_talent_entry()`, `_lock_aspect()`,
  `_WORD_NUMBERS`, `_COUNTED_TALENTS`, `_TALENTS_FROM`.
- **derived_stats.py — public:** `WOUND_ROWS`, `derive(character)` → damage
  bonuses, wound tracks, mental wounds, assets, Fame, Criminal Record.
  **Private:** none.

### `src/archive.py` — the SQLite character archive

Engine-side store (no UI imports); database in the dedicated `archive/`
folder (`ARCHIVE_DIR`, `DB_PATH` = `archive/archive.db` under
`tables.app_dir()`); full schema in [ARCHIVE.md](ARCHIVE.md). One row per
character in `characters`, skills/talents in child tables, full
`Lifepath.to_dict()` export in `characters.json`.

- **Public:** `ARCHIVE_DIR`, `DB_PATH`, `SCHEMA_VERSION`, `SCHEMA`,
  `EDITABLE_TEXT`, `EDITABLE_INT`, `EDITABLE_FIELDS`, `MIRRORED_IN_JSON`,
  `connect()`, `save(lifepath, name, tags, notes) -> id`,
  `list_characters(search, faction)`, `get(character_id)`,
  `faction_filter()`, `update(character_id, fields)`,
  `delete(character_id)`, `apply_archive_columns(character, row)`,
  `stats()`.
- **Private:** `_now()`, `_like(value)` (LIKE escaping).

## `src/decisions/` — the D1–D8 state machine

Package contract in `decisions/__init__.py`. Public per module:

| Module | Public interface | Private |
|---|---|---|
| `base.py` | `event_table_options(rows, label_key)` (event rows as free-method pick options); `Decision` (abstract: `key/title/prompt/needs_result/answers_attributes/pending_prompt`, `result/applied/pending_lp`, `apply()*`, capability defaults, `result_lines()`, `require_result()`, `record(choices, values)`, `choices_with_answers(character, answers)` — the choice specs given the answers already made in the same form, which the iconic career's sequential talent dropdowns override). The public `options()`/`pick()` wrap the overridable `_options()`/`_pick()` hooks: in the free method they zero every pick's LP cost, filter out roll options and route to the pending-pick API (`pending_pick()`, `pending_options()`, `pick_pending()`) while a life event is being chosen. Mixins `Rollable`, `Pickable` (abstract `_options`/`_pick`), `Rerollable`, `ExtraActions`, `PresentsChoices`, `TakesEntryTest` | protected helpers on `PresentsChoices`: `_choice()`, `_multi()`, `_talent_options()` |
| `registry.py` | `BUILDERS`, `SUCCESSORS`, `HUB_TARGETS`, `FIRST_STEP`, `LAST_STEP`, `build(key, character, initial_lp)`, `next_key(record, character)` | — |
| `factories.py` | `D3_VARIANTS`, `D4_VARIANTS`, `D5_VARIANTS`, `CAREER_VARIANTS`, `d3_for_faction()`, `d4_for_faction()`, `d5_for_faction()`, `career_for_faction(faction, phase)` | — |
| `choices.py` | choice-spec reading: `choice_value()`, `multi_values()`, `talents_for()`; UI constraints `exclusive_pairs(specs)`, `budget_groups(specs)` | — |
| `event_mech.py` | `Effect`, `STATUS_CHANGES`, `BASE_CORRUPTION_SOAK`, `HERETIC_COUNTERS`, `EFFECTS`, `apply_event_mech(character, mech)`, `resolve_mech_random(mech, resolved)`, `apply_persecution(character, result, roll_key)` | all `_handler` functions, `_present()`, `_truthy()` |
| `prerequisites.py` | `FACTIONS`, `Rule`, `RULES`, `prereq_met(character, text)` | the `_rule` factories and regexes |
| `career_hub.py` | `CareerHub` (key `hub`) | — |
| `career_tables.py` | `COLUMNS`, `is_meta_row()`, `career_rows()`, `career_row()`, `row_skills()`, `free_career_names()`, `row_for_roll()`, `roll_in_table()`, `match_career_key()`, `roll_column()`, `roll_column_restricted()` | — |
| `career_rolling.py` | `CareerRoller.with_events(resolved, character)`, `CareerRoller.roll_event(character, result, roll=None, used=None, with_heretic=True)` (rolls the 2d20, rerolling events the character already had — a career event never repeats in a lifepath; `roll` lets the iconic career pass its own dice), `CareerRoller.roll_events(character, result, count, roll=None)` (the per-year rule: `count` full events, first keeps the flat keys, the rest go to `additional_events`, one shared no-repeat set), `CareerRoller.event_for(character, result, roll, with_heretic=True)` (the shared event builder: lookup, mech, persecution, Heretic phase event), `event_views(result)` (all of a result's events as flat-key dicts), `event_choice_name(base, index)` (per-event choices names), `clear_picked_events(result)`, `career_event_options(character)`, `pick_career_event(result, character, option_id)` (free-method pick, one per year under the per-year rule) | — |
| `career_variants.py` | `CareerVariants.resolve(character, resolved)` + `_HANDLERS` | `_core_career()`, `_whitestar_blocks()`, per-faction handlers |
| `career_options.py` | `CareerOptions(phase).for_character(character)` | `_bauhaus_options()`, `_standard_options()` |
| `career_choices.py` | `CareerChoiceSpecs(result, phase).for_character(character)` | — |
| `career_apply.py` | `CareerApplier().apply(character, result, choices, specs)` | `_resolve_row()`, `_apply_*()` stages |
| `career_rules.py` | `last_primary(character, skipped=('Unemployed',))` (the shared "current career" walk back), `LIFELONG_EMPLOYMENT_ERROR`, `BauhausEmployment.prev_career/had_unemployment/locked/reject_if_locked` | — |
| `career_cartel.py` | `AFFILIATION`, `CartelCareers.table/replacement/offer/choice_specs/skills/continuation/adopt` | — |
| `d1_attributes.py` | `D1Attributes(initial_lp)` (`max_total`, `life_points_for()`, `record()`, `apply()`) | — |
| `d2_faction_heritage.py` | `D2FactionHeritage` | `_roll_event()`, `_make_result()`, `_fixed_skills()` |
| `d3_social_status.py` + `d3_{mishima,capitol,bauhaus,cybertronic,whitestar}_*.py` | `D3SocialStatus` and subclasses | per-class `_*` helpers |
| `d3_imperial_clan.py` | `D3ImperialClan` — its own `Decision` (the Clan Table replaces the status table, so it inherits the step protocol only) | per-class helpers (`_row_for()`, `_family()`, `_chosen()`, `_apparel()`) |
| `d4_environment.py` + `d4_{imperial,whitestar}_environment.py` | `D4Environment` and subclasses | — |
| `d5_education.py` + `d5_{mishima,capitol,bauhaus,cybertronic,imperial,whitestar}_education.py` | `D5Education` and subclasses | — |
| `d6_career.py` | `D6Career(phase)` — orchestration only, delegates to the `career_*` siblings | `_pick_named()` |
| `d6_cybertronic_career.py`, `d6_imperial_career.py`, `career_whitestar.py` | `D6CybertronicCareer`, `D6ImperialCareer`, `D6WhitestarCareer` (subclasses of `D6Career`) + module constants | — |
| `d7_iconic_career.py` | `D7IconicCareer` (`options/pick/choices/choices_with_answers/run_test/choices_after_test/apply`). Multi-talent awards are one dropdown per award (`talents_1..N`): each dropdown's options are computed on a simulated character — the career's mandatory skills and the chosen electives trained (apply() trains skills before talents), the career recorded as iconic, and the earlier picks gained in order, which is what locks a Brother to one Aspect of the Art — so later picks can go further down a tree, Art talents included. Archives recorded before the dropdowns keep their flat `talents` list, validated against the old flat options | `_test_stage_specs()`, `_talent_pick_specs()`, `_simulated()`, `_options_from()`, `_talent_awards()`, `_legacy_talent_awards()`, `_apply_*()` stages |
| `d7_iconic_fail.py` | `D7IconicFail` (records LP lost on a failed entry test) | — |
| `d8_final_customisation.py` | `D8FinalCustomisation` | — |
| `d8_cartel_settlement.py` | `CartelSettlement.applies/assets/property_options/service_options/security_options/choices/apply` | — |
| `brotherhood.py` | constants `JOIN`, `APPRENTICESHIP`, `REFUSED_HERITAGE`, `REPLACED_TALENTS`, `JOIN_APPRENTICE`, `JOIN_CAREER`; functions `may_join()`, `can_join()`, `apprentice_actions()`, `run_apprentice()`, `apply_apprentice()`, `career_join_option()`, `career_join_result()`, `apply_career_join()`, `after_career_phase()`, `join()`, `note_iconic_career()`, `career_locks_aspect()`, `aspect_choice_spec()`, `apply_aspect_choice()`, `art_talent_option()`, `refuse_assets()` | — |
| `heretic.py` | `AFFILIATION`, `is_heretic()`, `cults()`, `cult_of()`, `cult_of_character()`, `rank_entry()`, `rank_prereq_met()`, `requirements_met()`, `cult_benefits()`, `promote()`, `extra_actions()`, `run_extra()`, `pay()`, `join()`, `enter()`, `apply_overlay()`, `career_events()`, `career_result()` | regexes, `_*` helpers |

## `src/webapp/` — Flask + htmx frontend

| Module | Public | Private |
|---|---|---|
| `app.py` | `app` (Flask WSGI app, template/static folders resolved via `tables.app_dir()`); routes `home`, `standard_generation`, `points_system`, `free_character` (starts a 0-LP free-method lifepath), `decision_page(key)` (GET/POST; the POST action `refresh` re-renders the step with the posted answers as the basis for `choices_with_answers`, which is how the sequential talent dropdowns update), `undo`, `character_sheet`, `export`, `sheet_pdf` | `_attributes_context()`, `_form_rules()`, `_decision_context()` (renders a decision's pending pick: options stay open, the choices form waits), `_posted_answers()` |
| `actions.py` | handlers `roll/option/reroll/extra/test/apply`, `HANDLERS`, `dispatch(lifepath, action, form)` | — |
| `forms.py` | `choices_for(decision, character, form)`, `attribute_values(character, form)`, `read_answers(decision, character, form)` | — |
| `session.py` | `SessionStore` (`current` property, `start(life_points, point_buy, free)`, `reset()`), singleton `sessions` | `_lifepath` |
| `downloads.py` | `download_name(name)`, `json_download(payload, name)`, `pdf_download(character, name, back_url, back_label)` — the JSON/PDF attachments both frontends hand out | — |
| `archive_views.py` | blueprint `bp` (`url_prefix="/archive"`, registered on the app in `app.py`); routes `list` (`GET /archive/`), `save` (`GET /archive/save`), `stats` (`GET /archive/stats`), `detail` (`GET /archive/<cid>`), `edit` (`POST /archive/<cid>/edit`), `delete` (`POST .../delete`), `load` (`POST .../load`), `export_json` (`GET .../export`) | `_archived_lifepath(row)` |

Templates (`src/templates/`): `home.html`, `start_attributes.html`,
`decision.html`, `character.html`, `sidebar.html`, `sheet_pdf.html`,
`copyright.html`, `archive.html` (list/search), `archive_detail.html`
(view/edit), `archive_stats.html` (charts); assets `htmx.min.js` (vendored),
`style.css`, logos.

## `src/pdf_sheet.py`

- **Public:** `TEMPLATE_DIR`, `sheet_context(character)`, `html_to_pdf(html)`,
  `render_pdf(character) -> bytes`. Works without Flask; imported lazily by
  the web route so the server starts without xhtml2pdf.
- **Private:** `_env` (jinja2 environment).
