"""Tests for the iconic career's sequential talent dropdowns (Decision 7).

A career that awards several talents shows one dropdown per award. Each
dropdown offers the talents eligible once the career's own training (its
mandatory skills and the electives chosen in the same form — apply() trains
skills before it grants talents) and the earlier picks are accounted for, so
a second or third pick can go further down a talent tree than the first —
the Aspects of the Art included, with the single-Aspect lock they impose.

Covers: the dropdown specs and their simulated options, the career-training
and elective basis, the Art chains and the Aspect lock, apply-time
validation (including the rejections), the pre-dropdown archive format, and
the web layer's refresh round-trip that re-renders the form as the player
picks.

Run from the repository root with the project virtualenv:

    .venv\\Scripts\\python -m unittest discover -s tests -v
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
import talents
from data_model import Character
from decisions.choices import talents_for
from decisions.d7_iconic_career import D7IconicCareer
from decisions.registry import build
from errors import DecisionError


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def career_named(name: str) -> dict:
    return next(c for c in tables.iconic_careers() if c["career"] == name)


def iconic_result(career: dict, difficulty: int | None = None) -> dict:
    """A passed-entry-test result, as choices_after_test, apply and the
    decision page template read it."""
    test = {"skill": career["mandatory skills"][0], "attribute": "Physique",
            "tn": 7, "difficulty": difficulty or career["difficulty"],
            "base_difficulty": difficulty or career["difficulty"],
            "lp_reduce": 0, "promotions_spent": 0,
            "dice": [1, 1], "successes": 2, "passed": True}
    return {"career": career["career"], "data": career, "stage": "tested",
            "test": test, "age_years": 3,
            "event_roll": 2, "event": "event", "event_effects": "effects"}


def decision_for(character: Character, career: dict,
                 difficulty: int | None = None) -> D7IconicCareer:
    dec = D7IconicCareer()
    dec.result = iconic_result(career, difficulty)
    return dec


def specs_by_name(dec, character, answers=None) -> dict:
    return {s["name"]: s for s in dec.choices_after_test(character, answers)}


def award_skills_of(career: dict) -> list[str]:
    """The skills a career's talent text names (the d7 derivation)."""
    text = talents.as_text(career["talents"])
    skills = sorted(s for s in tables.skill_names() if s in text)
    return skills or career["mandatory skills"] + career["elective skills"]


def apply_career(dec, character, choices: dict) -> None:
    dec.apply(character, {"result": dec.result, "choices": choices,
                          "lp_spent": 0})


BONE_HUSSAR_ELECTIVES = ["Close Combat", "Resistance"]


# ---------------------------------------------------------------------------
# the dropdown specs
# ---------------------------------------------------------------------------

class TestDropdownSpecs(unittest.TestCase):
    def test_one_dropdown_per_award(self):
        ch = Character(5)
        ch.faction = "Whitestar"
        specs = specs_by_name(decision_for(ch, career_named("Bone Hussar")), ch)
        for i in (1, 2, 3):
            self.assertIn(f"talents_{i}", specs)
            self.assertEqual(specs[f"talents_{i}"]["kind"], "select")
        self.assertNotIn("talents_4", specs)
        # the old flat checkbox spec is gone
        self.assertNotIn("talents", specs)

    def test_a_single_award_gets_one_dropdown(self):
        ch = Character(5)
        specs = specs_by_name(
            decision_for(ch, career_named("Corporate Samurai")), ch)
        self.assertIn("talents_1", specs)
        self.assertNotIn("talents_2", specs)

    def test_talents_from_difficulty_sets_the_dropdown_count(self):
        ch = Character(5)
        artist = career_named("Martial Artist")
        specs = specs_by_name(decision_for(ch, artist, difficulty=3), ch)
        self.assertIn("talents_3", specs)
        specs = specs_by_name(decision_for(ch, artist, difficulty=1), ch)
        self.assertIn("talents_1", specs)
        self.assertNotIn("talents_2", specs)

    def test_later_dropdowns_wait_for_the_earlier_picks(self):
        ch = Character(5)
        ch.faction = "Whitestar"
        specs = specs_by_name(decision_for(ch, career_named("Bone Hussar")), ch)
        # no answers yet: only the first dropdown offers anything
        self.assertTrue(specs["talents_1"]["options"])
        self.assertEqual(specs["talents_2"]["options"], [])
        self.assertEqual(specs["talents_2"]["empty_hint"],
                         "Choose Talent 1 first")
        self.assertEqual(specs["talents_3"]["empty_hint"],
                         "Choose Talent 1 first")

    def test_the_dropdowns_mark_the_form_for_refresh(self):
        ch = Character(5)
        ch.faction = "Whitestar"
        specs = specs_by_name(decision_for(ch, career_named("Bone Hussar")), ch)
        self.assertTrue(specs["talents_1"].get("refresh_on_change"))
        self.assertTrue(specs["elective_skills"].get("refresh_on_change"))


# ---------------------------------------------------------------------------
# going further down a tree with the second and third picks
# ---------------------------------------------------------------------------

class TestSequentialEligibility(unittest.TestCase):
    def setUp(self):
        self.ch = Character(5)
        self.ch.faction = "Whitestar"
        self.career = career_named("Bone Hussar")  # three talents, trains Acrobatics
        self.dec = decision_for(self.ch, self.career)

    def test_the_second_dropdown_offers_what_the_first_unlocks(self):
        first = specs_by_name(self.dec, self.ch)["talents_1"]["options"]
        self.assertIn("Graceful", first)
        self.assertNotIn("Strong Legs", first)  # needs Graceful, not yet owned

        specs = specs_by_name(self.dec, self.ch, {"talents_1": "Graceful"})
        second = specs["talents_2"]["options"]
        self.assertIn("Strong Legs", second)     # unlocked by the first pick
        self.assertNotIn("Graceful", second)     # no duplicate picks
        self.assertNotIn("Catfall", second)      # still needs Strong Legs

    def test_the_third_dropdown_goes_further_down_the_tree(self):
        answers = {"talents_1": "Graceful", "talents_2": "Strong Legs"}
        specs = specs_by_name(self.dec, self.ch, answers)
        third = specs["talents_3"]["options"]
        self.assertIn("Catfall", third)          # Strong Legs + Acrobatics 2
        self.assertNotIn("Strong Legs", third)
        self.assertNotIn("Graceful", third)

    def test_the_careers_own_training_widens_the_first_dropdown(self):
        # the character has no Acrobatics, but the career trains it to 2
        # before the talents are granted, so the tree top is offered
        self.assertEqual(self.ch.skill("Acrobatics").expertise, 0)
        self.assertNotIn("Graceful",
                         talents_for(self.ch, ["Acrobatics"]))
        first = specs_by_name(self.dec, self.ch)["talents_1"]["options"]
        self.assertIn("Graceful", first)

    def test_the_chosen_electives_feed_the_dropdowns(self):
        ch = Character(5)
        ch.faction = "Capitol"
        doomtrooper = career_named("Doomtrooper")  # Mysticism is elective only
        dec = decision_for(ch, doomtrooper)
        # no electives chosen: Mysticism stays at 0, its tree top is out of reach
        first = specs_by_name(dec, ch)["talents_1"]["options"]
        self.assertNotIn("Spiritual Understanding", first)
        # Mysticism chosen as an elective: trained before the talents are granted
        answers = {"elective_skills": ["Mysticism", "Close Combat"]}
        first = specs_by_name(dec, ch, answers)["talents_1"]["options"]
        self.assertIn("Spiritual Understanding", first)

    def test_apply_gains_the_picks_in_order(self):
        choices = {"elective_skills": BONE_HUSSAR_ELECTIVES,
                   "talents_1": "Graceful",
                   "talents_2": "Strong Legs",
                   "talents_3": "Catfall"}
        apply_career(self.dec, self.ch, choices)
        self.assertEqual(self.ch.talents,
                         ["Graceful", "Strong Legs", "Catfall"])

    def test_apply_trains_the_careers_skills(self):
        choices = {"elective_skills": BONE_HUSSAR_ELECTIVES,
                   "talents_1": "Graceful",
                   "talents_2": "Strong Legs",
                   "talents_3": "Catfall"}
        apply_career(self.dec, self.ch, choices)
        self.assertEqual(self.ch.skill("Acrobatics").expertise, 2)


# ---------------------------------------------------------------------------
# apply-time validation
# ---------------------------------------------------------------------------

class TestValidation(unittest.TestCase):
    def setUp(self):
        self.ch = Character(5)
        self.ch.faction = "Whitestar"
        self.dec = decision_for(self.ch, career_named("Bone Hussar"))
        self.electives = {"elective_skills": BONE_HUSSAR_ELECTIVES}

    def test_a_pick_outside_its_dropdowns_options_is_refused(self):
        # Strong Legs needs Graceful, which the first dropdown cannot offer yet
        with self.assertRaises(DecisionError):
            apply_career(self.dec, self.ch,
                         dict(self.electives, talents_1="Strong Legs"))

    def test_a_later_pick_must_be_offered_at_its_position(self):
        # Catfall is not offered at position 2 (it needs Strong Legs first)
        with self.assertRaises(DecisionError):
            apply_career(self.dec, self.ch,
                         dict(self.electives, talents_1="Graceful",
                              talents_2="Catfall"))

    def test_duplicate_picks_are_refused(self):
        with self.assertRaises(DecisionError):
            apply_career(self.dec, self.ch,
                         dict(self.electives, talents_1="Graceful",
                              talents_2="Graceful"))

    def test_an_unanswered_required_dropdown_is_refused(self):
        with self.assertRaises(DecisionError) as caught:
            apply_career(self.dec, self.ch,
                         dict(self.electives, talents_2="Strong Legs"))
        self.assertIn("talents_1", str(caught.exception))

    def test_no_dropdown_answered_means_no_talents(self):
        # an archive recorded before the dropdowns existed (or a form whose
        # dropdowns all had nothing to offer): nothing is gained, nothing fails
        apply_career(self.dec, self.ch, dict(self.electives))
        self.assertEqual(self.ch.talents, [])

    def test_a_value_posted_for_an_empty_dropdown_is_refused(self):
        # dropdown 2 has no options until dropdown 1 is answered
        with self.assertRaises(DecisionError):
            apply_career(self.dec, self.ch,
                         dict(self.electives, talents_2="Graceful"))


# ---------------------------------------------------------------------------
# the Aspects of the Art
# ---------------------------------------------------------------------------

class TestArtTalents(unittest.TestCase):
    def brother(self, mysticism: int = 0) -> Character:
        ch = Character(5)
        ch.faction = "Brotherhood"
        ch.affiliation = "Brotherhood"
        talents.gain(ch, "Mystic")
        while ch.skill("Mysticism").expertise < mysticism:
            ch.train_skill("Mysticism", 1)
        return ch

    def test_the_art_chain_runs_through_the_careers_training(self):
        ch = self.brother(mysticism=0)
        dec = decision_for(ch, career_named("Mystic"))  # trains Mysticism to 2
        first = specs_by_name(dec, ch)["talents_1"]["options"]
        self.assertIn("Rubrum Minoris", first)          # needs only Mystic
        self.assertIn("Spiritual Understanding", first)  # Mysticism 1, trained
        # the first Art pick unlocks the next ring of its Aspect, on the
        # Mysticism rank the career itself trains
        specs = specs_by_name(dec, ch, {"talents_1": "Rubrum Minoris"})
        self.assertIn("Rubrum Mediatoris", specs["talents_2"]["options"])

    def test_the_mystic_career_is_not_locked_to_one_aspect(self):
        ch = self.brother(mysticism=0)
        dec = decision_for(ch, career_named("Mystic"))
        specs = specs_by_name(dec, ch, {"talents_1": "Rubrum Minoris"})
        second = specs["talents_2"]["options"]
        self.assertIn("Rubrum Mediatoris", second)   # same Aspect, deeper
        self.assertIn("Violaceum Minoris", second)   # another Aspect's entry

    def test_the_first_art_pick_locks_the_aspect_for_later_dropdowns(self):
        ch = self.brother(mysticism=1)
        dec = decision_for(ch, career_named("Doomtrooper"))  # not a Mystic career
        first = specs_by_name(dec, ch)["talents_1"]["options"]
        self.assertIn("Rubrum Minoris", first)
        self.assertIn("Violaceum Minoris", first)       # every Aspect, unlocked
        self.assertIn("Spiritual Understanding", first)  # the generic tree, too
        specs = specs_by_name(dec, ch, {"talents_1": "Rubrum Minoris"})
        second = specs["talents_2"]["options"]
        self.assertIn("Rubrum Mediatoris", second)    # the locked Aspect's chain
        self.assertNotIn("Violaceum Minoris", second)  # other Aspects are closed
        # a locked Brother draws Mysticism talents only from his Aspect's
        # tree, not the generic Mysticism one (talents.eligible)
        self.assertNotIn("Spiritual Understanding", second)
        # the other award skills' trees are not aspect-locked
        self.assertIn("Stubborn", second)

    def test_computing_the_dropdowns_does_not_mutate_the_character(self):
        ch = self.brother(mysticism=1)
        dec = decision_for(ch, career_named("Doomtrooper"))
        specs_by_name(dec, ch, {"talents_1": "Rubrum Minoris"})
        self.assertIsNone(ch.brotherhood.aspect)
        self.assertFalse(ch.brotherhood.aspect_locked)
        self.assertEqual(ch.talents, ["Mystic"])
        self.assertEqual(ch.skill("Mysticism").expertise, 1)

    def test_apply_gains_the_art_picks_and_locks_the_aspect(self):
        ch = self.brother(mysticism=1)
        dec = decision_for(ch, career_named("Doomtrooper"))
        choices = {"elective_skills": ["Close Combat", "Heavy Weapons"],
                   "talents_1": "Rubrum Minoris",
                   "talents_2": "Rubrum Mediatoris",
                   "talents_3": "Stubborn"}
        apply_career(dec, ch, choices)
        self.assertIn("Rubrum Minoris", ch.talents)
        self.assertIn("Rubrum Mediatoris", ch.talents)
        self.assertEqual(ch.brotherhood.aspect, "Aspect of Kinetics")
        self.assertTrue(ch.brotherhood.aspect_locked)

    def test_a_cross_aspect_second_pick_is_refused(self):
        ch = self.brother(mysticism=1)
        dec = decision_for(ch, career_named("Doomtrooper"))
        choices = {"elective_skills": ["Close Combat", "Heavy Weapons"],
                   "talents_1": "Rubrum Minoris",
                   "talents_2": "Violaceum Minoris",
                   "talents_3": "Stubborn"}
        with self.assertRaises(DecisionError):
            apply_career(dec, ch, choices)

    def test_single_aspect_careers_hold_the_art_talents_back(self):
        ch = self.brother(mysticism=1)
        dec = decision_for(ch, career_named("Inquisitor"))
        specs = specs_by_name(dec, ch)
        offered = set(specs["talents_1"]["options"])
        self.assertTrue(offered.isdisjoint(talents.all_aspect_talent_names()))
        self.assertIn("art_aspect", specs)  # the Aspect is chosen in this form


# ---------------------------------------------------------------------------
# archives recorded before the dropdowns existed
# ---------------------------------------------------------------------------

class TestLegacyFlatList(unittest.TestCase):
    def setUp(self):
        # a character whose own skills already meet the tree tops, so the old
        # flat option list (no career training) offered them; two prior
        # careers, so no Signature Skill benefit is offered (errata p. 57)
        self.ch = Character(5)
        self.ch.faction = "Whitestar"
        self.ch.careers.extend(["Military (basic)", "Corporate worker"])
        for skill in ("Acrobatics", "Close Combat", "Willpower"):
            self.ch.train_skill(skill, 1)
        self.career = career_named("Bone Hussar")
        self.dec = decision_for(self.ch, self.career)
        self.old_options = talents_for(self.ch, award_skills_of(self.career))
        self.old_count = min(3, len(self.old_options))

    def test_the_old_flat_list_still_applies(self):
        picks = self.old_options[: self.old_count]
        self.assertGreaterEqual(len(picks), 2)
        choices = {"elective_skills": BONE_HUSSAR_ELECTIVES,
                   "talents": picks}
        apply_career(self.dec, self.ch, choices)
        for pick in picks:
            self.assertIn(pick, self.ch.talents)

    def test_an_old_pick_outside_the_old_list_is_refused(self):
        with self.assertRaises(DecisionError):
            apply_career(self.dec, self.ch,
                         {"elective_skills": BONE_HUSSAR_ELECTIVES,
                          "talents": ["Catfall"] * self.old_count})

    def test_the_old_exact_count_is_enforced(self):
        with self.assertRaises(DecisionError):
            apply_career(self.dec, self.ch,
                         {"elective_skills": BONE_HUSSAR_ELECTIVES,
                          "talents": self.old_options[:1]})

    def test_replaying_the_recorded_input_reproduces_the_state(self):
        picks = self.old_options[: self.old_count]
        record = {"result": self.dec.result,
                  "choices": {"elective_skills": BONE_HUSSAR_ELECTIVES,
                              "talents": picks},
                  "lp_spent": 0}
        apply_career(self.dec, self.ch, record["choices"])
        # the archive replays the record onto a fresh, identical character
        replayed = Character(5)
        replayed.faction = "Whitestar"
        replayed.careers.extend(["Military (basic)", "Corporate worker"])
        for skill in ("Acrobatics", "Close Combat", "Willpower"):
            replayed.train_skill(skill, 1)
        dec = D7IconicCareer()
        dec.result = record["result"]
        dec.apply(replayed, record)
        self.assertEqual(replayed.to_dict(), self.ch.to_dict())

    def test_the_archived_json_of_the_old_format_replays(self):
        # the archive stores the lifepath history as JSON and replays each
        # record onto a fresh character (Lifepath.rebuild); the old-format
        # record must survive that round trip
        picks = self.old_options[: self.old_count]
        record = json.loads(json.dumps(
            {"result": self.dec.result,
             "choices": {"elective_skills": BONE_HUSSAR_ELECTIVES,
                         "talents": picks},
             "lp_spent": 0}))
        applied = Character(5)
        applied.faction = "Whitestar"
        applied.careers.extend(["Military (basic)", "Corporate worker"])
        for skill in ("Acrobatics", "Close Combat", "Willpower"):
            applied.train_skill(skill, 1)
        dec = D7IconicCareer()
        dec.result = record["result"]
        dec.apply(applied, record)
        self.assertEqual(applied.talents, picks)


# ---------------------------------------------------------------------------
# the web layer: the refresh round-trip re-renders the dropdowns
# ---------------------------------------------------------------------------

class TestWebappRefresh(unittest.TestCase):
    def setUp(self):
        from webapp.app import app
        from webapp.session import sessions
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.client.get("/standard_generation")
        self.lp = sessions.current
        self.ch = self.lp.character
        self.ch.faction = "Whitestar"
        self.lp.current = build("iconic", self.ch, self.lp.initial_lp)
        self.lp.current.result = iconic_result(career_named("Bone Hussar"))

    def _post(self, fields: dict):
        from werkzeug.datastructures import MultiDict
        form = MultiDict(fields)
        return self.client.post("/decision/iconic", data=form,
                                follow_redirects=False)

    def test_the_first_render_offers_only_the_first_dropdown(self):
        page = self.client.get("/decision/iconic").data.decode()
        self.assertIn('name="talents_1"', page)
        self.assertIn('value="Graceful"', page)
        # the later dropdowns wait, disabled with their hint
        self.assertIn("Choose Talent 1 first", page)

    def test_refresh_renders_the_unlocked_options_and_keeps_the_answers(self):
        r = self._post({"action": "refresh",
                        "elective_skills": BONE_HUSSAR_ELECTIVES,
                        "talents_1": "Graceful"})
        self.assertEqual(r.status_code, 200)
        page = r.data.decode()
        # the second dropdown now offers what the first pick unlocked
        self.assertIn('name="talents_2"', page)
        self.assertIn('value="Strong Legs"', page)
        # and the first pick survives the re-render
        self.assertIn('value="Graceful" selected', page)
        # the electives survive too
        self.assertIn('value="Acrobatics"', page)

    def test_apply_with_the_sequential_picks(self):
        r = self._post({"action": "apply",
                        "elective_skills": BONE_HUSSAR_ELECTIVES,
                        "talents_1": "Graceful",
                        "talents_2": "Strong Legs",
                        "talents_3": "Catfall"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.ch.talents,
                         ["Graceful", "Strong Legs", "Catfall"])
        self.assertEqual(self.ch.iconic_career, "Bone Hussar")

    def test_apply_rejects_a_pick_the_dropdowns_did_not_offer(self):
        r = self._post({"action": "apply",
                        "elective_skills": BONE_HUSSAR_ELECTIVES,
                        "talents_1": "Graceful",
                        "talents_2": "Catfall",
                        "talents_3": "Strong Legs"})
        self.assertEqual(r.status_code, 200)  # re-rendered with the error
        self.assertIn("Invalid choice", r.data.decode())
        self.assertEqual(self.ch.talents, [])


if __name__ == "__main__":
    unittest.main()
