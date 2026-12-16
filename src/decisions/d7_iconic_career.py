"""D7IconicCareer."""
import tables
from dice import d6, d20
from data_model import Character
from .base import Decision, DecisionError
from .common import (
    _apply_event_mech,
    _apply_persecution,
    _as_text,
    _prereq_met,
    _resolve_mech_random,
    _talent_awards
)




class D7IconicCareer(Decision):
    key = "iconic"
    title = "Iconic Career"
    prompt = ("Iconic Careers have prerequisites and an entry skill test: the "
              "difficulty is the number of successes needed on 2d20 against the "
              "chosen skill (attribute + expertise; dice within focus generate an "
              "extra success). One to three Life points reduce the difficulty by "
              "one each, spent before rolling. If you fail the test, you enter a "
              "Primary Career instead.")

    def options(self, character) -> list[dict]:
        out = []
        for c in tables.iconic_careers():
            prereqs = c["prerequisites"]
            if character.faction == "Bauhaus" and c.get("bauhaus_prerequisites"):
                prereqs = c["bauhaus_prerequisites"]
            if all(_prereq_met(character, p) for p in prereqs):
                out.append({"id": c["career"], "label": c["career"],
                            "lp": 0, "action": "pick",
                            "note": f"Difficulty {c['difficulty']}"})
        return out

    def pick(self, character, option_id: str):
        c = next((x for x in tables.iconic_careers()
                  if x["career"] == option_id), None)
        if c is None:
            raise DecisionError(f"Unknown iconic career: {option_id}")
        self.result = {"career": c["career"], "data": c, "stage": "test"}

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        if self.result.get("stage") == "test":
            data = self.result["data"]
            specs = [{"name": "test_skill", "label": "Skill for the entry test",
                      "kind": "select", "count": 1,
                      "options": data["mandatory skills"]}]
            if data.get("difficulty_choice"):
                specs.append({"name": "difficulty_choice",
                              "label": "Difficulty (player's choice)",
                              "kind": "select", "count": 1,
                              "options": [str(x) for x in data["difficulty_choice"]]})
            specs.append({"name": "lp_reduce",
                          "label": "Life points to reduce the difficulty "
                                   f"(you have {character.life_points - self.pending_lp})",
                          "kind": "number", "count": 1, "min": 0,
                          "max": min(3, character.life_points - self.pending_lp,
                                     data["difficulty"] - 1)})
            if character.faction == "Bauhaus" and character.promotions > 0:
                specs.append({"name": "promotions_spent",
                              "label": "Promotions to add extra test dice "
                                       f"(you have {character.promotions})",
                              "kind": "number", "count": 1, "min": 0,
                              "max": character.promotions})
            return specs
        return self.choices_after_test(character)

    def run_test(self, character, choices: dict) -> dict:
        if not self.result or self.result.get("stage") != "test":
            raise DecisionError("Nothing to test")
        data = self.result["data"]
        skill = self._choice(choices, "test_skill",
                             {"options": data["mandatory skills"]})
        base_difficulty = data["difficulty"]
        if data.get("difficulty_choice"):
            raw = choices.get("difficulty_choice")
            if raw in (None, ""):
                raise DecisionError("Missing choice: difficulty_choice")
            base_difficulty = int(raw)
            if base_difficulty not in data["difficulty_choice"]:
                raise DecisionError(f"Invalid difficulty: {raw}")
        try:
            lp_reduce = int(choices.get("lp_reduce", 0) or 0)
        except (TypeError, ValueError):
            lp_reduce = 0
        lp_reduce = max(0, min(lp_reduce, 3, base_difficulty - 1,
                               character.life_points - self.pending_lp))
        self.pending_lp += lp_reduce

        promotions_spent = 0
        if character.faction == "Bauhaus":
            try:
                promotions_spent = int(choices.get("promotions_spent", 0) or 0)
            except (TypeError, ValueError):
                promotions_spent = 0
            promotions_spent = max(0, min(promotions_spent, character.promotions))

        skill_obj = character.skill(skill)
        attribute = next(s["attribute"] for s in tables.skills()
                         if s["skill"] == skill)
        tn = character.attr(attribute) + skill_obj.expertise
        difficulty = max(0, base_difficulty - lp_reduce)
        dice = [d20(), d20()] + [d20() for _ in range(promotions_spent)]
        successes = (sum(1 for d in dice if d <= tn)
                    + sum(1 for d in dice if skill_obj.focus and d <= skill_obj.focus))
        test = {"skill": skill, "attribute": attribute, "lp_reduce": lp_reduce,
                "tn": tn, "difficulty": difficulty, "base_difficulty": base_difficulty,
                "promotions_spent": promotions_spent,
                "dice": dice,
                "successes": successes, "passed": successes >= difficulty}
        self.result["stage"] = "tested"
        self.result["test"] = test
        if test["passed"]:
            ev_roll = d20() + d20()
            ev = tables.career_event_for(ev_roll, character.faction)
            self.result["age_years"] = d6() + 1
            self.result["event_roll"] = ev_roll
            self.result["event"] = ev["event"]
            self.result["event_effects"] = ev["effects"]
            if character.faction == "Mishima":
                self.result["persecution_roll"] = d20()
            mech = ev.get("mech") or {}
            if mech:
                self.result["event_mech"] = _resolve_mech_random(mech, self.result)
        return test

    def choices_after_test(self, character) -> list[dict]:
        if not self.result or not self.result.get("test", {}).get("passed"):
            return []
        data = self.result["data"]
        specs = [{"name": "elective_skills",
                  "label": "Elective skills (2 ranks each): choose two",
                  "kind": "multi", "count": 2,
                  "options": data["elective skills"]}]

        award_skills = [s for s in tables.skill_names()
                        if s in _as_text(data["talents"])]
        if not award_skills:
            award_skills = data["mandatory skills"] + data["elective skills"]
        eligible = self._talent_options(character, award_skills)
        n_awards = _talent_awards(data["talents"])
        if data.get("talents_from_difficulty"):
            n_awards = self.result.get("test", {}).get("base_difficulty", 1)
        if n_awards > 0 and eligible:
            specs.append({"name": "talents", "label": "Select talents",
                          "kind": "multi", "count": min(n_awards, len(eligible)),
                          "options": eligible})

        if data.get("may_study_art"):
            specs.append({"name": "study_art",
                          "label": "Study the Art: exchange one career talent "
                                   "for Mystic (+2 years to this career)",
                          "kind": "select", "count": 1, "options": ["no", "yes"]})

        if len(character.signature_skills()) < Character.MAX_SIGNATURE_SKILLS:
            sig_options = [s for s in data.get("signature skill", [])
                           if character.skill(s).expertise >= 1
                           and not character.skill(s).signature]
            if sig_options:
                specs.append({"name": "signature_skill",
                              "label": "Signature Skill (gains two further ranks)",
                              "kind": "select", "count": 1, "options": sig_options})
        return specs

    def apply(self, character, input: dict):
        character.spend_lp(input.get("lp_spent", 0), self.title)
        result = input["result"]
        choices = input.get("choices", {})
        if not result.get("test", {}).get("passed"):
            raise DecisionError("Entry test not passed")
        data = result["data"]
        specs = {s["name"]: s for s in self.choices_after_test(character)}

        test = result.get("test") or {}
        if character.faction == "Bauhaus" and test.get("promotions_spent"):
            character.promotions -= test["promotions_spent"]
            character.log(f"Spent {test['promotions_spent']} Promotion(s) on "
                          f"extra entry-test dice (now {character.promotions})")
        if character.faction == "Bauhaus" and data.get("bauhaus_extra_equipment"):
            for item in data["bauhaus_extra_equipment"]:
                character.add_equipment(item)
            character.log(f"{data['career']}: extra equipment — "
                          f"{', '.join(data['bauhaus_extra_equipment'])}")

        for skill in data["mandatory skills"]:
            character.train_skill(skill, 2)
        for skill in self._multi(choices, specs["elective_skills"]):
            character.train_skill(skill, 2)
        if "talents" in specs:
            awards = self._multi(choices, specs["talents"])
            study_art = data.get("may_study_art") and choices.get("study_art") == "yes"
            if study_art and awards:
                awards = awards[:-1]  # one talent exchanged for the Mystic talent
            for t in awards:
                character.gain_talent(t)
        elif _talent_awards(data["talents"]) == 0:
            character.log(f"{data['career']}: {data['talents']} (GM adjudicated)")
        if data.get("may_study_art") and choices.get("study_art") == "yes":
            character.gain_talent("Mystic")
            character.age += 2
            character.log(f"{data['career']}: studied the Art — Mystic talent gained, "
                          "+2 years in this career")
        if data.get("granted_talent"):
            character.gain_talent(data["granted_talent"])
        if "signature_skill" in specs:
            skill = self._choice(choices, "signature_skill",
                                 specs["signature_skill"])
            character.skill(skill).signature = True
            character.train_skill(skill, 2)

        equipment = data.get("equipment") or []
        if isinstance(equipment, str):
            equipment = [equipment]
        for item in equipment:
            character.add_equipment(item)
        if data.get("earnings") is not None:
            character.earnings_floor(data["earnings"])
        if data.get("earnings_cap") is not None:
            character.cap_earnings(data["earnings_cap"])
        if data.get("fame"):
            character.add_fame(data["fame"])
        if data.get("expunge_criminal_record"):
            character.expunge_criminal_record()
        character.iconic_career = data["career"]
        character.careers.append(data["career"])
        if data.get("age_override"):
            character.age += data["age_override"]
            character.log(f"{data['career']}: age increases by "
                          f"{data['age_override']} years instead of "
                          f"{result['age_years']}")
        else:
            character.age += result["age_years"]
        if data.get("special"):
            character.log(f"{data['career']}: {data['special']}")
        test = result["test"]
        character.log(f"Iconic career: {data['career']} (entry test: "
                      f"{test['skill']} TN {test['tn']} vs D{test['difficulty']}, "
                      f"rolled {test['dice']}, {test['successes']} successes)")
        character.log(f"Career event ({result['event_roll']}): {result['event']}. "
                      f"{result['event_effects']}")
        _apply_persecution(character, result, "persecution_roll")
        _apply_event_mech(character, result.get("event_mech") or {}, result)
        if data.get("persecuted"):
            character.add_persecution(
                f"The iconic career '{data['career']}' is persecuted")
        if data.get("school"):
            character.martial_arts_school = data["school"]
