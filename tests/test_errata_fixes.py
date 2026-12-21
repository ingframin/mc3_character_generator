"""Regression tests for the errata fixes (Errata & Rules Clarifications).

Covers the four behavioral fixes: the Cartel career replacements corrected
on Cartel source book p. 14, the Signature Skill and Life point rules for
third/fourth career phases clarified on core book p. 57, and the
Doomtrooper's Corruption Soak clarified on core book p. 151.

Run from the repository root with the project virtualenv:

    .venv\\Scripts\\python -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
from data_model import Character
from decisions.career_cartel import CartelCareers
from decisions.career_hub import CareerHub
from decisions.career_tables import career_row
from decisions.d7_iconic_career import D7IconicCareer
from errors import DecisionError
from lifepath import Lifepath


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def auto_choices(decision, character) -> dict:
    """Answer every choice spec of the decision with its first option, one
    spec per round and re-reading the specs with the answers made so far:
    the iconic career's sequential talent dropdowns offer what the earlier
    picks and the chosen electives unlock, so each answer must see the
    previous ones."""
    choices = {}
    settled = set()
    for _ in range(64):
        specs = decision.choices_with_answers(character, choices)
        spec = next((s for s in specs if s["name"] not in settled), None)
        if spec is None:
            break
        settled.add(spec["name"])
        kind = spec["kind"]
        if kind == "select":
            value = spec["options"][0] if spec["options"] else ""
        elif kind == "multi":
            value = list(spec["options"])[: spec.get("count") or 1]
        elif kind == "number":
            value = spec.get("min", 0)
        elif kind == "text":
            value = "test"
        else:
            continue
        if value not in (None, "", []):
            choices[spec["name"]] = value
    return choices


def career_named(name: str) -> dict:
    return next(c for c in tables.iconic_careers() if c["career"] == name)


def drive_to_hub(lp: Lifepath, careers: int) -> None:
    """Play with free rolls only until the hub with `careers` recorded."""
    while True:
        dec = lp.current
        ch = lp.character
        if dec is None:
            raise AssertionError("lifepath finished before the hub")
        if dec.key == "hub":
            if len(ch.careers) >= careers:
                return
            lp.claim_option("career")
            lp.apply_current({})
            continue
        if dec.key == "d1":
            lp.apply_current({}, {name: 5 for name in ch.attributes})
            continue
        if dec.can_roll():
            try:
                lp.roll_current()
            except DecisionError:
                pass
        if dec.result is None:
            picks = [o for o in dec.options(ch)
                     if o["action"] == "pick" and o["lp"] == 0]
            if picks:
                lp.claim_option(picks[0]["id"])
        lp.apply_current(auto_choices(dec, ch))


def iconic_result(career: dict) -> dict:
    """A passed-entry-test result for choices_after_test."""
    return {"career": career["career"], "data": career, "stage": "tested",
            "test": {"passed": True}, "age_years": 3,
            "event_roll": 2, "event": "event", "event_effects": "effects"}


# ---------------------------------------------------------------------------
# Cartel source book p. 14: the corrected replacement bullets
# ---------------------------------------------------------------------------

class CartelReplacementTest(unittest.TestCase):
    def test_replacements_follow_the_errata(self):
        table = tables.career_variants_cartel()
        self.assertEqual(set(table), {"Police (beat cop)", "Corporate Executive",
                                      "Military (basic)"})
        self.assertEqual([e["career"] for e in table["Police (beat cop)"]],
                         ["Cartel Investigator"])
        self.assertEqual([e["career"] for e in table["Corporate Executive"]],
                         ["Consultant", "Lobbyist"])
        self.assertEqual([e["career"] for e in table["Military (basic)"]],
                         ["Bodyguard"])

    def test_offer_and_choice_specs(self):
        resolved = {"career": "Corporate Executive"}
        CartelCareers.offer(resolved)
        self.assertEqual(resolved["cartel_variant"], ["Consultant", "Lobbyist"])
        specs = CartelCareers.choice_specs(resolved)
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0]["options"],
                         ["Corporate Executive", "Consultant", "Lobbyist"])

        resolved = {"career": "Police (beat cop)"}
        CartelCareers.offer(resolved)
        self.assertEqual(resolved["cartel_variant"], ["Cartel Investigator"])

    def test_errata_removed_slots_offer_nothing(self):
        for career in ("Media (reporter)", "Academic (researcher)",
                       "Medical (first responder)"):
            resolved = {"career": career}
            CartelCareers.offer(resolved)
            self.assertNotIn("cartel_variant", resolved)
            self.assertEqual(CartelCareers.choice_specs(resolved), [])
            self.assertEqual(CartelCareers.skills(resolved, "mandatory skills"), [])

    def test_adopt_takes_the_chosen_replacement(self):
        resolved = {"career": "Corporate Executive"}
        CartelCareers.offer(resolved)
        row = {"career": "Corporate Executive", "attribs": {}}

        ch = Character(5)
        out = CartelCareers.adopt(ch, resolved, row, {"cartel_career": "Lobbyist"})
        self.assertEqual(out["career"], "Lobbyist")
        self.assertEqual(out["mandatory skills"],
                         ["Lifestyle", "Observation", "Persuade"])
        self.assertEqual(ch.affiliation, "Cartel")

        # keeping the rolled career changes nothing
        ch = Character(5)
        out = CartelCareers.adopt(ch, resolved, row,
                                  {"cartel_career": "Corporate Executive"})
        self.assertIs(out, row)
        self.assertIsNone(ch.affiliation)

        # a replacement of a different slot is refused
        with self.assertRaises(DecisionError):
            CartelCareers.adopt(Character(5), resolved, row,
                                {"cartel_career": "Bodyguard"})

    def test_continuation_uses_the_replaced_slot(self):
        ch = Character(5)
        ch.faction = "Capitol"
        cont = CartelCareers.continuation(ch, "continue|Bodyguard")
        self.assertIsNotNone(cont)
        self.assertEqual(cont["career"], "Bodyguard")
        column, row = career_row("Military (basic)", "Capitol")
        self.assertEqual((cont["column"], cont["roll"]), (column, row["roll"]))
        self.assertIsNone(CartelCareers.continuation(ch, "continue|ConsultantX"))
        self.assertIsNone(CartelCareers.continuation(ch, "career"))


# ---------------------------------------------------------------------------
# Core book p. 57 (errata): Signature Skills only from the first two phases
# ---------------------------------------------------------------------------

class IconicSignaturePhaseTest(unittest.TestCase):
    def specs_for(self, careers: list[str]) -> list[str]:
        ch = Character(5)
        ch.faction = "Capitol"
        ch.train_skill("Ranged Weapons", 1)
        ch.careers.extend(careers)
        dec = D7IconicCareer()
        dec.result = iconic_result(career_named("Doomtrooper"))
        return [s["name"] for s in dec.choices_after_test(ch)]

    def test_phase_two_grants_the_signature_skill(self):
        self.assertIn("signature_skill", self.specs_for(["Military (basic)"]))

    def test_phase_three_withholds_it(self):
        self.assertNotIn("signature_skill",
                         self.specs_for(["Military (basic)", "Corporate worker"]))

    def test_phase_four_withholds_it(self):
        self.assertNotIn("signature_skill",
                         self.specs_for(["Military (basic)", "Corporate worker",
                                         "Technical (repairman)"]))


# ---------------------------------------------------------------------------
# Core book p. 57 (errata): a third or fourth phase costs one extra Life point
# ---------------------------------------------------------------------------

class CareerPhaseLifePointTest(unittest.TestCase):
    def hub_options(self, careers: int, free: bool = False) -> dict:
        ch = Character(5, False, free)
        ch.careers.extend(["Military (basic)"] * careers)
        return {o["id"]: o for o in CareerHub().options(ch)}

    def test_first_two_phases_are_free(self):
        self.assertEqual(self.hub_options(0)["career"]["lp"], 0)
        self.assertEqual(self.hub_options(1)["career"]["lp"], 0)
        self.assertEqual(self.hub_options(1)["iconic"]["lp"], 0)

    def test_third_and_fourth_phases_cost_one(self):
        for total in (2, 3):
            options = self.hub_options(total)
            self.assertEqual(options["career"]["lp"], 1)
            self.assertEqual(options["iconic"]["lp"], 1)
            self.assertEqual(options["d8"]["lp"], 0)

    def test_free_method_charges_nothing(self):
        options = self.hub_options(2, free=True)
        self.assertEqual(options["career"]["lp"], 0)
        self.assertEqual(options["iconic"]["lp"], 0)

    def test_the_charge_is_spent_when_the_phase_opens(self):
        lp = Lifepath(5)
        drive_to_hub(lp, 2)
        ch = lp.character
        self.assertEqual(lp.current.key, "hub")
        options = {o["id"]: o for o in lp.current.options(ch)}
        self.assertEqual(options["career"]["lp"], 1)
        before = ch.life_points
        lp.claim_option("career")
        lp.apply_current({})
        self.assertEqual(ch.life_points, before - 1)
        # replay reproduces the charge exactly
        restored = Lifepath.from_dict(lp.to_dict())
        self.assertEqual(restored.character.life_points, ch.life_points)


# ---------------------------------------------------------------------------
# Core book p. 151 (errata): Doomtroopers increase Corruption Soak by one
# ---------------------------------------------------------------------------

class DoomtrooperCorruptionSoakTest(unittest.TestCase):
    def test_doomtrooper_applies_the_soak_for_any_faction(self):
        ch = Character(5)
        ch.faction = "Capitol"
        D7IconicCareer._apply_benefits(ch, career_named("Doomtrooper"))
        self.assertEqual(ch.capitol.corruption_soak_delta, 1)

    def test_whitestar_soak_careers_still_apply(self):
        career = next(c for c in tables.iconic_careers()
                      if c.get("corruption_soak"))
        ch = Character(5)
        ch.faction = "Whitestar"
        D7IconicCareer._apply_benefits(ch, career)
        self.assertEqual(ch.capitol.corruption_soak_delta,
                         career["corruption_soak"])
        self.assertEqual(ch.whitestar.commendations, 1)


if __name__ == "__main__":
    unittest.main()
