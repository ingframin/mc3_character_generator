"""D8FinalCustomisation."""
import tables
from dice import d20
from data_model import Character
from .base import Decision, DecisionError




# =====================================================================
# Decision 8: Final customisation
# =====================================================================

class D8FinalCustomisation(Decision):
    key = "d8"
    title = "Decision 8: Final Customisation"
    prompt = ("Gain two Chronicle points; up to two Life points may be converted "
              "to two Chronicle points each; each remaining Life point converts to "
              "an asset or a skill increase (no skill more than once this way). "
              "Increase one attribute by two or two attributes by one; increase "
              "two skills from 0 to 1; choose one talent. Finally, derived stats "
              "are computed from the character sheet.")

    def extra_actions(self, character) -> list[dict]:
        return [{"id": "relationship", "label": "Roll a relationship "
                                                 "(optional group rule)", "lp": 0}]

    def run_extra(self, character, extra_id: str):
        if extra_id != "relationship":
            raise DecisionError("Unknown action")
        if not self.result:
            self.result = {}
        roll = d20()
        row = next(r for r in tables.relationships() if r["roll"] == roll)
        self.result["relationship_roll"] = roll
        self.result["relationship"] = row["relationship"]

    def choices(self, character) -> list[dict]:
        lp = character.life_points - self.pending_lp
        attribute_names = list(character.attributes)
        trained = sorted(character.skills)
        # only completely untrained skills may take the 0 -> 1 increase
        untrained = sorted(
            s for s in tables.skill_names()
            if s not in character.skills
            or (character.skills[s].expertise == 0
                and character.skills[s].focus == 0))
        specs = [
            {"name": "attr_mode", "label": "Attribute increases",
             "kind": "select", "count": 1,
             "options": ["one attribute +2", "two attributes +1 each"]},
            {"name": "attr_one", "label": "Attribute to increase by 2",
             "kind": "select", "count": 1, "options": attribute_names},
            {"name": "attr_two_a", "label": "First attribute to increase by 1",
             "kind": "select", "count": 1, "options": attribute_names},
            {"name": "attr_two_b", "label": "Second attribute to increase by 1",
             "kind": "select", "count": 1, "options": attribute_names},
            {"name": "skill_1", "label": "First skill increase (from 0 to 1)",
             "kind": "select", "count": 1, "options": untrained},
            {"name": "skill_1_target", "label": "First increase goes to",
             "kind": "select", "count": 1, "options": ["Expertise", "Focus"]},
            {"name": "skill_2", "label": "Second skill increase (from 0 to 1)",
             "kind": "select", "count": 1, "options": untrained},
            {"name": "skill_2_target", "label": "Second increase goes to",
             "kind": "select", "count": 1, "options": ["Expertise", "Focus"]},
            {"name": "talent", "label": "One talent for any of your skills",
             "kind": "select", "count": 1,
             "options": self._talent_options(character, trained)},
        ]
        if character.point_buy:
            specs.append({"name": "lp_note", "label":
                          "Point Buy: leftover Life points are lost and may not "
                          "be traded for assets, skills, or Chronicle points",
                          "kind": "text", "count": 1, "options": []})
        else:
            specs.append({"name": "lp_cp",
                          "label": f"Life points to Chronicle points (max 2, "
                                   f"you have {lp})",
                          "kind": "number", "count": 1, "min": 0, "max": min(2, lp)})
            specs.append({"name": "lp_assets",
                          "label": f"Life points to assets (you have {lp})",
                          "kind": "number", "count": 1, "min": 0, "max": lp})
            specs.append({"name": "lp_skills",
                          "label": "Life points to skill increases "
                                   "(one distinct skill each)",
                          "kind": "multi", "count": None,
                          "options": sorted(character.skills)})
        if character.faction == "Bauhaus" and character.promotions > 0:
            # Promotions: Earnings Rating increases cost the current rating
            # each (each increase obtained separately); remaining Promotions
            # buy Expertise 1 / Focus 1 in any skill.
            er, promos = character.earnings_rating, character.promotions
            k = 0
            while (k + 1) * er + (k + 1) * k // 2 <= promos:
                k += 1
            specs.append({"name": "promo_earnings",
                          "label": f"Promotions to Earnings Rating increases "
                                   f"(each costs the current rating, {er}; you "
                                   f"have {promos} Promotions)",
                          "kind": "number", "count": 1, "min": 0, "max": k})
            specs.append({"name": "promo_skill_e",
                          "label": "Promotions for Expertise 1 in a skill "
                                   "(one Promotion each)",
                          "kind": "multi", "count": None,
                          "options": sorted(s for s in tables.skill_names()
                                            if character.skill(s).expertise == 0)})
            specs.append({"name": "promo_skill_f",
                          "label": "Promotions for Focus 1 in a skill "
                                   "(one Promotion each)",
                          "kind": "multi", "count": None,
                          "options": sorted(s for s in tables.skill_names()
                                            if character.skill(s).focus == 0)})
        specs.append({"name": "character_name",
                      "label": "Character name (printed on the sheet)",
                      "kind": "text", "count": 1, "options": []})
        specs.append({"name": "traits",
                      "label": "Character traits (comma separated, optional)",
                      "kind": "text", "count": 1, "options": []})
        return specs

    def _int(self, choices, name, maximum):
        raw = choices.get(name, 0)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            raise DecisionError(f"{name} must be a number")
        return max(0, min(value, maximum))

    def apply(self, character, input: dict):
        choices = input.get("choices", {})
        result = input.get("result") or {}
        specs = {s["name"]: s for s in self.choices(character)}

        # attributes
        mode = self._choice(choices, "attr_mode", specs["attr_mode"])
        if mode.startswith("one"):
            character.raise_attribute(self._choice(choices, "attr_one",
                                                    specs["attr_one"]), 2)
        else:
            a = self._choice(choices, "attr_two_a", specs["attr_two_a"])
            b = self._choice(choices, "attr_two_b", specs["attr_two_b"])
            if a == b:
                raise DecisionError("Choose two different attributes")
            character.raise_attribute(a, 1)
            character.raise_attribute(b, 1)

        # two skills from 0 to 1
        for i in (1, 2):
            skill = self._choice(choices, f"skill_{i}", specs[f"skill_{i}"])
            target = self._choice(choices, f"skill_{i}_target",
                                  specs[f"skill_{i}_target"])
            character.bump_skill_from_zero(skill, "F" if target == "Focus" else "E")

        # one talent
        if specs["talent"]["options"]:
            character.gain_talent(self._choice(choices, "talent", specs["talent"]))

        # life point conversions (standard method only)
        spent_here = 0
        if not character.point_buy:
            lp = character.life_points
            lp_cp = self._int(choices, "lp_cp", min(2, lp))
            lp_assets = self._int(choices, "lp_assets", lp - lp_cp)
            lp_skills = self._multi(choices, specs["lp_skills"], exact=False)
            if lp_cp + lp_assets + len(lp_skills) > lp:
                raise DecisionError("Not enough Life points left for conversions")
            spent_here = lp_cp + lp_assets + len(lp_skills)
            character.chronicle_points += 2 * lp_cp
            for _ in range(lp_assets):
                character.add_assets("Converted a Life point")
            for skill in lp_skills:
                character.train_skill(skill, 1)
        # Bauhaus: spend Promotions on Earnings Rating and bonus skill ranks
        if character.faction == "Bauhaus" and "promo_earnings" in specs:
            promo_earnings = self._int(choices, "promo_earnings",
                                       specs["promo_earnings"]["max"])
            er = character.earnings_rating
            er_cost = promo_earnings * er + promo_earnings * (promo_earnings - 1) // 2
            promo_e = self._multi(choices, specs["promo_skill_e"], exact=False)
            promo_f = self._multi(choices, specs["promo_skill_f"], exact=False)
            taken = {choices.get("skill_1"), choices.get("skill_2")}
            promo_e = [s for s in promo_e if s not in taken]
            promo_f = [s for s in promo_f if s not in taken]
            if er_cost + len(promo_e) + len(promo_f) > character.promotions:
                raise DecisionError("Not enough Promotions for these spends")
            character.promotions -= er_cost + len(promo_e) + len(promo_f)
            for _ in range(promo_earnings):
                character.adjust_earnings(1)
            for skill in promo_e:
                if character.skill(skill).expertise == 0:
                    character.bump_skill_from_zero(skill, "E")
            for skill in promo_f:
                if character.skill(skill).focus == 0:
                    character.bump_skill_from_zero(skill, "F")
            if er_cost or promo_e or promo_f:
                character.log(f"Spent Promotions: +{promo_earnings} Earnings "
                              f"Rating, Expertise 1 in {promo_e}, Focus 1 in "
                              f"{promo_f} (now {character.promotions} left)")
        character.spend_lp(spent_here, "final customisation")
        character.chronicle_points += 2

        # traits
        character.name = (choices.get("character_name") or "").strip()
        raw = (choices.get("traits") or "").strip()
        if raw:
            for trait in raw.split(","):
                character.add_trait(trait.strip())

        # relationship
        if result.get("relationship"):
            character.relationship = result["relationship"]
            character.log(f"Relationship ({result['relationship_roll']}): "
                          f"{result['relationship']}")

        derived = character.derived()
        character.log(f"Derived stats: ranged damage +{derived['ranged_bonus']}, "
                      f"close combat damage +{derived['close_combat_bonus']}, "
                      f"influence +{derived['influence']}, "
                      f"mental wounds {derived['mental_wounds']}, "
                      f"assets {derived['assets']}")
