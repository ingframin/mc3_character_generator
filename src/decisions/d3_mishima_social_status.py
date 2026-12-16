"""D3MishimaSocialStatus."""
import tables
from dice import d6
from .d3_social_status import D3SocialStatus




class D3MishimaSocialStatus(D3SocialStatus):
    """Mishima variant (faction source book): a caste-based 2d6 table. A roll
    of 6-8 offers a choice between Guildsman (commoner) and Ronin/Life
    (samurai). 1 LP picks any result up to High Shareholder; 2 LP picks
    Samurai Lord. Persecuted statuses are flagged on the character."""

    prompt = ("Roll 2d6 on the Mishiman Social Status Table. On a 6-8, choose "
              "Guildsman (commoner) or Ronin/Life (samurai). One Life point "
              "selects any result up to High Shareholder; two Life points "
              "select Samurai Lord.")

    def _rows(self) -> list[dict]:
        return tables.social_status_mishima()

    def _equip_rows(self) -> list[dict]:
        return tables.social_status_equipment_mishima()

    def roll(self, character):
        roll = d6() + d6()
        rows = [r for r in self._rows()
                if roll in (r["roll"] if isinstance(r["roll"], list) else [r["roll"]])]
        primary = rows[0]
        self.result = {"roll": roll, "status": primary["status"], "data": primary}
        if len(rows) > 1:
            self.result["alternatives"] = [r["status"] for r in rows]

    def options(self, character) -> list[dict]:
        return [{"id": row["status"],
                 "label": (f"{row['status']} (Earnings {row['earnings']}, "
                           f"Assets {row['assets']})"),
                 "lp": 2 if row["status"] == "Samurai Lord" else 1,
                 "action": "pick"} for row in self._rows()]

    def choices(self, character) -> list[dict]:
        specs = super().choices(character)
        if self.result and self.result.get("alternatives"):
            specs.insert(0, {"name": "status_variant",
                             "label": "Rolled 6-8: choose your status/caste",
                             "kind": "select", "count": 1,
                             "options": self.result["alternatives"]})
        return specs

    def apply(self, character, input: dict):
        result = input["result"]
        if result.get("alternatives"):
            chosen = self._choice(input.get("choices", {}), "status_variant",
                                  {"options": result["alternatives"]})
            row = next(r for r in self._rows() if r["status"] == chosen)
            self.result = {**result, "status": chosen, "data": row}
            input = {**input, "result": self.result}
        super().apply(character, input)
        row = self.result["data"]
        for _ in range(row.get("assets", 0)):
            character.add_assets(f"Assets from social status ({row['status']})")
        if row.get("persecuted"):
            character.add_persecution(
                f"Status '{row['status']}' is persecuted by the samurai class")
