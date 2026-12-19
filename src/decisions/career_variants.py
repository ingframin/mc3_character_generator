"""Faction sub-career resolution for a rolled primary career."""

import tables

from dice import d6
from errors import DecisionError
from .career_cartel import CartelCareers
from .career_luna import LunaCareers
from .career_tables import match_career_key, roll_column, roll_in_table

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
    an Unemployment Table; Imperial expands Military and Academic the same
    way. Random parts are rolled here and stored in `resolved` so replay
    stays deterministic."""

    @classmethod
    def resolve(cls, character, resolved: dict):
        """The birth faction shapes its own career table; an organisation the
        character joined then replaces individual careers of it (a Brother's
        Disciple for Unemployed, a Cartel career for the slot it fills)."""
        for faction in dict.fromkeys((character.faction, character.affiliation)):
            handler = cls._HANDLERS.get(faction or "")
            if handler:
                handler(character, resolved)
        CartelCareers.offer(resolved)
        LunaCareers.offer(resolved)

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

    @staticmethod
    def _brotherhood(character, resolved: dict):
        """A Brother's primary careers: the chapter's substitution table
        replaces the rolled core career (Disciple for Unemployed, a d6 table
        for the expanded careers, Paladin for Police), Criminal is forbidden,
        and Mystic-talent characters may also take the Mystic-only careers."""
        variants = tables.career_variants_brotherhood()
        substitution = variants["substitutions"]
        blocks = variants["careers"]
        career = resolved.get("career")
        if not career:
            return
        key = match_career_key(substitution, career)
        entry = substitution[key] if key else {}
        if entry.get("forbidden"):
            rerolled = CareerVariants._reroll_career(character, career)
            resolved.update(rerolled)
            resolved["brotherhood_reroll"] = (
                f"{career} is forbidden to a Brotherhood character")
            key = match_career_key(substitution, resolved["career"])
            entry = substitution[key] if key else {}
        mystic = "Mystic" in character.talents
        if entry.get("table"):
            # the chapter's d6 table: the roll picks the default sub-career,
            # and every listed career (plus the extra and Mystic-only ones)
            # is offered
            sub_roll = d6()
            srow = roll_in_table(entry["table"], sub_roll)
            offered = [row["variant"] for row in entry["table"]]
            offered += entry.get("extra_options", [])
            if mystic:
                offered += entry.get("mystic_options", [])
            offered = [n for n in dict.fromkeys(offered) if n in blocks]
            if srow["variant"] in offered:
                resolved["sub_variants"] = {n: blocks[n] for n in offered}
                resolved["sub_roll"] = sub_roll
                resolved["sub_name"] = srow["variant"]
            return
        offered = [entry.get("career")]
        offered += entry.get("extra_options", [])
        if mystic:
            offered += entry.get("mystic_options", [])
        offered = [n for n in dict.fromkeys(offered) if n in blocks]
        if offered:
            resolved["sub_variants"] = {n: blocks[n] for n in offered}
            resolved["sub_name"] = offered[0]

    @staticmethod
    def _reroll_career(character, career: str) -> dict:
        """A career column A roll that is not the forbidden career."""
        rerolled = None
        for _ in range(20):  # bounded; a career column has six rows
            rerolled = roll_column("A", character.faction)
            if rerolled["career"] != career:
                break
        return rerolled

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
        "Whitestar": _whitestar,
        "Brotherhood": _brotherhood,
    }
