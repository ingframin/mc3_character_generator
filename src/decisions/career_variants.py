"""Faction sub-career resolution for a rolled primary career."""

import tables

from dice import d6
from .career_tables import match_career_key, roll_in_table


class CareerVariants:
    """Mishima swaps in caste-dependent career blocks; Capitol and Bauhaus
    roll the 1d6 sub-career table for expanded careers; Bauhaus also has
    an Unemployment Table; Imperial expands Military and Academic the same
    way. Random parts are rolled here and stored in `resolved` so replay
    stays deterministic."""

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
    def _imperial(character, resolved: dict):
        variants = tables.career_variants_imperial()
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
        if key == "Military" and character.imperial.clan == "Finn":
            # Clan Finn may only serve in its own regimental brigade
            name = "Military (Clan Regimental Brigade)"
            resolved["sub_name"] = name
            resolved["sub_variants"] = {name: entry["variants"][name]}

    _HANDLERS = {
        "Mishima": _mishima,
        "Capitol": _capitol,
        "Bauhaus": _bauhaus,
        "Imperial": _imperial,
    }
