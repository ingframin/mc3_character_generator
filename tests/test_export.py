"""The character export: one key per state field, and no state may be lost.

`Character.to_dict()` used to flatten nine state dicts into one namespace, so
`criminal_record` (Capitol, Imperial) and `rank` (Brotherhood, Heretic)
overwrote each other and the archive/export silently recorded only the last
one. These tests pin the two survivors and the general contract.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from data_model import Character
from faction_state import STATE_CLASSES, export_state


class TestCharacterExport(unittest.TestCase):
    def setUp(self):
        self.character = Character()

    def test_every_state_field_is_exported_once(self):
        exported = self.character.to_dict()
        states = [value for value in vars(self.character).values()
                  if isinstance(value, STATE_CLASSES)]
        self.assertEqual(len(states), len(STATE_CLASSES))
        for state in states:
            for key in export_state(state):
                self.assertIn(key, exported)

    def test_both_criminal_records_survive(self):
        self.character.capitol.gain_criminal_record()
        self.character.imperial.add_criminal_record()
        exported = self.character.to_dict()
        self.assertTrue(exported["criminal_record"])
        self.assertTrue(exported["imperial_criminal_record"])

    def test_both_ranks_survive(self):
        self.character.brotherhood.rank = "Apprentice"
        self.character.heretic.rank = 2
        exported = self.character.to_dict()
        self.assertEqual(exported["rank"], "Apprentice")
        self.assertEqual(exported["heretic_rank"], 2)

    def test_clan_is_exported_next_to_the_imperial_copy(self):
        self.character.imperial.set_clan("Von Hölle", "House", True)
        exported = self.character.to_dict()
        self.assertEqual(exported["clan"], "Von Hölle")
        self.assertEqual(exported["imperial_clan"], "Von Hölle")
        self.assertEqual(exported["family"], "House")

    def test_journal_is_not_exported(self):
        self.character.mishima.add_persecution("a samurai enemy")
        self.assertTrue(self.character.background)
        exported = self.character.to_dict()
        self.assertNotIn("journal", exported)
        self.assertNotIn("mishima_journal", exported)

    def test_exported_values_are_copies(self):
        self.character.mishima.add_persecution("a samurai enemy")
        exported = export_state(self.character.mishima)
        exported["persecuted_reasons"].append("not saved")
        self.assertEqual(self.character.mishima.persecuted_reasons,
                         ["a samurai enemy"])

    def test_cartel_maintenance_is_derived(self):
        self.character.cartel.add_property(
            {"type": "Hab", "cost": 3, "maintenance": 2})
        self.character.cartel.add_service(
            {"profession": "Guard", "cost": 2, "maintenance": 1})
        self.assertEqual(self.character.to_dict()["cartel_maintenance"], 3)


if __name__ == "__main__":
    unittest.main()
