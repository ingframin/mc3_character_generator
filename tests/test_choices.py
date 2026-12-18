"""The choice-spec helpers every decision validates its answers with.

These are pure functions over the spec dicts the decisions declare, so the
contract is narrow: what counts as a missing answer, an invalid option, a
duplicate, and which specs share a point budget or must not answer the same.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import talents
import tables
from decisions.choices import (budget_groups, choice_value, exclusive_pairs,
                               multi_values, talents_for)
from errors import DecisionError
from data_model import Character


class TestChoiceValue(unittest.TestCase):
    def test_the_answer_is_returned(self):
        self.assertEqual(choice_value({"mode": "roll"}, "mode"), "roll")

    def test_a_missing_answer_is_a_rule_error(self):
        for choices in ({}, {"mode": None}, {"mode": ""}):
            with self.assertRaises(DecisionError) as caught:
                choice_value(choices, "mode")
            self.assertEqual(str(caught.exception), "Missing choice: mode")

    def test_a_value_outside_the_spec_options_is_refused(self):
        spec = {"name": "mode", "options": ["roll", "pick"]}
        with self.assertRaises(DecisionError) as caught:
            choice_value({"mode": "buy"}, "mode", spec)
        self.assertEqual(str(caught.exception), "Invalid choice for mode: buy")

    def test_a_value_inside_the_spec_options_is_accepted(self):
        spec = {"name": "mode", "options": ["roll", "pick"]}
        self.assertEqual(choice_value({"mode": "pick"}, "mode", spec), "pick")

    def test_a_spec_without_options_accepts_any_value(self):
        self.assertEqual(choice_value({"n": 3}, "n", {"name": "n"}), 3)


class TestMultiValues(unittest.TestCase):
    spec = {"name": "picks", "label": "Attribute picks", "count": 2,
            "options": ["a", "b", "c"]}

    def test_the_answers_are_returned(self):
        self.assertEqual(multi_values({"picks": ["a", "c"]}, self.spec),
                         ["a", "c"])

    def test_a_single_answer_is_coerced_to_a_list(self):
        self.assertEqual(
            multi_values({"picks": "a"}, dict(self.spec, count=1)), ["a"])

    def test_the_exact_count_is_enforced(self):
        with self.assertRaises(DecisionError) as caught:
            multi_values({"picks": ["a"]}, self.spec)
        self.assertEqual(str(caught.exception),
                         "Choose exactly 2 for Attribute picks")

    def test_duplicates_are_refused(self):
        with self.assertRaises(DecisionError) as caught:
            multi_values({"picks": ["a", "a"]}, self.spec)
        self.assertEqual(str(caught.exception), "Duplicate choice for picks")

    def test_a_value_outside_the_options_is_refused(self):
        with self.assertRaises(DecisionError):
            multi_values({"picks": ["a", "z"]}, self.spec)

    def test_without_a_count_any_number_is_accepted(self):
        spec = dict(self.spec, count=None)
        self.assertEqual(multi_values({"picks": ["a", "b", "c"]}, spec),
                         ["a", "b", "c"])

    def test_a_non_exact_read_skips_the_count(self):
        self.assertEqual(multi_values({"picks": ["a"]}, self.spec, exact=False),
                         ["a"])

    def test_no_answer_at_all_is_empty(self):
        spec = dict(self.spec, count=None)
        self.assertEqual(multi_values({}, spec), [])


class TestExclusivePairs(unittest.TestCase):
    def test_a_declared_pair_is_reported(self):
        specs = [{"name": "first", "distinct_from": "second"},
                 {"name": "second"}]
        self.assertEqual(exclusive_pairs(specs), [["first", "second"]])

    def test_a_declaration_naming_a_missing_spec_is_ignored(self):
        self.assertEqual(exclusive_pairs([{"name": "first",
                                           "distinct_from": "gone"}]), [])

    def test_specs_without_declarations_report_nothing(self):
        self.assertEqual(exclusive_pairs([{"name": "a"}, {"name": "b"}]), [])


class TestBudgetGroups(unittest.TestCase):
    def test_specs_sharing_a_budget_are_grouped_in_order(self):
        specs = [{"name": "a", "budget": "lp"},
                 {"name": "b"},
                 {"name": "c", "budget": "lp"},
                 {"name": "d", "budget": "promotion"}]
        groups = budget_groups(specs)
        self.assertEqual([s["name"] for s in groups["lp"]], ["a", "c"])
        self.assertEqual([s["name"] for s in groups["promotion"]], ["d"])

    def test_no_budgets_is_an_empty_mapping(self):
        self.assertEqual(budget_groups([{"name": "a"}]), {})


class TestTalentsFor(unittest.TestCase):
    def setUp(self):
        self.character = Character()
        self.skills = sorted(tables.skill_names())[:3]

    def test_the_union_of_the_eligible_talents(self):
        expected = []
        for skill in self.skills:
            for name in talents.eligible(self.character, skill):
                if name not in expected:
                    expected.append(name)
        self.assertEqual(talents_for(self.character, self.skills), expected)

    def test_a_skill_listed_twice_adds_its_talents_once(self):
        genes = talents.eligible(self.character, self.skills[0])
        once = talents_for(self.character, [self.skills[0]])
        twice = talents_for(self.character, [self.skills[0], self.skills[0]])
        self.assertEqual(once, twice)
        self.assertEqual(len(once), len(genes))

    def test_an_empty_skill_list_offers_nothing(self):
        self.assertEqual(talents_for(self.character, []), [])


if __name__ == "__main__":
    unittest.main()
