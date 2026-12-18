"""The decision page must survive a data gap in the step it is rendering.

Two places re-enter a decision's specs while handling a submit: the render
context and the "keep the answers of a rejected form" helper. Both used to
raise a second exception out of the view, which the browser saw as a 500
instead of the rule message.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from errors import DecisionError
from decisions.registry import build
from webapp.app import app
from webapp.session import sessions


def failing(*_args, **_kwargs):
    raise DecisionError("No career row on Column C for roll 5")


class TestDecisionPageSurvivesDataGaps(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.client.get("/standard_generation")
        self.lifepath = sessions.current
        self.lifepath.current = build("d2", self.lifepath.character,
                                      self.lifepath.initial_lp)
        self.decision = self.lifepath.current

    def tearDown(self):
        sessions.current = None

    def test_render_shows_the_rule_message(self):
        self.decision.options = failing
        response = self.client.get("/decision/d2")
        self.assertEqual(response.status_code, 200)
        self.assertIn("No career row on Column C for roll 5",
                      response.get_data(as_text=True))

    def test_rejected_submit_still_renders(self):
        # an invalid answer makes dispatch raise, which sends the view into
        # its rejected-submit path - where the specs are read a second time
        self.decision.choices = failing
        response = self.client.post("/decision/d2", data={"action": "apply"})
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("No career row on Column C for roll 5", body)


if __name__ == "__main__":
    unittest.main()
