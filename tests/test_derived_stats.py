"""The sheet-time derived statistics.

`derive()` is the only place the character sheet's damage bonuses, wound
track, Influence and asset total are computed. The faction modifiers
(Mishima's wound-row shift and Mental Wounds, Capitol's per-row wound deltas)
are applied here, and the wound track may never go below zero.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
from data_model import Character
from derived_stats import WOUND_ROWS, derive


def character_with(**attributes) -> Character:
    character = Character()
    character.attributes.update(attributes)
    return character


class TestDerivedSheet(unittest.TestCase):
    def test_the_sheet_has_exactly_the_documented_keys(self):
        self.assertEqual(
            set(derive(Character())),
            {"ranged_bonus", "close_combat_bonus", "influence",
             "mental_wounds", "wounds", "assets", "fame", "criminal_record",
             "corruption_soak_delta"})

    def test_the_wound_track_has_every_row(self):
        self.assertEqual(set(derive(Character())["wounds"]), set(WOUND_ROWS))

    def test_damage_bonuses_follow_their_attribute(self):
        character = character_with(Awareness=8, Strength=4, Personality=6)
        derived = derive(character)
        self.assertEqual(derived["ranged_bonus"],
                         tables.damage_bonus_for(8))
        self.assertEqual(derived["close_combat_bonus"],
                         tables.damage_bonus_for(4))
        self.assertEqual(derived["influence"],
                         tables.damage_bonus_for(6))

    def test_a_better_attribute_never_lowers_a_damage_bonus(self):
        low = derive(character_with(Strength=2))["close_combat_bonus"]
        high = derive(character_with(Strength=10))["close_combat_bonus"]
        self.assertGreaterEqual(high, low)

    def test_wounds_come_from_physique_plus_strength(self):
        character = character_with(Physique=5, Strength=6)
        expected = tables.wounds_for(11)
        self.assertEqual(derive(character)["wounds"],
                         {row: expected[row] for row in WOUND_ROWS})

    def test_the_mishima_row_shift_moves_the_wound_lookup(self):
        character = character_with(Physique=5, Strength=6)
        character.mishima.wounds_row_shift = 2
        self.assertEqual(derive(character)["wounds"],
                         {row: tables.wounds_for(13)[row] for row in WOUND_ROWS})

    def test_capitol_wound_deltas_are_added_per_row(self):
        character = character_with(Physique=5, Strength=6)
        baseline = derive(character)["wounds"]
        character.capitol.shift_wounds("torso", 2)
        derived = derive(character)["wounds"]
        self.assertEqual(derived["torso"], baseline["torso"] + 2)
        self.assertEqual(derived["head"], baseline["head"])

    def test_a_wound_row_never_goes_below_zero(self):
        character = character_with(Physique=1, Strength=1)
        for row in WOUND_ROWS:
            character.capitol.shift_wounds(row, -99)
        self.assertEqual(set(derive(character)["wounds"].values()), {0})

    def test_mental_wounds_are_the_attribute_plus_the_mishima_bonus(self):
        character = character_with(**{"Mental Strength": 7})
        self.assertEqual(derive(character)["mental_wounds"], 7)
        character.mishima.bonus_mental_wounds = 2
        self.assertEqual(derive(character)["mental_wounds"], 9)

    def test_assets_are_personality_plus_the_asset_notes(self):
        character = character_with(Personality=6)
        self.assertEqual(derive(character)["assets"], 6)
        character.add_assets("a flat")
        character.add_assets("a car")
        self.assertEqual(derive(character)["assets"], 8)

    def test_fame_and_the_criminal_record_come_from_the_capitol_state(self):
        character = Character()
        character.capitol.add_fame(3)
        character.capitol.gain_criminal_record()
        derived = derive(character)
        self.assertEqual(derived["fame"], 0)  # the record wiped it
        self.assertTrue(derived["criminal_record"])

    def test_the_corruption_soak_delta_is_passed_through(self):
        character = Character()
        character.capitol.corruption_soak_delta = -2
        self.assertEqual(derive(character)["corruption_soak_delta"], -2)

    def test_deriving_does_not_change_the_character(self):
        character = character_with(Strength=5)
        before = (dict(character.attributes), character.capitol.wounds_delta,
                  list(character.asset_notes), character.capitol.fame)
        derive(character)
        self.assertEqual(
            (character.attributes, character.capitol.wounds_delta,
             character.asset_notes, character.capitol.fame),
            (before[0], before[1], before[2], before[3]))

    def test_deriving_twice_gives_the_same_sheet(self):
        character = character_with(Physique=6, Strength=6, Awareness=5)
        character.capitol.shift_wounds("legs", 1)
        character.mishima.bonus_mental_wounds = 1
        self.assertEqual(derive(character), derive(character))


if __name__ == "__main__":
    unittest.main()
