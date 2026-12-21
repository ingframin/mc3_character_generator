"""The career-event builder shared by the primary career and the iconic career.

A career phase and a passed iconic entry test both roll 2d20 on the faction's
career event table. That used to be two implementations, and the iconic one
had drifted: it skipped the Heretic's phase event. These tests pin the shared
builder, the fact that the iconic career goes through it, and the no-repeat
rule: a career event never happens twice in one lifepath, so a roll landing
on an event already had is rerolled (the same number on a different faction's
table is a different event and stays allowed).
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
import decisions.career_rolling as rolling
import decisions.d7_iconic_career as d7mod
from data_model import Character
from decisions import heretic
from decisions.career_rolling import CareerRoller, pick_career_event
from decisions.d6_career import D6Career
from decisions.d7_iconic_career import D7IconicCareer
from decisions.registry import build
from lifepath import Lifepath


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


# ---------------------------------------------------------------------------
# the no-repeat rule: a career event never happens twice in one lifepath
# ---------------------------------------------------------------------------

class TestNoRepeatRolls(unittest.TestCase):
    def test_a_roll_repeating_an_event_had_is_rerolled(self):
        subject = character("Capitol")
        repeated = tables.career_event_for(4, "Capitol")["event"]
        subject.used_career_events.append(repeated)
        with mock.patch.object(rolling, "d20", side_effect=[2, 2, 3, 5]):
            event = CareerRoller.roll_event(subject, {})
        self.assertEqual(event["event_roll"], 8)  # 2+2 repeated; 3+5 is fresh
        self.assertNotEqual(event["event"], repeated)

    def test_the_same_number_on_another_factions_table_is_accepted(self):
        # roll 4 on the Capitol table and roll 4 on the Brotherhood table are
        # different events; switching tables must not block the number
        subject = character("Capitol")
        subject.used_career_events.append(
            tables.career_event_for(4, "Capitol")["event"])
        subject.adopt_affiliation("Brotherhood")
        with mock.patch.object(rolling, "d20", side_effect=[2, 2]):
            event = CareerRoller.roll_event(subject, {})
        self.assertEqual(event["event_roll"], 4)
        self.assertEqual(event["event"],
                         tables.career_event_for(4, "Brotherhood")["event"])

    def test_two_numbers_of_one_table_row_count_as_the_same_event(self):
        # the Brotherhood table's row covering rolls 20 and 21 is one event
        subject = character("Capitol")
        subject.adopt_affiliation("Brotherhood")
        row = tables.career_event_for(20, "Brotherhood")
        self.assertEqual(tables.career_event_for(21, "Brotherhood"), row)
        subject.used_career_events.append(row["event"])
        with mock.patch.object(rolling, "d20", side_effect=[10, 11, 1, 1]):
            event = CareerRoller.roll_event(subject, {})
        self.assertEqual(event["event_roll"], 2)  # 10+11=21 repeated the row

    def test_loaded_dice_eventually_accept_their_roll(self):
        # bounded loop: dice that keep repeating old events cannot hang it
        subject = character("Capitol")
        subject.used_career_events.append(
            tables.career_event_for(2, "Capitol")["event"])
        with mock.patch.object(rolling, "d20", return_value=1):
            event = CareerRoller.roll_event(subject, {})
        self.assertEqual(event["event_roll"], 2)

    def test_a_primary_career_roll_avoids_events_already_had(self):
        subject = character("Capitol")
        subject.used_career_events.append(
            tables.career_event_for(2, "Capitol")["event"])
        decision = D6Career(1)
        with mock.patch.object(rolling, "d20", side_effect=[1, 1, 3, 3]):
            decision.roll(subject)
        self.assertEqual(decision.result["event_roll"], 6)

    def test_the_iconic_event_roll_avoids_events_already_had(self):
        subject = character("Whitestar")
        subject.used_career_events.append(
            tables.career_event_for(4, "Whitestar")["event"])
        decision = D7IconicCareer()
        decision.result = {"career": "Bone Hussar"}
        with mock.patch.object(d7mod, "d20", side_effect=[2, 2, 3, 4]), \
                mock.patch.object(d7mod, "d6", return_value=1):
            decision._roll_career_event(subject)
        self.assertEqual(decision.result["event_roll"], 7)  # 2+2 repeated

    def test_a_free_method_pick_may_repeat_an_event_had(self):
        # the rule covers rolls; the free method's deliberate pick from the
        # table is left to the player
        subject = character("Capitol")
        row = tables.career_event_for(9, "Capitol")
        subject.used_career_events.append(row["event"])
        result = {"stage": "event"}
        pick_career_event(result, subject, "event|9")
        self.assertEqual(result["event_roll"], 9)
        self.assertEqual(result["event"], row["event"])


# ---------------------------------------------------------------------------
# recording the events had, and rebuilding them on replay
# ---------------------------------------------------------------------------

class TestRecordingEventsHad(unittest.TestCase):
    def test_recording_is_idempotent(self):
        subject = character()
        subject.record_career_event("An event")
        subject.record_career_event("An event")
        self.assertEqual(subject.used_career_events, ["An event"])

    def test_the_primary_career_apply_records_the_event(self):
        from decisions.career_apply import CareerApplier
        from decisions.career_tables import career_row
        subject = character("Capitol")
        column, row = career_row("Corporate worker", "Capitol")
        result = {"column": column, "roll": row["roll"],
                  "career": row["career"], "data": row, "age_years": 3,
                  "event_roll": 9, "event": "A career event",
                  "event_effects": "effects"}
        specs = {"elective_skills": {
            "name": "elective_skills", "count": 2,
            "options": list(row["elective skills"])}}
        choices = {"elective_skills": list(row["elective skills"][:2])}
        CareerApplier().apply(subject, result, choices, specs)
        self.assertEqual(subject.used_career_events, ["A career event"])

    def test_the_iconic_apply_records_the_event_and_replay_rebuilds_it(self):
        career = next(c for c in tables.iconic_careers()
                      if c["career"] == "Bone Hussar")
        result = {"career": career["career"], "data": career,
                  "stage": "tested",
                  "test": {"passed": True, "skill": "Acrobatics",
                           "attribute": "Physique", "tn": 7, "difficulty": 3,
                           "base_difficulty": 3, "lp_reduce": 0,
                           "promotions_spent": 0, "dice": [1, 1],
                           "successes": 2},
                  "age_years": 3, "event_roll": 9, "event": "An iconic event",
                  "event_effects": "effects"}
        lp = Lifepath(5, False)
        lp.character.faction = "Whitestar"
        lp.current = build("iconic", lp.character, lp.initial_lp)
        lp.current.result = result
        lp.commit({"result": result,
                   "choices": {"elective_skills": ["Close Combat",
                                                   "Resistance"]},
                   "lp_spent": 0})
        self.assertEqual(lp.character.used_career_events, ["An iconic event"])
        # the archive replays the history through apply(), which records again
        restored = Lifepath.from_dict(json.loads(lp.to_json()))
        self.assertEqual(restored.character.used_career_events,
                         ["An iconic event"])


if __name__ == "__main__":
    unittest.main()
