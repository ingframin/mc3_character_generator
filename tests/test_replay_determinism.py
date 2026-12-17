"""Tests for the Dark Gift menus.

The Dark Gift a Heretic names is picked from a menu whose options come
from the gift tables (core rulebook ch. 16 and Dark Soul ch. 06), so a
recorded choice validates on replay whatever the live session read.

Run from the repository root with the project virtualenv:

    .venv\\Scripts\\python -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from data_model import Character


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
