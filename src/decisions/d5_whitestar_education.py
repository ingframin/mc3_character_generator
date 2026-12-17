"""D5WhitestarEducation."""
from .d5_education import D5Education

SDVC = "Stronghold Defence Volunteer Cadre"


class D5WhitestarEducation(D5Education):
    """Whitestar variant (faction source book): the core education table under
    the State Sponsored Whitestar Education Program. A character with an
    Earnings Rating of one or more may take Ranged Weapons as an education
    Elective Skill to join the Stronghold Defence Volunteer Cadre, or Command
    or Ranged Weapons as one of Those Who Govern. A character reduced to an
    Earnings Rating of zero may freely choose the Nameless Iconic Career. The
    Whitestar Adolescent Event Table replaces the core one."""

    prompt = ("Roll 1d6 on Column A of the Education Table. One Life point "
              "picks (or rolls) from Column A or B; two Life points pick (or "
              "roll) from Column C. An Earnings Rating of one or more lets "
              "you join the Stronghold Defence Volunteer Cadre by taking its "
              "skill as an elective. Afterwards roll 2d20 on the Whitestar "
              "Adolescent Event Table (one Life point re-rolls).")

    def _sdvc_skills(self, character) -> list[str]:
        """The Cadre skills this education may still offer as an elective."""
        if not self.result or character.earnings_rating < 1:
            return []
        block = self.result["data"]
        provided = set(block.get("mandatory skills") or []) | \
            set(block.get("elective skills") or [])
        wanted = (["Ranged Weapons", "Command"]
                  if character.social_status == "Those Who Govern"
                  else ["Ranged Weapons"])
        return [skill for skill in wanted if skill not in provided]

    def choices(self, character) -> list[dict]:
        specs = super().choices(character)
        sdvc = self._sdvc_skills(character)
        if not sdvc:
            return specs
        for spec in specs:
            if spec["name"] == "elective_skills":
                spec["options"] = list(spec["options"]) + sdvc
                spec["label"] = (f"{spec['label']} ({' or '.join(sdvc)} "
                                 f"also joins the {SDVC})")
        return specs

    def apply(self, character, data: dict):
        super().apply(character, data)
        self._apply_sdvc(character, data)
        self._apply_nameless_rule(character)

    def _apply_sdvc(self, character, data: dict) -> None:
        """Joining the Cadre is taking its skill as one of the electives."""
        if character.earnings_rating < 1:
            return
        chosen = (data.get("choices") or {}).get("elective_skills") or []
        if isinstance(chosen, str):
            chosen = [chosen]
        block = data["result"]["data"]
        provided = set(block.get("mandatory skills") or []) | \
            set(block.get("elective skills") or [])
        skill = next((s for s in ("Ranged Weapons", "Command")
                      if s in chosen and s not in provided), None)
        if skill is None:
            return
        character.whitestar.sdvc_skill = skill
        for item in ("Zhivotnoye infantry weapon", "combat helmet",
                     "bullet-proof vest", "light military shoulder pads"):
            character.add_equipment(item)
        officer = ", may be exchanged for an Ironhand Autopistol" \
            if skill == "Command" else ""
        character.log(f"{SDVC} ({skill}): the kit stays locked in a cabinet "
                      f"at home unless you are training or called "
                      f"up{officer}; every use must be reported")

    @staticmethod
    def _apply_nameless_rule(character) -> None:
        """Earnings Rating zero: the Nameless Iconic Career is open."""
        if character.earnings_rating > 0:
            return
        character.whitestar.nameless = True
        character.log("State Sponsored Whitestar Education Program: reduced "
                      "to an Earnings Rating of zero, you may freely choose "
                      "the Nameless Iconic Career, regardless of "
                      "prerequisites")
