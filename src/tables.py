"""Unified loader for all lifepath tables in ./tables/*.json."""
import json
import os
import sys
from functools import lru_cache


def app_dir() -> str:
    """Directory holding the data folders (tables/, templates/).

    In a frozen application (cx_Freeze) the data folders are installed next
    to the executable; otherwise they live next to this source file.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


TABLE_DIR = os.path.join(app_dir(), "tables")


@lru_cache(maxsize=None)
def _load(name: str):
    with open(os.path.join(TABLE_DIR, name), encoding="utf-8") as fp:
        return json.load(fp)


def attributes() -> list[dict]:
    return _load("attributes.json")


def skills() -> list[dict]:
    return _load("skills.json")


def skill_names() -> set[str]:
    return {s["skill"] for s in skills()}


def factions() -> list[dict]:
    return _load("factions_heritage.json")


def faction_by_name(name: str) -> dict:
    for f in factions():
        if f["name"] == name:
            return f
    raise KeyError(f"Unknown faction: {name}")


def heritage_factions() -> list[dict]:
    """The Heritage Table: the six major corporations (id > 3)."""
    return [f for f in factions() if f["id"] > 3]


def faction_events() -> list[dict]:
    return _load("faction_events.json")


def social_status() -> list[dict]:
    return _load("social_status.json")


def social_status_mishima() -> list[dict]:
    return _load("social_status_mishima.json")


def status_table(faction: str | None) -> list[dict] | None:
    """Faction-variant social status table, or None for the core table."""
    if faction == "Mishima":
        return social_status_mishima()
    return None


def social_status_equipment() -> list[dict]:
    return _load("social_status_equipment.json")


def social_status_equipment_mishima() -> list[dict]:
    return _load("social_status_equipment_mishima.json")


def status_equipment_table(faction: str | None) -> list[dict] | None:
    if faction == "Mishima":
        return social_status_equipment_mishima()
    return None


def environment() -> list[dict]:
    return _load("environment_table.json")


def region() -> list[dict]:
    return _load("region_table.json")


def regional_equipment() -> list[dict]:
    return _load("regional_equipment.json")


def education_names() -> list[dict]:
    """The 1d6 table mapping rolls to education names per column."""
    return _load("education.json")


def education(column: str) -> list[dict]:
    return _load(f"education{column}.json")


def adolescent_events() -> list[dict]:
    return _load("adolescent_events.json")


def career_events() -> list[dict]:
    return _load("career_events.json")


def primary_careers(column: str) -> list[dict]:
    return _load(f"primary_career_table{column}.json")


def iconic_careers() -> list[dict]:
    return _load("iconic_careers.json") + _load("iconic_careers_mishima.json")


def talents() -> list[dict]:
    return _load("talents.json")


def damage_bonus() -> list[dict]:
    return _load("damage_bonus.json")


def starting_wounds() -> list[dict]:
    return _load("starting_wounds.json")


def aging() -> list[dict]:
    return _load("aging.json")


def relationships() -> list[dict]:
    return _load("relationships.json")


def _lookup(rows: list[dict], roll: int, roll_key: str = "roll"):
    for r in rows:
        v = r.get(roll_key)
        if v is not None and (v == roll or (isinstance(v, list) and roll in v)):
            return r
    raise KeyError(f"No table row for roll {roll}")


def social_status_for(roll: int) -> dict:
    return _lookup(social_status(), roll)


def environment_for(roll: int) -> dict:
    return _lookup(environment(), roll)


def education_for(column: str, roll: int) -> dict:
    return _lookup(education(column), roll)


def adolescent_event_for(roll: int) -> dict:
    return _lookup(adolescent_events(), roll)


def career_event_for(roll: int) -> dict:
    for r in career_events():
        if r["roll"] == roll:
            return r
    raise KeyError(f"No career event for roll {roll}")


def career_for(column: str, roll: int) -> dict:
    return _lookup(primary_careers(column), roll)


def faction_event_for(faction_name: str, roll: int) -> str:
    for r in faction_events():
        if r["roll"] == roll:
            return r[faction_name]
    raise KeyError(f"No faction event for roll {roll}")


def damage_bonus_for(value: int) -> int:
    for r in damage_bonus():
        lo = r.get("min")
        hi = r.get("max")
        if (lo is None or value >= lo) and (hi is None or value <= hi):
            return r["bonus"]
    raise KeyError(f"No damage bonus for {value}")


def wounds_for(physique_plus_strength: int) -> dict:
    for r in starting_wounds():
        lo = r.get("min")
        hi = r.get("max")
        if (lo is None or physique_plus_strength >= lo) and (hi is None or physique_plus_strength <= hi):
            return r
    raise KeyError(f"No wounds row for {physique_plus_strength}")


def education_mishima_blocks() -> list[dict]:
    return _load("education_mishima.json")


def education_mishima_table(caste: str) -> list[dict]:
    return _load("education_mishima_tables.json").get(caste, [])


def education_by_name(name: str) -> dict | None:
    """Find a core education stat block by exact description text."""
    # the Mishima book abbreviates some core education names
    aliases = {
        "Officer Trained": "Officer Training",
        "Post Graduate Technical": "Post Graduate Technical/Scientific",
        "Post Graduate Scientific": "Post Graduate Technical/Scientific",
    }
    name = aliases.get(name, name)
    for column in ("A", "B", "C"):
        for row in education(column):
            if row.get("description") == name:
                return row
    return None


def adolescent_events_mishima() -> list[dict]:
    return _load("adolescent_events_mishima.json")


def adolescent_event_for(faction, roll):
    """Faction-aware lookup: Mishima has its own adolescent event table."""
    if faction == "Mishima":
        return _lookup(adolescent_events_mishima(), roll)
    return _lookup(adolescent_events(), roll)


def career_events_mishima() -> list[dict]:
    return _load("career_events_mishima.json")


def career_event_for(roll, faction=None):
    """Faction-aware lookup: Mishima has its own career event table."""
    rows = career_events_mishima() if faction == "Mishima" else career_events()
    for r in rows:
        if r["roll"] == roll:
            return r
    raise KeyError(f"No career event for roll {roll}")


def career_variants_mishima() -> dict:
    return _load("primary_career_variants_mishima.json")
