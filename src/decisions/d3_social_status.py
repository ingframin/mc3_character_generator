"""D3SocialStatus."""
import tables
from dice import d6
from errors import DecisionError
from .base import Decision, Pickable, PresentsChoices, Rollable


# =====================================================================
# Decision 3: Social status
# =====================================================================

class D3SocialStatus(Rollable, Pickable, PresentsChoices, Decision):
    key = "d3"
    title = "Decision 3: Social Status"
    prompt = ("Roll 2d6 on the Social Status Table. One Life point selects any "
              "result up to Upper Status; two Life points select Elite Status.")

    #: faction whose status table this decision uses (None = the core table)
    faction: str | None = None

    def _rows(self) -> list[dict]:
        return tables.status_table(self.faction)

    def _equip_rows(self) -> list[dict]:
        return tables.status_equipment_table(self.faction)

    def _row_for_roll(self, roll: int) -> dict:
        for r in self._rows():
            v = r["roll"]
            if roll in (v if isinstance(v, list) else [v]):
                return r
        raise DecisionError(f"No social status row for roll {roll}")

    def roll(self, character):
        roll = d6() + d6()
        row = self._row_for_roll(roll)
        self.result = {"roll": roll, "status": row["status"], "data": row}

    def pick(self, character, option_id: str):
        for row in self._rows():
            if row["status"] == option_id:
                self.result = {"roll": None, "status": row["status"],
                               "data": row, "picked": True}
                return
        raise DecisionError(f"Unknown social status: {option_id}")

    def options(self, character) -> list[dict]:
        return [{"id": row["status"],
                 "label": f"{row['status']} (Earnings {row['earnings']})",
                 "lp": 2 if row["status"] == "Elite" else 1,
                 "action": "pick"} for row in self._rows()]

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        equip = self._equipment_row(self.result["status"])
        return [{"name": "item", "label": "Pick one item of interest",
                 "kind": "select", "count": 1,
                 "options": equip["Items of Interest"]}]

    def _equipment_row(self, status: str) -> dict:
        for row in self._equip_rows():
            if row["status"] == status:
                return row
        raise DecisionError(f"No items of interest for status: {status}")

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        result = data["result"]
        choices = data.get("choices", {})
        row = result["data"]
        specs = {s["name"]: s for s in self.choices(character)}

        for attr in row["Attribute Bonus"]:
            character.raise_attribute(attr, 1)
        for skill in row["skills"]:
            character.train_skill(skill, 1)
        character.earnings_floor(row["earnings"])
        character.social_status = row["status"]
        equip = self._equipment_row(row["status"])
        character.add_equipment(self._choice(choices, "item", specs["item"]))
        character.add_equipment(equip["Apparel"])
        character.add_equipment(f"Lodgings: {equip['Rented Lodgins']}")
        character.log(f"Social status: {row['status']} (rolled {result['roll']})")
