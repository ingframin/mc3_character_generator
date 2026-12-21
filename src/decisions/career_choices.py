"""Choice specs shown to the player after a primary career is rolled."""

import tables

from data_model import Character

from . import heretic
from .brotherhood import aspect_choice_spec
from .career_cartel import CartelCareers
from .career_luna import LunaCareers
from .career_rolling import event_choice_name, event_views
from .career_tables import row_skills
from .choices import talents_for


class CareerChoiceSpecs:
    """Builds the {name, label, kind, count, options} specs for a rolled
    career result (self.result), in their original order."""

    def __init__(self, result: dict | None, phase: int):
        self.result = result
        self.phase = phase

    def for_character(self, character) -> list[dict]:
        if not self.result:
            return []
        row = self.result["data"]
        specs = (self._sub_career_spec()
                 + CartelCareers.choice_specs(self.result)
                 + LunaCareers.choice_specs(self.result)
                 + self._trial_outcome_specs()
                 + self._unemployment_specs(character)
                 + self._choice26_specs()
                 + self._elective_specs(character, row)
                 + self._talent_spec(character, row)
                 + self._signature_specs(character, row))
        aspect_spec = aspect_choice_spec(character)
        if aspect_spec:
            specs.append(aspect_spec)
        return heretic.choice_specs(character, self.result, specs)

    def _sub_career_spec(self) -> list[dict]:
        if not self.result.get("sub_variants"):
            return []
        return [{"name": "sub_career",
                 "label": "Sub-career (pick one, or keep the roll)",
                 "kind": "select", "count": 1,
                 "options": list(self.result["sub_variants"].keys())}]

    def _trial_outcome_specs(self) -> list[dict]:
        """One trial-outcome spec per career event whose mech asks for it.
        The per-year rule can roll several events; the first keeps the plain
        choices name, the later ones are suffixed with the event number."""
        specs = []
        for index, view in enumerate(event_views(self.result)):
            mech = view.get("event_mech") or {}
            if not mech.get("trial_choice"):
                continue
            label = ("Trial outcome (event 18: Caught)" if index == 0 else
                     f"Trial outcome (career event {index + 1}: Caught)")
            specs.append({"name": event_choice_name("trial_outcome", index),
                          "label": label,
                          "kind": "select", "count": 1,
                          "options": ["win", "lose"]})
        return specs

    def _unemployment_specs(self, character) -> list[dict]:
        """Bauhaus Unemployment Table: the allowed careers (entry
        restrictions applied) plus the rolled career's elective skill."""
        if not self.result.get("unemployment_variants"):
            return []
        variants = self.result["unemployment_variants"]
        allowed = []
        for name, block in variants.items():
            if not isinstance(block, dict):
                allowed.append(name)
                continue
            if character.education in block.get("barred_education", []):
                continue
            if any(c == b or c.startswith(b)
                   for b in block.get("barred_careers", [])
                   for c in character.careers):
                continue
            if character.social_status == "Thrall" and name.startswith("Student"):
                continue  # Thralls may not take the Student careers
            allowed.append(name)
        if self.result.get("unemployment") in allowed:
            allowed = [self.result["unemployment"]] + \
                      [n for n in allowed if n != self.result["unemployment"]]
        block = variants.get(self.result["unemployment"], {})
        return [{"name": "unemployed_career",
                 "label": "Unemployment (roll or choose)",
                 "kind": "select", "count": 1,
                 "options": allowed or [self.result["unemployment"]]},
                {"name": "elective_skills",
                 "label": "Elective skill: one of",
                 "kind": "select", "count": 1,
                 "options": row_skills(block, "elective skills")}]

    def _choice26_specs(self) -> list[dict]:
        """One Reserve-duty spec per career event whose mech asks for it
        (see _trial_outcome_specs for the per-year rule's naming)."""
        specs = []
        for index, view in enumerate(event_views(self.result)):
            mech = view.get("event_mech") or {}
            if not mech.get("choice26"):
                continue
            label = ("Reserve duty: choose one effect" if index == 0 else
                     f"Reserve duty (career event {index + 1}): choose one effect")
            specs.append({"name": event_choice_name("choice26", index),
                          "label": label,
                          "kind": "select", "count": 1,
                          "options": ["Reduce Serious Wounds by one",
                                      "Gain an enemy in a random corporation",
                                      "Reduce Mental Wounds by one"]})
        return specs

    def _elective_specs(self, character, row: dict) -> list[dict]:
        if self.result.get("unemployment_variants"):
            return []
        if row["career"] == "Unemployed":
            return [{"name": "other_skill",
                     "label": "Unemployed: one other skill of your choice",
                     "kind": "select", "count": 1,
                     "options": sorted(tables.skill_names())},
                    {"name": "elective_skills",
                     "label": "Elective skill: one skill of your choice",
                     "kind": "select", "count": 1,
                     "options": sorted(tables.skill_names())}]
        elective_options = row_skills(row, "elective skills")
        if self.result.get("sub_variants") and self.result.get("officer_rule"):
            block = self.result["sub_variants"].get(self.result.get("sub_name"))
            if isinstance(block, dict) and block.get("officer elective skills") \
                    and (character.is_noble()
                         or character.education == "Officer Training"):
                elective_options = row_skills(block, "officer elective skills")
        if character.bauhaus.reserves and character.bauhaus.reserves not in elective_options \
                and character.bauhaus.reserves not in row_skills(row, "mandatory skills"):
            elective_options = elective_options + [character.bauhaus.reserves]
        cartel = CartelCareers.skills(self.result, "elective skills")
        elective_options = elective_options + [s for s in cartel
                                               if s not in elective_options]
        luna = LunaCareers.skills(self.result, "elective skills")
        elective_options = elective_options + [s for s in luna
                                               if s not in elective_options]
        return [{"name": "elective_skills",
                 "label": "Elective skills: choose two",
                 "kind": "multi", "count": 2,
                 "options": elective_options}]

    def _talent_spec(self, character, row: dict) -> list[dict]:
        eligible = talents_for(character, row_skills(row, "mandatory skills"))
        cartel = talents_for(
            character, CartelCareers.skills(self.result, "mandatory skills"))
        eligible = eligible + [t for t in cartel if t not in eligible]
        luna = talents_for(
            character, LunaCareers.skills(self.result, "mandatory skills"))
        eligible = eligible + [t for t in luna if t not in eligible]
        if not eligible:
            return []
        return [{"name": "talent", "label": "Select one talent",
                 "kind": "select", "count": 1, "options": eligible}]

    def _signature_specs(self, character, row: dict) -> list[dict]:
        if len(character.careers) < 2:  # no signature benefit on 3rd/4th career
            sig_options = [s for s in row_skills(row, "signature skill")
                           if character.skill(s).expertise >= 1
                           and not character.skill(s).signature]
            cartel = [s for s in
                      CartelCareers.skills(self.result, "signature skill")
                      if s not in sig_options
                      and character.skill(s).expertise >= 1
                      and not character.skill(s).signature]
            sig_options = sig_options + cartel
            luna = [s for s in
                    LunaCareers.skills(self.result, "signature skill")
                    if s not in sig_options
                    and character.skill(s).expertise >= 1
                    and not character.skill(s).signature]
            sig_options = sig_options + luna
            if sig_options and len(character.signature_skills()) < \
                    Character.MAX_SIGNATURE_SKILLS:
                return [{"name": "signature_skill",
                         "label": "Signature Skill (gains an additional rank)",
                         "kind": "select", "count": 1,
                         "options": sig_options}]
            return []
        if not (character.faction == "Bauhaus" and self.phase >= 3
                and character.bauhaus.promotions >= 2):
            return []
        # Bauhaus: on the 3rd/4th career phase, spend two Promotions to
        # replace an existing Signature Skill (< 4 ranks) with one of the
        # current career's Signature Skills.
        replaceable = [s.name for s in character.signature_skills()
                       if s.expertise + s.focus < 4]
        new_options = [s for s in row_skills(row, "signature skill")
                       if character.skill(s).expertise >= 1
                       and not character.skill(s).signature]
        if not (replaceable and new_options):
            return []
        return [{"name": "sig_replace_old",
                 "label": "Signature Skill to replace "
                          "(spends 2 Promotions)",
                 "kind": "select", "count": 1,
                 "options": replaceable},
                {"name": "sig_replace_new",
                 "label": "New Signature Skill (from this career)",
                 "kind": "select", "count": 1,
                 "options": new_options}]
