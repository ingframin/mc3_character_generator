"""Regression tests for replay determinism.

The archive rebuilds a character by replaying its recorded history onto a
fresh Character (Lifepath.from_dict), so a record must apply to the same
result no matter what the live session read in between. These tests pin the
two rules that broken that invariant:

- reading a skill (Character.skill) must not create an entry — page renders
  and prerequisite checks read skills constantly, and entries created by
  reads made spec options depend on read history;
- a Decision 8 record whose Life-point skill conversions name a skill the
  character did not have yet must apply and re-apply identically (the book
  allows converting a Life point to a new skill).

Run from the repository root with the project virtualenv:

    .venv\\Scripts\\python -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from data_model import Character
from decisions.d8_final_customisation import D8FinalCustomisation
from errors import DecisionError


class TestSkillReadsArePure(unittest.TestCase):
    def test_reading_an_untrained_skill_creates_no_entry(self):
        ch = Character(5)
        ch.skill("Ranged Weapons")
        self.assertNotIn("Ranged Weapons", ch.skills)
        self.assertEqual(ch.skill("Ranged Weapons").expertise, 0)

    def test_reading_an_unknown_skill_is_refused(self):
        ch = Character(5)
        with self.assertRaises(DecisionError):
            ch.skill("Not A Skill")

    def test_training_stores_the_entry(self):
        ch = Character(5)
        ch.train_skill("Ranged Weapons", 1)
        self.assertEqual(ch.skills["Ranged Weapons"].expertise, 1)
        ch.bump_skill_from_zero("Mysticism", "F")
        self.assertEqual(ch.skills["Mysticism"].focus, 1)

    def test_computing_choices_does_not_mutate_the_character(self):
        # the Bauhaus Promotion specs read every skill; that must not add
        # entries (it used to, making the lp_skills options depend on how
        # often the page had been rendered)
        ch = Character(12)
        ch.faction = "Bauhaus"
        ch.bauhaus.promotions = 3
        dec = D8FinalCustomisation()
        before = set(ch.skills)
        dec.choices(ch)
        dec.choices(ch)
        self.assertEqual(set(ch.skills), before)


class TestD8RecordReplays(unittest.TestCase):
    """A d8 input must apply to the same result on a fresh character —
    that is exactly what the archive's replay does."""

    def _d8_input(self, ch: Character) -> dict:
        dec = D8FinalCustomisation()
        specs = {s["name"]: s for s in dec.choices(ch)}
        choices = {
            "attr_mode": "one attribute +2",
            "attr_one": "Strength",
            "skill_1": "Gunnery", "skill_1_target": "Expertise",
            "skill_2": "Resistance", "skill_2_target": "Focus",
            # a skill the character does not have: the book allows converting
            # a Life point to a new skill
            "lp_skills": ["Ranged Weapons"],
            "character_name": "Test", "traits": "",
        }
        if specs["talent"]["options"]:
            choices["talent"] = specs["talent"]["options"][0]
        return {"result": {}, "choices": choices, "lp_spent": 0}

    def test_lp_conversion_of_a_new_skill_applies_and_replays(self):
        data = None
        results = []
        for _ in range(2):  # live apply, then the replay onto a fresh character
            ch = Character(12)
            ch.train_skill("Stealth", 1)
            if data is None:
                data = self._d8_input(ch)
            D8FinalCustomisation().apply(ch, data)
            results.append(ch.to_dict())
        self.assertEqual(results[0]["skills"], results[1]["skills"])
        self.assertEqual(results[0]["skills"]["Ranged Weapons"]["expertise"], 1)


class TestPointBuyD8Note(unittest.TestCase):
    """Point buy has no Life-point conversions at Decision 8: the step
    offers an informational "note" spec instead, which is never an answer."""

    def test_point_buy_offers_a_note_spec_not_conversion_fields(self):
        ch = Character(12, point_buy=True)
        specs = {s["name"]: s for s in D8FinalCustomisation().choices(ch)}
        self.assertEqual(specs["lp_note"]["kind"], "note")
        self.assertIn("leftover Life points are lost",
                      specs["lp_note"]["label"])
        for name in ("lp_cp", "lp_assets", "lp_skills"):
            self.assertNotIn(name, specs)

    def test_standard_method_offers_conversions_and_no_note(self):
        ch = Character(5)
        specs = {s["name"]: s for s in D8FinalCustomisation().choices(ch)}
        self.assertNotIn("lp_note", specs)
        for name in ("lp_cp", "lp_assets", "lp_skills"):
            self.assertIn(name, specs)

    def test_apply_ignores_a_stray_note_answer_and_converts_nothing(self):
        ch = Character(12, point_buy=True)
        data = {"result": {}, "lp_spent": 0, "choices": {
            "attr_mode": "one attribute +2",
            "attr_one": "Strength",
            "skill_1": "Gunnery", "skill_1_target": "Expertise",
            "skill_2": "Resistance", "skill_2_target": "Focus",
            "character_name": "Test", "traits": "",
            # a hand-crafted post: the note is not an answer and must be
            # ignored, and no Life point may be converted in point buy
            "lp_note": "typed nonsense",
            "lp_cp": "2", "lp_assets": "5", "lp_skills": ["Stealth"],
        }}
        D8FinalCustomisation().apply(ch, data)
        self.assertEqual(ch.life_points, 12)  # nothing converted or spent
        self.assertEqual(ch.chronicle_points, 2)  # only the flat grant
        self.assertNotIn("Stealth", ch.skills)
        self.assertEqual(ch.asset_notes, [])


class TestHereticGiftMenus(unittest.TestCase):
    """The Dark Gift picks are menus whose options come from the tables, so
    a recorded choice validates on replay whatever the live session read."""

    def test_talent_trade_offers_general_list_and_patron_pattern(self):
        import tables
        from decisions import heretic

        ch = Character(5)
        heretic.enter(ch, "Ilian", "Dark Curse")
        spec = heretic.gift_specs(ch, {"talent_traded": True})[0]
        self.assertEqual(spec["kind"], "select")
        self.assertEqual(spec["options"][:len(tables.dark_gifts())],
                         tables.dark_gifts())
        self.assertIn("Call the Wild Hunt", spec["options"])   # Ilian pattern
        self.assertNotIn("Blood Boil", spec["options"])        # Demnogonis

    def test_talent_trade_choice_applies_and_replays(self):
        from decisions import heretic

        results = []
        for _ in range(2):  # live apply, then the replay onto a fresh character
            ch = Character(5)
            heretic.enter(ch, "Semai", "Dark Curse")
            heretic.apply_overlay(ch, {"talent_traded": True},
                                  {"talent_gift": "Well of Despair"})
            results.append(ch.to_dict())
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]["gifts"], ["Dark Curse", "Well of Despair"])


if __name__ == "__main__":
    unittest.main()
