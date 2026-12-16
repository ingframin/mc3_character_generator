"""D3CapitolSocialStatus."""
import tables
from .d3_social_status import D3SocialStatus




class D3CapitolSocialStatus(D3SocialStatus):
    """Capitol variant (faction source book): its own 2d6 status table with a
    Fame score per status and assets. 1 LP picks up to Upper Middle Class,
    2 LP picks Capitalist Class. All Capitolians are Shareholders (the D2
    citizen talent covers this)."""

    prompt = ("Roll 2d6 on the Capitol Social Status Table. One Life point "
              "selects any result up to Upper Middle Class; two Life points "
              "select Capitalist Class. Your status sets your starting Fame.")

    def _rows(self) -> list[dict]:
        return tables.social_status_capitol()

    def _equip_rows(self) -> list[dict]:
        return tables.status_equipment_table("Capitol")

    def options(self, character) -> list[dict]:
        return [{"id": row["status"],
                 "label": (f"{row['status']} (Earnings {row['earnings']}, "
                           f"Assets {row['assets']}, Fame {row['fame']})"),
                 "lp": 2 if row["status"] == "Capitalist Class" else 1,
                 "action": "pick"} for row in self._rows()]

    def apply(self, character, input: dict):
        super().apply(character, input)
        row = self.result["data"]
        for _ in range(row.get("assets", 0)):
            character.add_assets(f"Assets from social status ({row['status']})")
        character.fame = row.get("fame", 0)
        character.log(f"Starting Fame from status: {character.fame}")
