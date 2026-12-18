"""D3WhitestarSocialStatus."""
import talents
from .d3_social_status import D3SocialStatus


class D3WhitestarSocialStatus(D3SocialStatus):
    """Whitestar variant (faction source book): its own 2d6 status table, where
    social standing is a direct reflection of community contribution. 1 LP
    selects any result up to Those Who Govern, 2 LP selects Those Who Counsel.
    Every Whitestar character also receives the Tovarich of Whitestar citizen
    talent; Those Who Govern have their family as an important contact."""

    faction = "Whitestar"

    prompt = ("Roll 2d6 on the Whitestar Status Table. One Life point selects "
              "any result up to and including Those Who Govern; two Life "
              "points select Those Who Counsel. Your status sets your base "
              "Earnings Rating.")

    def _options(self, character) -> list[dict]:
        return [{"id": row["status"],
                 "label": f"{row['status']} (Earnings {row['earnings']})",
                 "lp": 2 if row["status"] == "Those Who Counsel" else 1,
                 "action": "pick"} for row in self._rows()]

    def apply(self, character, data: dict):
        super().apply(character, data)
        row = data["result"]["data"]
        talents.gain(character, "Tovarich of Whitestar")
        character.log("Citizen talent: Tovarich of Whitestar (Restriction "
                      "Rating -1 and Cost -1 on Whitestar goods, Cost -2 for "
                      "your own Stronghold)")
        if row.get("household"):
            character.whitestar.family_contact = True
            character.log("Advantage for Those Who Govern: your family is "
                          "an important contact, provided you have not been "
                          "chastised as neglectful or otherwise disgraced. "
                          "The help depends on their sphere of influence.")
