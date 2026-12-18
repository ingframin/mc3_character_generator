"""The data gateway: file loading, caching and the roll lookups.

`tables.py` is the only module that knows the table files, so every rule in
the engine is one typo away from an empty list or a silently missing row. The
lookups also carry semantics the decisions depend on: a row may cover a list
of rolls, a band table may leave one end open, and a missing row is a rule
error with the table named in it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
from errors import DecisionError


class TestAppDir(unittest.TestCase):
    def test_the_data_folders_live_beside_the_module(self):
        expected = os.path.dirname(os.path.abspath(tables.__file__))
        self.assertEqual(tables.app_dir(), expected)

    def test_the_table_dir_holds_the_json_tables(self):
        self.assertTrue(os.path.isdir(tables.TABLE_DIR))
        self.assertTrue(os.path.isfile(
            os.path.join(tables.TABLE_DIR, "attributes.json")))


class TestCaching(unittest.TestCase):
    def test_a_table_is_loaded_once(self):
        self.assertIs(tables.attributes(), tables.attributes())
        self.assertIs(tables.skills(), tables.skills())

    def test_skill_names_are_cached_and_frozen(self):
        names = tables.skill_names()
        self.assertIsInstance(names, frozenset)
        self.assertIs(names, tables.skill_names())
        self.assertEqual(names, {s["skill"] for s in tables.skills()})

    def test_the_skill_set_cannot_be_edited_by_a_caller(self):
        with self.assertRaises(AttributeError):
            tables.skill_names().add("Not A Skill")

    def test_a_variant_file_is_found_by_faction_name(self):
        self.assertIsNotNone(tables._load_variant("social_status", "Capitol"))
        self.assertIsNotNone(tables._load_variant("social_status", "capitol"))

    def test_a_missing_variant_or_faction_is_none(self):
        self.assertIsNone(tables._load_variant("social_status", "Nowhere"))
        self.assertIsNone(tables._load_variant("social_status", None))
        self.assertIsNone(tables._load_variant("social_status", ""))


class TestLookup(unittest.TestCase):
    def test_a_roll_finds_its_row(self):
        self.assertEqual(tables._lookup(tables.environment(), 3)["roll"], 3)

    def test_a_row_may_cover_a_list_of_rolls(self):
        rows = tables.social_status()
        expected = rows[1]["status"]
        for roll in (3, 4, 5):
            self.assertEqual(tables._lookup(rows, roll)["status"], expected)

    def test_a_missing_roll_names_the_table(self):
        with self.assertRaises(DecisionError) as caught:
            tables._lookup(tables.environment(), 21, "environment")
        self.assertEqual(str(caught.exception),
                         "No environment for roll 21")

    def test_a_band_lookup_covers_its_bounds(self):
        rows = tables.damage_bonus()
        self.assertEqual(tables._bounded_lookup(rows, 9)["bonus"], 1)
        self.assertEqual(tables._bounded_lookup(rows, 10)["bonus"], 2)
        self.assertEqual(tables._bounded_lookup(rows, 11)["bonus"], 2)

    def test_an_open_band_end_matches_everything_beyond_it(self):
        rows = tables.damage_bonus()
        self.assertEqual(tables._bounded_lookup(rows, 0)["bonus"], 0)
        self.assertEqual(tables._bounded_lookup(rows, 16)["bonus"], 5)
        self.assertEqual(tables._bounded_lookup(rows, 99)["bonus"], 5)

    def test_a_value_outside_every_band_is_a_rule_error(self):
        rows = [{"min": 10, "max": 12, "value": "x"}]
        with self.assertRaises(DecisionError):
            tables._bounded_lookup(rows, 5, "thing")
        with self.assertRaises(DecisionError):
            tables._bounded_lookup(rows, 13, "thing")


class TestRollRows(unittest.TestCase):
    """One implementation of "a row's roll may be a single value or a list"."""

    ROWS = [{"roll": 1, "name": "one"},
            {"roll": [2, 3], "name": "two-or-three"},
            {"roll": 6, "name": "six"}]

    def test_a_single_roll_covers_only_itself(self):
        self.assertTrue(tables.covers_roll({"roll": 4}, 4))
        self.assertFalse(tables.covers_roll({"roll": 4}, 5))

    def test_a_list_roll_covers_each_of_its_values(self):
        row = {"roll": [2, 3]}
        self.assertTrue(tables.covers_roll(row, 2))
        self.assertTrue(tables.covers_roll(row, 3))
        self.assertFalse(tables.covers_roll(row, 4))

    def test_a_row_without_a_roll_covers_nothing(self):
        self.assertFalse(tables.covers_roll({}, 1))

    def test_find_row_returns_the_matching_row(self):
        self.assertEqual(tables.find_row(self.ROWS, 3)["name"], "two-or-three")

    def test_find_row_returns_none_when_no_row_covers_the_roll(self):
        self.assertIsNone(tables.find_row(self.ROWS, 4))
        self.assertIsNone(tables.find_row([], 1))

    def test_find_row_takes_the_first_match(self):
        rows = [{"roll": [1, 2], "name": "first"}, {"roll": 2, "name": "second"}]
        self.assertEqual(tables.find_row(rows, 2)["name"], "first")


class TestCharacterTables(unittest.TestCase):
    def test_attributes_have_a_name_and_a_start_value(self):
        for attribute in tables.attributes():
            self.assertIsInstance(attribute["name"], str)
            self.assertIsInstance(attribute["value"], int)

    def test_every_skill_belongs_to_an_attribute(self):
        attribute_names = {a["name"] for a in tables.attributes()}
        for skill in tables.skills():
            self.assertIn(skill["attribute"], attribute_names, skill["skill"])

    def test_damage_bonus_grows_with_the_attribute(self):
        bonuses = [tables.damage_bonus_for(value)
                   for value in range(0, 30)]
        self.assertEqual(bonuses, sorted(bonuses))
        self.assertEqual(bonuses[0], 0)

    def test_wounds_grow_with_physique_plus_strength(self):
        heads = [tables.wounds_for(value)["head"] for value in range(0, 40)]
        self.assertEqual(heads, sorted(heads))

    def test_a_wound_row_covers_every_track(self):
        self.assertEqual(set(tables.wounds_for(10)),
                         {"min", "max", "head", "torso", "arms", "legs",
                          "serious", "critical"})


class TestFactionTables(unittest.TestCase):
    def test_factions_can_be_read_by_name(self):
        self.assertEqual(tables.faction_by_name("Capitol")["id"], 5)

    def test_an_unknown_faction_is_a_key_error(self):
        with self.assertRaises(KeyError):
            tables.faction_by_name("Nowhere")

    def test_the_heritage_table_is_the_six_corporations(self):
        heritage = tables.heritage_factions()
        self.assertEqual(len(heritage), 6)
        self.assertTrue(all(f["id"] > 3 for f in heritage))
        self.assertEqual([f["name"] for f in heritage],
                         ["Mishima", "Capitol", "Bauhaus", "Imperial",
                          "Cybertronic", "Whitestar"])

    def test_every_faction_event_roll_names_every_faction(self):
        rows = tables.faction_events()
        for row in rows:
            for faction in tables.heritage_factions():
                self.assertIn(faction["name"], row)

    def test_a_faction_event_is_read_by_roll(self):
        first = tables.faction_events()[0]["Capitol"]
        self.assertEqual(tables.faction_event_for("Capitol", 1), first)

    def test_a_faction_event_roll_past_the_table_is_a_rule_error(self):
        with self.assertRaises(DecisionError):
            tables.faction_event_for("Capitol", 60)


class TestStatusTables(unittest.TestCase):
    def test_a_faction_with_a_variant_table_gets_it(self):
        capitol = tables.status_table("Capitol")
        self.assertIsNot(capitol, tables.social_status())
        self.assertEqual([row["status"] for row in capitol][-1],
                         "Capitalist Class")

    def test_a_faction_without_a_variant_gets_the_core_table(self):
        self.assertIs(tables.status_table("Freelancer"), tables.social_status())
        self.assertIs(tables.status_table(None), tables.social_status())

    def test_the_status_equipment_table_follows_the_same_rule(self):
        self.assertIsNot(tables.status_equipment_table("Capitol"),
                         tables.social_status_equipment())
        self.assertIs(tables.status_equipment_table("Freelancer"),
                      tables.social_status_equipment())

    def test_the_core_status_table_covers_two_dice(self):
        for roll in range(2, 13):
            self.assertTrue(tables._lookup(tables.social_status(), roll))


class TestEducationTables(unittest.TestCase):
    def test_every_column_covers_one_to_six(self):
        for column in ("A", "B", "C"):
            for roll in range(1, 7):
                row = tables.education_for(column, roll)
                self.assertTrue(row["description"], f"{column}{roll}")

    def test_an_unknown_column_is_a_load_error(self):
        with self.assertRaises(FileNotFoundError):
            tables.education("Z")

    def test_an_education_is_found_by_its_block_name(self):
        block = tables.education_by_name("Officer Training")
        self.assertEqual(block["description"], "Officer Training")

    def test_the_faction_abbreviations_resolve_to_the_core_blocks(self):
        aliases = {
            "Officer Trained": "Officer Training",
            "Post Graduate Technical": "Post Graduate Technical/Scientific",
            "Post Graduate Scientific": "Post Graduate Technical/Scientific",
            "Managerial Experience": "Management Experience",
        }
        for alias, core in aliases.items():
            self.assertEqual(tables.education_by_name(alias)["description"],
                             core, alias)

    def test_an_unknown_education_is_none(self):
        self.assertIsNone(tables.education_by_name("Not An Education"))


class TestAspectTables(unittest.TestCase):
    def test_aspects_have_names(self):
        names = tables.aspect_names()
        self.assertTrue(names)
        self.assertIn("Aspect of Kinetics", names)

    def test_an_aspect_is_found_by_name(self):
        self.assertEqual(tables.aspect_by_name("Aspect of Kinetics")["name"],
                         "Aspect of Kinetics")

    def test_a_missing_aspect_name_is_none(self):
        self.assertIsNone(tables.aspect_by_name(None))
        self.assertIsNone(tables.aspect_by_name("Aspect of Nothing"))


if __name__ == "__main__":
    unittest.main()
