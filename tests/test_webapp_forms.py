"""Reading posted forms and dispatching the posted action.

These two adapters sit between HTTP and the controller, so a mistake here is
invisible to the rules tests: a multi-select read as a scalar, an unparsable
number swallowed, or an action routed to the wrong lifepath command. The tests
use Werkzeug's MultiDict (what Flask's request.form is) and stub decisions, so
no page has to render.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from werkzeug.datastructures import MultiDict

import tables
from data_model import Character
from errors import DecisionError
from webapp.actions import dispatch
from webapp.forms import attribute_values, choices_for, read_answers


class StubDecision:
    """A decision that only declares choice specs."""

    def __init__(self, specs, answers_attributes=False):
        self._specs = specs
        self.answers_attributes = answers_attributes

    def choices(self, character):
        return self._specs


SPECS = [
    {"name": "mode", "label": "Mode", "kind": "select"},
    {"name": "picks", "label": "Picks", "kind": "multi"},
    {"name": "age", "label": "Age", "kind": "number"},
    {"name": "note", "label": "Note", "kind": "text"},
]


class TestChoicesFor(unittest.TestCase):
    def setUp(self):
        self.character = Character()
        self.decision = StubDecision(SPECS)

    def read(self, form):
        return choices_for(self.decision, self.character, MultiDict(form))

    def test_every_posted_field_is_read(self):
        choices = self.read({"mode": "roll", "picks": ["a", "b"], "age": "3",
                             "note": "hello"})
        self.assertEqual(choices, {"mode": "roll", "picks": ["a", "b"],
                                   "age": 3, "note": "hello"})

    def test_a_multi_select_keeps_every_value(self):
        self.assertEqual(self.read({"picks": ["a", "b", "c"]})["picks"],
                         ["a", "b", "c"])

    def test_an_empty_multi_select_is_an_empty_list(self):
        self.assertEqual(self.read({})["picks"], [])

    def test_a_number_is_converted(self):
        self.assertIsInstance(self.read({"age": "4"})["age"], int)

    def test_an_unparsable_number_is_kept_as_written(self):
        # the decision's own validation reports it with the field's label
        self.assertEqual(self.read({"age": "four"})["age"], "four")

    def test_an_empty_number_is_kept_as_written(self):
        # "" reads as an empty answer, which the decision reports as missing
        self.assertEqual(self.read({"age": ""})["age"], "")

    def test_a_missing_field_is_not_read_at_all(self):
        self.assertEqual(self.read({}), {"picks": []})

    def test_an_empty_string_answer_is_kept(self):
        self.assertEqual(self.read({"note": ""})["note"], "")

    def test_a_note_spec_is_never_read_even_when_posted(self):
        # a "note" spec is informational only: no form field is rendered for
        # it, and a hand-crafted post must not smuggle an answer in either
        self.decision = StubDecision(SPECS + [
            {"name": "info", "label": "Info", "kind": "note"}])
        choices = self.read({"mode": "roll", "info": "typed nonsense"})
        self.assertEqual(choices["mode"], "roll")
        self.assertNotIn("info", choices)


class TestAttributeValues(unittest.TestCase):
    def setUp(self):
        self.character = Character()

    def form(self, **overrides):
        values = {name: "5" for name in self.character.attributes}
        values.update(overrides)
        return MultiDict(values)

    def test_every_attribute_is_read_as_a_number(self):
        values = attribute_values(self.character, self.form())
        self.assertEqual(values, {name: 5 for name in self.character.attributes})

    def test_a_non_number_names_the_attribute(self):
        with self.assertRaises(DecisionError) as caught:
            attribute_values(self.character, self.form(Physique="strong"))
        self.assertEqual(str(caught.exception), "Physique must be a number.")

    def test_a_missing_attribute_names_it(self):
        form = self.form()
        del form["Physique"]
        with self.assertRaises(DecisionError) as caught:
            attribute_values(self.character, form)
        self.assertEqual(str(caught.exception), "Physique must be a number.")


class TestReadAnswers(unittest.TestCase):
    def setUp(self):
        self.character = Character()

    def test_a_normal_step_returns_no_attribute_values(self):
        choices, values = read_answers(
            StubDecision(SPECS), self.character,
            MultiDict({"mode": "roll", "picks": ["a"]}))
        self.assertEqual(choices["mode"], "roll")
        self.assertIsNone(values)

    def test_decision_one_also_returns_the_attribute_values(self):
        decision = StubDecision(SPECS, answers_attributes=True)
        form = MultiDict({"mode": "roll", "picks": [],
                          **{name: "5" for name in self.character.attributes}})
        choices, values = read_answers(decision, self.character, form)
        self.assertEqual(len(values), len(self.character.attributes))
        self.assertEqual(choices["mode"], "roll")


class TestDispatch(unittest.TestCase):
    def setUp(self):
        self.lifepath = mock.Mock()
        self.form = MultiDict({"option_id": "A|Soldier",
                               "reroll_id": "result",
                               "extra_id": "vow"})

    def test_an_unknown_action_is_refused(self):
        with self.assertRaises(DecisionError) as caught:
            dispatch(self.lifepath, "explode", self.form)
        self.assertEqual(str(caught.exception), "Unknown action.")

    def test_a_missing_action_is_refused(self):
        with self.assertRaises(DecisionError):
            dispatch(self.lifepath, None, self.form)

    def test_roll_rolls_and_asks_for_a_redraw(self):
        self.assertFalse(dispatch(self.lifepath, "roll", self.form))
        self.lifepath.roll_current.assert_called_once_with()

    def test_option_claims_the_posted_option(self):
        self.assertFalse(dispatch(self.lifepath, "option", self.form))
        self.lifepath.claim_option.assert_called_once_with("A|Soldier")

    def test_reroll_uses_the_posted_reroll_id(self):
        self.assertFalse(dispatch(self.lifepath, "reroll", self.form))
        self.lifepath.reroll_result.assert_called_once_with("result")

    def test_extra_runs_the_posted_action(self):
        self.assertFalse(dispatch(self.lifepath, "extra", self.form))
        self.lifepath.run_extra_action.assert_called_once_with("vow")

    def test_a_passed_entry_test_asks_for_a_redraw(self):
        self.lifepath.current = StubDecision([])
        self.lifepath.run_entry_test.return_value = {"passed": True}
        self.assertFalse(dispatch(self.lifepath, "test", self.form))

    def test_a_failed_entry_test_commits_the_step(self):
        self.lifepath.current = StubDecision([])
        self.lifepath.run_entry_test.return_value = {"passed": False}
        self.assertTrue(dispatch(self.lifepath, "test", self.form))

    def test_apply_reads_the_answers_and_commits(self):
        self.lifepath.current = StubDecision(SPECS)
        form = MultiDict({"mode": "roll", "picks": ["a"]})
        self.assertTrue(dispatch(self.lifepath, "apply", form))
        choices, values = self.lifepath.apply_current.call_args.args
        self.assertEqual(choices["mode"], "roll")
        self.assertIsNone(values)


class TestEveryHandlerIsReachable(unittest.TestCase):
    def test_the_action_names_match_the_form_buttons(self):
        from webapp.actions import HANDLERS
        self.assertEqual(set(HANDLERS),
                         {"roll", "option", "reroll", "extra", "test", "apply"})

    def test_the_fixed_buttons_post_known_actions(self):
        template = os.path.join(tables.app_dir(), "templates", "decision.html")
        with open(template, encoding="utf-8") as fp:
            markup = fp.read()
        # apply and test share one form whose action the view passes in
        for action in ("roll", "option", "reroll", "extra"):
            self.assertIn(f'value="{action}"', markup, action)
        self.assertIn('value="{{ form_action }}"', markup)

    def test_the_shared_form_posts_apply_for_a_normal_step(self):
        from webapp.app import app
        from webapp.session import sessions
        client = app.test_client()
        try:
            client.get("/standard_generation")
            body = client.get("/decision/d1").get_data(as_text=True)
            self.assertIn('value="apply"', body)
        finally:
            sessions.reset()


class TestNoteSpecRendering(unittest.TestCase):
    """A "note" spec renders as a message, not as a form field: the point-buy
    Decision 8 page must not show a text input the player cannot answer."""

    def open_d8(self, method_url):
        from webapp.app import app
        from webapp.session import sessions
        from decisions.registry import build
        client = app.test_client()
        try:
            client.get(method_url)
            lifepath = sessions.current
            lifepath.current = build("d8", lifepath.character,
                                     lifepath.initial_lp)
            response = client.get("/decision/d8")
            self.assertEqual(response.status_code, 200)
            return response.get_data(as_text=True)
        finally:
            sessions.reset()

    def test_point_buy_renders_the_note_without_an_input(self):
        body = self.open_d8("/points_system")
        self.assertIn("leftover Life points are lost", body)
        self.assertNotIn('name="lp_note"', body)

    def test_standard_renders_conversion_fields_and_no_note(self):
        body = self.open_d8("/standard_generation")
        self.assertIn('name="lp_cp"', body)
        self.assertNotIn("leftover Life points are lost", body)


if __name__ == "__main__":
    unittest.main()
