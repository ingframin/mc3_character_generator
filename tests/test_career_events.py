"""The career-event builder shared by the primary career and the iconic career.

A career phase and a passed iconic entry test both roll 2d20 on the faction's
career event table. That used to be two implementations, and the iconic one
had drifted: it skipped the Heretic's phase event. These tests pin the shared
builder and the fact that the iconic career goes through it.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
import decisions.career_rolling as rolling
from data_model import Character
from decisions import heretic
from decisions.career_rolling import CareerRoller
from decisions.d7_iconic_career import D7IconicCareer


def character(faction: str = "Capitol") -> Character:
    character = Character()
    character.faction = faction
    return character


class TestRollEvent(unittest.TestCase):
    def test_the_event_roll_is_the_sum_of_two_d20(self):
        with mock.patch.object(rolling, "d20", side_effect=[3, 5]):
            event = CareerRoller.roll_event(character(), {})
        self.assertEqual(event["event_roll"], 8)

    def test_the_event_fields_come_from_the_faction_table(self):
        with mock.patch.object(rolling, "d20", return_value=2):
            event = CareerRoller.roll_event(character("Capitol"), {})
        expected = tables.career_event_for(4, "Capitol")
        self.assertEqual(event["event_roll"], 4)
        self.assertEqual(event["event"], expected["event"])
        self.assertEqual(event["event_effects"], expected["effects"])

    def test_the_affiliation_chooses_the_event_table(self):
        subject = character("Capitol")
        subject.adopt_affiliation("Bauhaus")
        with mock.patch.object(rolling, "d20", side_effect=[1, 1]):
            event = CareerRoller.roll_event(subject, {})
        self.assertEqual(event["event"],
                         tables.career_event_for(2, "Bauhaus")["event"])

    def test_a_mishima_character_also_rolls_the_persecution_check(self):
        with mock.patch.object(rolling, "d20", side_effect=[1, 1, 5]):
            event = CareerRoller.roll_event(character("Mishima"), {})
        self.assertEqual(event["persecution_roll"], 5)

    def test_other_factions_do_not_roll_a_persecution_check(self):
        with mock.patch.object(rolling, "d20", side_effect=[1, 1]):
            event = CareerRoller.roll_event(character("Capitol"), {})
        self.assertNotIn("persecution_roll", event)

    def test_a_heretic_records_his_phase_event_inside_the_career_event(self):
        subject = character("Capitol")
        subject.adopt_affiliation("Heretic")
        with mock.patch.object(heretic, "d20", return_value=1):
            expected_keys = set(heretic.career_events(subject))
        self.assertTrue(expected_keys)
        with mock.patch.object(rolling, "d20", return_value=1), \
                mock.patch.object(heretic, "d20", return_value=1):
            event = CareerRoller.roll_event(subject, {})
        self.assertLessEqual(expected_keys, set(event))

    def test_a_non_heretic_records_no_heretic_keys(self):
        with mock.patch.object(rolling, "d20", side_effect=[1, 1]):
            event = CareerRoller.roll_event(character("Capitol"), {})
        self.assertNotIn("heretic_dice", event)


class TestEventFor(unittest.TestCase):
    def test_the_given_roll_is_used_without_rolling_again(self):
        with mock.patch.object(rolling, "d20") as d20:
            event = CareerRoller.event_for(character(), {}, 7)
        self.assertEqual(event["event_roll"], 7)
        d20.assert_not_called()

    def test_a_mech_is_pre_resolved_against_the_result(self):
        subject = character("Whitestar")
        resolved = {"age_years": 3}
        event = CareerRoller.event_for(subject, resolved, 18)  # age_flat: 1
        self.assertEqual(event["event_mech"]["age_flat"], 1)
        self.assertEqual(resolved["age_years"], 4)

    def test_an_event_without_a_mech_records_none(self):
        # Capitol roll 9 is one of the plain events (text only)
        event = CareerRoller.event_for(character(), {}, 9)
        self.assertNotIn("event_mech", event)


class TestTheIconicCareerUsesIt(unittest.TestCase):
    def test_the_post_test_event_comes_from_the_shared_builder(self):
        decision = D7IconicCareer()
        decision.result = {"career": "Bone Hussar"}
        with mock.patch.object(CareerRoller, "event_for",
                               return_value={"event": "a shared event"}) as shared:
            decision._roll_career_event(character())
        shared.assert_called_once()
        self.assertEqual(decision.result["event"], "a shared event")
        self.assertIn("age_years", decision.result)

    def test_the_iconic_event_includes_a_heretics_phase_event(self):
        subject = character("Whitestar")
        subject.adopt_affiliation("Heretic")
        decision = D7IconicCareer()
        decision.result = {"career": "Shadow Walker Cultist"}
        with mock.patch.object(rolling, "d20", return_value=1), \
                mock.patch.object(heretic, "d20", return_value=1):
            decision._roll_career_event(subject)
        self.assertIn("heretic_dice", decision.result)


if __name__ == "__main__":
    unittest.main()
