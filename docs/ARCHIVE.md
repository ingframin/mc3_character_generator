# Character archive (SQLite)

Generated characters can be archived into a local **SQLite** database so they
survive the session. From the web/desktop UI:

- **Store** — on the character sheet, *Archive this character* saves the
  current character (`GET /archive/save`, then the detail page).
- **Browse & search** — *Character archive* on the home page
  (`GET /archive/`) lists all archived characters with a full-text search
  box (`q`) and a faction filter (`faction`). The search matches
  case-insensitively against name, faction, affiliation, heritage, social
  status, education, environment, iconic career, careers, tags, notes and
  the archived **skill and talent names**.
- **Edit** — the detail page (`GET /archive/<id>`) has an edit form
  (`POST /archive/<id>/edit`) for the descriptive fields (name, tags,
  notes, faction, affiliation, heritage, social status, education,
  environment, iconic career, age, life points, chronicle points, earnings
  rating). Edited fields are written back into both the row and the stored
  JSON export, and *Load into editor* applies them on top of the replayed
  lifepath (`archive.apply_archive_columns`), so loading/exporting the
  character shows the edited values. Skills, talents and the lifepath
  itself are changed by *Load into editor* (`POST /archive/<id>/load`),
  editing the character, and archiving it again.
- **Visualise** — `GET /archive/stats` renders bar charts of the whole
  archive (factions, social status, age bands, top skills/talents/careers,
  average attributes) with plain CSS, no chart library.
- **Export / delete** — `GET /archive/<id>/export` downloads the same JSON
  as the sheet's *Export as JSON*; `POST /archive/<id>/delete` removes the
  row (skills and talents cascade).

`sqlite3` is part of the Python standard library, so the archive adds **no
new dependency**.

## File location

The archive lives in a dedicated folder, `archive/`, next to the application
data folders (resolved via `tables.app_dir()`):

| Install | Archive folder | Database file |
|---|---|---|
| Source checkout (`python src/flapp.py`, `src/desktop_app.py`) | `src/archive/` | `src/archive/archive.db` |
| Frozen Windows build (`build/mc3-character-generator/`) | `build/mc3-character-generator/archive/` | `.../archive/archive.db` |

Folder and database are created on first use (`archive.connect()`); the
folder is in `.gitignore`, so archived characters are never committed.

## Schema

The DDL below is mirrored from the single source of truth,
`SCHEMA` in `src/archive.py` (`CREATE TABLE IF NOT EXISTS`, so re-opening
an existing database is a no-op). The schema version is stored in
`PRAGMA user_version` (currently `1`).

```sql
CREATE TABLE IF NOT EXISTS characters (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL DEFAULT '',
    faction         TEXT,
    affiliation     TEXT,
    heritage        TEXT,
    social_status   TEXT,
    education       TEXT,
    environment     TEXT,
    age             INTEGER NOT NULL DEFAULT 16,
    life_points     INTEGER NOT NULL DEFAULT 0,
    chronicle_points INTEGER NOT NULL DEFAULT 0,
    earnings_rating INTEGER NOT NULL DEFAULT 0,
    iconic_career   TEXT,
    careers         TEXT    NOT NULL DEFAULT '[]',  -- JSON array of strings
    tags            TEXT    NOT NULL DEFAULT '',     -- comma-separated
    notes           TEXT    NOT NULL DEFAULT '',
    done            INTEGER NOT NULL DEFAULT 0,     -- lifepath complete when archived
    json            TEXT    NOT NULL,                -- full Lifepath.to_dict() export
    created_at      TEXT    NOT NULL,                -- ISO 8601 UTC
    updated_at      TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS character_skills (
    character_id    INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    skill           TEXT    NOT NULL,
    expertise       INTEGER NOT NULL DEFAULT 0,
    focus           INTEGER NOT NULL DEFAULT 0,
    signature       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (character_id, skill)
);

CREATE TABLE IF NOT EXISTS character_talents (
    character_id    INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    talent          TEXT    NOT NULL,
    PRIMARY KEY (character_id, talent)
);

CREATE INDEX IF NOT EXISTS idx_characters_name    ON characters(name);
CREATE INDEX IF NOT EXISTS idx_characters_faction ON characters(faction);
CREATE INDEX IF NOT EXISTS idx_skills_skill       ON character_skills(skill);
CREATE INDEX IF NOT EXISTS idx_talents_talent   ON character_talents(talent);
```

### Table and column reference

**`characters`** — one row per archived character.

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | Archive id; used in the URLs (`/archive/<id>`). |
| `name` | TEXT | Character name (defaults to `Unnamed`); editable. |
| `faction` / `affiliation` / `heritage` | TEXT NULL | Birth faction, joined organisation, heritage; editable. |
| `social_status` / `education` / `environment` | TEXT NULL | Lifepath results; editable. |
| `age` | INTEGER | Age at the end of the lifepath; editable. |
| `life_points` / `chronicle_points` / `earnings_rating` | INTEGER | Remaining LP, CP and earnings rating; editable. |
| `iconic_career` | TEXT NULL | Iconic career, if any; editable. |
| `careers` | TEXT (JSON array) | Primary career phases, e.g. `["Soldier","Pilot"]`; read-only in the UI. |
| `tags` | TEXT | Comma-separated user tags; editable, searched. Archive-only. |
| `notes` | TEXT | Free-text archive notes; editable, searched. Archive-only (the character's own `notes` live inside `json`). |
| `done` | INTEGER (0/1) | Whether the lifepath was complete when archived. |
| `json` | TEXT (JSON) | The full `Lifepath.to_dict()` export — `initial_lp`, `point_buy`, `done`, `history` (the committed decision records) and `character` (the complete character dict). This is the restore source: `Lifepath.from_dict(json)` rebuilds the character exactly by deterministic replay. |
| `created_at` / `updated_at` | TEXT | ISO 8601 UTC timestamps; `updated_at` changes on every edit and drives the list ordering. |

The plain columns **mirror** fields of the `character` object inside `json`;
they exist so listing and searching never have to parse JSON. `archive.update()`
keeps both in sync for the mirrored fields (`MIRRORED_IN_JSON` in
`src/archive.py`).

**`character_skills`** — one row per trained skill of a character
(`expertise`, `focus`, `signature` as 0/1). Powers the skill search and the
"most common skills" statistic. Deleted with the character (cascade).

**`character_talents`** — one row per talent. Powers the talent search and
statistics. Deleted with the character (cascade).

Foreign keys are enforced per connection (`PRAGMA foreign_keys = ON` in
`archive.connect()`).

## Querying the database directly

With the sqlite3 CLI (or any SQLite tool):

```sh
sqlite3 src/archive/archive.db
```

```sql
-- all archived characters, newest first
SELECT id, name, faction, age, updated_at FROM characters
ORDER BY updated_at DESC;

-- full-text-ish search across the mirrored columns and skills/talents
SELECT c.* FROM characters c
WHERE c.name LIKE '%yuki%'
   OR EXISTS (SELECT 1 FROM character_skills s
              WHERE s.character_id = c.id AND s.skill LIKE '%Pilot%');

-- a character's full export (restore source)
SELECT json FROM characters WHERE id = 1;

-- top skills across the archive
SELECT skill, COUNT(*) AS n, AVG(expertise + focus) AS avg_rank
FROM character_skills GROUP BY skill ORDER BY n DESC LIMIT 10;

-- schema version
PRAGMA user_version;
```

## Code map

| Piece | Where |
|---|---|
| Store: schema, save/list/get/update/delete/stats | `src/archive.py` (engine-side, no UI imports) |
| HTTP routes (`/archive/...`) | `src/webapp/archive_views.py` (blueprint, registered in `src/webapp/app.py`) |
| Pages | `src/templates/archive.html` (list/search), `archive_detail.html` (view/edit), `archive_stats.html` (charts) |
| Entry points | *Character archive* button on `home.html`; *Archive this character* on `character.html` |
