"""The Imperial clan decision (Decision 3 for the Imperial source book).

It replaces the social status table with the Clan Table, so it used to reject
the status table's seams only by overriding nearly all of them; these tests
pin the clan behaviour and that it no longer claims to be a status-table
decision.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
import decisions.d3_imperial_clan as clan_module
from data_model import Character
from decisions.d3_imperial_clan import D3ImperialClan
from decisions.d3_social_status import D3SocialStatus


def character() -> Character:
    character = Character()
    character.faction = "Imperial"
    return character


def first_clan() -> str:
    return tables.imperial_clans()[0]["clan"]


class TestItIsItsOwnDecision(unittest.TestCase):
    def test_it_does_not_inherit_the_status_table_decision(self):
        self.assertFalse(issubclass(D3ImperialClan, D3SocialStatus))

    def test_it_still_keeps_the_step_key_and_title(self):
        self.assertEqual(D3ImperialClan.key, "d3")
        self.assertEqual(D3ImperialClan.title, "Decision 3: Social Status")

    def test_it_has_no_social_status_row_lookup(self):
        self.assertFalse(hasattr(D3ImperialClan(), "_row_for_roll"))

    def test_its_rows_are_the_clan_table(self):
        self.assertEqual(D3ImperialClan()._rows(), tables.imperial_clans())


class TestRollingAndPicking(unittest.TestCase):
    def test_a_roll_records_the_clan_and_its_family(self):
        decision = D3ImperialClan()
        with mock.patch.object(clan_module, "d20", return_value=1):
            decision.roll(character())
        self.assertEqual(decision.result["roll"], 1)
        self.assertEqual(decision.result["clan"], first_clan())
        self.assertIn("family", decision.result)
        self.assertIn("standing", decision.result)
        self.assertIn("family_roll", decision.result)

    def test_a_chosen_clan_has_no_table_roll(self):
        decision = D3ImperialClan()
        decision.pick(character(), f"clan|{first_clan()}")
        self.assertIsNone(decision.result["roll"])
        self.assertTrue(decision.result["picked"])

    def test_an_unknown_clan_is_refused(self):
        with self.assertRaises(Exception):
            D3ImperialClan().pick(character(), "clan|Nobody")

    def test_every_clan_is_an_option_except_choose_one(self):
        options = D3ImperialClan().options(character())
        names = [o["id"].split("|", 1)[1] for o in options]
        self.assertNotIn("Choose One", names)
        self.assertIn(first_clan(), names)
        self.assertTrue(all(o["lp"] == 1 for o in options))

    def test_choose_one_offers_a_choice_of_clan(self):
        decision = D3ImperialClan()
        choose_one = next(r for r in tables.imperial_clans()
                          if r["clan"] == "Choose One")
        roll = choose_one["roll"]
        roll = roll[0] if isinstance(roll, list) else roll
        with mock.patch.object(clan_module, "d20", return_value=roll):
            decision.roll(character())
        self.assertTrue(decision.result["choose_one"])
        specs = decision.choices(character())
        self.assertEqual(specs[0]["name"], "clan")
        self.assertEqual(len(specs[0]["options"]),
                         len(tables.imperial_clans()) - 1)


class TestApplying(unittest.TestCase):
    def result(self, decision) -> dict:
        return decision.result

    def test_applying_records_the_clan_family_and_standing(self):
        character_ = character()
        decision = D3ImperialClan()
        with mock.patch.object(clan_module, "d20", return_value=1):
            decision.roll(character_)
        clan = decision.result["clan"]
        entry = tables.imperial_clan(clan)
        data = {"result": decision.result, "lp_spent": 1,
                "choices": {"clan_skills": entry["skills"][:2],
                            "trapping": entry["trappings"][0]}}
        decision.apply(character_, data)
        self.assertEqual(character_.imperial.clan, clan)
        self.assertEqual(character_.social_status,
                         f"Social Standing {decision.result['standing']}")
        self.assertEqual(character_.earnings_rating,
                         decision.result["earnings"])
        self.assertIn(entry["trappings"][0], character_.equipment)
        self.assertEqual(character_.life_points, 4)

    def test_applying_adds_the_apparel_of_the_standing(self):
        character_ = character()
        decision = D3ImperialClan()
        decision.result = {"roll": 1, "clan": first_clan(),
                           "family": "Test", "core_family": True,
                           "standing": 3, "earnings": 2, "family_roll": 1}
        entry = tables.imperial_clan(first_clan())
        decision.apply(character_, {"result": decision.result, "lp_spent": 0,
                                    "choices": {"clan_skills": entry["skills"][:2],
                                                "trapping": entry["trappings"][0]}})
        apparel = tables.status_equipment_table("Imperial")[2]["Apparel"]
        self.assertIn(apparel, character_.equipment)

    def test_the_standing_drives_the_rank_rules(self):
        character_ = character()
        decision = D3ImperialClan()
        decision.result = {"roll": 1, "clan": first_clan(),
                           "family": "Test", "core_family": True,
                           "standing": 4, "earnings": 2, "family_roll": 1}
        entry = tables.imperial_clan(first_clan())
        decision.apply(character_, {"result": decision.result, "lp_spent": 0,
                                    "choices": {"clan_skills": entry["skills"][:2],
                                                "trapping": entry["trappings"][0]}})
        self.assertEqual(character_.status_rank(), 4)


if __name__ == "__main__":
    unittest.main()
