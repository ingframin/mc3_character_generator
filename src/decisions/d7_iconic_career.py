"""D7IconicCareer."""
import talents
import tables
from dice import d6, d20
from data_model import Character
from errors import DecisionError
from . import heretic
from .career_rolling import (CareerRoller, career_event_options,
                             pick_career_event)
from .event_mech import apply_event_mech, apply_persecution
from .prerequisites import prereq_met
from .base import Decision, Pickable, PresentsChoices, TakesEntryTest
from .brotherhood import (apply_aspect_choice, career_locks_aspect,
                          note_iconic_career)


class D7IconicCareer(Pickable, PresentsChoices, TakesEntryTest, Decision):
    key = "iconic"
    title = "Iconic Career"
    prompt = ("Iconic Careers have prerequisites and an entry skill test: the "
              "difficulty is the number of successes needed on 2d20 against the "
              "chosen skill (attribute + expertise; dice within focus generate an "
              "extra success). One to three Life points reduce the difficulty by "
              "one each, spent before rolling. If you fail the test, you enter a "
              "Primary Career instead.")

    def _options(self, character) -> list[dict]:
        out = []
        faction_key = (character.faction or "").lower()
        for c in tables.iconic_careers():
            if c.get("heretic_entry") and heretic.is_heretic(character):
                # a Heretic enters the cult's own Iconic Careers instead
                continue
            prereqs = c["prerequisites"]
            faction_prereqs = c.get(f"{faction_key}_prerequisites") if faction_key else None
            if faction_prereqs:
                prereqs = faction_prereqs
            if all(prereq_met(character, p) for p in prereqs):
                note = f"Difficulty {c['difficulty']}"
                if c.get("difficulty_choice"):
                    note = (f"Difficulty {c['difficulty_choice'][0]}"
                            f"-{c['difficulty_choice'][-1]} (your choice)")
                if character.free and c.get("heretic_entry"):
                    # no entry test in the free method, so the patron is
                    # chosen with the career itself
                    for cult in tables.heretic_cults():
                        out.append({"id": f"{c['career']}|{cult['apostle']}",
                                    "label": f"{c['career']} (patron: "
                                             f"{cult['apostle']})",
                                    "lp": 0, "action": "pick",
                                    "note": note})
                    continue
                out.append({"id": c["career"], "label": c["career"],
                            "lp": 0, "action": "pick",
                            "note": note})
        return out

    def _pick(self, character, option_id: str):
        career_name, _, patron = option_id.partition("|")
        c = next((x for x in tables.iconic_careers()
                  if x["career"] == career_name), None)
        if c is None:
            raise DecisionError(f"Unknown iconic career: {option_id}")
        if c.get("heretic_entry") and heretic.is_heretic(character):
            raise DecisionError("Already a Heretic; enter the cult's own "
                                "Iconic Careers instead")
        if character.free:
            # the free method bypasses the entry test: the career is
            # granted once its prerequisites are met (checked in _options),
            # and its career event is picked from the table next. With no
            # test, the highest offered difficulty is the rational choice
            # (it grants the most Gifts/talents), so it is recorded here.
            if c.get("heretic_entry"):
                if heretic.cult_of(patron) is None:
                    raise DecisionError(f"Unknown Dark Apostle: {patron}")
            elif patron:
                raise DecisionError(f"Unknown iconic career: {option_id}")
            self.result = {"career": c["career"], "data": c,
                           "stage": "event", "age_years": d6() + 1,
                           "free_difficulty": max(
                               c.get("difficulty_choice")
                               or [c["difficulty"]])}
            if c.get("heretic_entry"):
                self.result["patron"] = patron
            return
        if patron:
            raise DecisionError(f"Unknown iconic career: {option_id}")
        self.result = {"career": c["career"], "data": c, "stage": "test"}

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        if self.pending_pick(character):
            # the career event is being picked; the form follows it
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
            highest = max(data.get("difficulty_choice") or [data["difficulty"]])
            specs.append({"name": "lp_reduce",
                          "label": "Life points to reduce the difficulty "
                                   f"(you have {character.life_points - self.pending_lp})",
                          "kind": "number", "count": 1, "min": 0,
                          "max": min(3, character.life_points - self.pending_lp,
                                     highest - 1)})
            if character.faction == "Bauhaus" and character.bauhaus.promotions > 0:
                specs.append({"name": "promotions_spent",
                              "label": "Promotions to add extra test dice "
                                       f"(you have {character.bauhaus.promotions})",
                              "kind": "number", "count": 1, "min": 0,
                              "max": character.bauhaus.promotions})
            if data.get("heretic_entry"):
                # the core book's Heretic career: the patron Apostle is
                # chosen on entering and determines the available Gifts
                specs.append({"name": "patron",
                              "label": "Patron Apostle (determines your Dark "
                                       "Gifts and Bleed effects)",
                              "kind": "select", "count": 1,
                              "options": [c["apostle"]
                                          for c in tables.heretic_cults()]})
            return specs
        return self.choices_after_test(character)

    def run_test(self, character, choices: dict) -> dict:
        """Take the entry test: 2d20 against attribute + expertise, extra dice
        for Bauhaus Promotions; the difficulty is reduced by Life points."""
        if character.free:
            raise DecisionError("The free method grants iconic careers "
                                "without an entry test.")
        if not self.result or self.result.get("stage") != "test":
            raise DecisionError("Nothing to test")
        data = self.result["data"]
        skill = self._choice(choices, "test_skill",
                             {"options": data["mandatory skills"]})
        if data.get("heretic_entry"):
            # recorded in the result so the post-test Gift menu and the
            # replay both know the patron
            self.result["patron"] = self._choice(
                choices, "patron",
                {"options": [c["apostle"] for c in tables.heretic_cults()]})
        base_difficulty = self._chosen_difficulty(data, choices)
        lp_reduce = self._life_points_spent(character, base_difficulty, choices)
        self.pending_lp += lp_reduce
        promotions_spent = self._promotions_spent(character, choices)

        test = self._roll_test(character, skill, base_difficulty, lp_reduce,
                              promotions_spent)
        self.result["stage"] = "tested"
        self.result["test"] = test
        if test["passed"]:
            self._roll_career_event(character)
        return test

    def _chosen_difficulty(self, data: dict, choices: dict) -> int:
        base_difficulty = data["difficulty"]
        if not data.get("difficulty_choice"):
            return base_difficulty
        raw = choices.get("difficulty_choice")
        if raw in (None, ""):
            raise DecisionError("Missing choice: difficulty_choice")
        if int(raw) not in data["difficulty_choice"]:
            raise DecisionError(f"Invalid difficulty: {raw}")
        return int(raw)

    def _life_points_spent(self, character, base_difficulty: int,
                           choices: dict) -> int:
        """Life points reduce the difficulty by one each (at most three)."""
        try:
            requested = int(choices.get("lp_reduce", 0) or 0)
        except (TypeError, ValueError):
            requested = 0
        return max(0, min(requested, 3, base_difficulty - 1,
                          character.life_points - self.pending_lp))

    @staticmethod
    def _promotions_spent(character, choices: dict) -> int:
        """Bauhaus Promotions buy extra entry-test dice, one each."""
        if character.faction != "Bauhaus":
            return 0
        try:
            requested = int(choices.get("promotions_spent", 0) or 0)
        except (TypeError, ValueError):
            requested = 0
        return max(0, min(requested, character.bauhaus.promotions))

    @staticmethod
    def _roll_test(character, skill: str, base_difficulty: int,
                   lp_reduce: int, promotions_spent: int) -> dict:
        skill_obj = character.skill(skill)
        attribute = next(s["attribute"] for s in tables.skills()
                         if s["skill"] == skill)
        tn = character.attr(attribute) + skill_obj.expertise
        difficulty = max(0, base_difficulty - lp_reduce)
        dice = [d20(), d20()] + [d20() for _ in range(promotions_spent)]
        successes = (sum(1 for d in dice if d <= tn)
                     + sum(1 for d in dice if skill_obj.focus and d <= skill_obj.focus))
        return {"skill": skill, "attribute": attribute, "lp_reduce": lp_reduce,
                "tn": tn, "difficulty": difficulty,
                "base_difficulty": base_difficulty,
                "promotions_spent": promotions_spent,
                "dice": dice,
                "successes": successes, "passed": successes >= difficulty}

    def _roll_career_event(self, character):
        """The career event of a passed entry test (pre-resolved for replay)."""
        self.result["age_years"] = d6() + 1
        self.result.update(
            CareerRoller.event_for(character, self.result, d20() + d20()))

    # -- the free method: no entry test, the career event is picked --------

    pending_prompt = "Choose a career event"

    def pending_pick(self, character) -> bool:
        return bool(character.free and self.result
                    and self.result.get("stage") == "event")

    def pending_options(self, character) -> list[dict]:
        return career_event_options(character)

    def pick_pending(self, character, option_id: str):
        pick_career_event(self.result, character, option_id)

    def rerolls(self, character) -> list[dict]:
        if character.free and self.result and not self.pending_pick(character):
            return [{"id": "event",
                     "label": "Choose a different career event", "lp": 0}]
        return []

    def reroll(self, character, reroll_id: str):
        if character.free and reroll_id == "event" and self.result:
            # re-open the event pick instead of rolling a new event
            self.result["stage"] = "event"
            return
        raise DecisionError("Nothing to re-roll")

    def _base_difficulty(self) -> int:
        """The difficulty that grants Gifts/talents: recorded in the test,
        or at pick time in the free method (which bypasses the test)."""
        return (self.result.get("free_difficulty")
                or self.result.get("test", {}).get("base_difficulty", 1))

    def choices_after_test(self, character) -> list[dict]:
        if not self.result:
            return []
        if not character.free and not self.result.get("test", {}).get("passed"):
            return []
        data = self.result["data"]
        elective = {"name": "elective_skills",
                    "label": "Elective skills (2 ranks each): choose two",
                    "kind": "multi", "count": 2,
                    "options": data["elective skills"]}
        patron = self.result.get("patron")
        if data.get("heretic_entry") and patron:
            # the new Heretic keeps the cult's extra Elective option, as on
            # a cult join (Dark Soul)
            cult = heretic.cult_of(patron)
            if cult:
                elective = heretic.widen(elective, cult)
        specs = [elective]

        if data.get("heretic_entry"):
            # the core book's Heretic career (p. 58): Dark Gifts instead of
            # talents, as many as the chosen difficulty
            n_gifts = self._base_difficulty()
            specs.append({"name": "iconic_gifts",
                          "label": f"Dark Gifts instead of talents — from the "
                                   f"Dark Symmetry or {patron}'s Pattern "
                                   f"(choose {n_gifts})",
                          "kind": "multi", "count": n_gifts,
                          "options": (tables.dark_gifts()
                                      + tables.dark_gift_pattern(patron))})
        else:
            talent_text = talents.as_text(data["talents"])
            award_skills = sorted(s for s in tables.skill_names()
                                  if s in talent_text)
            if not award_skills:
                award_skills = data["mandatory skills"] + data["elective skills"]
            eligible = self._talent_options(character, award_skills)
            if career_locks_aspect(data):
                # the Aspect is chosen in this same form; its talents become
                # available from the next step onward, once the lock and the
                # choice are applied
                aspect_names = set(talents.all_aspect_talent_names())
                eligible = [t for t in eligible if t not in aspect_names]
            n_awards = talents.talent_awards(data["talents"])
            if data.get("talents_from_difficulty"):
                n_awards = self._base_difficulty()
            if n_awards > 0 and eligible:
                specs.append({"name": "talents", "label": "Select talents",
                              "kind": "multi", "count": min(n_awards, len(eligible)),
                              "options": eligible})

        if data.get("granted_dark_gift_pattern") and heretic.is_heretic(character):
            # a cult Iconic Career grants a Dark Gift of its Apostle's
            # Pattern; the player names which one
            apostle = data["granted_dark_gift_pattern"]
            specs.append({"name": "pattern_gift",
                          "label": f"Dark Gift from the Pattern of {apostle}",
                          "kind": "select", "count": 1,
                          "options": tables.dark_gift_pattern(apostle)})

        if data.get("may_study_art"):
            specs.append({"name": "study_art",
                          "label": "Study the Art: exchange one career talent "
                                   "for Mystic (+2 years to this career)",
                          "kind": "select", "count": 1, "options": ["no", "yes"]})

        if career_locks_aspect(data):
            # a Mortificator or Inquisitor must pick a single Aspect now;
            # note_iconic_career sets the lock in apply(), so the spec is
            # built from the career data rather than the state flag
            specs.append({"name": "art_aspect",
                          "label": "Aspect of the Art (locked to this one "
                                   "from now on)",
                          "kind": "select", "count": 1,
                          "options": tables.aspect_names()})

        # no Signature Skill benefit on the 3rd/4th career (core p. 50,
        # clarified by the errata on p. 57), as for Primary Careers
        if len(character.careers) < 2 and \
                len(character.signature_skills()) < Character.MAX_SIGNATURE_SKILLS:
            sig_options = [s for s in data.get("signature skill", [])
                           if character.skill(s).expertise >= 1
                           and not character.skill(s).signature]
            if sig_options:
                specs.append({"name": "signature_skill",
                              "label": "Signature Skill (gains two further ranks)",
                              "kind": "select", "count": 1, "options": sig_options})
        return specs

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        result = data["result"]
        choices = data.get("choices", {})
        if not character.free and not result.get("test", {}).get("passed"):
            raise DecisionError("Entry test not passed")
        career = result["data"]
        specs = {s["name"]: s for s in self.choices_after_test(character)}

        self._apply_entry_costs(character, career, result)
        self._apply_training(character, career, choices, specs)
        if career.get("heretic_entry"):
            # the core book's Heretic career converts the character and
            # grants Dark Gifts instead of talents (p. 58)
            heretic.enter_iconic(character, result.get("patron"),
                                 self._multi(choices, specs["iconic_gifts"]))
        if career.get("granted_dark_gift_pattern") and heretic.is_heretic(character):
            gift = self._choice(choices, "pattern_gift", specs["pattern_gift"])
            character.heretic.gain_gift(gift)
            character.log(f"{career['career']}: Dark Gift from the Pattern of "
                          f"{career['granted_dark_gift_pattern']} — {gift}")
        self._apply_benefits(character, career)
        self._apply_career_record(character, career, result)
        self._apply_event(character, career, result)
        note_iconic_career(character, career)
        apply_aspect_choice(character, choices, specs.get("art_aspect"))

    @staticmethod
    def _apply_entry_costs(character, career: dict, result: dict):
        """What the entry itself cost: Promotions and extra Bauhaus kit."""
        test = result.get("test") or {}
        if character.faction == "Bauhaus" and test.get("promotions_spent"):
            character.bauhaus.promotions -= test["promotions_spent"]
            character.log(f"Spent {test['promotions_spent']} Promotion(s) on "
                          f"extra entry-test dice "
                          f"(now {character.bauhaus.promotions})")
        if character.faction == "Bauhaus" and career.get("bauhaus_extra_equipment"):
            for item in career["bauhaus_extra_equipment"]:
                character.add_equipment(item)
            character.log(f"{career['career']}: extra equipment — "
                          f"{', '.join(career['bauhaus_extra_equipment'])}")

    def _apply_training(self, character, career: dict, choices: dict,
                        specs: dict):
        """Two ranks in each mandatory skill and in the two electives."""
        for skill in career["mandatory skills"]:
            character.train_skill(skill, 2)
        for skill in self._multi(choices, specs["elective_skills"]):
            character.train_skill(skill, 2)
        self._apply_talents(character, career, choices, specs)

    def _apply_talents(self, character, career: dict, choices: dict,
                       specs: dict):
        if "talents" in specs:
            awards = self._multi(choices, specs["talents"])
            if career.get("may_study_art") and choices.get("study_art") == "yes":
                awards = awards[:-1]  # one talent exchanged for the Mystic talent
            for talent in awards:
                talents.gain(character, talent)
        elif (talents.talent_awards(career["talents"]) == 0
              and not career.get("heretic_entry")):
            character.log(f"{career['career']}: {career['talents']} "
                          "(GM adjudicated)")
        if career.get("may_study_art") and choices.get("study_art") == "yes":
            talents.gain(character, "Mystic")
            character.age += 2
            character.log(f"{career['career']}: studied the Art — Mystic talent "
                          "gained, +2 years in this career")
        if career.get("granted_talent"):
            talents.gain(character, career["granted_talent"])
        if "signature_skill" in specs:
            skill = self._choice(choices, "signature_skill",
                                 specs["signature_skill"])
            character.skill(skill).signature = True
            character.train_skill(skill, 2)

    @staticmethod
    def _apply_benefits(character, career: dict):
        """Equipment, Earnings Rating, Fame and record effects."""
        equipment = career.get("equipment") or []
        if isinstance(equipment, str):
            equipment = [equipment]
        for item in equipment:
            character.add_equipment(item)
        if career.get("earnings") is not None:
            character.earnings_floor(career["earnings"])
        if career.get("earnings_cap") is not None:
            character.cap_earnings(career["earnings_cap"])
        if career.get("fame"):
            character.capitol.add_fame(career["fame"])
        if career.get("expunge_criminal_record"):
            character.capitol.expunge_criminal_record()
        if character.faction == "Whitestar":
            # moving into an Iconic Career earns one Federation Commendation
            character.whitestar.add_commendations(
                1, f"moved into the Iconic Career {career['career']}")
        if career.get("corruption_soak"):
            character.capitol.corruption_soak_delta += \
                career["corruption_soak"]
            character.log(f"Corruption Soak "
                          f"{career['corruption_soak']:+d}")

    @staticmethod
    def _apply_career_record(character, career: dict, result: dict):
        character.iconic_career = career["career"]
        if career.get("affiliation"):
            character.adopt_affiliation(career["affiliation"])
        character.careers.append(career["career"])
        if career.get("age_override"):
            character.age += career["age_override"]
            character.log(f"{career['career']}: age increases by "
                          f"{career['age_override']} years instead of "
                          f"{result['age_years']}")
        else:
            character.age += result["age_years"]
        if career.get("special"):
            character.log(f"{career['career']}: {career['special']}")
        test = result.get("test")
        if test:
            character.log(f"Iconic career: {career['career']} (entry test: "
                          f"{test['skill']} TN {test['tn']} vs "
                          f"D{test['difficulty']}, rolled {test['dice']}, "
                          f"{test['successes']} successes)")
        else:
            # the free method bypasses the entry test
            character.log(f"Iconic career: {career['career']} "
                          "(free method: no entry test)")
        character.log(f"Career event ({result['event_roll']}): {result['event']}. "
                      f"{result['event_effects']}")

    @staticmethod
    def _apply_event(character, career: dict, result: dict):
        apply_persecution(character, result, "persecution_roll")
        apply_event_mech(character, result.get("event_mech") or {})
        if career.get("persecuted"):
            character.mishima.add_persecution(
                f"The iconic career '{career['career']}' is persecuted")
        if career.get("school"):
            character.mishima.martial_arts_school = career["school"]
        heretic.iconic_overlay(character, career, result)
