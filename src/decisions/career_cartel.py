"""The Cartel's career replacements (Cartel source book, p. 14, as corrected
by the errata: Cartel Investigator for Police, Consultant and Lobbyist for
Corporate Executive, Bodyguard for Military).

The Cartel offers four careers in place of core ones: a character who rolls
or picks a replaced career may take a Cartel career instead of it. Taking
one is how a character joins the Cartel, so it sets the Cartel affiliation.
"""
import tables
from errors import DecisionError

from .career_tables import career_row, row_skills

#: the affiliation a character takes on with a Cartel career
AFFILIATION = "Cartel"


class CartelCareers:
    """The replacements the Cartel provides for core careers.

    Each of them is a potential replacement for the career which is rolled,
    so the rolled row is what the player chooses between: keeping it, or
    taking a Cartel career's own attribute block, skills, talents,
    equipment and Earnings Rating. One rolled career may have several
    replacements (Corporate Executive offers both Consultant and Lobbyist).
    """

    @staticmethod
    def table() -> dict:
        """Rolled core career -> the list of Cartel careers that may replace it."""
        return tables.career_variants_cartel()

    @classmethod
    def replacements(cls, result: dict | None) -> list[dict]:
        """The Cartel entries of a career result, when it has any."""
        if not result or not result.get("cartel_variant"):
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
            resolved["cartel_variant"] = [e["career"] for e in entries]

    @classmethod
    def choice_specs(cls, result: dict | None) -> list[dict]:
        """The choice between the rolled career and its Cartel replacements."""
        entries = cls.replacements(result)
        if not entries:
            return []
        names = [e["career"] for e in entries]
        return [{"name": "cartel_career",
                 "label": f"Cartel replacement: {' or '.join(names)} in place "
                          f"of {result['career']} (taking one joins the Cartel)",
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
        """A later career phase continuing a Cartel career.

        The Continue option names the previous career, which is not in the
        birth faction's career tables: the slot the Cartel career replaced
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
        """The career row to apply: the Cartel block if the player takes it.

        Both careers are offered on one form, so the elective and talent
        choices may name either one; the adopted career decides what is
        trained. Taking the Cartel career sets the Cartel affiliation.
        """
        entries = cls.replacements(result)
        if not entries:
            return row
        chosen = choices.get("cartel_career") or result["career"]
        if chosen not in [result["career"]] + [e["career"] for e in entries]:
            raise DecisionError(f"Invalid Cartel career: {chosen}")
        if chosen == result["career"]:
            return row
        entry = next(e for e in entries if e["career"] == chosen)
        character.adopt_affiliation(AFFILIATION)
        character.log(f"Cartel career: {chosen} in place of "
                      f"{result['career']}, {entry['bureau']}")
        return {**entry["block"], "career": chosen}
