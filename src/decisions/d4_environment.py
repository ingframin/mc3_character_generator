"""D4Environment."""
import tables
from dice import d6
from errors import DecisionError
from .base import Decision, Pickable, PresentsChoices, Rollable


# =====================================================================
# Decision 4: Environment
# =====================================================================

class D4Environment(Rollable, Pickable, PresentsChoices, Decision):
    key = "d4"
    title = "Decision 4: Environment"
    prompt = ("Roll 1d6 on the Environment Table. One Life point chooses the "
              "result. Gain +1 to one of the two listed attributes, one rank in "
              "the listed skill, and a piece of regional equipment.")

    def roll(self, character):
        roll = d6()
        row = tables.environment_for(roll)
        self.result = {"roll": roll, "environment": row["Environment"], "data": row}

    def _pick(self, character, option_id: str):
        for row in tables.environment():
            if row["Environment"] == option_id:
                self.result = {"roll": None, "environment": row["Environment"],
                               "data": row, "picked": True}
                return
        raise DecisionError(f"Unknown environment: {option_id}")

    def _options(self, character) -> list[dict]:
        return [{"id": row["Environment"], "label": row["Environment"],
                 "lp": 1, "action": "pick"} for row in tables.environment()]

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        return [{"name": "attribute", "label": "Attribute bonus (+1): choose one",
                 "kind": "select", "count": 1,
                 "options": self.result["data"]["attribute bonus"]}]

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        result = data["result"]
        choices = data.get("choices", {})
        specs = {s["name"]: s for s in self.choices(character)}
        row = result["data"]

        character.raise_attribute(self._choice(choices, "attribute", specs["attribute"]), 1)
        character.train_skill(row["skill"], 1)
        character.environment = row["Environment"]

        column = character.heritage or character.faction
        region_row = next((r for r in tables.region()
                           if r["Environment"] == row["Environment"]), None)
        if region_row and column in region_row:
            character.log(f"Grew up in {region_row[column]} ({row['Environment']})")
        equip = next((e for e in tables.regional_equipment()
                      if e["Environment"] == row["Environment"]), None)
        if equip:
            character.add_equipment(equip["Equipment"])
