"""D3CybertronicSocialStatus."""
import talents
import tables
from dice import d6, d20
from errors import DecisionError
from .d3_social_status import D3SocialStatus


class D3CybertronicSocialStatus(D3SocialStatus):
    """Cybertronic variant (faction source book): there are no social castes,
    so Decision 3 rolls 1d6 on the Pillar Table instead. The row gives a
    Pillar (AEM/RDM/SWI) and an employee type (VAC or TIFF), two attribute
    points, a choice of one of two skills and the Pillar's Earnings Rating;
    the row's name becomes the social status. One Life point picks any VAC
    result, two pick any TIFF result.

    The book prints the Earnings Rating as "1+2" (VAC) and "3+1" (TIFF) with a
    die icon between the numbers, and says that each Dark Symmetry Icon on the
    die rolled for Earnings grants two assets but does not increase the
    rating: the rating is the base plus one per die that is not an Icon.
    """

    faction = "Cybertronic"

    prompt = ("Roll 1d6 on the Pillar Table. One Life point selects any VAC "
              "result; two Life points select any TIFF result. You choose one "
              "of your Pillar's two skills. Your Earnings Rating is rolled "
              "(2d20 for a VAC, 1d20 for a TIFF: every die that is not a Dark "
              "Symmetry Icon raises it by one, each Icon instead grants two "
              "assets), and it gives you the items, apparel and accommodation "
              "from the Cybertronic Starting Equipment Table.")

    #: the d20 face that shows the Dark Symmetry Icon
    ICON = 20

    #: assets granted by each Dark Symmetry Icon on the Earnings roll
    ASSETS_PER_ICON = 2

    def _rows(self) -> list[dict]:
        return tables.status_table(self.faction)

    def _equip_rows(self) -> list[dict]:
        return tables.status_equipment_table(self.faction)

    def _roll_earnings(self, row: dict) -> dict:
        """The Pillar's randomly determined Earnings Rating."""
        dice = [d20() for _ in range(row["earnings_dice"])]
        icons = sum(1 for die in dice if die == self.ICON)
        return {"earnings_dice_roll": dice,
                "earnings_icons": icons,
                "earnings": row["earnings"] + len(dice) - icons}

    def _make_result(self, row: dict, roll: int | None,
                     picked: bool = False) -> dict:
        return {"roll": roll, "status": row["status"], "data": row,
                "picked": picked, **self._roll_earnings(row)}

    def roll(self, character):
        roll = d6()
        row = next(r for r in self._rows()
                   if roll in (r["roll"] if isinstance(r["roll"], list)
                               else [r["roll"]]))
        self.result = self._make_result(row, roll)

    def pick(self, character, option_id: str):
        row = next((r for r in self._rows() if r["status"] == option_id), None)
        if row is None:
            raise DecisionError(f"Unknown Pillar result: {option_id}")
        self.result = self._make_result(row, None, picked=True)

    def options(self, character) -> list[dict]:
        return [{"id": row["status"],
                 "label": (f"{row['status']} (Earnings {row['earnings']}"
                           f"+{row['earnings_dice']}d20)"),
                 "lp": 1 if row["type"] == "VAC" else 2,
                 "action": "pick"} for row in self._rows()]

    def _equipment_row(self, earnings: int) -> dict:
        """The starting equipment row of an Earnings Rating."""
        rows = self._equip_rows()
        highest = max(row["earnings"] for row in rows)
        rating = max(1, min(highest, earnings))
        return next(row for row in rows if row["earnings"] == rating)

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        row = self.result["data"]
        equip = self._equipment_row(self.result["earnings"])
        return [{"name": "skill",
                 "label": f"Pillar skill: choose one ({row['status']})",
                 "kind": "select", "count": 1,
                 "options": list(row["skills"])},
                {"name": "item", "label": "Pick one item of interest",
                 "kind": "select", "count": 1,
                 "options": equip["Items of Interest"]}]

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        result = data["result"]
        choices = data.get("choices", {})
        row = result["data"]
        specs = {s["name"]: s for s in self.choices(character)}

        for attr in row["Attribute Bonus"]:
            character.raise_attribute(attr, 1)
        skill = self._choice(choices, "skill", specs["skill"])
        character.train_skill(skill, 1)

        equip = self._equipment_row(result["earnings"])
        character.add_equipment(self._choice(choices, "item", specs["item"]))
        character.add_equipment(equip["Apparel"])
        character.add_equipment(f"Lodgings: {equip['Rented Lodgins']}")
        for _ in range(result.get("earnings_icons", 0) * self.ASSETS_PER_ICON):
            character.add_assets(
                f"Dark Symmetry Icon on the Earnings roll ({row['status']})")
        character.earnings_floor(result["earnings"])
        character.social_status = row["status"]

        state = character.cybertronic
        state.pillar = row["pillar"]
        state.employee_type = row["type"]
        state.starting_earnings = result["earnings"]
        state.xlr8 = f"XLR8 Mark {1 if row['type'] == 'VAC' else 2}"
        self._apply_employee_benefits(character, row)

        character.log(f"Pillar: {row['status']} (rolled {result['roll']}, "
                      f"Earnings Rating {result['earnings']} from "
                      f"{result['earnings_dice_roll']})")
        character.log(f"Cybertronic starting equipment for Earnings Rating "
                      f"{result['earnings']}")

    @staticmethod
    def _apply_employee_benefits(character, row: dict):
        """The Citizen talent, the XLR8 issue and the implants of the type."""
        if any("Cybertronic" in name for name in character.talents):
            character.log("Employee of Cybertronic (Citizen talent) already "
                          "granted")
        else:
            talents.gain(character, "Employee of Cybertronic")
        if row["type"] == "VAC":
            character.add_equipment(
                "XLR8 Mark 1 (Employee of Cybertronic issue)")
            character.raise_attribute("Intelligence", 1)
            character.raise_attribute("Personality", -1)
            character.log("XLR8 Mark 1: Intelligence +1, Personality -1")
        else:
            character.add_equipment(
                "XLR8 Mark 2 (Employee of Cybertronic issue)")
            character.add_equipment("subreal receptor implant")
            character.add_equipment("cell-link implant")
            character.log("XLR8 Mark 2, with subreal receptors and a cell "
                          "link")
        character.log("Employee of Cybertronic: items you buy from "
                      "Cybertronic have their Restriction Rating and cost "
                      "reduced by one, and you have free access to subreality")
