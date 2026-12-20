"""D3MishimaSocialStatus."""
import tables
from dice import d6
from .d3_social_status import D3SocialStatus


class D3MishimaSocialStatus(D3SocialStatus):
    """Mishima variant (faction source book): a caste-based 2d6 table. A roll
    of 6-8 offers a choice between Guildsman (commoner) and Ronin/Life
    (samurai). 1 LP picks any result up to High Shareholder; 2 LP picks
    Samurai Lord. Persecuted statuses are flagged on the character."""

    faction = "Mishima"

    prompt = ("Roll 2d6 on the Mishiman Social Status Table. On a 6-8, choose "
              "Guildsman (commoner) or Ronin/Life (samurai). One Life point "
              "selects any result up to High Shareholder; two Life points "
              "select Samurai Lord.")

    def roll(self, character):
        roll = d6() + d6()
        rows = [r for r in self._rows() if tables.covers_roll(r, roll)]
        if not rows:
            raise DecisionError(f"No social status row for roll {roll}")
        primary = rows[0]
        self.result = {"roll": roll, "status": primary["status"], "data": primary}
        if len(rows) > 1:
            self.result["alternatives"] = [r["status"] for r in rows]

    def _options(self, character) -> list[dict]:
        return [{"id": row["status"],
                 "label": (f"{row['status']} (Earnings {row['earnings']}, "
                           f"Assets {row['assets']})"),
                 "lp": 2 if row["status"] == "Samurai Lord" else 1,
                 "action": "pick"} for row in self._rows()]

    def choices(self, character) -> list[dict]:
        if self.result and self.result.get("alternatives"):
            # BUG FIX: the original built the item spec from the primary
            # (rolled) status via super().choices(), but apply() validates
            # against the CHOSEN status's items. When the caste choice switches
            # between disjoint item lists (Guildsman vs Ronin/Life), a
            # primary-list item failed validation. The fix: offer the union of
            # all alternatives' items so every shown option is valid for at
            # least one choice; apply() validates against the chosen status.
            all_items = []
            for status in self.result["alternatives"]:
                equip = self._equipment_row(status)
                for item in equip["Items of Interest"]:
                    if item not in all_items:
                        all_items.append(item)
            specs = [{"name": "status_variant",
                      "label": "Rolled 6-8: choose your status/caste",
                      "kind": "select", "count": 1,
                      "options": self.result["alternatives"]},
                     {"name": "item", "label": "Pick one item of interest",
                      "kind": "select", "count": 1, "options": all_items}]
            return specs
        return super().choices(character)

    def apply(self, character, data: dict):
        result = data["result"]
        if result.get("alternatives"):
            chosen = self._choice(data.get("choices", {}), "status_variant",
                                  {"options": result["alternatives"]})
            row = next(r for r in self._rows() if r["status"] == chosen)
            self.result = {**result, "status": chosen, "data": row}
            data = {**data, "result": self.result}
        super().apply(character, data)
        row = data["result"]["data"]
        for _ in range(row.get("assets", 0)):
            character.add_assets(f"Assets from social status ({row['status']})")
        if row.get("persecuted"):
            character.mishima.add_persecution(
                f"Status '{row['status']}' is persecuted by the samurai class")
