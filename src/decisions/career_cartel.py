"""The Cartel's career replacements (Cartel source book, p. 14).

The Cartel offers four careers in place of core ones: a character who rolls
or picks a replaced career may take the Cartel career instead of it. Taking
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
    taking the Cartel career's own attribute block, skills, talents,
    equipment and Earnings Rating.
    """

    @staticmethod
    def table() -> dict:
        """Rolled core career -> the Cartel career that may replace it."""
        return tables.career_variants_cartel()

    @classmethod
    def replacement(cls, result: dict | None) -> dict | None:
        """The Cartel entry of a career result, when it has one."""
        if not result or not result.get("cartel_variant"):
            return None
        return cls.table().get(result.get("career"))

    @classmethod
    def offer(cls, resolved: dict) -> None:
        """Offer the replacement on a rolled career.

        The swap is the player's decision, so the rolled row stays in the
        result until the choice is applied.
        """
        entry = cls.table().get(resolved.get("career"))
        if entry:
            resolved["cartel_variant"] = entry["career"]

    @classmethod
    def choice_specs(cls, result: dict | None) -> list[dict]:
        """The choice between the rolled career and its Cartel replacement."""
        entry = cls.replacement(result)
        if entry is None:
            return []
        return [{"name": "cartel_career",
                 "label": f"Cartel replacement: {entry['career']} in place "
                          f"of {result['career']} (taking it joins the Cartel)",
                 "kind": "select", "count": 1,
                 "options": [result["career"], entry["career"]]}]

    @classmethod
    def skills(cls, result: dict | None, key: str) -> list[str]:
        """The replacement's `key` skills, so both careers' are offered."""
        entry = cls.replacement(result)
        if entry is None:
            return []
        return row_skills(entry["block"], key)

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
        core = next((rolled for rolled, entry in cls.table().items()
                     if entry["career"] == name), None)
        if core is None:
            return None
        column, row = career_row(core, character.faction)
        return {"column": column, "roll": row["roll"], "career": name,
                "data": {**cls.table()[core]["block"], "career": name},
                "continue": True}

    @classmethod
    def adopt(cls, character, result: dict, row: dict, choices: dict) -> dict:
        """The career row to apply: the Cartel block if the player takes it.

        Both careers are offered on one form, so the elective and talent
        choices may name either one; the adopted career decides what is
        trained. Taking the Cartel career sets the Cartel affiliation.
        """
        entry = cls.replacement(result)
        if entry is None:
            return row
        chosen = choices.get("cartel_career") or result["career"]
        if chosen not in (result["career"], entry["career"]):
            raise DecisionError(f"Invalid Cartel career: {chosen}")
        if chosen != entry["career"]:
            return row
        character.adopt_affiliation(AFFILIATION)
        character.log(f"Cartel career: {chosen} in place of "
                      f"{result['career']}, {entry['bureau']}")
        return {**entry["block"], "career": chosen}
