"""Option lists for the primary career decision."""

import tables

from . import heretic
from .career_tables import (career_rows, free_career_names, match_career_key)
from .career_rules import BauhausEmployment


class CareerOptions:
    """The options offered before a career is rolled/picked. Bauhaus
    lifelong employment restricts later phases; a first-career Criminal
    Record (Capitol) restricts to Columns A/B."""

    def __init__(self, phase: int):
        self.phase = phase

    def for_character(self, character) -> list[dict]:
        if character.faction == "Bauhaus" and len(character.careers) >= 1:
            out = self._bauhaus_options(character)
        else:
            out = self._standard_options(character)
        if character.free:
            out = self._free_filters(character, out)
        return out

    @staticmethod
    def _free_filters(character, options: list[dict]) -> list[dict]:
        """Free-method filters: a Brotherhood character may not pick a
        forbidden career (in rolled play the substitution re-rolls it, which
        the free method never does)."""
        if "Brotherhood" not in (character.faction, character.affiliation):
            return options
        substitutions = tables.career_variants_brotherhood()["substitutions"]
        forbidden = {key: None for key, entry in substitutions.items()
                     if entry.get("forbidden")}
        if not forbidden:
            return options
        return [o for o in options
                if match_career_key(forbidden, o["id"].split("|", 1)[-1])
                is None]

    @staticmethod
    def _column_roll_options(columns=("C", "D")) -> list[dict]:
        return [{"id": col, "label": f"Roll on Column {col}", "lp": 1,
                 "action": "roll"} for col in columns]

    def _table_options(self, character, *, columns=("A", "B", "C", "D"),
                       excluded=None, dishonour_pricing=True,
                       free_criminal=False) -> list[dict]:
        """All career rows from the given columns as pick options,
        deduplicated by name, skipping the placeholder meta rows and
        anything the `excluded(name)` predicate rejects."""
        out = []
        seen = set()
        for col, cost in (("A", 1), ("B", 1), ("C", 2), ("D", 2)):
            if col not in columns:
                continue
            for row in career_rows(col, character.faction):
                name = row["career"]
                if name in ("Pick result from Column A", "Roll on Column B"):
                    continue
                if excluded and excluded(name):
                    continue
                if name in seen:
                    continue
                seen.add(name)
                lp = cost
                label = name
                if dishonour_pricing and name in character.mishima.dishonoured_careers:
                    lp += 2
                    label += " (Dishonoured: +2 LP, -1 Earnings)"
                if free_criminal and (name == "Criminal"
                                      or name.startswith("Military")):
                    lp = 0
                if free_criminal and lp == 0:
                    label += " (free: Criminal Record)"
                out.append({"id": f"{col}|{name}", "label": label,
                            "lp": lp, "action": "pick"})
        return out

    def _bauhaus_options(self, character) -> list[dict]:
        had_unemp = BauhausEmployment.had_unemployment(character)
        if BauhausEmployment.locked(character):
            prev = BauhausEmployment.prev_career(character)
            return self._bauhaus_locked_options(character, prev, had_unemp)
        # fired, or unemployed as the first phase (no career to return to):
        # the full career table is available again, minus a second
        # unemployment phase
        out = []
        if not had_unemp:
            out += self._column_roll_options()
        out += self._table_options(
            character, excluded=(lambda name: name == "Unemployed")
            if had_unemp else None,
            dishonour_pricing=False)
        out = heretic.career_options(character, out)
        return out

    @staticmethod
    def _bauhaus_locked_options(character, prev: str, had_unemp: bool) -> list[dict]:
        out = [{"id": f"continue|{prev}",
                "label": f"Continue: {prev} (gains one Promotion)",
                "lp": 0, "action": "pick"}]
        if not had_unemp:
            out.append({"id": "A|Unemployed",
                        "label": "Unemployed (Bauhaus Unemployment Table)"
                                 if character.social_status != "Thrall"
                                 else "Unemployed (normal career)",
                        "lp": 0, "action": "pick"})
        if character.bauhaus.reserves:
            out.append({"id": "free|Military (basic)",
                        "label": "Military (basic) (free: Reservist)",
                        "lp": 0, "action": "pick"})
        out = heretic.career_options(character, out)
        return out

    def _standard_options(self, character) -> list[dict]:
        """The full career table plus free education careers. With a
        Criminal Record on the first career (Capitol): only Columns A/B,
        never police or corporate executive, Criminal/Military are free."""
        criminal_first = character.capitol.criminal_record and len(character.careers) == 0
        out = []
        if not criminal_first:
            out += self._column_roll_options()
        out += self._table_options(
            character,
            columns=("A", "B") if criminal_first else ("A", "B", "C", "D"),
            excluded=(lambda name: name.startswith("Police")
                      or name == "Corporate Executive")
            if criminal_first else None,
            free_criminal=criminal_first)
        if self.phase <= 2:
            for entry in character.free_careers:
                for name in free_career_names(entry):
                    out.append({"id": f"free|{name}",
                                 "label": f"{name} (free career from education)",
                                 "lp": 0, "action": "pick"})
        out = heretic.career_options(character, out)
        return out
