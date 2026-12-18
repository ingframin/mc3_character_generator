"""SQLite archive of generated characters.

Generated characters can be stored in a local SQLite database so they survive
the session: the database lives in the dedicated ``archive/`` folder next to
the application data (``src/archive/`` in a source checkout, beside the .exe
in a frozen build) as ``archive.db``. The folder and database are created on
first use; nothing is written until the first character is archived.

One archived character is one row in ``characters`` plus its skills and
talents in the child tables. The full lifepath export (``Lifepath.to_dict()``)
is kept in ``characters.json`` so an archived character can be rebuilt
exactly (``Lifepath.from_dict``) — e.g. to load it back into the editor.
The columns mirror the most searchable fields of that JSON so searching and
listing never have to parse JSON; ``update()`` keeps both in sync when a
field is edited.

The schema is versioned (``PRAGMA user_version``) and documented, with
example queries, in docs/ARCHIVE.md — the DDL below is the single source of
truth the documentation mirrors.

This module is engine-side: it imports no UI toolkit, only ``tables`` (for
the app folder) and ``errors`` (for the one rule error type).
"""

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

import tables
from errors import DecisionError

#: dedicated folder holding the archive database
ARCHIVE_DIR = os.path.join(tables.app_dir(), "archive")

#: the SQLite database file inside the archive folder
DB_PATH = os.path.join(ARCHIVE_DIR, "archive.db")

#: schema version, stored in PRAGMA user_version
SCHEMA_VERSION = 1

#: The archive schema (single source of truth; mirrored in docs/ARCHIVE.md).
#: IF NOT EXISTS keeps re-opening an existing database a no-op.
SCHEMA = """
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
"""

#: text columns of ``characters`` the edit form may change
EDITABLE_TEXT = ("name", "faction", "affiliation", "heritage", "social_status",
                 "education", "environment", "iconic_career", "tags", "notes")

#: integer columns of ``characters`` the edit form may change
EDITABLE_INT = ("age", "life_points", "chronicle_points", "earnings_rating")

#: every column the edit form may change
EDITABLE_FIELDS = EDITABLE_TEXT + EDITABLE_INT

#: the editable columns that also exist in the character dict of the stored
#: JSON export; update() writes them back into the JSON so loading or
#: exporting the archived character shows the edited values. "tags" and
#: "notes" are archive-only metadata (the character's own "notes" is a list)
#: and are deliberately not mirrored.
MIRRORED_IN_JSON = ("name", "faction", "affiliation", "heritage",
                   "social_status", "education", "environment", "age",
                   "life_points", "chronicle_points", "earnings_rating",
                   "iconic_career")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    """Open the archive database, creating folder, file and schema if needed.

    A fresh connection per call keeps the store safe under Flask's threaded
    dev server; foreign keys are enforced per connection.
    """
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    if con.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        con.commit()
    return con


def _like(value: str) -> str:
    """Escape a search term for LIKE ... ESCAPE '\\'."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ---------------------------------------------------------------------------
# Storing
# ---------------------------------------------------------------------------

def save(lifepath, name: str | None = None, tags: str = "",
         notes: str = "") -> int:
    """Archive the lifepath's character; returns the new row id."""
    character = lifepath.character
    name = (name or character.name or "Unnamed").strip() or "Unnamed"
    now = _now()
    payload = json.dumps(lifepath.to_dict())
    with closing(connect()) as con, con:
        cur = con.execute(
            """INSERT INTO characters
               (name, faction, affiliation, heritage, social_status, education,
                environment, age, life_points, chronicle_points, earnings_rating,
                iconic_career, careers, tags, notes, done, json,
                created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (name, character.faction, character.affiliation, character.heritage,
             character.social_status, character.education, character.environment,
             character.age, character.life_points, character.chronicle_points,
             character.earnings_rating, character.iconic_career,
             json.dumps(character.careers), tags.strip(), notes.strip(),
             1 if lifepath.done else 0, payload, now, now))
        cid = cur.lastrowid
        con.executemany(
            "INSERT OR REPLACE INTO character_skills"
            " (character_id, skill, expertise, focus, signature) VALUES (?,?,?,?,?)",
            [(cid, n, s.expertise, s.focus, 1 if s.signature else 0)
             for n, s in sorted(character.skills.items())
             if s.expertise or s.focus or s.signature])
        con.executemany(
            "INSERT OR REPLACE INTO character_talents (character_id, talent) VALUES (?,?)",
            [(cid, t) for t in sorted(set(character.talents))])
    return cid


# ---------------------------------------------------------------------------
# Reading and searching
# ---------------------------------------------------------------------------

def list_characters(search: str = "", faction: str = "") -> list[dict]:
    """Archived characters, newest first, optionally filtered.

    ``search`` matches (case-insensitively) against the name, the mirrored
    text columns, tags, notes, careers and the archived skill/talent names;
    ``faction`` is an exact faction filter.
    """
    clauses, params = [], []
    if search:
        term = f"%{_like(search)}%"
        likes = [f"c.{col} LIKE ? ESCAPE '\\'" for col in
                 ("name", "faction", "affiliation", "heritage", "social_status",
                  "education", "environment", "iconic_career", "careers",
                  "tags", "notes")]
        likes.append("EXISTS (SELECT 1 FROM character_skills s"
                     " WHERE s.character_id = c.id"
                     " AND s.skill LIKE ? ESCAPE '\\')")
        likes.append("EXISTS (SELECT 1 FROM character_talents t"
                     " WHERE t.character_id = c.id"
                     " AND t.talent LIKE ? ESCAPE '\\')")
        clauses.append(f"({' OR '.join(likes)})")
        params.extend([term] * len(likes))
    if faction:
        clauses.append("c.faction = ?")
        params.append(faction)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with closing(connect()) as con:
        rows = con.execute(
            f"SELECT * FROM characters c {where}"
            " ORDER BY c.updated_at DESC, c.id DESC", params).fetchall()
    result = [dict(r) for r in rows]
    for row in result:
        row["careers_list"] = json.loads(row["careers"] or "[]")
    return result


def get(character_id: int) -> dict:
    """One archived character: the row, its skills/talents and parsed JSON."""
    with closing(connect()) as con:
        row = con.execute("SELECT * FROM characters WHERE id = ?",
                          (character_id,)).fetchone()
        if row is None:
            raise DecisionError(f"No archived character with id {character_id}.")
        skills = con.execute(
            "SELECT skill, expertise, focus, signature FROM character_skills"
            " WHERE character_id = ? ORDER BY skill", (character_id,)).fetchall()
        talents = con.execute(
            "SELECT talent FROM character_talents WHERE character_id = ?"
            " ORDER BY talent", (character_id,)).fetchall()
    result = dict(row)
    result["skills"] = [dict(s) for s in skills]
    result["talents"] = [t["talent"] for t in talents]
    result["careers_list"] = json.loads(result["careers"] or "[]")
    try:
        result["json_data"] = json.loads(result["json"])
    except (json.JSONDecodeError, TypeError) as exc:
        raise DecisionError(
            f"Archived character {character_id} has unreadable data: {exc}")
    return result


def faction_filter() -> list[str]:
    """Faction names offered by the archive search filter."""
    return [f["name"] for f in tables.factions()]


# ---------------------------------------------------------------------------
# Editing and deleting
# ---------------------------------------------------------------------------

def update(character_id: int, fields: dict) -> dict:
    """Edit an archived character's editable columns.

    The mirrored fields are also written back into the stored JSON export, so
    loading or exporting the character afterwards shows the edited values.
    Unknown fields are refused; integer fields must parse as integers.
    """
    unknown = set(fields) - set(EDITABLE_FIELDS)
    if unknown:
        raise DecisionError(f"Not editable: {', '.join(sorted(unknown))}")
    values: dict = {}
    for key in EDITABLE_TEXT:
        if key in fields:
            values[key] = str(fields[key]).strip()
    for key in EDITABLE_INT:
        if key in fields:
            try:
                values[key] = int(str(fields[key]).strip())
            except (TypeError, ValueError):
                raise DecisionError(f"{key} must be a number.")
    if not values:
        raise DecisionError("Nothing to update.")
    if "name" in values and not values["name"]:
        values["name"] = "Unnamed"

    with closing(connect()) as con, con:
        row = con.execute("SELECT * FROM characters WHERE id = ?",
                          (character_id,)).fetchone()
        if row is None:
            raise DecisionError(f"No archived character with id {character_id}.")
        payload = json.loads(row["json"])
        character = payload.setdefault("character", {})
        for key in MIRRORED_IN_JSON:
            if key in values:
                character[key] = values[key]
        # the column names come from the EDITABLE_* tuples above (never from
        # the request), so only the values need parameter binding
        assignments = ", ".join(f"{k} = ?" for k in values)
        con.execute(
            f"UPDATE characters SET {assignments}, json = ?, updated_at = ?"
            " WHERE id = ?",
            (*values.values(), json.dumps(payload), _now(), character_id))
    return get(character_id)


def delete(character_id: int):
    """Remove an archived character (skills/talents cascade)."""
    with closing(connect()) as con, con:
        cur = con.execute("DELETE FROM characters WHERE id = ?",
                          (character_id,))
        if cur.rowcount == 0:
            raise DecisionError(f"No archived character with id {character_id}.")


def apply_archive_columns(character, row: dict):
    """Overlay the archived columns onto a rebuilt character.

    ``Lifepath.from_dict`` replays the recorded history, which reproduces the
    values the character had when it was archived; the editable columns may
    have been changed since (via ``update``), so they are applied on top.
    """
    for key in MIRRORED_IN_JSON:
        value = row.get(key)
        if value is not None:
            setattr(character, key, value)


# ---------------------------------------------------------------------------
# Visualisation
# ---------------------------------------------------------------------------

def stats() -> dict:
    """Aggregate figures for the archive statistics page.

    Counts come from SQL; the attribute averages are computed from the
    stored JSON exports (the archive is a local, small dataset).
    """
    with closing(connect()) as con:
        total = con.execute("SELECT COUNT(*) AS n FROM characters").fetchone()["n"]
        by_faction = con.execute(
            "SELECT COALESCE(faction, '(none)') AS name, COUNT(*) AS n"
            " FROM characters GROUP BY faction ORDER BY n DESC, name").fetchall()
        by_status = con.execute(
            "SELECT COALESCE(social_status, '(none)') AS name, COUNT(*) AS n"
            " FROM characters GROUP BY social_status ORDER BY n DESC, name").fetchall()
        top_skills = con.execute(
            "SELECT skill AS name, COUNT(*) AS n,"
            " ROUND(AVG(expertise + focus), 2) AS avg_rank"
            " FROM character_skills GROUP BY skill"
            " ORDER BY n DESC, name LIMIT 12").fetchall()
        top_talents = con.execute(
            "SELECT talent AS name, COUNT(*) AS n FROM character_talents"
            " GROUP BY talent ORDER BY n DESC, name LIMIT 12").fetchall()
        top_careers = con.execute(
            "SELECT je.value AS name, COUNT(*) AS n"
            " FROM characters c, json_each(c.careers) je"
            " GROUP BY je.value ORDER BY n DESC, name LIMIT 12").fetchall()
        ages = [r[0] for r in con.execute("SELECT age FROM characters").fetchall()]
        payloads = [json.loads(r[0]) for r in con.execute(
            "SELECT json FROM characters").fetchall()]

    bands = [("< 20", lambda a: a < 20), ("20-29", lambda a: 20 <= a < 30),
             ("30-39", lambda a: 30 <= a < 40), ("40-49", lambda a: 40 <= a < 50),
             ("50+", lambda a: a >= 50)]
    age_bands = [(label, sum(1 for a in ages if pred(a))) for label, pred in bands]

    attribute_names = [a["name"] for a in tables.attributes()]
    sums = {name: 0 for name in attribute_names}
    for payload in payloads:
        attrs = payload.get("character", {}).get("attributes", {})
        for name in attribute_names:
            sums[name] += attrs.get(name, 0)
    avg_attributes = [(name, round(sums[name] / total, 2) if total else 0)
                        for name in attribute_names]

    return {
        "total": total,
        "by_faction": [(r["name"], r["n"]) for r in by_faction],
        "by_status": [(r["name"], r["n"]) for r in by_status],
        "age_bands": age_bands,
        "top_skills": [(r["name"], r["n"], r["avg_rank"]) for r in top_skills],
        "top_talents": [(r["name"], r["n"]) for r in top_talents],
        "top_careers": [(r["name"], r["n"]) for r in top_careers],
        "avg_attributes": avg_attributes,
        "avg_age": round(sum(ages) / total, 1) if ages else 0,
    }
