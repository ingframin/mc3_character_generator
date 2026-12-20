"""D3BauhausSocialStatus."""
import talents
import tables
from dice import d20
from errors import DecisionError
from .d3_social_status import D3SocialStatus


class D3BauhausSocialStatus(D3SocialStatus):
    """Bauhaus variant (faction source book): its own 2d6 status table.
    Nobility / Great House / Electoral House characters belong to a Noble
    House (d20 table per tier) whose attribute bonus and skill replace the
    status's own. 1 LP up to Great House, 2 LP for Electoral House."""

    faction = "Bauhaus"

    prompt = ("Roll 2d6 on the Bauhaus Social Status Table. Nobility and Noble "
              "House characters also roll d20 for their Noble House. One Life "
              "point selects any result up to Noble: Great House; two Life points "
              "select Noble: Electoral House.")

    NOBLE_TIERS = {"Nobility": "noble", "Noble: Great House": "greater",
                   "Noble: Electoral House": "elector"}

    def _options(self, character) -> list[dict]:
        return [{"id": row["status"],
                 "label": f"{row['status']} (Earnings {row['earnings']})",
                 "lp": 2 if row["status"] == "Noble: Electoral House" else 1,
                 "action": "pick"} for row in self._rows()]

    def _roll_house(self):
        tier = self.NOBLE_TIERS.get(self.result["status"])
        if not tier:
            return
        houses = tables.noble_houses_bauhaus()[tier]
        hroll = d20()
        house = tables.find_row(houses, hroll)
        if house is None:
            raise DecisionError(f"No noble house for roll {hroll}")
        self.result["house_roll"] = hroll
        self.result["house"] = house["house"]
        self.result["house_options"] = [h["house"] for h in houses]

    def roll(self, character):
        super().roll(character)
        self._roll_house()

    def _pick(self, character, option_id: str):
        super()._pick(character, option_id)
        self._roll_house()

    def _house_entry(self, tier: str, name: str) -> dict:
        return next(h for h in tables.noble_houses_bauhaus()[tier]
                    if h["house"] == name)

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        specs = []
        tier = self.NOBLE_TIERS.get(self.result["status"])
        house = None
        if tier and self.result.get("house_options"):
            options = list(self.result["house_options"])
            if "Choose One" in options:  # expand to all houses of the tier
                options = [h for h in options if h != "Choose One"] or options
            if self.result["status"] == "Nobility":
                options = options + ["(standard Nobility benefits)"]
            specs.append({"name": "noble_house",
                          "label": "Noble House (roll or choose)",
                          "kind": "select", "count": 1, "options": options})
            rolled = next((h for h in tables.noble_houses_bauhaus()[tier]
                           if h["house"] == self.result["house"]), None)
            house = rolled
            all_houses = tables.noble_houses_bauhaus()[tier]
            skill_opts = []
            for h in all_houses:
                for s in (h.get("skill_options") or []):
                    if s not in skill_opts:
                        skill_opts.append(s)
            attr_opts = []
            for h in all_houses:
                for a in (h.get("attribs_options") or []):
                    if a not in attr_opts:
                        attr_opts.append(a)
            if skill_opts:
                specs.append({"name": "house_skill",
                              "label": "House skill (from the chosen house)",
                              "kind": "select", "count": 1,
                              "options": skill_opts})
            if attr_opts:
                specs.append({"name": "house_attrs",
                              "label": "House attribute bonuses (choose two)",
                              "kind": "multi", "count": 2,
                              "options": attr_opts})
        # item of interest: house items when noble, else the status row's
        item_options = None
        if tier and house and house.get("items"):
            item_options = house["items"]
        if item_options is None:
            item_options = self._equipment_row(self.result["status"])["Items of Interest"]
        specs.append({"name": "item", "label": "Pick one item of interest",
                      "kind": "select", "count": 1, "options": item_options})
        return specs

    def apply(self, character, data: dict):
        result = data["result"]
        choices = data.get("choices", {})
        tier = self.NOBLE_TIERS.get(result["status"])
        if tier and result.get("house_options"):
            chosen = self._choice(choices, "noble_house",
                                  {"options": [h for h in result["house_options"]]
                                   + (["(standard Nobility benefits)"]
                                      if result["status"] == "Nobility" else [])})
            if chosen != "(standard Nobility benefits)":
                house = self._house_entry(tier, chosen)
                row = dict(result["data"])
                if house.get("attribs"):
                    row["Attribute Bonus"] = list(house["attribs"])
                elif house.get("attribs_options"):
                    row["Attribute Bonus"] = self._multi(
                        choices, {"name": "house_attrs", "label": "house_attrs",
                                  "kind": "multi", "count": 2,
                                  "options": house["attribs_options"]})
                if house.get("skill"):
                    row["skills"] = [house["skill"]]
                elif house.get("skill_options"):
                    row["skills"] = [self._choice(
                        choices, "house_skill",
                        {"options": house["skill_options"]})]
                result = {**result, "data": row, "house": chosen}
                data = {**data, "result": result}
            else:
                # BUG FIX: the original left result["house"] as the ROLLED
                # house name when "(standard Nobility benefits)" was chosen,
                # so the house extras guard below (result["house"] != standard)
                # was true and the rolled house's talent/earnings/assets were
                # still applied. The fix: record the standard choice as the
                # house so the extras are correctly skipped.
                result = {**result, "house": "(standard Nobility benefits)"}
                data = {**data, "result": result}
        super().apply(character, data)
        result = data["result"]
        if tier and result.get("house") and \
                result["house"] != "(standard Nobility benefits)":
            house = self._house_entry(tier, result["house"])
            character.bauhaus.noble_house = house["house"]
            character.log(f"Noble House: {house['house']} (d20 {result.get('house_roll')}). "
                          f"{house.get('note', '')}")
            if house.get("talent"):
                talents.gain(character, house["talent"])
            if house.get("earnings_delta"):
                character.adjust_earnings(house["earnings_delta"])
            if house.get("corruption_soak"):
                character.capitol.corruption_soak_delta += house["corruption_soak"]
            if house.get("assets"):
                for _ in range(house["assets"]):
                    character.add_assets(f"Assets from House {house['house']}")
