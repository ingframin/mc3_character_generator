"""Faction sub-career resolution for a rolled primary career."""

import tables

from dice import d6
from errors import DecisionError
from .career_tables import match_career_key, roll_in_table

COLUMNS = ("A", "B", "C", "D")


def _core_career(name: str) -> dict:
    """The core-book career a Whitestar sub-table points at: the Whitestar
    columns carry the Federation's own career names, not the core ones."""
    wanted = name.lower()
    for column in COLUMNS:
        for row in tables.career_table(None, column):
            if row["career"].lower() == wanted:
                return dict(row)
    raise DecisionError(f"No core career named {name}")


def _whitestar_blocks(variants: dict) -> dict:
    """Sub-career blocks; a "core" entry is filled in from the core table."""
    return {name: _core_career(name) if block == "core" else block
            for name, block in variants.items()}


class CareerVariants:
    """Mishima swaps in caste-dependent career blocks; Capitol and Bauhaus
    roll the 1d6 sub-career table for expanded careers; Bauhaus also has
    an Unemployment Table. Random parts are rolled here and stored in
    `resolved` so replay stays deterministic."""

    @classmethod
    def resolve(cls, character, resolved: dict):
        handler = cls._HANDLERS.get(character.faction)
        if handler:
            handler(character, resolved)

    @staticmethod
    def _mishima(character, resolved: dict):
        variants = tables.career_variants_mishima()
        career = resolved.get("career")
        if not career:
            return
        key = match_career_key(variants, career)
        if key and character.caste in variants[key]:
            v = variants[key][character.caste]
            resolved["data"] = {**v, "career": career}
            resolved["variant"] = v.get("variant")

    @staticmethod
    def _capitol(character, resolved: dict):
        variants = tables.career_variants_capitol()
        career = resolved.get("career")
        if not career:
            return
        key = match_career_key(variants, career)
        if not key:
            return
        entry = variants[key]
        sub_roll = d6()
        srow = roll_in_table(entry["table"], sub_roll)
        resolved["sub_variants"] = entry["variants"]
        resolved["sub_roll"] = sub_roll
        resolved["sub_name"] = srow["variant"]
        resolved["variant_fame"] = entry.get("fame", 0)

    @staticmethod
    def _bauhaus(character, resolved: dict):
        career = resolved.get("career")
        if career == "Unemployed" and character.social_status != "Thrall":
            # Bauhaus Unemployment Table replaces the normal Unemployed career
            u = tables.unemployment_bauhaus()
            uroll = d6()
            urow = roll_in_table(u["table"], uroll)
            resolved["unemployment_roll"] = uroll
            resolved["unemployment"] = urow["career"]
            resolved["unemployment_variants"] = u["variants"]
            resolved["age_years"] = 2  # unemployment adds only 2 years
            return
        variants = tables.career_variants_bauhaus()
        if not career:
            return
        key = match_career_key(variants, career)
        if key:
            entry = variants[key]
            sub_roll = d6()
            srow = roll_in_table(entry["table"], sub_roll)
            resolved["sub_variants"] = entry["variants"]
            resolved["sub_roll"] = sub_roll
            resolved["sub_name"] = srow["variant"]
            resolved["officer_rule"] = bool(entry.get("officer_rule"))

    @staticmethod
    def _whitestar(character, resolved: dict):
        row = resolved.get("data") or {}
        if row.get("core"):
            core = _core_career(row["core"])
            resolved["data"] = {**core, "career": row["career"]}
        career = resolved.get("career")
        if not career:
            return
        variants = tables.career_variants_whitestar()
        key = match_career_key(variants, career)
        if not key:
            return
        entry = variants[key]
        sub_roll = d6()
        srow = roll_in_table(entry["table"], sub_roll)
        blocks = _whitestar_blocks(entry["variants"])
        resolved["sub_variants"] = blocks
        resolved["sub_roll"] = sub_roll
        resolved["sub_name"] = srow["variant"]
        resolved["officer_rule"] = bool(entry.get("officer_rule"))
        block = blocks.get(srow["variant"])
        if isinstance(block, dict):
            # the family heading carries no stat block of its own
            resolved["data"] = {**block, "career": career}

    _HANDLERS = {
        "Mishima": _mishima,
        "Capitol": _capitol,
        "Bauhaus": _bauhaus,
        "Whitestar": _whitestar,
    }
