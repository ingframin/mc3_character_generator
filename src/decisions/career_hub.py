"""CareerHub."""
from .base import Decision, Pickable
from .brotherhood import (apply_career_join, career_join_option,
                          career_join_result)


# =====================================================================
# Career hub: routing between career phases, iconic career and the finish
# =====================================================================

class CareerHub(Pickable, Decision):
    key = "hub"
    title = "Careers"
    prompt = ("At least two career phases are required (a Primary Career may be "
              "repeated, or one phase may be an Iconic Career). No more than four "
              "careers in total, at most one Iconic Career.")

    def _options(self, character) -> list[dict]:
        out = []
        total = len(character.careers)
        if total < 4:
            out.append({"id": "career", "label": "Take a Primary Career phase",
                        "lp": 0, "action": "pick"})
        if character.iconic_career is None and 1 <= total < 4:
            out.append({"id": "iconic", "label": "Attempt an Iconic Career",
                        "lp": 0, "action": "pick"})
        if total >= 2:
            out.append({"id": "d8", "label": "Finish character (Final Customisation)",
                        "lp": 0, "action": "pick"})
        out += career_join_option(character)
        return out

    def _pick(self, character, option_id: str):
        self.result = {"target": option_id}
        join = career_join_result(option_id)
        if join:
            self.result = join

    def apply(self, character, data: dict):
        # routing only, plus a Brotherhood joining made from this hub
        apply_career_join(character, data.get("result") or {})
