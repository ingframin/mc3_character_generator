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
              "careers in total, at most one Iconic Career. The first two phases "
              "are free; opening a third or fourth costs one extra Life point.")

    def _options(self, character) -> list[dict]:
        out = []
        total = len(character.careers)
        # the first two career phases are free; a third or fourth costs one
        # extra Life point (core p. 50, clarified by the errata on p. 57),
        # however the phase is reached
        phase_lp = 1 if total >= 2 else 0
        if total < 4:
            out.append({"id": "career", "label": "Take a Primary Career phase",
                        "lp": phase_lp, "action": "pick"})
        if character.iconic_career is None and 1 <= total < 4:
            out.append({"id": "iconic", "label": "Attempt an Iconic Career",
                        "lp": phase_lp, "action": "pick"})
        if total >= 2:
            out.append({"id": "d8", "label": "Finish character (Final Customisation)",
                        "lp": 0, "action": "pick"})
        # joining the Brotherhood here leads straight into a career phase
        out += [{**option, "lp": phase_lp}
                for option in career_join_option(character)]
        return out

    def _pick(self, character, option_id: str):
        self.result = {"target": option_id}
        join = career_join_result(option_id)
        if join:
            self.result = join

    def apply(self, character, data: dict):
        # routing only, plus a Brotherhood joining made from this hub
        character.spend_lp(data.get("lp_spent", 0), self.title)
        apply_career_join(character, data.get("result") or {})
