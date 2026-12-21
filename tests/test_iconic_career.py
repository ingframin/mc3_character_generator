"""Tests for Decision 7: joining an Iconic Career.

Covers the whole path a player takes to join an iconic career: the career
hub offering the attempt, the prerequisite filter on the option list, the
entry test (target number, successes, Life point reduction, Promotions),
applying a passed test, the failed-test record (and its player-facing
message), a sweep proving every iconic career in the tables can actually be
joined, and the web UI showing the failure message.

Run from the repository root with the project virtualenv:

    .venv\\Scripts\\python -m unittest discover -s tests -v
"""

import itertools
import json
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
import talents
import decisions.d7_iconic_career as d7mod
from data_model import Character
from decisions.base import TakesEntryTest
from decisions.d7_iconic_career import D7IconicCareer
from decisions.d7_iconic_fail import fail_notice
from errors import DecisionError
from lifepath import Lifepath


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def auto_choices(decision, character) -> dict:
    """Answer every choice spec of the decision with its first option.

    One spec per round, re-reading the specs with the answers made so far:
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


def drive(lp: Lifepath, iconic: bool = True) -> None:
    """Play the lifepath with rolls and first-option answers.

    With iconic=True the driver takes one Primary Career and then attempts an
    Iconic Career at the hub, leaving the lifepath on the "iconic" step.
    """
    while not lp.done:
        key = lp.current.key
        dec = lp.current
        ch = lp.character
        if key == "d1":
            lp.apply_current({}, {name: 5 for name in ch.attributes})
            continue
        if key == "hub":
            ids = [o["id"] for o in dec.options(ch)]
            if iconic and "iconic" in ids:
                target = "iconic"
            elif "career" in ids and len(ch.careers) < 2:
                target = "career"
            elif "d8" in ids and len(ch.careers) >= 2:
                target = "d8"
            else:
                target = "career" if "career" in ids else ids[0]
            lp.claim_option(target)
            lp.apply_current({})
            if target == "iconic":
                return
            continue
        if dec.can_roll():
            try:
                lp.roll_current()
            except DecisionError:
                pass
        if dec.result is None:
            picks = [o for o in dec.options(ch) if o["action"] == "pick"]
            if picks:
                lp.claim_option(picks[0]["id"])
        if (isinstance(dec, TakesEntryTest) and dec.result
                and dec.result.get("stage") == "test"):
            test = lp.run_entry_test(auto_choices(dec, ch))
            if not test["passed"]:
                continue
        lp.apply_current(auto_choices(dec, ch))
    if iconic:
        raise AssertionError("lifepath finished without reaching the iconic step")


def drive_to_iconic(lp: Lifepath) -> Lifepath:
    drive(lp, iconic=True)
    assert lp.current is not None and lp.current.key == "iconic"
    return lp


def career_named(name: str) -> dict:
    return next(c for c in tables.iconic_careers() if c["career"] == name)


def find_career(predicate) -> dict:
    return next(c for c in tables.iconic_careers() if predicate(c))


def strong_character(faction: str | None = None) -> Character:
    ch = Character(5, False)
    ch.faction = faction
    for attr in ch.attributes:
        ch.attributes[attr] = 8
    ch.careers.append("Corporate worker")
    return ch


def force_dice(test_case, d20_value, d6_value=1):
    """Patch the dice the iconic decision rolls with (it imports them by name)."""
    return (mock.patch.object(d7mod, "d20", lambda: d20_value),
            mock.patch.object(d7mod, "d6", lambda: d6_value))


# ---------------------------------------------------------------------------
# the tables themselves: every iconic career must be joinable data-wise
# ---------------------------------------------------------------------------

class TestIconicCareerData(unittest.TestCase):

    def test_all_referenced_skills_exist(self):
        """Every skill an iconic career names must be a real skill (a typo
        here crashes the post-test choices with 'Unknown skill')."""
        names = tables.skill_names()
        for career in tables.iconic_careers():
            for key in ("mandatory skills", "elective skills", "signature skill"):
                for skill in career.get(key, []):
                    self.assertIn(skill, names,
                                  f"{career['career']}: {key} names {skill!r}")

    def test_all_careers_have_the_required_fields(self):
        for career in tables.iconic_careers():
            for key in ("career", "prerequisites", "difficulty",
                        "mandatory skills", "elective skills"):
                self.assertIn(key, career, f"{career.get('career')}: missing {key}")
            self.assertGreaterEqual(career["difficulty"], 1)

    def test_every_iconic_career_can_be_joined(self):
        """Sweep: pick every iconic career, force the entry test to pass and
        apply it, for each faction that has faction-specific rules."""
        factions = [None, "Capitol", "Bauhaus", "Mishima", "Whitestar",
                    "Imperial", "Cybertronic", "Brotherhood", "Cartel"]
        for career in tables.iconic_careers():
            for faction in factions:
                with self.subTest(career=career["career"], faction=faction):
                    ch = strong_character(faction)
                    dec = D7IconicCareer()
                    p20, p6 = force_dice(self, 1, 1)  # every die succeeds
                    with p20, p6:
                        dec.pick(ch, career["career"])
                        choices = auto_choices(dec, ch)
                        spec = next((s for s in dec.choices(ch)
                                     if s["name"] == "lp_reduce"), None)
                        if spec:
                            choices["lp_reduce"] = spec["max"]
                        test = dec.run_test(ch, choices)
                        self.assertTrue(test["passed"], test)
                        dec.apply(ch, {"result": dec.result,
                                        "choices": auto_choices(dec, ch),
                                        "lp_spent": dec.pending_lp})
                    self.assertEqual(ch.iconic_career, career["career"])
                    self.assertIn(career["career"], ch.careers)
                    for skill in career["mandatory skills"]:
                        self.assertGreaterEqual(ch.skill(skill).expertise, 2,
                                                f"{career['career']}: {skill}")


# ---------------------------------------------------------------------------
# the hub and the prerequisite filter
# ---------------------------------------------------------------------------

class TestHubAndPrerequisites(unittest.TestCase):

    def test_hub_offers_iconic_only_after_a_primary_career(self):
        lp = Lifepath(5, False)
        while lp.current.key != "hub":
            dec, ch = lp.current, lp.character
            if dec.key == "d1":
                lp.apply_current({}, {n: 5 for n in ch.attributes})
                continue
            if dec.can_roll():
                try:
                    lp.roll_current()
                except DecisionError:
                    pass
            if dec.result is None:
                picks = [o for o in dec.options(ch) if o["action"] == "pick"]
                if picks:
                    lp.claim_option(picks[0]["id"])
            lp.apply_current(auto_choices(dec, ch))
        ids = [o["id"] for o in lp.current.options(lp.character)]
        self.assertNotIn("iconic", ids)  # no career phase yet
        lp.claim_option("career")
        lp.apply_current(auto_choices(lp.current, lp.character))
        # finish the career phase, then the hub offers the iconic attempt
        while lp.current.key == "career":
            dec, ch = lp.current, lp.character
            if dec.can_roll():
                try:
                    lp.roll_current()
                except DecisionError:
                    pass
            if dec.result is None:
                picks = [o for o in dec.options(ch) if o["action"] == "pick"]
                if picks:
                    lp.claim_option(picks[0]["id"])
            if (isinstance(dec, TakesEntryTest) and dec.result
                    and dec.result.get("stage") == "test"):
                if not lp.run_entry_test(auto_choices(dec, ch))["passed"]:
                    break
            lp.apply_current(auto_choices(dec, ch))
        ids = [o["id"] for o in lp.current.options(lp.character)]
        self.assertIn("iconic", ids)

    def test_faction_prerequisite_filters_options(self):
        ronin = career_named("Ronin")  # prerequisites: Mishima, Any Samurai
        self.assertIn("Mishima", ronin["prerequisites"])
        capitol = strong_character("Capitol")
        dec = D7IconicCareer()
        self.assertNotIn("Ronin", [o["id"] for o in dec.options(capitol)])
        mishima = strong_character("Mishima")
        mishima.social_status = "Samurai (Low Shareholder)"
        self.assertIn("Ronin", [o["id"] for o in dec.options(mishima)])
        mishima_commoner = strong_character("Mishima")
        mishima_commoner.social_status = "Commoner"
        self.assertNotIn("Ronin", [o["id"] for o in dec.options(mishima_commoner)])

    def test_brotherhood_only_prerequisite_filters_options(self):
        """The Inquisitor's 'Brotherhood only' prerequisite resolves like
        'Brotherhood': membership by birth faction or by joining (the
        affiliation). Regression: the raw string never equalled the faction
        name, so the career was hidden from every Brotherhood character."""
        inquisitor = career_named("Inquisitor")
        self.assertIn("Brotherhood only", inquisitor["prerequisites"])
        dec = D7IconicCareer()
        # a Brother who joined (affiliation, not a birth faction) and
        # holds the Mystic talent may enter the Inquisitor career
        brother = strong_character("Capitol")
        brother.affiliation = "Brotherhood"
        talents.gain(brother, "Mystic")
        self.assertIn("Inquisitor", [o["id"] for o in dec.options(brother)])
        # a birth-faction Brotherhood Mystic may enter it too
        born = strong_character("Brotherhood")
        talents.gain(born, "Mystic")
        self.assertIn("Inquisitor", [o["id"] for o in dec.options(born)])
        # without the Mystic talent the career stays hidden
        novice = strong_character("Capitol")
        novice.affiliation = "Brotherhood"
        self.assertNotIn("Inquisitor", [o["id"] for o in dec.options(novice)])
        # and a Mystic outside the Brotherhood may not take it
        outsider = strong_character("Capitol")
        talents.gain(outsider, "Mystic")
        self.assertNotIn("Inquisitor", [o["id"] for o in dec.options(outsider)])

    def test_fame_prerequisite_filters_options(self):
        celebrity = find_career(lambda c: any(p.startswith("Fame")
                                              for p in c["prerequisites"]))
        ch = strong_character("Capitol")
        ch.capitol.fame = 0
        dec = D7IconicCareer()
        self.assertNotIn(celebrity["career"], [o["id"] for o in dec.options(ch)])
        ch.capitol.fame = 1
        self.assertIn(celebrity["career"], [o["id"] for o in dec.options(ch)])

    def test_skill_expertise_prerequisite_filters_options(self):
        hussar = career_named("Bone Hussar")  # Whitestar, Close Combat Expertise 1
        ch = strong_character("Whitestar")
        dec = D7IconicCareer()
        self.assertNotIn("Bone Hussar", [o["id"] for o in dec.options(ch)])
        ch.train_skill("Close Combat", 1)
        self.assertIn("Bone Hussar", [o["id"] for o in dec.options(ch)])

    def test_bauhaus_specific_prerequisites_override_the_general_ones(self):
        merchant = find_career(lambda c: "bauhaus_prerequisites" in c)
        self.assertIn("Bauhaus", merchant["prerequisites"])
        # the general prerequisites also demand Space Expertise 1, which the
        # character lacks: only the Bauhaus variant (status only) can let it in
        bauhaus = strong_character("Bauhaus")
        bauhaus.social_status = "Retainer"  # passes the Bauhaus variant
        dec = D7IconicCareer()
        self.assertIn(merchant["career"], [o["id"] for o in dec.options(bauhaus)])
        bauhaus.social_status = "Commoner"  # below Retainer: fails the variant
        self.assertNotIn(merchant["career"], [o["id"] for o in dec.options(bauhaus)])

    def test_pick_unknown_career_raises(self):
        dec = D7IconicCareer()
        with self.assertRaises(DecisionError):
            dec.pick(strong_character(), "Not A Real Career")


# ---------------------------------------------------------------------------
# the entry test itself
# ---------------------------------------------------------------------------

class TestEntryTestMechanics(unittest.TestCase):

    def test_requires_a_pick_first(self):
        dec = D7IconicCareer()
        with self.assertRaises(DecisionError):
            dec.run_test(strong_character(), {})

    def test_pick_enters_the_test_stage_with_choices(self):
        dec = D7IconicCareer()
        ch = strong_character()
        dec.pick(ch, "Heretic")
        self.assertEqual(dec.result["stage"], "test")
        names = [s["name"] for s in dec.choices(ch)]
        self.assertIn("test_skill", names)
        self.assertIn("lp_reduce", names)
        skill_spec = next(s for s in dec.choices(ch) if s["name"] == "test_skill")
        self.assertEqual(skill_spec["options"], career_named("Heretic")["mandatory skills"])

    def test_tn_is_attribute_plus_expertise(self):
        dec = D7IconicCareer()
        ch = strong_character()
        ch.attributes["Mental Strength"] = 6  # Willpower's attribute
        ch.train_skill("Willpower", 2)
        dec.pick(ch, "Heretic")
        p20, _ = force_dice(self, 20)
        with p20:
            test = dec.run_test(ch, {"test_skill": "Willpower", "lp_reduce": 0,
                                     "difficulty_choice": "1", "patron": "Ilian"})
        self.assertEqual(test["tn"], 8)
        self.assertFalse(test["passed"])

    def test_successes_count_dice_at_or_below_tn_plus_focus(self):
        dec = D7IconicCareer()
        ch = strong_character()
        ch.attributes["Mental Strength"] = 5  # TN 5 with no expertise
        ch.train_skill("Willpower", 1)  # store the entry, then shape it
        will = ch.skill("Willpower")
        will.expertise = 0
        will.focus = 3
        dec.pick(ch, "Heretic")  # difficulty 1
        p20 = mock.patch.object(d7mod, "d20", side_effect=itertools.cycle([2, 7]))
        with p20:
            test = dec.run_test(ch, {"test_skill": "Willpower", "lp_reduce": 0,
                                     "difficulty_choice": "1", "patron": "Ilian"})
        # die 2: <= TN 5 and <= focus 3 -> 2 successes; die 7: neither
        self.assertEqual(test["dice"], [2, 7])
        self.assertEqual(test["successes"], 2)
        self.assertTrue(test["passed"])

    def test_life_points_reduce_difficulty_capped(self):
        hussar = career_named("Bone Hussar")  # difficulty 3
        dec = D7IconicCareer()
        ch = strong_character("Whitestar")
        ch.life_points = 5
        dec.pick(ch, "Bone Hussar")
        p20, _ = force_dice(self, 20)  # fail either way
        with p20:
            test = dec.run_test(ch, {"test_skill": "Close Combat", "lp_reduce": 99})
        # capped at min(3, LP, difficulty - 1) = 2, so difficulty 3 -> 1
        self.assertEqual(test["lp_reduce"], 2)
        self.assertEqual(test["difficulty"], 1)
        self.assertEqual(test["base_difficulty"], 3)
        self.assertEqual(dec.pending_lp, 2)

    def test_promotions_add_extra_dice_for_bauhaus(self):
        dec = D7IconicCareer()
        ch = strong_character("Bauhaus")
        ch.bauhaus.promotions = 2
        dec.pick(ch, "Heretic")
        rolls = itertools.cycle([1, 20, 20, 20])
        with mock.patch.object(d7mod, "d20", lambda: next(rolls)):
            test = dec.run_test(ch, {"test_skill": "Willpower", "lp_reduce": 0,
                                      "promotions_spent": 2,
                                      "difficulty_choice": "1", "patron": "Ilian"})
        self.assertEqual(len(test["dice"]), 4)
        self.assertEqual(test["promotions_spent"], 2)
        self.assertTrue(test["passed"])  # the 1 succeeds against difficulty 1

    def test_difficulty_choice_is_validated(self):
        artist = career_named("Martial Artist")  # difficulty_choice [1, 2, 3]
        self.assertEqual(artist["difficulty_choice"], [1, 2, 3])
        dec = D7IconicCareer()
        ch = strong_character()
        dec.pick(ch, "Martial Artist")
        with self.assertRaises(DecisionError):
            dec.run_test(ch, {"test_skill": artist["mandatory skills"][0],
                              "difficulty_choice": "5", "lp_reduce": 0})
        p20, _ = force_dice(self, 20)
        with p20:
            test = dec.run_test(ch, {"test_skill": artist["mandatory skills"][0],
                                      "difficulty_choice": "3", "lp_reduce": 0})
        self.assertEqual(test["base_difficulty"], 3)

    def test_missing_skill_choice_raises(self):
        dec = D7IconicCareer()
        ch = strong_character()
        dec.pick(ch, "Heretic")
        with self.assertRaises(DecisionError):
            dec.run_test(ch, {"lp_reduce": 0})


# ---------------------------------------------------------------------------
# joining after a passed test, via the lifepath controller
# ---------------------------------------------------------------------------

class TestJoiningIconicCareer(unittest.TestCase):

    def test_passed_test_lets_the_character_join(self):
        lp = drive_to_iconic(Lifepath(5, False))
        dec, ch = lp.current, lp.character
        options = dec.options(ch)
        self.assertTrue(options, "no iconic career available for the test character")
        lp.claim_option(options[0]["id"])
        career = dec.result["career"]
        p20, p6 = force_dice(self, 1, 1)
        with p20, p6:
            test = lp.run_entry_test(auto_choices(dec, ch))
        self.assertTrue(test["passed"])
        age_before = ch.age
        lp.apply_current(auto_choices(dec, ch))
        self.assertEqual(ch.iconic_career, career)
        self.assertIn(career, ch.careers)
        self.assertGreater(ch.age, age_before)
        data = career_named(career)
        for skill in data["mandatory skills"]:
            self.assertGreaterEqual(ch.skill(skill).expertise, 2)
        self.assertEqual(lp.history[-1]["key"], "iconic")
        self.assertEqual(lp.current.key, "hub")
        # only one iconic career per character: the hub no longer offers it
        ids = [o["id"] for o in lp.current.options(ch)]
        self.assertNotIn("iconic", ids)

    def test_cannot_apply_a_failed_test(self):
        dec = D7IconicCareer()
        ch = strong_character()
        dec.pick(ch, "Heretic")
        p20, _ = force_dice(self, 20)
        with p20:
            test = dec.run_test(ch, {"test_skill": "Willpower", "lp_reduce": 0,
                                     "difficulty_choice": "1", "patron": "Ilian"})
        self.assertFalse(test["passed"])
        with self.assertRaises(DecisionError):
            dec.apply(ch, {"result": dec.result, "choices": {}, "lp_spent": 0})
        self.assertIsNone(ch.iconic_career)

    def test_applied_iconic_career_survives_serialization(self):
        lp = drive_to_iconic(Lifepath(5, False))
        dec, ch = lp.current, lp.character
        lp.claim_option(dec.options(ch)[0]["id"])
        p20, p6 = force_dice(self, 1, 1)
        with p20, p6:
            lp.run_entry_test(auto_choices(dec, ch))
        lp.apply_current(auto_choices(dec, ch))
        restored = Lifepath.from_dict(json.loads(lp.to_json()))
        self.assertEqual(restored.character.iconic_career, ch.iconic_career)
        self.assertEqual(restored.character.careers, ch.careers)
        self.assertEqual(restored.character.skills.keys(), ch.skills.keys())
        self.assertEqual(restored.character.age, ch.age)


# ---------------------------------------------------------------------------
# failing the entry test: the record, the lost Life points, the message
# ---------------------------------------------------------------------------

class TestFailedEntryTest(unittest.TestCase):

    def _fail_at_iconic(self, lp):
        dec, ch = lp.current, lp.character
        lp.claim_option(dec.options(ch)[0]["id"])
        career = dec.result["career"]
        choices = auto_choices(dec, ch)
        # choose the highest difficulty so the Life point reduction the
        # form allows is actually spendable at the chosen difficulty
        diff = next((s for s in dec.choices(ch)
                     if s["name"] == "difficulty_choice"), None)
        if diff:
            choices["difficulty_choice"] = diff["options"][-1]
        spec = next(s for s in dec.choices(ch) if s["name"] == "lp_reduce")
        choices["lp_reduce"] = spec["max"]  # spend as much as allowed
        p20, _ = force_dice(self, 20)
        with p20:
            test = lp.run_entry_test(choices)
        return career, test, test["lp_reduce"]

    def test_failed_test_returns_to_the_hub_and_records_the_fail(self):
        lp = drive_to_iconic(Lifepath(5, False))
        ch = lp.character
        lp_before = ch.life_points
        career, test, spent = self._fail_at_iconic(lp)
        self.assertFalse(test["passed"])
        self.assertEqual(lp.current.key, "hub")
        self.assertEqual(lp.history[-1]["key"], "iconic_fail")
        self.assertIsNone(ch.iconic_career)
        self.assertNotIn(career, ch.careers)
        # the Life points spent on difficulty reduction are lost
        self.assertEqual(ch.life_points, lp_before - spent)
        # the hub still offers another attempt (no iconic career was taken)
        ids = [o["id"] for o in lp.current.options(ch)]
        self.assertIn("iconic", ids)

    def test_failed_test_sets_a_player_facing_notice(self):
        lp = drive_to_iconic(Lifepath(5, False))
        career, test, _ = self._fail_at_iconic(lp)
        notice = lp.pop_notice()
        self.assertIsNotNone(notice)
        self.assertIn("Failed the entry test", notice)
        self.assertIn(career, notice)
        self.assertIn(test["skill"], notice)
        self.assertIn("Primary Career", notice)
        self.assertIsNone(lp.pop_notice())  # shown once

    def test_failed_test_is_logged_with_details(self):
        lp = drive_to_iconic(Lifepath(5, False))
        career, test, spent = self._fail_at_iconic(lp)
        entry = lp.character.background[-1]
        self.assertIn("Failed the entry test", entry)
        self.assertIn(career, entry)
        self.assertIn("Primary Career", entry)
        if spent:
            self.assertIn("Life point", entry)
        # replay reproduces the same message
        restored = Lifepath.from_dict(json.loads(lp.to_json()))
        self.assertEqual(restored.character.background[-1], entry)
        self.assertEqual(restored.character.life_points, lp.character.life_points)

    def test_fail_notice_wording(self):
        result = {"career": "Ronin", "lp_spent": 2,
                  "test": {"skill": "Close Combat", "tn": 7, "difficulty": 2,
                           "dice": [18, 15], "successes": 0}}
        message = fail_notice(result)
        self.assertIn("Ronin", message)
        self.assertIn("Close Combat TN 7 against D2", message)
        self.assertIn("[18, 15]", message)
        self.assertIn("0 successes", message)
        self.assertIn("Primary Career", message)
        self.assertIn("2 Life point", message)
        # without details it still says what happens
        self.assertIn("Primary Career", fail_notice({"lp_spent": 0}))

    def test_undo_after_a_failed_test(self):
        lp = drive_to_iconic(Lifepath(5, False))
        self._fail_at_iconic(lp)
        self.assertTrue(lp.undo())
        self.assertEqual(lp.current.key, "iconic")  # back at the attempt
        self.assertIsNone(lp.character.iconic_career)


# ---------------------------------------------------------------------------
# the web UI: the failure message must be visible after the redirect
# ---------------------------------------------------------------------------

class TestWebappFailMessage(unittest.TestCase):

    def setUp(self):
        from webapp.app import app
        from webapp.session import sessions
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.sessions = sessions
        self.client.get("/standard_generation")
        self.lp = drive_to_iconic(sessions.current)

    def _post_test(self, choices):
        from werkzeug.datastructures import MultiDict
        form = MultiDict({"action": "test"})
        for key, value in choices.items():
            if isinstance(value, list):
                form.setlist(key, value)
            else:
                form[key] = str(value)
        return self.client.post("/decision/iconic", data=form,
                                follow_redirects=False)

    def test_failed_entry_test_shows_a_message_on_the_next_page(self):
        lp = self.lp
        dec, ch = lp.current, lp.character
        options = dec.options(ch)
        self.assertTrue(options)
        career = options[0]["id"]
        r = self.client.post("/decision/iconic",
                             data={"action": "option", "option_id": career})
        self.assertEqual(r.status_code, 200)
        p20, _ = force_dice(self, 20)
        with p20:
            r = self._post_test(auto_choices(lp.current, lp.character))
        self.assertEqual(r.status_code, 302)  # the fail commits and redirects
        self.assertIn("/decision/hub", r.headers["Location"])
        page = self.client.get(r.headers["Location"]).data.decode()
        self.assertIn('class="notice"', page)
        self.assertIn("Failed the entry test", page)
        self.assertIn(career, page)
        self.assertIn("Primary Career", page)
        # shown once: a later render of the same page has no notice
        page2 = self.client.get("/decision/hub").data.decode()
        self.assertNotIn('class="notice"', page2)

    def test_passed_entry_test_shows_the_result_and_can_be_applied(self):
        lp = self.lp
        dec, ch = lp.current, lp.character
        career = dec.options(ch)[0]["id"]
        self.client.post("/decision/iconic",
                         data={"action": "option", "option_id": career})
        p20, p6 = force_dice(self, 1, 1)
        with p20, p6:
            r = self._post_test(auto_choices(lp.current, lp.character))
        self.assertEqual(r.status_code, 200)  # passed: stay on the page
        page = r.data.decode()
        self.assertIn("PASSED", page)
        self.assertIn('value="apply"', page)
        # confirm the career
        from werkzeug.datastructures import MultiDict
        form = MultiDict({"action": "apply"})
        for key, value in auto_choices(lp.current, lp.character).items():
            if isinstance(value, list):
                form.setlist(key, value)
            else:
                form[key] = str(value)
        r = self.client.post("/decision/iconic", data=form,
                              follow_redirects=False)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(ch.iconic_career, career)
        self.assertIn(career, ch.careers)


# ---------------------------------------------------------------------------
# the core book's Heretic Iconic Career (p. 58): difficulty 1-3 chosen by the
# player, Dark Gifts instead of talents, patron Apostle chosen on entry
# ---------------------------------------------------------------------------

class TestHereticIconicCareer(unittest.TestCase):

    def test_offered_with_the_difficulty_choice_note(self):
        dec = D7IconicCareer()
        ch = strong_character()
        option = next(o for o in dec.options(ch) if o["id"] == "Heretic")
        self.assertEqual(option["note"], "Difficulty 1-3 (your choice)")

    def test_test_stage_offers_patron_and_difficulty_choice(self):
        dec = D7IconicCareer()
        ch = strong_character()
        dec.pick(ch, "Heretic")
        specs = {s["name"]: s for s in dec.choices(ch)}
        self.assertEqual(specs["difficulty_choice"]["options"], ["1", "2", "3"])
        self.assertIn("Ilian", specs["patron"]["options"])
        # Life points may reduce up to the highest selectable difficulty
        self.assertEqual(specs["lp_reduce"]["max"], 2)

    def test_hidden_from_and_refused_for_existing_heretics(self):
        from decisions import heretic
        dec = D7IconicCareer()
        ch = strong_character()
        heretic.enter(ch, "Ilian", "Dark Curse")
        self.assertNotIn("Heretic", {o["id"] for o in dec.options(ch)})
        with self.assertRaises(DecisionError):
            dec.pick(ch, "Heretic")

    def test_patron_is_required_for_the_test(self):
        dec = D7IconicCareer()
        ch = strong_character()
        dec.pick(ch, "Heretic")
        with self.assertRaises(DecisionError):
            dec.run_test(ch, {"test_skill": "Willpower", "lp_reduce": 0,
                              "difficulty_choice": "1"})

    def test_entry_grants_gifts_instead_of_talents_and_converts(self):
        import decisions.d7_iconic_career as d7mod
        dec = D7IconicCareer()
        ch = strong_character()
        dec.pick(ch, "Heretic")
        rolls = itertools.cycle([3, 4, 20, 20])  # two successes
        with mock.patch.object(d7mod, "d20", lambda: next(rolls)):
            test = dec.run_test(ch, {"test_skill": "Willpower",
                                     "difficulty_choice": "2", "lp_reduce": 0,
                                     "patron": "Semai"})
        self.assertTrue(test["passed"])
        self.assertEqual(dec.result["patron"], "Semai")

        specs = {s["name"]: s for s in dec.choices_after_test(ch)}
        self.assertNotIn("talents_1", specs)
        gifts = specs["iconic_gifts"]
        self.assertEqual(gifts["count"], 2)  # the chosen difficulty
        self.assertIn("Well of Despair", gifts["options"])   # Semai pattern
        self.assertIn("Dark Acuity", gifts["options"])        # general list
        self.assertNotIn("Call the Wild Hunt", gifts["options"])  # Ilian
        # the cult's extra Elective option widens the choice, as on a join
        self.assertIn("Lifestyle", specs["elective_skills"]["options"])

        dec.apply(ch, {"result": dec.result, "lp_spent": 0,
                       "choices": {"elective_skills": ["Mysticism",
                                                       "Close Combat"],
                                   "iconic_gifts": ["Dark Curse",
                                                    "Well of Despair"]}})
        self.assertEqual(ch.affiliation, "Heretic")
        self.assertEqual(ch.heretic.cult, "Semai")
        self.assertEqual(ch.heretic.rank, 1)
        self.assertEqual(ch.heretic.gifts, ["Dark Curse", "Well of Despair"])
        self.assertIn("Secret Kohort", ch.talents)
        self.assertEqual(ch.iconic_career, "Heretic")
        self.assertIn("SMG", ch.equipment)

    def test_entry_survives_serialization(self):
        import decisions.d7_iconic_career as d7mod
        lp = drive_to_iconic(Lifepath(5, False))
        dec, ch = lp.current, lp.character
        lp.claim_option("Heretic")
        rolls = itertools.cycle([3, 4, 20, 20])
        with mock.patch.object(d7mod, "d20", lambda: next(rolls)):
            test = lp.run_entry_test({"test_skill": "Willpower",
                                      "difficulty_choice": "2", "lp_reduce": 0,
                                      "patron": "Muawijhe"})
        self.assertTrue(test["passed"])
        specs = {s["name"]: s for s in dec.choices_after_test(ch)}
        choices = {"elective_skills": specs["elective_skills"]["options"][:2],
                   "iconic_gifts": ["Lunacy", "Waking Nightmare"]}
        if "signature_skill" in specs:
            choices["signature_skill"] = specs["signature_skill"]["options"][0]
        lp.apply_current(choices)
        self.assertEqual(ch.affiliation, "Heretic")
        restored = Lifepath.from_dict(json.loads(lp.to_json()))
        self.assertEqual(restored.character.to_dict(), ch.to_dict())


# ---------------------------------------------------------------------------
# the Dark Soul cult Iconic Careers (Void Weaver, Frozen Soul, ...)
# ---------------------------------------------------------------------------

class TestCultIconicCareers(unittest.TestCase):
    """The Dark Soul cult-chapter Iconic Careers: 'Heretic of <Apostle>'
    prerequisites, the Pattern Gift choice and the fixed Gifts they grant.

    CULT_CAREERS pins each career's cult, the skills its prerequisites
    demand and the Gifts it grants: "pattern" for a Gift chosen from the
    cult's own Pattern, a list of fixed Gift names, or None.
    """

    CULT_CAREERS = {
        "Void Weaver": ("Ilian", [("Mysticism", 2), ("Insight", 1)], None),
        "Frozen Soul": ("Ilian", [("Stealth", 2), ("Persuade", 1)],
                        ["Dark Ward", "Obfuscation"]),
        "Destroyer": ("Algeroth", [("Close Combat", 2)], None),
        "Technomancer": ("Algeroth", [("Mechanics", 2), ("Sciences", 1)], None),
        "Strain Weaver": ("Demnogonis", [("Medicine", 2)], "pattern"),
        "Dark Carrier": ("Demnogonis", [("Treatment", 1), ("Survival", 1)],
                         ["See Sickness"]),
        "Engineers of Corruption": ("Semai", [("Lifestyle", 2),
                                             ("Persuade", 2)], "pattern"),
        "Reaper": ("Semai", [("Close Combat", 2), ("Stealth", 2)], None),
        "Eater of Souls": ("Muawijhe", [("Persuade", 2), ("Willpower", 2)],
                           "pattern"),
        "Dread Shadow": ("Muawijhe", [("Stealth", 2), ("Willpower", 2)],
                         "pattern"),
    }

    #: the two Heretic Iconic Careers every cult shares
    SHARED = ("Seeker", "Master of Rites")

    def _heretic(self, apostle, skills=()):
        from decisions import heretic
        ch = strong_character("Capitol")
        heretic.enter(ch, apostle, "Dark Curse")
        self._train(ch, skills)
        return ch

    @staticmethod
    def _train(ch, skills):
        for skill, rank in skills:
            while ch.skill(skill).expertise < rank:
                ch.train_skill(skill, 1)

    def _dice(self):
        """Minimum dice everywhere, with the Heretic parity check coming up
        mixed (one odd, one even) so no Heretic event table roll interferes
        with the career assertions."""
        import dice
        from decisions import heretic as heretic_mod
        parity = itertools.cycle([1, 2])
        return (mock.patch.object(dice, "randint", lambda a, b: a),
                mock.patch.object(heretic_mod, "d20", lambda: next(parity)))

    def _join(self, ch, career):
        """Pick the career, pass the entry test (minimum dice, maximum Life
        point reduction) and apply it; returns the decision."""
        dec = D7IconicCareer()
        self.assertIn(career, {o["id"] for o in dec.options(ch)})
        p_randint, p_parity = self._dice()
        with p_randint, p_parity:
            dec.pick(ch, career)
            choices = auto_choices(dec, ch)
            spec = next((s for s in dec.choices(ch)
                         if s["name"] == "lp_reduce"), None)
            if spec:
                choices["lp_reduce"] = spec["max"]
            test = dec.run_test(ch, choices)
            self.assertTrue(test["passed"], test)
            dec.apply(ch, {"result": dec.result,
                           "choices": auto_choices(dec, ch),
                           "lp_spent": dec.pending_lp})
        return dec

    def test_table_matches_the_expectation_map(self):
        careers = {c["career"]: c for c in tables.iconic_careers_heretic()}
        self.assertEqual(set(careers) - set(self.SHARED),
                         set(self.CULT_CAREERS))
        apostles = {c["apostle"] for c in tables.heretic_cults()}
        general = set(tables.dark_gifts())
        for name, (apostle, _skills, gifts) in self.CULT_CAREERS.items():
            with self.subTest(career=name):
                career = careers[name]
                self.assertIn(apostle, apostles)
                self.assertIn(f"Heretic of {apostle}", career["prerequisites"])
                pattern = career.get("granted_dark_gift_pattern")
                fixed = (career.get("granted_dark_gifts")
                         or ([career["granted_dark_gift"]]
                             if career.get("granted_dark_gift") else []))
                if gifts == "pattern":
                    self.assertEqual(pattern, apostle)
                    self.assertTrue(tables.dark_gift_pattern(apostle))
                    self.assertEqual(fixed, [])
                else:
                    self.assertIsNone(pattern)
                    self.assertEqual(fixed, gifts or [])
                    for gift in fixed:
                        self.assertIn(gift, general
                                      | set(tables.dark_gift_pattern(apostle)))

    def test_cult_prerequisite_filters_options(self):
        apostles = sorted({c["apostle"] for c in tables.heretic_cults()})
        for name, (apostle, skills, _gifts) in self.CULT_CAREERS.items():
            with self.subTest(career=name):
                dec = D7IconicCareer()
                # the right cult, with the skills, is offered the career
                ch = self._heretic(apostle, skills)
                self.assertIn(name, {o["id"] for o in dec.options(ch)})
                # another cult with the same skills is not
                other = next(a for a in apostles if a != apostle)
                ch = self._heretic(other, skills)
                self.assertNotIn(name, {o["id"] for o in dec.options(ch)})
                # and neither is a non-Heretic, however skilled
                ch = strong_character("Capitol")
                self._train(ch, skills)
                self.assertNotIn(name, {o["id"] for o in dec.options(ch)})

    def test_every_cult_career_joins(self):
        for name, (apostle, skills, gifts) in self.CULT_CAREERS.items():
            with self.subTest(career=name):
                ch = self._heretic(apostle, skills)
                rank = ch.heretic.rank
                self._join(ch, name)
                self.assertEqual(ch.iconic_career, name)
                self.assertIn(name, ch.careers)
                self.assertEqual(ch.heretic.rank, rank + 1)  # Rank up
                career = next(c for c in tables.iconic_careers_heretic()
                             if c["career"] == name)
                for skill in career["mandatory skills"]:
                    self.assertGreaterEqual(ch.skill(skill).expertise, 2)
                granted = [g for g in ch.heretic.gifts if g != "Dark Curse"]
                if gifts == "pattern":
                    # the chosen Gift comes from the cult's own Pattern
                    self.assertEqual(len(granted), 1)
                    self.assertIn(granted[0],
                                  tables.dark_gift_pattern(apostle))
                elif gifts:
                    for gift in gifts:
                        self.assertIn(gift, ch.heretic.gifts)
                else:
                    self.assertEqual(granted, [])

    def test_pattern_gift_spec_offers_the_cults_pattern(self):
        for name, (apostle, skills, gifts) in self.CULT_CAREERS.items():
            if gifts != "pattern":
                continue
            with self.subTest(career=name):
                dec = D7IconicCareer()
                ch = self._heretic(apostle, skills)
                p_randint, p_parity = self._dice()
                with p_randint, p_parity:
                    dec.pick(ch, name)
                    choices = auto_choices(dec, ch)
                    spec = next((s for s in dec.choices(ch)
                                 if s["name"] == "lp_reduce"), None)
                    if spec:
                        choices["lp_reduce"] = spec["max"]
                    test = dec.run_test(ch, choices)
                    self.assertTrue(test["passed"], test)
                specs = {s["name"]: s for s in dec.choices_after_test(ch)}
                self.assertEqual(specs["pattern_gift"]["options"],
                                 tables.dark_gift_pattern(apostle))

    def test_any_of_prerequisite_accepts_either_skill(self):
        # the Destroyer asks for Close Combat 2 *or* Ranged Weapons 2
        dec = D7IconicCareer()
        ch = self._heretic("Algeroth", [("Ranged Weapons", 2)])
        self.assertIn("Destroyer", {o["id"] for o in dec.options(ch)})
        ch = self._heretic("Algeroth", [("Close Combat", 2)])
        self.assertIn("Destroyer", {o["id"] for o in dec.options(ch)})
        ch = self._heretic("Algeroth", [("Close Combat", 1),
                                        ("Ranged Weapons", 1)])
        self.assertNotIn("Destroyer", {o["id"] for o in dec.options(ch)})

    def test_free_method_joins_a_cult_career(self):
        from decisions import heretic
        ch = Character(0, False, True)
        ch.faction = "Capitol"
        for attr in ch.attributes:
            ch.attributes[attr] = 8
        heretic.enter(ch, "Muawijhe", "Dark Curse")
        self._train(ch, [("Persuade", 2), ("Willpower", 2)])
        dec = D7IconicCareer()
        self.assertIn("Eater of Souls", {o["id"] for o in dec.options(ch)})
        p_randint, p_parity = self._dice()
        with p_randint, p_parity:
            dec.pick(ch, "Eater of Souls")
            # the free method picks the career event instead of rolling it
            pending = dec.pending_options(ch)
            dec.pick_pending(ch, pending[0]["id"])
            specs = {s["name"] for s in dec.choices(ch)}
            self.assertIn("pattern_gift", specs)
            dec.apply(ch, {"result": dec.result,
                           "choices": auto_choices(dec, ch), "lp_spent": 0})
        self.assertEqual(ch.iconic_career, "Eater of Souls")
        self.assertEqual(ch.heretic.rank, 2)
        granted = [g for g in ch.heretic.gifts if g != "Dark Curse"]
        self.assertEqual(len(granted), 1)
        self.assertIn(granted[0], tables.dark_gift_pattern("Muawijhe"))

    def test_no_pattern_gift_spec_for_non_heretics(self):
        # the data-wise join sweep picks every career for every faction; a
        # non-Heretic must not be asked for a Pattern Gift
        dec = D7IconicCareer()
        ch = strong_character("Capitol")
        p_randint, p_parity = self._dice()
        with p_randint, p_parity:
            dec.pick(ch, "Strain Weaver")
            choices = auto_choices(dec, ch)
            spec = next((s for s in dec.choices(ch)
                         if s["name"] == "lp_reduce"), None)
            if spec:
                choices["lp_reduce"] = spec["max"]
            test = dec.run_test(ch, choices)
            self.assertTrue(test["passed"], test)
            specs = {s["name"] for s in dec.choices_after_test(ch)}
            self.assertNotIn("pattern_gift", specs)
            dec.apply(ch, {"result": dec.result,
                           "choices": auto_choices(dec, ch),
                           "lp_spent": dec.pending_lp})
        self.assertEqual(ch.iconic_career, "Strain Weaver")
        self.assertEqual(ch.heretic.gifts, [])


if __name__ == "__main__":
    unittest.main()
