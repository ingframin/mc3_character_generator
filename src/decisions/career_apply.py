"""Applying a rolled primary career to the character."""

import talents
from errors import DecisionError
from .career_cartel import CartelCareers
from .career_luna import LunaCareers
from .career_rolling import event_choice_name, event_views
from .career_tables import career_row, row_skills
from .event_mech import apply_event_mech, apply_persecution
from .choices import choice_value, multi_values


class CareerApplier:
    """Applies a decision result (plus the player's choices) to the
    character, stage by stage: row resolution, attribute bonuses, skills,
    talents/signatures, career record, event outcomes."""

    def apply(self, character, result: dict, choices: dict, specs: dict):
        row, variant = self._resolve_row(character, result, choices)
        row = CartelCareers.adopt(character, result, row, choices)
        row = LunaCareers.adopt(character, result, row, choices)
        self._apply_attribute_bonuses(character, row)
        self._apply_skills(character, row, choices, specs)
        self._apply_talents_and_signatures(character, choices, specs)
        self._apply_career_record(character, result, row, variant)
        self._apply_event_outcomes(character, result, row, choices)

    def _resolve_row(self, character, result: dict, choices: dict) -> tuple[dict, str | None]:
        """Swap the rolled career row for the chosen sub-career or
        unemployment variant block, validating the choice.
        Returns (row, variant name)."""
        row = result["data"]
        variant = None
        if result.get("sub_variants"):
            chosen = choices.get("sub_career") or result.get("sub_name")
            if chosen not in result["sub_variants"]:
                raise DecisionError(f"Invalid sub-career: {chosen}")
            block = result["sub_variants"][chosen]
            if block == "core":
                _, block = career_row(result["career"], character.faction)
            row = {**block, "career": result["career"]}
            variant = chosen
        if result.get("unemployment_variants"):
            chosen = choices.get("unemployed_career") or result.get("unemployment")
            if chosen not in result["unemployment_variants"]:
                raise DecisionError(f"Invalid unemployment career: {chosen}")
            block = result["unemployment_variants"][chosen]
            barred_edu = block.get("barred_education", []) if isinstance(block, dict) else []
            barred_car = block.get("barred_careers", []) if isinstance(block, dict) else []
            if character.education in barred_edu or any(
                    c == b or c.startswith(b)
                    for b in barred_car for c in character.careers):
                raise DecisionError(f"Entry restriction for {chosen}: "
                                    f"{block.get('restriction', '')}")
            row = {**block, "career": chosen}
            variant = chosen
        return row, variant

    @staticmethod
    def _apply_attribute_bonuses(character, row: dict):
        if len(character.careers) == 0:  # attribute bonuses: first career only
            for attr, bonus in row["attribs"].items():
                if bonus:
                    character.raise_attribute(attr, bonus)

    def _apply_skills(self, character, row: dict, choices: dict, specs: dict):
        mandatory = row_skills(row, "mandatory skills")
        if row["career"] == "Unemployed":
            mandatory.append(choice_value(
                choices, "other_skill", self._spec(specs, "other_skill")))
            elective = [choice_value(
                choices, "elective_skills", self._spec(specs, "elective_skills"))]
        else:
            elective = multi_values(choices, self._spec(specs, "elective_skills"))
        for skill in mandatory + elective:
            character.train_skill(skill, 1)

    @staticmethod
    def _spec(specs: dict, name: str) -> dict:
        """A choice spec by name; DecisionError instead of KeyError if the
        character state drifted between rendering and applying."""
        if name not in specs:
            raise DecisionError(f"Choices for {name} are not available; "
                                "re-roll the career")
        return specs[name]

    def _apply_talents_and_signatures(self, character, choices: dict, specs: dict):
        if "talent" in specs and specs["talent"]["options"]:
            talents.gain(character, choice_value(choices, "talent", specs["talent"]))
        if "signature_skill" in specs:
            character.nominate_signature(
                choice_value(choices, "signature_skill", specs["signature_skill"]))
        if "sig_replace_old" in specs:
            old = choice_value(choices, "sig_replace_old", specs["sig_replace_old"])
            new = choice_value(choices, "sig_replace_new", specs["sig_replace_new"])
            character.bauhaus.promotions -= 2
            character.skill(old).signature = False
            character.skill(new).signature = True
            character.train_skill(new, 1)
            character.log(f"Spent 2 Promotions: Signature Skill {old} replaced "
                          f"by {new} (now {character.bauhaus.promotions})")

    def _apply_career_record(self, character, result: dict, row: dict,
                             variant: str | None):
        """Record the career: earnings, equipment, age, unemployment phases,
        career history and its log entries, dishonoured re-entry."""
        character.earnings_floor(row.get("earnings") or 0)

        equipment = row.get("equipment")
        if isinstance(equipment, str):
            character.add_equipment(equipment)
        elif isinstance(equipment, list):
            for item in equipment:
                character.add_equipment(item)

        character.age += result["age_years"]
        if row["career"] == "Unemployed":
            self._regain_lp_if_unemployed(character)
        if result.get("free"):
            character.log(f"Used free career option from education: "
                          f"{row['career']}")
        character.careers.append(row["career"])
        character.log(f"Career: {row['career']} for {result['age_years']} years "
                      f"(Column {result['column']}, roll {result['roll']})")
        if variant:
            character.log(f"Career variant: {variant}")
        if row["career"] in character.mishima.dishonoured_careers and not result.get("free"):
            character.adjust_earnings(-1)
            character.log(f"Dishonoured re-entry into {row['career']}: "
                          "-1 Earnings Rating")

    def _apply_event_outcomes(self, character, result: dict, row: dict,
                              choices: dict):
        """Apply every rolled career event (one per career, or one per year
        spent under the per-year rule). The career-level effects stay with
        the first event, keeping the single-event order unchanged."""
        for index, view in enumerate(event_views(result)):
            mech = view.get("event_mech") or {}
            apply_persecution(character, view, "persecution_roll")
            apply_event_mech(character, mech)
            if index == 0:
                if result.get("variant_fame"):
                    character.capitol.add_fame(result["variant_fame"])
                if character.faction == "Capitol" \
                        and row["career"].startswith("Military"):
                    character.capitol.add_military_years(result["age_years"])
            if mech.get("trial_choice"):
                outcome = choices.get(event_choice_name("trial_outcome", index))
                if outcome == "win":
                    character.adjust_earnings(-1)
                    character.log("Won the trial: -1 Earnings Rating; owe four "
                                  "assets in legal fees")
                elif outcome == "lose":
                    character.capitol.gain_criminal_record()
                else:
                    raise DecisionError("Choose the trial outcome (win or lose)")
            if index == 0:
                if result.get("continue"):
                    character.bauhaus.promotions += 1
                    character.log(f"Continued {row['career']}: gained one Promotion "
                                  f"(now {character.bauhaus.promotions})")
                if result.get("unemployment"):
                    self._regain_lp_if_unemployed(character)
                    if row.get("promotion"):
                        character.bauhaus.promotions += row["promotion"]
                        character.log(f"Gained {row['promotion']} Promotion(s) "
                                      f"from {row['career']}")
            if mech.get("choice26"):
                c26 = choices.get(event_choice_name("choice26", index))
                if c26 == "Reduce Serious Wounds by one":
                    character.capitol.shift_wounds("serious", -1)
                elif c26 == "Gain an enemy in a random corporation":
                    character.log("Gained an enemy in a random corporation")
                elif c26 == "Reduce Mental Wounds by one":
                    character.mishima.bonus_mental_wounds -= 1
                else:
                    raise DecisionError("Choose one effect for the Reserve duty event")
            character.log(f"Career event ({view['event_roll']}): {view['event']}. "
                          f"{view['event_effects']}")
            character.record_career_event(view["event"])

    @staticmethod
    def _regain_lp_if_unemployed(character):
        character.unemployed_phases += 1
        if character.unemployed_phases <= 2:
            character.life_points += 1
            character.log("Unemployed: regained one Life point")
