"""The optional per-year career-event rule (the books' rules conflict).

One rule says a career brings one event; another says one event per year
spent in the career (1+1d6 years). The starting screen's checkbox chooses
which rule a lifepath uses (character.event_per_year, default off). Under
the per-year rule a career rolls one FULL event per year spent: the first
event keeps the flat result keys, the later ones go to
result["additional_events"]; the free method picks one event per year;
the Life-point re-roll re-rolls the first event only. These tests pin the
flag's plumbing, the rolling, the picks, the re-roll, the per-event
choice specs and the replay.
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
from decisions.career_choices import CareerChoiceSpecs
from decisions.career_rolling import (CareerRoller, event_views,
                                      pick_career_event)
from decisions.career_apply import CareerApplier
from decisions.career_tables import career_row
from decisions.d6_career import D6Career
from decisions.d7_iconic_career import D7IconicCareer
from errors import DecisionError
from lifepath import Lifepath


def character(faction: str = "Capitol", per_year: bool = True,
              free: bool = False) -> Character:
    subject = Character(free=free, event_per_year=per_year)
    subject.faction = faction
    return subject


def resolved_row(name: str = "Corporate worker", faction: str = "Capitol") -> dict:
    column, row = career_row(name, faction)
    return {"column": column, "roll": row["roll"], "career": row["career"],
            "data": row}


def auto_choices(specs: list[dict]) -> dict:
    """Answer every spec with its first option(s) (the primary career's
    specs do not depend on earlier answers, so one pass suffices)."""
    choices = {}
    for spec in specs:
        kind = spec["kind"]
        if kind == "select":
            value = spec["options"][0] if spec["options"] else ""
        elif kind == "multi":
            value = list(spec["options"])[: spec.get("count") or 1]
        elif kind == "number":
            value = spec.get("min", 0)
        else:
            continue
        if value not in (None, "", []):
            choices[spec["name"]] = value
    return choices


def career_dict(name: str) -> dict:
    return next(c for c in tables.iconic_careers() if c["career"] == name)


# ---------------------------------------------------------------------------
# the flag's plumbing
# ---------------------------------------------------------------------------

class TestFlagPlumbing(unittest.TestCase):
    def test_the_rule_is_off_by_default(self):
        self.assertFalse(Character().event_per_year)
        lifepath = Lifepath(5)
        self.assertFalse(lifepath.event_per_year)
        self.assertFalse(lifepath.character.event_per_year)

    def test_the_lifepath_passes_the_flag_to_its_character(self):
        lifepath = Lifepath(5, event_per_year=True)
        self.assertTrue(lifepath.character.event_per_year)

    def test_a_rebuild_keeps_the_flag(self):
        lifepath = Lifepath(5, event_per_year=True)
        lifepath.rebuild()
        self.assertTrue(lifepath.character.event_per_year)

    def test_the_export_roundtrip_carries_the_flag(self):
        lifepath = Lifepath(5, event_per_year=True)
        data = json.loads(lifepath.to_json())
        self.assertTrue(data["event_per_year"])
        self.assertTrue(data["character"]["event_per_year"])
        restored = Lifepath.from_dict(data)
        self.assertTrue(restored.event_per_year)
        self.assertTrue(restored.character.event_per_year)

    def test_an_archive_without_the_flag_loads_with_the_rule_off(self):
        data = json.loads(Lifepath(5, event_per_year=True).to_json())
        del data["event_per_year"]
        del data["character"]["event_per_year"]
        restored = Lifepath.from_dict(data)
        self.assertFalse(restored.event_per_year)
        self.assertFalse(restored.character.event_per_year)


# ---------------------------------------------------------------------------
# rolling one full event per year spent (the primary career)
# ---------------------------------------------------------------------------

class TestPerYearRolls(unittest.TestCase):
    def roll(self, subject, years_d6: int, dice: list[int],
             resolved: dict | None = None) -> dict:
        """Run with_events with the age die and the event dice loaded."""
        with mock.patch.object(rolling.CareerVariants, "resolve"), \
                mock.patch.object(rolling, "d6", return_value=years_d6), \
                mock.patch.object(rolling, "d20", side_effect=dice):
            return CareerRoller.with_events(resolved or resolved_row(), subject)

    def test_one_full_event_per_year_spent(self):
        # 1+1d6 = 1+3 = 4 years -> four events (2d20 sums 2, 4, 6, 8)
        result = self.roll(character(), 3, [1, 1, 2, 2, 3, 3, 4, 4])
        self.assertEqual(result["age_years"], 4)
        self.assertEqual(result["event_roll"], 2)
        additional = result["additional_events"]
        self.assertEqual([e["event_roll"] for e in additional], [4, 6, 8])
        views = event_views(result)
        self.assertEqual(len(views), 4)
        self.assertEqual(len({v["event"] for v in views}), 4)

    def test_the_first_event_keeps_the_flat_keys(self):
        result = self.roll(character(), 1, [1, 1, 2, 2])
        self.assertEqual(result["event"],
                         tables.career_event_for(2, "Capitol")["event"])
        self.assertIn("event_effects", result)
        for view in result["additional_events"]:
            self.assertIn("event", view)
            self.assertIn("event_effects", view)

    def test_the_rule_off_rolls_exactly_one_event(self):
        result = self.roll(character(per_year=False), 3, [1, 1])
        self.assertEqual(result["event_roll"], 2)
        self.assertNotIn("additional_events", result)

    def test_the_events_of_one_career_never_repeat_each_other(self):
        # the second year's first roll (2) repeats the first year's event
        result = self.roll(character(), 1, [1, 1, 1, 1, 2, 2])
        self.assertEqual(result["event_roll"], 2)
        self.assertEqual(result["additional_events"][0]["event_roll"], 4)

    def test_the_events_avoid_the_characters_history(self):
        subject = character()
        subject.used_career_events.append(
            tables.career_event_for(2, "Capitol")["event"])
        result = self.roll(subject, 1, [1, 1, 3, 3, 4, 4])
        self.assertEqual(result["event_roll"], 6)   # 2 repeated; 6 is fresh
        self.assertEqual(result["additional_events"][0]["event_roll"], 8)

    def test_a_mishima_character_rolls_persecution_per_event(self):
        result = self.roll(character("Mishima"), 1, [1, 1, 5, 2, 2, 7],
                           resolved_row(faction="Mishima"))
        self.assertEqual(result["persecution_roll"], 5)
        self.assertEqual(result["additional_events"][0]["persecution_roll"], 7)

    def test_the_heretic_parity_check_rolls_once_per_career(self):
        subject = character()
        subject.adopt_affiliation("Heretic")
        with mock.patch.object(rolling.CareerVariants, "resolve"), \
                mock.patch.object(rolling, "d6", return_value=2), \
                mock.patch.object(rolling, "d20",
                                  side_effect=[1, 1, 2, 2, 3, 3]), \
                mock.patch.object(heretic, "d20", return_value=1) as parity:
            result = CareerRoller.with_events(resolved_row(), subject)
        # two parity dice + one table die, for the first event only
        self.assertEqual(parity.call_count, 3)
        self.assertIn("heretic_dice", result)
        for view in result["additional_events"]:
            self.assertNotIn("heretic_dice", view)
            self.assertNotIn("heretic_table", view)


# ---------------------------------------------------------------------------
# the free method: one picked event per year
# ---------------------------------------------------------------------------

class TestFreeMethodPicks(unittest.TestCase):
    def open_picks(self, subject, years_d6: int = 2) -> dict:
        with mock.patch.object(rolling.CareerVariants, "resolve"), \
                mock.patch.object(rolling, "d6", return_value=years_d6):
            return CareerRoller.with_events(resolved_row(), subject)

    def test_the_free_career_offers_one_pick_per_year(self):
        subject = character(free=True)
        result = self.open_picks(subject)  # 1+2 = 3 years
        self.assertEqual(result["event_count"], 3)
        self.assertEqual(result["stage"], "event")
        self.assertNotIn("event_roll", result)

    def test_the_stage_stays_open_until_every_year_is_picked(self):
        subject = character(free=True)
        result = self.open_picks(subject)
        decision = D6Career(1)
        decision.result = result
        pick_career_event(result, subject, "event|9")
        self.assertTrue(decision.pending_pick(subject))
        self.assertEqual(decision.pending_prompt,
                         "Choose a career event (2 of 3)")
        pick_career_event(result, subject, "event|19")
        self.assertTrue(decision.pending_pick(subject))
        pick_career_event(result, subject, "event|26")
        self.assertFalse(decision.pending_pick(subject))
        self.assertNotIn("stage", result)
        self.assertEqual([v["event_roll"] for v in event_views(result)],
                         [9, 19, 26])

    def test_the_rule_off_free_pick_closes_after_one(self):
        subject = character(per_year=False, free=True)
        result = self.open_picks(subject)
        self.assertNotIn("event_count", result)
        pick_career_event(result, subject, "event|9")
        self.assertNotIn("stage", result)
        self.assertNotIn("additional_events", result)
        self.assertEqual(result["event_roll"], 9)

    def test_rechoosing_clears_the_full_set_of_picks(self):
        subject = character(free=True)
        result = self.open_picks(subject)
        for roll in (9, 19, 26):
            pick_career_event(result, subject, f"event|{roll}")
        decision = D6Career(1)
        decision.result = result
        decision.reroll(subject, "event")
        self.assertEqual(result["stage"], "event")
        self.assertNotIn("event_roll", result)
        self.assertNotIn("additional_events", result)
        self.assertEqual(result["event_count"], 3)  # the count survives
        # and the full set can be picked again from the first pick
        pick_career_event(result, subject, "event|29")
        self.assertEqual(result["event_roll"], 29)
        self.assertTrue(decision.pending_pick(subject))


# ---------------------------------------------------------------------------
# the Life-point re-roll: the first event only
# ---------------------------------------------------------------------------

class TestLpReroll(unittest.TestCase):
    def rolled(self, subject) -> dict:
        with mock.patch.object(rolling.CareerVariants, "resolve"), \
                mock.patch.object(rolling, "d6", return_value=1), \
                mock.patch.object(rolling, "d20", side_effect=[1, 1, 2, 2]):
            return CareerRoller.with_events(resolved_row(), subject)

    def test_the_reroll_replaces_only_the_first_event(self):
        subject = character()
        decision = D6Career(1)
        decision.result = self.rolled(subject)  # events 2 and 4
        with mock.patch.object(rolling, "d20", side_effect=[3, 3]):
            decision.reroll(subject, "event")
        self.assertEqual(decision.result["event_roll"], 6)
        self.assertEqual(
            [e["event_roll"] for e in decision.result["additional_events"]],
            [4])

    def test_the_reroll_does_not_repeat_the_careers_other_events(self):
        subject = character()
        decision = D6Career(1)
        decision.result = self.rolled(subject)  # events 2 and 4
        with mock.patch.object(rolling, "d20", side_effect=[2, 2, 5, 5]):
            decision.reroll(subject, "event")
        # 2+2 = 4 would repeat the second year's event; 5+5 = 10 is fresh
        self.assertEqual(decision.result["event_roll"], 10)
        self.assertEqual(
            [e["event_roll"] for e in decision.result["additional_events"]],
            [4])


# ---------------------------------------------------------------------------
# the iconic career under the per-year rule
# ---------------------------------------------------------------------------

class TestIconicPerYear(unittest.TestCase):
    def test_the_iconic_career_rolls_one_event_per_year(self):
        subject = character("Whitestar")
        decision = D7IconicCareer()
        decision.result = {"career": "Bone Hussar",
                           "data": career_dict("Bone Hussar")}
        with mock.patch.object(d7mod, "d6", return_value=2), \
                mock.patch.object(d7mod, "d20",
                                  side_effect=[1, 1, 2, 2, 3, 3]):
            decision._roll_career_event(subject)
        self.assertEqual(decision.result["event_roll"], 2)
        self.assertEqual(
            [e["event_roll"] for e in decision.result["additional_events"]],
            [4, 6])

    def test_the_age_override_sets_the_event_count(self):
        subject = character("Whitestar")
        decision = D7IconicCareer()
        decision.result = {"career": "Free Marine",
                           "data": career_dict("Free Marine")}  # override 10
        dice = [die for i in range(1, 11) for die in (1, i)]  # sums 2..11
        with mock.patch.object(d7mod, "d6", return_value=1), \
                mock.patch.object(d7mod, "d20", side_effect=dice):
            decision._roll_career_event(subject)
        views = event_views(decision.result)
        self.assertEqual(len(views), 10)
        self.assertEqual([v["event_roll"] for v in views],
                         list(range(2, 12)))

    def test_the_rule_off_iconic_career_rolls_one_event(self):
        subject = character("Whitestar", per_year=False)
        decision = D7IconicCareer()
        decision.result = {"career": "Bone Hussar",
                           "data": career_dict("Bone Hussar")}
        with mock.patch.object(d7mod, "d6", return_value=2), \
                mock.patch.object(d7mod, "d20", side_effect=[1, 1]):
            decision._roll_career_event(subject)
        self.assertEqual(decision.result["event_roll"], 2)
        self.assertNotIn("additional_events", decision.result)

    def test_the_iconic_free_method_picks_one_event_per_year(self):
        subject = character("Whitestar", free=True)
        decision = D7IconicCareer()
        with mock.patch.object(d7mod, "d6", return_value=2):
            decision._pick(subject, "Bone Hussar")
        self.assertEqual(decision.result["event_count"], 3)
        self.assertEqual(decision.result["stage"], "event")
        for roll in (9, 19):
            decision.pick_pending(subject, f"event|{roll}")
            self.assertTrue(decision.pending_pick(subject))
        decision.pick_pending(subject, "event|26")
        self.assertFalse(decision.pending_pick(subject))
        self.assertEqual([v["event_roll"]
                          for v in event_views(decision.result)],
                         [9, 19, 26])

    def test_the_iconic_free_rechoose_clears_the_full_set(self):
        subject = character("Whitestar", free=True)
        decision = D7IconicCareer()
        with mock.patch.object(d7mod, "d6", return_value=2):
            decision._pick(subject, "Bone Hussar")
        for roll in (9, 19, 26):
            decision.pick_pending(subject, f"event|{roll}")
        decision.reroll(subject, "event")
        self.assertEqual(decision.result["stage"], "event")
        self.assertNotIn("event_roll", decision.result)
        self.assertNotIn("additional_events", decision.result)


# ---------------------------------------------------------------------------
# per-event choice specs and apply
# ---------------------------------------------------------------------------

def two_event_result(mech: dict, second_mech: dict) -> dict:
    """A hand-built primary-career result with two career events."""
    result = resolved_row()
    result.update({"age_years": 3,
                   "event_roll": 18, "event": "Caught",
                   "event_effects": "arrested and charged",
                   "event_mech": mech,
                   "additional_events": [
                       {"event_roll": 18, "event": "Caught again",
                        "event_effects": "arrested again",
                        "event_mech": second_mech}]})
    return result


class TestPerEventChoices(unittest.TestCase):
    def test_the_trial_spec_is_per_event(self):
        result = two_event_result({"trial_choice": True},
                                  {"trial_choice": True})
        specs = CareerChoiceSpecs(result, 1).for_character(character())
        names = {s["name"] for s in specs}
        self.assertIn("trial_outcome", names)
        self.assertIn("trial_outcome_2", names)

    def test_the_reserve_duty_spec_is_per_event(self):
        result = two_event_result({"choice26": True}, {"choice26": True})
        specs = CareerChoiceSpecs(result, 1).for_character(character())
        names = {s["name"] for s in specs}
        self.assertIn("choice26", names)
        self.assertIn("choice26_2", names)

    def test_a_single_event_keeps_the_plain_spec_names(self):
        result = resolved_row()
        result.update({"age_years": 3, "event_roll": 18, "event": "Caught",
                       "event_effects": "arrested",
                       "event_mech": {"trial_choice": True}})
        specs = CareerChoiceSpecs(result, 1).for_character(character())
        names = {s["name"] for s in specs}
        self.assertIn("trial_outcome", names)
        self.assertNotIn("trial_outcome_2", names)

    def test_apply_reads_each_events_own_choice(self):
        subject = character()
        result = two_event_result({"trial_choice": True},
                                  {"trial_choice": True})
        specs = {s["name"]: s
                 for s in CareerChoiceSpecs(result, 1).for_character(subject)}
        choices = auto_choices(list(specs.values()))
        choices["trial_outcome"] = "win"
        choices["trial_outcome_2"] = "lose"
        CareerApplier().apply(subject, result, choices, specs)
        self.assertTrue(any("Won the trial" in line
                            for line in subject.background))
        self.assertTrue(subject.capitol.criminal_record)
        self.assertEqual(subject.used_career_events,
                         ["Caught", "Caught again"])

    def test_apply_refuses_a_missing_per_event_choice(self):
        subject = character()
        result = two_event_result({"trial_choice": True},
                                  {"trial_choice": True})
        specs = {s["name"]: s
                 for s in CareerChoiceSpecs(result, 1).for_character(subject)}
        choices = auto_choices(list(specs.values()))
        choices["trial_outcome"] = "win"
        choices.pop("trial_outcome_2")  # the second event's choice missing
        with self.assertRaises(DecisionError):
            CareerApplier().apply(subject, result, choices, specs)

    def test_every_events_mech_applies(self):
        subject = character()
        result = two_event_result({"fame": 2}, {"fame": 1})
        specs = {s["name"]: s
                 for s in CareerChoiceSpecs(result, 1).for_character(subject)}
        choices = auto_choices(list(specs.values()))
        CareerApplier().apply(subject, result, choices, specs)
        self.assertEqual(subject.capitol.fame, 3)  # 2 + 1, both events
        self.assertEqual(subject.used_career_events,
                         ["Caught", "Caught again"])


# ---------------------------------------------------------------------------
# replay
# ---------------------------------------------------------------------------

class TestReplay(unittest.TestCase):
    def test_a_per_year_career_replays_exactly(self):
        lifepath = Lifepath(5, event_per_year=True)
        subject = lifepath.character
        # D1 and D2 are played for real so the faction lives in the history
        lifepath.apply_current({}, {n: 5 for n in subject.attributes})
        decision = lifepath.current
        pick = next(o["id"] for o in decision.options(subject)
                    if o["id"].startswith("Capitol|"))
        lifepath.claim_option(pick)
        while decision.pending_pick(subject):
            lifepath.claim_option(decision.options(subject)[0]["id"])
        lifepath.apply_current(auto_choices(decision.choices(subject)))
        self.assertEqual(subject.faction, "Capitol")
        # the career phase itself, with three events (the per-year rule)
        result = resolved_row()
        result.update({
            "age_years": 4,
            "event_roll": 9, "event": "Fired",
            "event_effects": "you lost your job.",
            "additional_events": [
                {"event_roll": 19, "event": "Shadowed",
                 "event_effects": "someone is following you"},
                {"event_roll": 26, "event": "Security Service Contacts",
                 "event_effects": "contacts with the security services"}]})
        decision = D6Career(1)
        decision.result = result
        lifepath.current = decision
        choices = auto_choices(decision.choices(subject))
        lifepath.commit({"result": result, "choices": choices,
                         "lp_spent": 0})
        self.assertEqual(len(subject.used_career_events), 3)
        restored = Lifepath.from_dict(json.loads(lifepath.to_json()))
        self.assertTrue(restored.event_per_year)
        self.assertEqual(restored.character.to_dict(),
                         lifepath.character.to_dict())


if __name__ == "__main__":
    unittest.main()
