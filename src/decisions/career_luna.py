"""The Luna & Freelancers career replacements (Luna & Freelancers source book,
pp. 72-73 and 109-110).

Luna offers alternative careers in place of core ones: a character who rolls
or picks a replaced career may take a Luna career instead of it. Unlike the
Cartel, taking a Luna career does not set an affiliation — Luna is a location,
not an organisation the character joins.
"""
import tables
from errors import DecisionError

from .career_tables import career_row, row_skills


class LunaCareers:
    """The replacements the Luna book provides for core careers.

    Each of them is a potential replacement for the career which is rolled,
    so the rolled row is what the player chooses between: keeping it, or
    taking a Luna career's own attribute block, skills, talents, equipment
    and Earnings Rating. One rolled career may have several replacements
    (Police offers the four Luna PD careers; Media offers Archaeologist and
    the PR Officer).
    """

    @staticmethod
    def table() -> dict:
        """Rolled core career -> the list of Luna careers that may replace it."""
        return tables.career_variants_luna()

    @classmethod
    def replacements(cls, result: dict | None) -> list[dict]:
        """The Luna entries of a career result, when it has any."""
        if not result or not result.get("luna_variant"):
            return []
        return cls.table().get(result.get("career")) or []

    @classmethod
    def offer(cls, resolved: dict) -> None:
        """Offer the replacement on a rolled career.

        The swap is the player's decision, so the rolled row stays in the
        result until the choice is applied.
        """
        entries = cls.table().get(resolved.get("career"))
        if entries:
            resolved["luna_variant"] = [e["career"] for e in entries]

    @classmethod
    def choice_specs(cls, result: dict | None) -> list[dict]:
        """The choice between the rolled career and its Luna replacements."""
        entries = cls.replacements(result)
        if not entries:
            return []
        names = [e["career"] for e in entries]
        return [{"name": "luna_career",
                 "label": f"Luna replacement: {' or '.join(names)} in place "
                          f"of {result['career']}",
                 "kind": "select", "count": 1,
                 "options": [result["career"]] + names}]

    @classmethod
    def skills(cls, result: dict | None, key: str) -> list[str]:
        """The replacements' `key` skills, so both careers' are offered."""
        out = []
        for entry in cls.replacements(result):
            for skill in row_skills(entry["block"], key):
                if skill not in out:
                    out.append(skill)
        return out

    @classmethod
    def continuation(cls, character, option_id: str) -> dict | None:
        """A later career phase continuing a Luna career.

        The Continue option names the previous career, which is not in the
        birth faction's career tables: the slot the Luna career replaced
        provides the column and roll.
        """
        if not option_id.startswith("continue|"):
            return None
        name = option_id[len("continue|"):]
        for rolled, entries in cls.table().items():
            entry = next((e for e in entries if e["career"] == name), None)
            if entry is None:
                continue
            column, row = career_row(rolled, character.faction)
            return {"column": column, "roll": row["roll"], "career": name,
                    "data": {**entry["block"], "career": name},
                    "continue": True}
        return None

    @classmethod
    def adopt(cls, character, result: dict, row: dict, choices: dict) -> dict:
        """The career row to apply: the Luna block if the player takes it.

        Both careers are offered on one form, so the elective and talent
        choices may name either one; the adopted career decides what is
        trained.
        """
        entries = cls.replacements(result)
        if not entries:
            return row
        chosen = choices.get("luna_career") or result["career"]
        if chosen not in [result["career"]] + [e["career"] for e in entries]:
            raise DecisionError(f"Invalid Luna career: {chosen}")
        if chosen == result["career"]:
            return row
        entry = next(e for e in entries if e["career"] == chosen)
        character.log(f"Luna career: {chosen} in place of "
                      f"{result['career']} ({entry.get('source', 'Luna & Freelancers')})")
        return {**entry["block"], "career": chosen}
