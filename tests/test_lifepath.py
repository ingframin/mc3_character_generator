"""The lifepath controller: Life point charging, commands, undo, replay.

Every frontend goes through this object, so its guards are the only thing
between a posted form and a corrupted character: a charge must be rolled back
when the action it paid for fails, a step may not be rolled twice, and undo
must restore the character by replaying the history, not by patching it.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
from data_model import Character
from errors import DecisionError
from lifepath import Lifepath


class StubDecision:
    """A step whose capabilities the tests drive one at a time."""

    key = "stub"
    title = "Stub Step"
    pending_prompt = "Choose one"

    def __init__(self):
        self.pending_lp = 0
        self.result = None
        self.applied = False
        self.picked: list[str] = []
        self.rolled: list[str] = []
        self.extras: list[str] = []
        self.rerolled: list[str] = []
        self.fail = False
        self.test = {"passed": True}

    def pending_pick(self, character):
        return False

    def options(self, character):
        return [{"id": "pick-me", "label": "Pick me", "lp": 1,
                 "action": "pick"},
                {"id": "roll-a", "label": "Roll A", "lp": 2, "action": "roll"},
                {"id": "too-dear", "label": "Too dear", "lp": 99,
                 "action": "pick"}]

    def roll(self, character):
        if self.fail:
            raise DecisionError("the table has no row for this roll")
        self.result = {"rolled": "the step's own table"}

    def pick(self, character, option_id):
        if self.fail:
            raise DecisionError("the table has no such row")
        self.picked.append(option_id)
        self.result = {"picked": option_id}

    def roll_target(self, character, target):
        self.rolled.append(target)
        self.result = {"rolled": target}

    def rerolls(self, character):
        return [{"id": "result", "label": "Re-roll", "lp": 1}]

    def reroll(self, character, reroll_id):
        self.rerolled.append(reroll_id)

    def extra_actions(self, character):
        return [{"id": "vow", "label": "Take a vow", "lp": 0}]

    def run_extra(self, character, extra_id):
        self.extras.append(extra_id)

    def run_test(self, character, choices):
        return self.test

    def record(self, choices, values=None):
        return {"result": {}, "choices": choices, "lp_spent": self.pending_lp}

    def apply(self, character, data):
        pass


def attribute_values() -> dict[str, int]:
    """A legal Decision 1 answer: the table defaults, one point moved."""
    values = {a["name"]: a["value"] for a in tables.attributes()}
    names = list(values)
    values[names[0]] -= 1
    values[names[1]] += 1
    return values


class LifepathTestCase(unittest.TestCase):
    def setUp(self):
        self.lifepath = Lifepath(life_points=5)
        self.stub = StubDecision()
        self.lifepath.current = self.stub


class TestLifePointCharge(LifepathTestCase):
    def test_nothing_is_committed_at_first(self):
        self.assertEqual(self.stub.pending_lp, 0)
        self.assertEqual(self.lifepath.lp_available(), 5)

    def test_a_pick_charges_its_cost_against_the_available_points(self):
        self.lifepath.claim_option("pick-me")
        self.assertEqual(self.stub.pending_lp, 1)
        self.assertEqual(self.lifepath.lp_available(), 4)
        # the character is charged only when the step is applied
        self.assertEqual(self.lifepath.character.life_points, 5)

    def test_a_roll_target_is_rolled_and_charged(self):
        self.lifepath.claim_option("roll-a")
        self.assertEqual(self.stub.rolled, ["roll-a"])
        self.assertEqual(self.stub.pending_lp, 2)

    def test_an_unaffordable_option_is_refused(self):
        with self.assertRaises(DecisionError) as caught:
            self.lifepath.claim_option("too-dear")
        self.assertEqual(str(caught.exception),
                         "Not enough Life points (5 left) for Stub Step")
        self.assertEqual(self.stub.pending_lp, 0)

    def test_a_failed_action_does_not_keep_its_charge(self):
        self.stub.fail = True
        with self.assertRaises(DecisionError):
            self.lifepath.claim_option("pick-me")
        self.assertEqual(self.stub.pending_lp, 0)
        self.assertEqual(self.lifepath.lp_available(), 5)

    def test_a_second_claim_after_the_result_is_refused(self):
        self.lifepath.claim_option("pick-me")
        with self.assertRaises(DecisionError) as caught:
            self.lifepath.claim_option("roll-a")
        self.assertEqual(str(caught.exception),
                         "Already resolved; you cannot spend Life points after "
                         "seeing the roll.")

    def test_a_reroll_charges_its_cost(self):
        self.lifepath.reroll_result("result")
        self.assertEqual(self.stub.rerolled, ["result"])
        self.assertEqual(self.stub.pending_lp, 1)

    def test_an_extra_action_costs_nothing(self):
        self.lifepath.run_extra_action("vow")
        self.assertEqual(self.stub.extras, ["vow"])
        self.assertEqual(self.stub.pending_lp, 0)


class TestPointBuyRollCost(unittest.TestCase):
    """The point-buy method charges one Life point for the basic roll."""

    def setUp(self):
        self.lifepath = Lifepath(life_points=12, point_buy=True)
        self.stub = StubDecision()
        self.lifepath.current = self.stub

    def test_roll_cost_is_one_in_point_buy(self):
        self.assertEqual(self.lifepath.roll_cost(), 1)

    def test_roll_cost_is_zero_in_standard(self):
        standard = Lifepath(life_points=5)
        self.assertEqual(standard.roll_cost(), 0)

    def test_rolling_charges_one_life_point(self):
        self.lifepath.roll_current()
        self.assertEqual(self.stub.pending_lp, 1)
        self.assertEqual(self.lifepath.lp_available(), 11)
        self.assertIsNotNone(self.stub.result)

    def test_rolling_without_life_points_is_refused(self):
        self.lifepath.character.life_points = 0
        with self.assertRaises(DecisionError) as caught:
            self.lifepath.roll_current()
        self.assertIn("Not enough Life points", str(caught.exception))
        self.assertEqual(self.stub.pending_lp, 0)
        self.assertIsNone(self.stub.result)

    def test_standard_method_rolls_for_free(self):
        standard = Lifepath(life_points=5)
        stub = StubDecision()
        standard.current = stub
        standard.roll_current()
        self.assertEqual(stub.pending_lp, 0)
        self.assertEqual(standard.lp_available(), 5)

    def test_a_failed_roll_does_not_keep_the_charge(self):
        self.stub.fail = True
        with self.assertRaises(DecisionError):
            self.lifepath.roll_current()
        self.assertEqual(self.stub.pending_lp, 0)
        self.assertEqual(self.lifepath.lp_available(), 12)


class TestCommandGuards(LifepathTestCase):
    def test_a_step_cannot_be_rolled_twice(self):
        self.lifepath.roll_current()
        with self.assertRaises(DecisionError) as caught:
            self.lifepath.roll_current()
        self.assertEqual(str(caught.exception),
                         "Already rolled; pick or apply instead.")

    def test_an_unknown_option_is_refused(self):
        with self.assertRaises(DecisionError) as caught:
            self.lifepath.claim_option("nope")
        self.assertEqual(str(caught.exception), "Unknown option.")

    def test_an_unknown_reroll_is_refused(self):
        with self.assertRaises(DecisionError) as caught:
            self.lifepath.reroll_result("nope")
        self.assertEqual(str(caught.exception), "Unknown re-roll.")

    def test_an_unknown_extra_action_is_refused(self):
        with self.assertRaises(DecisionError) as caught:
            self.lifepath.run_extra_action("nope")
        self.assertEqual(str(caught.exception), "Unknown action.")

    def test_a_finished_lifepath_refuses_commands(self):
        self.lifepath.current = None
        for command in (self.lifepath.roll_current,
                        lambda: self.lifepath.claim_option("pick-me"),
                        lambda: self.lifepath.reroll_result("result"),
                        lambda: self.lifepath.run_extra_action("vow")):
            with self.assertRaises(DecisionError) as caught:
                command()
            self.assertEqual(str(caught.exception), "The lifepath is finished")


class TestEntryTest(LifepathTestCase):
    def test_a_passed_test_keeps_the_charge_and_commits_nothing(self):
        result = self.lifepath.run_entry_test({})
        self.assertTrue(result["passed"])
        self.assertEqual(self.lifepath.history, [])
        self.assertIsNone(self.lifepath.notice)

    def test_a_failed_test_is_recorded_with_the_points_spent(self):
        self.lifepath.claim_option("pick-me")  # spends one point, then rolls
        self.stub.test = {"passed": False, "skill": "Dodge", "tn": 12,
                          "difficulty": 12, "dice": [3, 4], "successes": 1}
        self.lifepath.run_entry_test({})
        self.assertEqual(len(self.lifepath.history), 1)
        record = self.lifepath.history[0]
        self.assertEqual(record["key"], "iconic_fail")
        self.assertEqual(record["input"]["result"]["lp_spent"],
                         self.stub.pending_lp)

    def test_the_notice_is_built_from_the_record_and_read_once(self):
        self.stub.test = {"passed": False, "skill": "Dodge", "tn": 12,
                          "difficulty": 12, "dice": [3, 4], "successes": 1}
        self.lifepath.run_entry_test({})
        notice = self.lifepath.pop_notice()
        self.assertIn("Failed the entry test", notice)
        self.assertIn("Dodge", notice)
        self.assertIsNone(self.lifepath.pop_notice())


class TestUndoAndReplay(unittest.TestCase):
    def setUp(self):
        self.lifepath = Lifepath(life_points=5)

    def commit_decision_one(self):
        values = attribute_values()
        self.lifepath.apply_current({}, values)
        return values

    def test_committing_a_step_advances(self):
        self.commit_decision_one()
        self.assertEqual(len(self.lifepath.history), 1)
        self.assertEqual(self.lifepath.current.key, "d2")
        self.assertFalse(self.lifepath.done)

    def test_undo_restores_the_character_by_replay(self):
        before = Character().to_dict()
        self.commit_decision_one()
        self.assertNotEqual(self.lifepath.character.to_dict(), before)
        self.assertTrue(self.lifepath.undo())
        self.assertEqual(self.lifepath.history, [])
        self.assertEqual(self.lifepath.current.key, "d1")
        self.assertEqual(self.lifepath.character.to_dict(), before)

    def test_undo_with_no_history_does_nothing(self):
        self.assertFalse(self.lifepath.undo())
        self.assertEqual(self.lifepath.current.key, "d1")

    def test_rebuild_reproduces_the_same_character(self):
        self.commit_decision_one()
        expected = self.lifepath.character.to_dict()
        self.lifepath.rebuild()
        self.assertEqual(self.lifepath.character.to_dict(), expected)
        self.assertEqual(len(self.lifepath.history), 1)

    def test_rebuilding_twice_is_stable(self):
        self.commit_decision_one()
        self.lifepath.rebuild()
        once = self.lifepath.character.to_dict()
        self.lifepath.rebuild()
        self.assertEqual(self.lifepath.character.to_dict(), once)


class TestSerialization(unittest.TestCase):
    def setUp(self):
        self.lifepath = Lifepath(life_points=5)
        values = attribute_values()
        self.lifepath.apply_current({}, values)

    def test_the_export_has_the_documented_shape(self):
        data = self.lifepath.to_dict()
        self.assertEqual(set(data),
                         {"initial_lp", "point_buy", "free", "event_per_year",
                          "done", "history", "character"})
        self.assertEqual(data["initial_lp"], 5)
        self.assertFalse(data["free"])
        self.assertFalse(data["event_per_year"])

    def test_the_exported_history_is_a_copy(self):
        data = self.lifepath.to_dict()
        data["history"].clear()
        self.assertEqual(len(self.lifepath.history), 1)

    def test_the_json_export_matches_the_dict(self):
        self.assertEqual(json.loads(self.lifepath.to_json()),
                         self.lifepath.to_dict())

    def test_a_round_trip_restores_the_character_and_the_step(self):
        restored = Lifepath.from_dict(json.loads(self.lifepath.to_json()))
        self.assertEqual(restored.character.to_dict(),
                         self.lifepath.character.to_dict())
        self.assertEqual(restored.history, self.lifepath.history)
        self.assertEqual(restored.current.key, self.lifepath.current.key)
        self.assertEqual(restored.initial_lp, self.lifepath.initial_lp)
        self.assertEqual(restored.done, self.lifepath.done)

    def test_a_round_trip_keeps_the_point_buy_flag(self):
        points = Lifepath(life_points=12, point_buy=True)
        restored = Lifepath.from_dict(json.loads(points.to_json()))
        self.assertTrue(restored.point_buy)
        self.assertEqual(restored.initial_lp, 12)


class TestDecisionOneAnswers(unittest.TestCase):
    """The one step answered with numbers instead of a roll."""

    def test_the_attribute_total_is_checked(self):
        lifepath = Lifepath()
        too_low = {name: 4 for name in lifepath.character.attributes}
        with self.assertRaises(DecisionError) as caught:
            lifepath.apply_current({}, too_low)
        self.assertIn("between 40", str(caught.exception))

    def test_an_attribute_out_of_range_is_refused(self):
        lifepath = Lifepath()
        values = attribute_values()
        name = list(values)[0]
        values[name] = 9
        with self.assertRaises(DecisionError) as caught:
            lifepath.apply_current({}, values)
        self.assertIn(name, str(caught.exception))

    def test_life_points_above_forty_costs_one_each(self):
        lifepath = Lifepath(life_points=5)
        values = {name: 5 for name in lifepath.character.attributes}
        values[list(values)[0]] = 6
        lifepath.apply_current({}, values)
        self.assertEqual(lifepath.character.life_points, 4)


if __name__ == "__main__":
    unittest.main()
