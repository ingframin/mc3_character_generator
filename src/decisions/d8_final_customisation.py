"""D8FinalCustomisation."""
import derived_stats
import talents
import tables
from dice import d20
from errors import DecisionError
from .base import Decision, ExtraActions, PresentsChoices
from .brotherhood import (apply_aspect_choice, art_talent_option,
                          aspect_choice_spec, refuse_assets)
from .d8_cartel_settlement import CartelSettlement


# =====================================================================
# Decision 8: Final customisation
# =====================================================================

class D8FinalCustomisation(ExtraActions, PresentsChoices, Decision):
    key = "d8"
    needs_result = False
    title = "Decision 8: Final Customisation"
    prompt = ("Gain two Chronicle points; up to two Life points may be converted "
              "to two Chronicle points each; each remaining Life point converts to "
              "an asset or a skill increase (no skill more than once this way). "
              "Increase one attribute by two or two attributes by one; increase "
              "two skills from 0 to 1; choose one talent. Finally, derived stats "
              "are computed from the character sheet.")

    def extra_actions(self, character) -> list[dict]:
        if character.free:
            # the free method: the relationship is picked, not rolled
            return [{"id": f"relationship|{row['roll']}",
                     "label": f"Relationship ({row['roll']}): "
                              f"{row['relationship']}",
                     "lp": 0}
                    for row in tables.relationships()]
        return [{"id": "relationship", "label": "Roll a relationship "
                                                 "(optional group rule)", "lp": 0}]

    def run_extra(self, character, extra_id: str):
        if character.free and extra_id.startswith("relationship|"):
            raw = extra_id.split("|", 1)[1]
            row = next((r for r in tables.relationships()
                        if str(r["roll"]) == raw), None)
            if row is None:
                raise DecisionError("Unknown action")
            if not self.result:
                self.result = {}
            self.result["relationship_roll"] = row["roll"]
            self.result["relationship"] = row["relationship"]
            return
        if extra_id != "relationship":
            raise DecisionError("Unknown action")
        if not self.result:
            self.result = {}
        roll = d20()
        row = next(r for r in tables.relationships() if r["roll"] == roll)
        self.result["relationship_roll"] = roll
        self.result["relationship"] = row["relationship"]

    def choices(self, character) -> list[dict]:
        specs = (self._attribute_specs(character)
                 + self._skill_specs(character)
                 + self._talent_specs(character)
                 + self._life_point_specs(character)
                 + self._promotion_specs(character)
                 + CartelSettlement.choices(character)
                 + self._identity_specs())
        aspect_spec = aspect_choice_spec(character)
        if aspect_spec:
            specs.append(aspect_spec)
        return specs

    @staticmethod
    def _attribute_specs(character) -> list[dict]:
        names = list(character.attributes)
        one, two = "one attribute +2", "two attributes +1 each"
        return [
            {"name": "attr_mode", "label": "Attribute increases",
             "kind": "select", "count": 1,
             "options": [one, two]},
            {"name": "attr_one", "label": "Attribute to increase by 2",
             "kind": "select", "count": 1, "options": names,
             "show_if": {"attr_mode": one}},
            {"name": "attr_two_a", "label": "First attribute to increase by 1",
             "kind": "select", "count": 1, "options": names,
             "distinct_from": "attr_two_b",
             "show_if": {"attr_mode": two}},
            {"name": "attr_two_b", "label": "Second attribute to increase by 1",
             "kind": "select", "count": 1, "options": names,
             "show_if": {"attr_mode": two}},
        ]

    @staticmethod
    def _skill_specs(character) -> list[dict]:
        # only completely untrained skills may take the 0 -> 1 increase
        untrained = sorted(
            name for name in tables.skill_names()
            if name not in character.skills
            or (character.skills[name].expertise == 0
                and character.skills[name].focus == 0))
        targets = ["Expertise", "Focus"]
        return [
            {"name": "skill_1", "label": "First skill increase (from 0 to 1)",
             "kind": "select", "count": 1, "options": untrained,
             "distinct_from": "skill_2"},
            {"name": "skill_1_target", "label": "First increase goes to",
             "kind": "select", "count": 1, "options": targets},
            {"name": "skill_2", "label": "Second skill increase (from 0 to 1)",
             "kind": "select", "count": 1, "options": untrained},
            {"name": "skill_2_target", "label": "Second increase goes to",
             "kind": "select", "count": 1, "options": targets},
        ]

    def _talent_specs(self, character) -> list[dict]:
        trained = sorted(character.skills)
        return [{"name": "talent", "label": "One talent for any of your skills",
                 "kind": "select", "count": 1,
                 "options": art_talent_option(
                     character, self._talent_options(character, trained))}]

    def _life_point_specs(self, character) -> list[dict]:
        """Life point conversions, standard method only."""
        if character.point_buy:
            return [{"name": "lp_note", "label":
                     "Point Buy: leftover Life points are lost and may not "
                     "be traded for assets, skills, or Chronicle points",
                     "kind": "note", "count": 1, "options": []}]
        if character.free:
            # the free method has no Life point rules
            return []
        lp = character.life_points - self.pending_lp
        return [
            {"name": "lp_cp",
             "label": f"Life points to Chronicle points (max 2, you have {lp})",
             "kind": "number", "count": 1, "min": 0,
             "max": min(2, lp), "budget": "lp"},
            {"name": "lp_assets", "label": f"Life points to assets (you have {lp})",
             "kind": "number", "count": 1, "min": 0, "max": lp, "budget": "lp"},
            {"name": "lp_skills",
             "label": "Life points to skill increases (one distinct skill each)",
             "kind": "multi", "count": None,
             # the book allows converting a Life point to a skill increase,
             # including skills the character does not have yet ("Further
             # Life points maybe converted to assets or new Skills", core
             # rulebook, Decision 8), so every skill is offered; listing them
             # from the table also keeps recorded choices replayable
             "options": sorted(tables.skill_names()), "budget": "lp"},
        ]

    def _promotion_specs(self, character) -> list[dict]:
        """Bauhaus Promotions: Earnings Rating increases cost the current
        rating each (each increase obtained separately); remaining Promotions
        buy Expertise 1 / Focus 1 in any skill."""
        if character.faction != "Bauhaus" or character.bauhaus.promotions <= 0:
            return []
        rating = character.earnings_rating
        promotions = character.bauhaus.promotions
        affordable = 0
        while ((affordable + 1) * rating
               + (affordable + 1) * affordable // 2) <= promotions:
            affordable += 1
        return [
            {"name": "promo_earnings",
             "label": f"Promotions to Earnings Rating increases "
                      f"(each costs the current rating, {rating}; you "
                      f"have {promotions} Promotions)",
             "kind": "number", "count": 1, "min": 0, "max": affordable},
            {"name": "promo_skill_e",
             "label": "Promotions for Expertise 1 in a skill (one Promotion each)",
             "kind": "multi", "count": None,
             "options": sorted(s for s in tables.skill_names()
                               if character.skill(s).expertise == 0)},
            {"name": "promo_skill_f",
             "label": "Promotions for Focus 1 in a skill (one Promotion each)",
             "kind": "multi", "count": None,
             "options": sorted(s for s in tables.skill_names()
                               if character.skill(s).focus == 0)},
        ]

    @staticmethod
    def _identity_specs() -> list[dict]:
        return [
            {"name": "character_name",
             "label": "Character name (printed on the sheet)",
             "kind": "text", "count": 1, "options": []},
            {"name": "traits",
             "label": "Character traits (comma separated, optional)",
             "kind": "text", "count": 1, "options": []},
        ]

    def _int(self, choices, name, maximum):
        raw = choices.get(name, 0)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            raise DecisionError(f"{name} must be a number")
        return max(0, min(value, maximum))

    def apply(self, character, data: dict):
        choices = data.get("choices", {})
        result = data.get("result") or {}
        specs = {s["name"]: s for s in self.choices(character)}

        self._apply_attribute_increases(character, choices, specs)
        self._apply_skill_increases(character, choices, specs)
        self._apply_talent(character, choices, specs)
        spent = self._convert_life_points(character, choices, specs)
        self._spend_promotions(character, choices, specs)
        CartelSettlement.apply(character, choices, specs)
        apply_aspect_choice(character, choices, specs.get("art_aspect"))

        character.spend_lp(spent, "final customisation")
        character.chronicle_points += 2

        self._apply_identity(character, choices)
        self._apply_relationship(character, result)
        self._log_derived_stats(character)

    def _apply_attribute_increases(self, character, choices: dict, specs: dict):
        mode = self._choice(choices, "attr_mode", specs["attr_mode"])
        if mode.startswith("one"):
            character.raise_attribute(
                self._choice(choices, "attr_one", specs["attr_one"]), 2)
            return
        first = self._choice(choices, "attr_two_a", specs["attr_two_a"])
        second = self._choice(choices, "attr_two_b", specs["attr_two_b"])
        if first == second:
            raise DecisionError("Choose two different attributes")
        character.raise_attribute(first, 1)
        character.raise_attribute(second, 1)

    def _apply_skill_increases(self, character, choices: dict, specs: dict):
        """Two skills from 0 to 1, in Expertise or Focus as chosen."""
        for index in (1, 2):
            skill = self._choice(choices, f"skill_{index}", specs[f"skill_{index}"])
            target = self._choice(choices, f"skill_{index}_target",
                                  specs[f"skill_{index}_target"])
            character.bump_skill_from_zero(skill, "F" if target == "Focus" else "E")

    def _apply_talent(self, character, choices: dict, specs: dict):
        if specs["talent"]["options"]:
            talents.gain(character, self._choice(choices, "talent", specs["talent"]))

    def _convert_life_points(self, character, choices: dict, specs: dict) -> int:
        """Life points to Chronicle points, assets or skill ranks (standard
        method only). Returns how many Life points were converted."""
        if character.point_buy or character.free:
            return 0
        available = character.life_points
        chronicle = self._int(choices, "lp_cp", min(2, available))
        assets = self._int(choices, "lp_assets", available - chronicle)
        refuse_assets(character, assets)
        skills = self._multi(choices, specs["lp_skills"], exact=False)
        if chronicle + assets + len(skills) > available:
            raise DecisionError("Not enough Life points left for conversions")
        character.chronicle_points += 2 * chronicle
        for _ in range(assets):
            character.add_assets("Converted a Life point")
        for skill in skills:
            character.train_skill(skill, 1)
        return chronicle + assets + len(skills)

    def _spend_promotions(self, character, choices: dict, specs: dict):
        """Bauhaus: Promotions buy Earnings Rating and bonus skill ranks."""
        if "promo_earnings" not in specs:
            return
        increases = self._int(choices, "promo_earnings",
                              specs["promo_earnings"]["max"])
        rating = character.earnings_rating
        earnings_cost = increases * rating + increases * (increases - 1) // 2
        experts = self._multi(choices, specs["promo_skill_e"], exact=False)
        focus = self._multi(choices, specs["promo_skill_f"], exact=False)
        # a skill already raised above cannot also be bought here
        taken = {choices.get("skill_1"), choices.get("skill_2")}
        experts = [s for s in experts if s not in taken]
        focus = [s for s in focus if s not in taken]
        if earnings_cost + len(experts) + len(focus) > character.bauhaus.promotions:
            raise DecisionError("Not enough Promotions for these spends")
        character.bauhaus.promotions -= earnings_cost + len(experts) + len(focus)
        for _ in range(increases):
            character.adjust_earnings(1)
        for skill in experts:
            if character.skill(skill).expertise == 0:
                character.bump_skill_from_zero(skill, "E")
        for skill in focus:
            if character.skill(skill).focus == 0:
                character.bump_skill_from_zero(skill, "F")
        if earnings_cost or experts or focus:
            character.log(f"Spent Promotions: +{increases} Earnings "
                          f"Rating, Expertise 1 in {experts}, Focus 1 in "
                          f"{focus} (now {character.bauhaus.promotions} left)")

    @staticmethod
    def _apply_identity(character, choices: dict):
        character.name = (choices.get("character_name") or "").strip()
        raw = (choices.get("traits") or "").strip()
        if raw:
            for trait in raw.split(","):
                character.add_trait(trait.strip())

    @staticmethod
    def _apply_relationship(character, result: dict):
        if result.get("relationship"):
            character.relationship = result["relationship"]
            character.log(f"Relationship ({result['relationship_roll']}): "
                          f"{result['relationship']}")

    @staticmethod
    def _log_derived_stats(character):
        derived = derived_stats.derive(character)
        character.log(f"Derived stats: ranged damage +{derived['ranged_bonus']}, "
                      f"close combat damage +{derived['close_combat_bonus']}, "
                      f"influence +{derived['influence']}, "
                      f"mental wounds {derived['mental_wounds']}, "
                      f"assets {derived['assets']}")
