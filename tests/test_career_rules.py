"""Career history: what counts as the character's current Primary Career.

Two factions lock a career phase to "your current career" and each used to keep
its own walk back through the career list. `last_primary()` is now the one
rule: skip the iconic career and the names the faction records as non-careers
(unemployment, Pilgrim years). These tests pin it and the Bauhaus lock built on
it, plus the Whitestar phase that reads the same list.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
from data_model import Character
from decisions.career_rules import (LIFELONG_EMPLOYMENT_ERROR,
                                    BauhausEmployment, last_primary)
from decisions.career_whitestar import D6WhitestarCareer
from errors import DecisionError


def character_with(careers: list[str], faction: str = "Bauhaus",
                   iconic: str | None = None) -> Character:
    character = Character()
    character.faction = faction
    character.careers = list(careers)
    character.iconic_career = iconic
    return character


class TestLastPrimary(unittest.TestCase):
    def test_no_careers_is_nothing(self):
        self.assertIsNone(last_primary(Character()))

    def test_the_most_recent_career_is_used(self):
        character = character_with(["Soldier", "Officer"])
        self.assertEqual(last_primary(character), "Officer")

    def test_unemployment_is_skipped_by_default(self):
        character = character_with(["Soldier", "Unemployed"])
        self.assertEqual(last_primary(character), "Soldier")

    def test_the_iconic_career_is_always_skipped(self):
        character = character_with(["Soldier", "Bone Hussar"], iconic="Bone Hussar")
        self.assertEqual(last_primary(character), "Soldier")

    def test_a_faction_supplies_its_own_skipped_names(self):
        character = character_with(["Soldier", "Pilgrim"])
        self.assertEqual(last_primary(character), "Pilgrim")
        self.assertEqual(last_primary(character, {"Pilgrim"}), "Soldier")

    def test_a_history_of_nothing_but_skipped_names_is_nothing(self):
        character = character_with(["Unemployed", "Unemployed"])
        self.assertIsNone(last_primary(character))

    def test_an_iconic_career_alone_is_nothing(self):
        character = character_with(["Bone Hussar"], iconic="Bone Hussar")
        self.assertIsNone(last_primary(character))

    def test_a_repeated_career_reads_as_itself(self):
        character = character_with(["Soldier", "Unemployed", "Soldier"])
        self.assertEqual(last_primary(character), "Soldier")


class TestBauhausEmployment(unittest.TestCase):
    def test_the_bauhaus_unemployment_entries_are_skipped(self):
        variants = list(tables.unemployment_bauhaus()["variants"])
        self.assertTrue(variants)
        character = character_with(["Soldier", variants[0]])
        self.assertEqual(BauhausEmployment.prev_career(character), "Soldier")

    def test_a_pilgrim_year_is_skipped(self):
        character = character_with(["Soldier", "Pilgrim"])
        self.assertEqual(BauhausEmployment.prev_career(character), "Soldier")

    def test_a_character_with_no_history_is_not_locked(self):
        character = character_with([])
        self.assertIsNone(BauhausEmployment.prev_career(character))
        self.assertFalse(BauhausEmployment.locked(character))

    def test_another_faction_is_never_locked(self):
        character = character_with(["Soldier"], faction="Capitol")
        self.assertFalse(BauhausEmployment.locked(character))

    def test_a_bauhauser_is_locked_to_his_career(self):
        character = character_with(["Soldier"])
        self.assertTrue(BauhausEmployment.locked(character))

    def test_a_fired_career_does_not_lock(self):
        character = character_with(["Soldier"])
        character.bauhaus.fired_careers.append("Soldier")
        self.assertFalse(BauhausEmployment.locked(character))

    def test_rejecting_a_locked_character_uses_the_lifelong_message(self):
        character = character_with(["Soldier"])
        with self.assertRaises(DecisionError) as caught:
            BauhausEmployment.reject_if_locked(character)
        self.assertEqual(str(caught.exception), LIFELONG_EMPLOYMENT_ERROR)

    def test_an_unlocked_character_passes_the_check(self):
        character = character_with(["Soldier"], faction="Capitol")
        BauhausEmployment.reject_if_locked(character)

    def test_any_unemployment_in_the_history_is_reported(self):
        self.assertFalse(BauhausEmployment.had_unemployment(
            character_with(["Soldier"])))
        self.assertTrue(BauhausEmployment.had_unemployment(
            character_with(["Soldier", "Unemployed"])))
        variant = list(tables.unemployment_bauhaus()["variants"])[0]
        self.assertTrue(BauhausEmployment.had_unemployment(
            character_with(["Soldier", variant])))


class TestWhitestarPhase(unittest.TestCase):
    def test_the_first_phase_offers_the_column_a_careers(self):
        character = character_with([], faction="Whitestar")
        names = D6WhitestarCareer(1)._unemployment_alternatives(character)
        self.assertIn("Preservation (Military)", names)

    def test_a_later_phase_offers_the_previous_primary_career(self):
        character = character_with(["Organisation", "Unemployed"],
                                   faction="Whitestar")
        names = D6WhitestarCareer(2)._unemployment_alternatives(character)
        self.assertIn("Organisation", names)

    def test_the_iconic_career_is_not_offered_back(self):
        character = character_with(["Organisation", "Bone Hussar"],
                                   faction="Whitestar", iconic="Bone Hussar")
        names = D6WhitestarCareer(2)._unemployment_alternatives(character)
        self.assertNotIn("Bone Hussar", names)
        self.assertIn("Organisation", names)


if __name__ == "__main__":
    unittest.main()
