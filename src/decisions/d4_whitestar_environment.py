"""D4WhitestarEnvironment."""
import tables
from dice import d6, d20
from errors import DecisionError
from .d4_environment import D4Environment

#: the Dark Symmetry Icon face of a d20
DARK_SYMMETRY_ICON = 20


class D4WhitestarEnvironment(D4Environment):
    """Whitestar variant (faction source book): the Whitestar Environment Table
    (1d6) and, on a 4-6, the Heritage Table (1d6 on the column the environment
    names) place the character in one of the Federation's regions. The region
    gives a choice of two attributes and two skills, an Earnings Rating
    adjustment and an item of interest.

    Several regions print the Earnings roll as a lost die glyph: "Roll one
    _ to determine if the character's Earnings Rating is affected. Rolling a
    Dark Symmetry Icon will also increase the character's Earnings Rating by
    one." Only a d20 has a Dark Symmetry Icon, so those regions are rolled on
    a d20 and a 20 raises the rating, as the plain reading of the rule."""

    prompt = ("Roll 1d6 on the Whitestar Environment Table; on a 4-6 also "
              "roll 1d6 on the relevant column of the Heritage Table for your "
              "region. One Life point chooses the environment. Gain +1 to one "
              "of the region's two listed attributes, one rank in one of its "
              "two skills, its Earnings Rating adjustment and one item of "
              "interest.")

    def _environment_row(self, roll: int) -> dict:
        row = tables.find_row(tables.environment_whitestar(), roll)
        if row is None:
            raise DecisionError(f"No Whitestar environment for roll {roll}")
        return row

    def _region(self, name: str) -> dict:
        for row in tables.regions_whitestar():
            if row["region"] == name:
                return row
        raise DecisionError(f"Unknown Whitestar region: {name}")

    def _heritage_region(self, column: str, roll: int) -> str:
        row = tables.find_row(tables.heritage_whitestar(), roll)
        if row is None:
            raise DecisionError(f"No heritage row for roll {roll}")
        return row[column]

    def _resolve(self, row: dict, character=None) -> dict:
        out = {"roll": row["roll"], "environment": row["Environment"],
               "data": row}
        column = row.get("heritage column")
        if column:
            out["heritage_column"] = column
            if character is not None and character.free:
                # the free method: the region is picked from the Heritage
                # Table column as a pending pick; the earnings die rolls
                # with it
                out["stage"] = "region"
                return out
            heritage_roll = d6()
            out["heritage_roll"] = heritage_roll
            out["region"] = self._heritage_region(column, heritage_roll)
        else:
            out["region"] = row["region"]
        rule = self._region(out["region"])["earnings"]
        out["earnings_roll"] = d6() if rule.get("die") == 6 else d20()
        return out

    def roll(self, character):
        self.result = self._resolve(self._environment_row(d6()), character)

    def _pick(self, character, option_id: str):
        for row in tables.environment_whitestar():
            if row["Environment"] == option_id:
                resolved = self._resolve(row, character)
                resolved.update({"roll": None, "picked": True})
                self.result = resolved
                return
        raise DecisionError(f"Unknown environment: {option_id}")

    def _options(self, character) -> list[dict]:
        return [{"id": row["Environment"],
                 "label": f"{row['Environment']}: {row['Whitestar']}",
                 "lp": 1, "action": "pick"}
                for row in tables.environment_whitestar()]

    # -- the free method: the region is picked from the Heritage Table -----

    pending_prompt = "Choose your region"

    def pending_pick(self, character) -> bool:
        return bool(character.free and self.result
                    and self.result.get("stage") == "region")

    def pending_options(self, character) -> list[dict]:
        column = self.result["heritage_column"]
        out = []
        seen = set()
        for row in tables.heritage_whitestar():
            region = row.get(column)
            if not region or region in seen:
                continue
            seen.add(region)
            out.append({"id": f"region|{row['roll']}", "label": region,
                        "lp": 0, "action": "pick"})
        return out

    def pick_pending(self, character, option_id: str):
        kind, _, raw = option_id.partition("|")
        if kind != "region" or not raw.isdigit():
            raise DecisionError(f"Unknown region: {option_id}")
        roll = int(raw)
        region = self._heritage_region(self.result["heritage_column"], roll)
        self.result["heritage_roll"] = roll
        self.result["region"] = region
        rule = self._region(region)["earnings"]
        self.result["earnings_roll"] = d6() if rule.get("die") == 6 else d20()
        self.result.pop("stage", None)

    def choices(self, character) -> list[dict]:
        if not self.result or self.pending_pick(character):
            return []
        region = self._region(self.result["region"])
        return [
            {"name": "attribute", "label": "Attribute bonus (+1): choose one",
             "kind": "select", "count": 1,
             "options": region["Attribute Bonus"]},
            {"name": "skill", "label": "Skill (+1 rank): choose one",
             "kind": "select", "count": 1, "options": region["skills"]},
            {"name": "item", "label": "Item of interest: pick one",
             "kind": "select", "count": 1, "options": region["items"]},
        ]

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        result = data["result"]
        choices = data.get("choices", {})
        specs = {s["name"]: s for s in self.choices(character)}
        region = self._region(result["region"])

        character.raise_attribute(
            self._choice(choices, "attribute", specs["attribute"]), 1)
        character.train_skill(
            self._choice(choices, "skill", specs["skill"]), 1)
        character.add_equipment(self._choice(choices, "item", specs["item"]))
        character.environment = result["environment"]

        rolled = result.get("roll")
        from_text = (f"rolled {rolled} on the Environment Table"
                     if rolled else "environment chosen")
        if result.get("heritage_roll"):
            from_text += (f", {result['heritage_roll']} on the "
                          f"{result['heritage_column']} column of the "
                          "Heritage Table")
        character.log(f"Region: {region['region']} ({from_text})")
        self._apply_earnings(character, region, result.get("earnings_roll"))
        if character.whitestar.family_contact:
            character.log(f"Your family's sphere of influence as a contact is "
                          f"{region['region']}")

    @staticmethod
    def _apply_earnings(character, region: dict, roll: int | None) -> None:
        """The region's Earnings Rating adjustment (none if it misses)."""
        rule = region.get("earnings") or {}
        if roll is None:
            return
        if rule.get("dark_symmetry_icon"):
            if roll != DARK_SYMMETRY_ICON:
                character.log(f"{region['region']}: Earnings Rating unchanged "
                              f"(d20 {roll})")
                return
            character.adjust_earnings(1)
            character.log(f"{region['region']}: Earnings Rating +1 (Dark "
                          f"Symmetry Icon) - it is due to "
                          f"{rule.get('cause')}, which may cause trouble in "
                          "the future")
            return
        if roll in (rule.get("increase") or []):
            character.adjust_earnings(1)
            character.log(f"{region['region']}: Earnings Rating +1 "
                          f"(d6 {roll})")
        else:
            character.log(f"{region['region']}: Earnings Rating unchanged "
                          f"(d6 {roll})")
