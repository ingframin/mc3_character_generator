"""Single gateway to the lifepath data files in ./tables/*.json.

The tables are static JSON resources, loaded once and cached. This module is
the only place that knows about file names and file layout: the rules engine
asks for tables in domain terms ("the primary career table, column B") and
never touches the filesystem.
"""
import json
import os
import sys
from functools import lru_cache

from errors import DecisionError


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
def _load(name: str) -> list[dict] | dict:
    with open(os.path.join(TABLE_DIR, name), encoding="utf-8") as fp:
        return json.load(fp)


def _load_variant(base: str, faction: str | None):
    """Faction-variant table file (<base>_<faction>.json), if it exists."""
    if not faction:
        return None
    fname = f"{base}_{faction.lower()}.json"
    if os.path.exists(os.path.join(TABLE_DIR, fname)):
        return _load(fname)
    return None


# ---------------------------------------------------------------------------
# Row lookups shared by the table-specific accessors below
# ---------------------------------------------------------------------------

def covers_roll(row: dict, roll: int) -> bool:
    """Whether a table row covers a roll; a row's 'roll' may be a list."""
    values = row.get("roll")
    return values == roll or (isinstance(values, list) and roll in values)


def find_row(rows: list[dict], roll: int) -> dict | None:
    """The first row covering a roll, or None when the table has no such row.

    Every table that is rolled on has this shape, so the "a row may cover a
    list of rolls" rule lives here once instead of in each decision.
    """
    return next((row for row in rows if covers_roll(row, roll)), None)


def _lookup(rows: list[dict], roll: int, what: str = "table row") -> dict:
    """The row whose 'roll' is (or contains) the given roll."""
    row = find_row(rows, roll)
    if row is None:
        raise DecisionError(f"No {what} for roll {roll}")
    return row


def _bounded_lookup(rows: list[dict], value: int,
                    what: str = "table row") -> dict:
    """The row whose [min, max] band contains the given value."""
    for r in rows:
        lo = r.get("min")
        hi = r.get("max")
        if (lo is None or value >= lo) and (hi is None or value <= hi):
            return r
    raise DecisionError(f"No {what} for {value}")


# ---------------------------------------------------------------------------
# Character basics
# ---------------------------------------------------------------------------

def attributes() -> list[dict]:
    return _load("attributes.json")


def skills() -> list[dict]:
    return _load("skills.json")


@lru_cache(maxsize=None)
def skill_names() -> frozenset[str]:
    """Every skill name, built once.

    Character.skill() and the prerequisite checks read this per skill, so it
    is cached; frozen so a caller cannot change what the rules read. It has
    no ordering: sort it for display.
    """
    return frozenset(s["skill"] for s in skills())


def talents() -> list[dict]:
    return _load("talents.json")


def aspects() -> dict:
    """The Aspects of the Art: basic spells and the four Aspect talent trees."""
    return _load("aspects.json")


def aspect_names() -> list[str]:
    return [a["name"] for a in aspects()["aspects"]]


def aspect_by_name(name: str | None) -> dict | None:
    if not name:
        return None
    return next((a for a in aspects()["aspects"] if a["name"] == name), None)


def damage_bonus() -> list[dict]:
    return _load("damage_bonus.json")


def starting_wounds() -> list[dict]:
    return _load("starting_wounds.json")


def relationships() -> list[dict]:
    return _load("relationships.json")


def damage_bonus_for(value: int) -> int:
    return _bounded_lookup(damage_bonus(), value, "damage bonus")["bonus"]


def wounds_for(physique_plus_strength: int) -> dict:
    return _bounded_lookup(starting_wounds(), physique_plus_strength,
                           "wounds row")


# ---------------------------------------------------------------------------
# Decision 2: factions and heritage
# ---------------------------------------------------------------------------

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


def faction_event_for(faction_name: str, roll: int) -> str:
    return _lookup(faction_events(), roll, "faction event")[faction_name]


# ---------------------------------------------------------------------------
# Decision 3: social status (core table and faction variants)
# ---------------------------------------------------------------------------

def social_status() -> list[dict]:
    return _load("social_status.json")


def status_table(faction: str | None) -> list[dict]:
    """The social status table for a faction (the core table if it has none)."""
    return _load_variant("social_status", faction) or social_status()


def social_status_equipment() -> list[dict]:
    return _load("social_status_equipment.json")


def status_equipment_table(faction: str | None) -> list[dict]:
    """The equipment/items-of-interest table for a faction's statuses."""
    return _load_variant("social_status_equipment", faction) \
        or social_status_equipment()


# ---------------------------------------------------------------------------
# Decision 4: environment
# ---------------------------------------------------------------------------

def environment() -> list[dict]:
    return _load("environment_table.json")


def environment_for(roll: int) -> dict:
    return _lookup(environment(), roll)


def region() -> list[dict]:
    return _load("region_table.json")


def regional_equipment() -> list[dict]:
    return _load("regional_equipment.json")


def environment_whitestar() -> list[dict]:
    """Whitestar Environment Table (1d6) and the Heritage column to roll."""
    return _load("environment_whitestar.json")


def heritage_whitestar() -> list[dict]:
    """Whitestar Heritage Table (1d6 by three columns) naming the region."""
    return _load("heritage_whitestar.json")


def regions_whitestar() -> list[dict]:
    """The Federation's regions: attributes, skills, Earnings, items."""
    return _load("regions_whitestar.json")


# ---------------------------------------------------------------------------
# Decision 5: education (core table and faction variants)
# ---------------------------------------------------------------------------

def education_names() -> list[dict]:
    """The 1d6 table mapping rolls to education names per column."""
    return _load("education.json")


def education(column: str) -> list[dict]:
    return _load(f"education{column}.json")


def education_for(column: str, roll: int) -> dict:
    return _lookup(education(column), roll)


def education_by_name(name: str) -> dict | None:
    """Find a core education stat block by exact description text."""
    # the faction books abbreviate some core education names
    aliases = {
        "Officer Trained": "Officer Training",
        "Post Graduate Technical": "Post Graduate Technical/Scientific",
        "Post Graduate Scientific": "Post Graduate Technical/Scientific",
        "Managerial Experience": "Management Experience",
    }
    name = aliases.get(name, name)
    for column in ("A", "B", "C"):
        for row in education(column):
            if row.get("description") == name:
                return row
    return None


def education_names_capitol() -> list[dict]:
    """Capitol Education Table: 1d6 roll -> names per column A/B/C."""
    return _load("education_capitol_names.json")


def education_capitol_blocks() -> list[dict]:
    """New Capitol-only education stat blocks (Streetwise sub-options,
    Athletic Scholarship)."""
    return _load("education_capitol.json")


def education_mishima_blocks() -> list[dict]:
    return _load("education_mishima.json")


def education_mishima_table(caste: str) -> list[dict]:
    return _load("education_mishima_tables.json").get(caste, [])


def education_cybertronic_table(pillar: str) -> list[dict]:
    """The Cybertronic Education Table (1d6), by Pillar (AEM/RDM/SWI)."""
    return _load("education_cybertronic.json").get(pillar, [])


# ---------------------------------------------------------------------------
# Event tables (factions with their own tables replace the core ones)
# ---------------------------------------------------------------------------

def adolescent_events() -> list[dict]:
    return _load("adolescent_events.json")


def adolescent_event_table(faction: str | None) -> list[dict]:
    """The adolescent event table rows for a faction (core table if none)."""
    return _load_variant("adolescent_events", faction) or adolescent_events()


def adolescent_event_for(faction: str | None, roll: int) -> dict:
    return _lookup(adolescent_event_table(faction), roll)


def adolescent_event_tiff_table() -> list[dict]:
    """The Cybertronic TIFF Adolescent Event Table rows (2d20, rolls 2-40)."""
    return _load("adolescent_events_cybertronic_tiff.json")


def adolescent_event_tiff(roll: int) -> dict:
    """The Cybertronic TIFF Adolescent Event Table (2d20, rows 2-40).

    It is keyed to the employee type rather than to the faction, so it is not
    a `adolescent_events_<faction>.json` variant: VACs roll the core table.
    """
    return _lookup(adolescent_event_tiff_table(), roll, "TIFF adolescent event")


def career_events() -> list[dict]:
    return _load("career_events.json")


def career_event_table(faction: str | None) -> list[dict]:
    """The career event table rows for a faction (core table if none)."""
    return _load_variant("career_events", faction) or career_events()


def career_event_for(roll: int, faction: str | None = None) -> dict:
    return _lookup(career_event_table(faction), roll, "career event")


# ---------------------------------------------------------------------------
# Decision 6: primary careers
# ---------------------------------------------------------------------------

def primary_careers(column: str) -> list[dict]:
    return _load(f"primary_career_table{column}.json")


def career_table(faction: str | None, column: str) -> list[dict]:
    """A career column as the character's faction sees it.

    A faction source book may replace a column (Capitol replaces Column A to
    add the Athlete career); the replacement is a
    primary_career_table<column>_<faction>.json file.
    """
    if faction:
        name = f"primary_career_table{column}_{faction.lower()}.json"
        if os.path.exists(os.path.join(TABLE_DIR, name)):
            return _load(name)
    return primary_careers(column)


def career_variants_mishima() -> dict:
    return _load("primary_career_variants_mishima.json")


def career_variants_capitol() -> dict:
    """Capitol sub-career tables: career -> {table, variants, fame}."""
    return _load("primary_career_variants_capitol.json")


def career_variants_bauhaus() -> dict:
    """Bauhaus sub-careers: Technical, Rural, Military."""
    return _load("primary_career_variants_bauhaus.json")


def career_variants_cybertronic() -> dict:
    """Cybertronic's Primary Career Table: Pillar (AEM/RDM/SWI) -> d6 rows.

    Each row is a Division with the two careers of that Division, one for VACs
    and one for TIFFs.
    """
    return _load("primary_career_variants_cybertronic.json")


def career_variants_imperial() -> dict:
    """Imperial sub-careers: Military (six) and Academic (two)."""
    return _load("primary_career_variants_imperial.json")


def imperial_clans() -> list[dict]:
    """The Imperial Clan Table (1d20) with each clan's own tables."""
    return _load("imperial_clans.json")


def imperial_clan(name: str | None) -> dict | None:
    """One clan's entry; a clan that shares another's tables (Smythe) is
    filled in from the clan it copies."""
    if not name:
        return None
    entry = next((c for c in imperial_clans() if c["clan"] == name), None)
    if entry is None:
        return None
    alias = entry.get("alias_of")
    if not alias:
        return entry
    base = next(c for c in imperial_clans() if c["clan"] == alias)
    merged = {k: v for k, v in base.items() if k != "roll"}
    own = {k: v for k, v in entry.items() if k not in ("roll", "alias_of")}
    merged.update(own)
    return merged


def imperial_education_blocks() -> list[dict]:
    """The Imperial schools: the twelve schools plus the clan colleges."""
    return _load("education_imperial.json")


def imperial_education_field(name: str | None) -> str | None:
    """The field of study an Imperial school teaches (Law, Medical, ...)."""
    for block in imperial_education_blocks():
        if block.get("description") == name:
            return block.get("speciality")
    return None


def unemployment_bauhaus() -> dict:
    """Bauhaus Unemployment Table (Student careers + Pilgrim)."""
    return _load("unemployment_bauhaus.json")


def career_variants_whitestar() -> dict:
    """Whitestar sub-careers: Organisation, Renewal (Technical), Gathering
    and Preservation (Military)."""
    return _load("primary_career_variants_whitestar.json")


def career_variants_brotherhood() -> dict:
    """Brotherhood career substitutions and the Disciple/Qualifier blocks."""
    return _load("primary_career_variants_brotherhood.json")


def career_variants_cartel() -> dict:
    """Cartel careers: rolled core career -> list of its Cartel replacements."""
    return _load("primary_career_variants_cartel.json")


def career_variants_luna() -> dict:
    """Luna & Freelancers careers: rolled core career -> list of its Luna
    replacements (Cabbie, Engineer, Archaeologist, Luna PD careers, PR Officer)."""
    return _load("primary_career_variants_luna.json")


def cartel_settlement() -> dict:
    """Cartel property, services, site security and micro-corp tables."""
    return _load("cartel_settlement.json")


# ---------------------------------------------------------------------------
# Decision 7: iconic careers
# ---------------------------------------------------------------------------

@lru_cache(maxsize=None)
def _iconic_files() -> tuple[str, ...]:
    return tuple(sorted(name for name in os.listdir(TABLE_DIR)
                        if name.startswith("iconic_careers")
                        and name.endswith(".json")))


def iconic_careers() -> list[dict]:
    """Every iconic career, core book first then the faction source books."""
    out: list[dict] = []
    for name in _iconic_files():
        out.extend(_load(name))
    return out


# ---------------------------------------------------------------------------
# Decision 3 (Bauhaus variant): noble houses
# ---------------------------------------------------------------------------

def noble_houses_bauhaus() -> dict:
    """Noble/Great/Electoral house tables with per-house bonuses."""
    return _load("noble_houses_bauhaus.json")


# ---------------------------------------------------------------------------
# The Dark Soul book: Heretic cults, Ranks, events and professions
# ---------------------------------------------------------------------------

def heretic_cults() -> list[dict]:
    """The five Dark Apostle cults: Elective skills, Endowments, Rank rows."""
    return _load("heretic_cults.json")


def dark_gifts() -> list[str]:
    """The general Dark Symmetry Gifts available to all Heretics (core
    rulebook ch. 16 and Dark Soul ch. 06): the list a starting Heretic's
    first Gift comes from, not the Patron Apostle's own Pattern."""
    return [gift["name"] for gift in _load("dark_gifts.json")]


def dark_gift_pattern(apostle: str | None) -> list[str]:
    """The Dark Gifts of one Patron Apostle's Pattern (core rulebook ch. 16
    and Dark Soul ch. 06); empty for an unknown or missing Apostle."""
    if not apostle:
        return []
    return list(_load("dark_gift_patterns.json").get(apostle, []))


def heretic_ranks() -> list[dict]:
    """Heretic Ranks 1 to 11+ with their requirements and benefits."""
    return _load("heretic_ranks.json")


def heretic_events() -> dict:
    """The Positive, Negative and optional Recruitment Heretic Event Tables."""
    return _load("heretic_events.json")


def heretic_careers() -> dict:
    """The professions only a Heretic may enter, by name (the Sacristan)."""
    return _load("heretic_careers.json")


def iconic_careers_heretic() -> list[dict]:
    """The Heretic Iconic Careers every cult shares (Seeker, Rites)."""
    return _load("iconic_careers_heretic.json")
