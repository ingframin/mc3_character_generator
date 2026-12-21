"""The free method: every table result is picked, none rolled, no Life points.

The free method (home page button "Free method", route /free_character)
starts a lifepath with 0 Life points and the character's `free` flag set.
Decision 1 keeps its own rules (attribute total exactly 40); every later
step offers its full table as free picks, life events are picked from their
tables as a pending second stage, and iconic careers bypass the entry test
(kept: prerequisites). Residual dice (age, event mech, persecution) still
roll at pick time and are recorded, so replay stays exact.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from errors import DecisionError
from lifepath import Lifepath
from webapp.app import app
from webapp.session import sessions


def fill_choices(decision, character):
    """Generic valid answers for a decision's choice specs, one spec per
    round and re-reading the specs with the answers made so far: the iconic
    career's sequential talent dropdowns offer what the earlier picks and
    the chosen electives unlock, so each answer must see the previous ones."""
    choices = {}
    settled = set()
    for _ in range(64):
        specs = decision.choices_with_answers(character, choices)
        spec = next((s for s in specs if s["name"] not in settled), None)
        if spec is None:
            break
        settled.add(spec["name"])
        name = spec["name"]
        if spec["kind"] == "multi":
            count = spec.get("count") or 1
            value = list(spec["options"][:count])
        elif spec["kind"] == "number":
            value = 0
        elif spec["kind"] == "text":
            value = ""
        elif spec["options"]:
            value = spec["options"][0]
        else:
            continue
        if value not in (None, "", []):
            choices[name] = value
    specs = decision.choices_with_answers(character, choices)
    by_name = {s["name"]: s for s in specs}
    for spec in specs:
        other = spec.get("distinct_from")
        if other and other in by_name \
                and choices.get(spec["name"]) == choices.get(other):
            alt = next((o for o in by_name[other]["options"]
                        if o != choices.get(spec["name"])), None)
            if alt is not None:
                choices[other] = alt
    return choices


def start_free():
    return Lifepath(life_points=0, free=True)


def pass_d1(lifepath):
    values = {name: 5 for name in lifepath.character.attributes}
    lifepath.apply_current({}, values)


def pick_pending(lifepath, index=0):
    """Resolve the current step's pending pick with its index-th option."""
    decision = lifepath.current
    assert decision.pending_pick(lifepath.character)
    options = decision.options(lifepath.character)
    lifepath.claim_option(options[index]["id"])


def playthrough(faction_pick, iconic=False, d4_index=0, d5_event_index=1):
    """A full free-method character; returns the finished lifepath."""
    lifepath = start_free()
    pass_d1(lifepath)

    # D2: faction + heritage, then the faction event
    decision = lifepath.current
    lifepath.claim_option(faction_pick)
    pick_pending(lifepath, 2)
    lifepath.apply_current(fill_choices(decision, lifepath.character))

    # D3 (Imperial picks the family as a pending second stage)
    decision = lifepath.current
    options = decision.options(lifepath.character)
    lifepath.claim_option(options[0]["id"])
    if decision.pending_pick(lifepath.character):
        pick_pending(lifepath)
    lifepath.apply_current(fill_choices(decision, lifepath.character))

    # D4 (Whitestar may pick the region as a pending second stage)
    decision = lifepath.current
    options = decision.options(lifepath.character)
    lifepath.claim_option(options[d4_index]["id"])
    if decision.pending_pick(lifepath.character):
        pick_pending(lifepath)
    lifepath.apply_current(fill_choices(decision, lifepath.character))

    # D5: education, then the adolescent event
    decision = lifepath.current
    options = decision.options(lifepath.character)
    lifepath.claim_option(options[0]["id"])
    pick_pending(lifepath, d5_event_index)
    lifepath.apply_current(fill_choices(decision, lifepath.character))

    # career phases via the hub
    while True:
        decision = lifepath.current
        assert decision.key == "hub"
        if iconic and lifepath.character.iconic_career is None \
                and len(lifepath.character.careers) >= 1:
            lifepath.claim_option("iconic")
            lifepath.apply_current({})
            decision = lifepath.current
            options = decision.options(lifepath.character)
            lifepath.claim_option(options[0]["id"])
            pick_pending(lifepath)
            lifepath.apply_current(fill_choices(decision, lifepath.character))
            iconic = False
            continue
        if len(lifepath.character.careers) >= 2:
            lifepath.claim_option("d8")
            lifepath.apply_current({})
            break
        lifepath.claim_option("career")
        lifepath.apply_current({})
        decision = lifepath.current
        options = decision.options(lifepath.character)
        lifepath.claim_option(options[0]["id"])
        pick_pending(lifepath)
        lifepath.apply_current(fill_choices(decision, lifepath.character))

    # D8
    decision = lifepath.current
    assert decision.key == "d8"
    lifepath.apply_current(fill_choices(decision, lifepath.character))
    assert lifepath.done
    return lifepath


class TestFreeStart(unittest.TestCase):
    def test_the_route_starts_a_free_lifepath(self):
        client = app.test_client()
        try:
            response = client.get("/free_character")
            self.assertEqual(response.status_code, 302)
            lifepath = sessions.current
            self.assertIsNotNone(lifepath)
            self.assertTrue(lifepath.free)
            self.assertTrue(lifepath.character.free)
            self.assertEqual(lifepath.initial_lp, 0)
            self.assertEqual(lifepath.character.life_points, 0)
            self.assertEqual(lifepath.current.key, "d1")
        finally:
            sessions.current = None

    def test_d1_keeps_its_rules_with_no_life_points(self):
        lifepath = start_free()
        values = {name: 5 for name in lifepath.character.attributes}
        values["Strength"] = 6
        values["Agility"] = 4  # total still 40: allowed
        lifepath.apply_current({}, values)
        self.assertEqual(lifepath.character.attr("Strength"), 6)

    def test_d1_refuses_a_total_above_40(self):
        lifepath = start_free()
        values = {name: 5 for name in lifepath.character.attributes}
        values["Strength"] = 6  # total 41: one Life point, which free lacks
        with self.assertRaises(DecisionError):
            lifepath.apply_current({}, values)

    def test_d1_refuses_a_total_below_40(self):
        lifepath = start_free()
        values = {name: 5 for name in lifepath.character.attributes}
        values["Strength"] = 4  # total 39
        with self.assertRaises(DecisionError):
            lifepath.apply_current({}, values)


class TestFreePicks(unittest.TestCase):
    def setUp(self):
        self.lifepath = start_free()
        pass_d1(self.lifepath)

    def test_rolling_is_refused(self):
        with self.assertRaises(DecisionError):
            self.lifepath.roll_current()

    def test_roll_options_are_not_offered(self):
        decision = self.lifepath.current
        options = decision.options(self.lifepath.character)
        self.assertTrue(options)
        self.assertTrue(all(o["action"] == "pick" for o in options))

    def test_every_pick_costs_no_life_points(self):
        decision = self.lifepath.current
        options = decision.options(self.lifepath.character)
        self.assertTrue(all(o["lp"] == 0 for o in options))

    def test_d2_waits_for_the_faction_event_pick(self):
        decision = self.lifepath.current
        self.lifepath.claim_option("Mishima|Mishima")
        self.assertTrue(decision.pending_pick(self.lifepath.character))
        # applying while the event is unpicked is refused
        with self.assertRaises(DecisionError):
            self.lifepath.apply_current(
                fill_choices(decision, self.lifepath.character))
        # the event table is offered as free picks
        events = decision.options(self.lifepath.character)
        self.assertTrue(events)
        self.assertTrue(all(o["lp"] == 0 for o in events))
        self.lifepath.claim_option(events[0]["id"])
        self.assertFalse(decision.pending_pick(self.lifepath.character))
        self.assertIsNotNone(decision.result["event_text"])

    def test_the_event_pick_can_be_reopened(self):
        decision = self.lifepath.current
        self.lifepath.claim_option("Mishima|Mishima")
        pick_pending(self.lifepath)
        first = decision.result["event_text"]
        rerolls = decision.rerolls(self.lifepath.character)
        self.assertEqual([r["lp"] for r in rerolls], [0])
        self.lifepath.reroll_result(rerolls[0]["id"])
        self.assertTrue(decision.pending_pick(self.lifepath.character))
        events = decision.options(self.lifepath.character)
        self.lifepath.claim_option(events[-1]["id"])
        self.assertNotEqual(decision.result["event_text"], first)

    def test_a_second_claim_after_the_result_is_refused(self):
        decision = self.lifepath.current
        self.lifepath.claim_option("Mishima|Mishima")
        pick_pending(self.lifepath)
        with self.assertRaises(DecisionError):
            self.lifepath.claim_option("Capitol|Capitol")


class TestFreePlaythrough(unittest.TestCase):
    """One full character per birth faction, all picks, exact replay."""

    def check_run(self, faction_pick, **kwargs):
        lifepath = playthrough(faction_pick, **kwargs)
        character = lifepath.character
        self.assertEqual(character.faction, faction_pick.split("|")[0])
        self.assertGreaterEqual(len(character.careers), 2)
        # replay is exact
        data = lifepath.to_dict()
        self.assertTrue(data["free"])
        replayed = Lifepath.from_dict(data)
        self.assertEqual(replayed.character.to_dict(), character.to_dict())
        self.assertTrue(replayed.done)
        # undo still works in the free method
        self.assertTrue(replayed.undo())
        self.assertFalse(replayed.done)
        return lifepath

    def test_mishima(self):
        self.check_run("Mishima|Mishima")

    def test_capitol(self):
        self.check_run("Capitol|Capitol")

    def test_bauhaus(self):
        self.check_run("Bauhaus|Bauhaus")

    def test_imperial(self):
        # Imperial: D3 picks the family, D5 may pick a clan event
        self.check_run("Imperial|Imperial")

    def test_cybertronic(self):
        self.check_run("Cybertronic|Cybertronic")

    def test_whitestar(self):
        self.check_run("Whitestar|Whitestar")

    def test_whitestar_region_pick(self):
        # environment index 3+ carries a Heritage Table column: the region
        # becomes a pending pick
        lifepath = start_free()
        pass_d1(lifepath)
        decision = lifepath.current
        lifepath.claim_option("Whitestar|Whitestar")
        pick_pending(lifepath, 0)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        decision = lifepath.current  # d3
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        decision = lifepath.current  # d4
        options = decision.options(lifepath.character)
        # rolls 4-6 carry a Heritage Table column: the region becomes a
        # pending pick ("Heritage World" and "Heritage Foothold" do not)
        with_column = next(o for o in options
                           if o["id"] in ("Heritage Hotspot",
                                          "Orbital / Minor Heritage Location",
                                          "Sequestered Core"))
        lifepath.claim_option(with_column["id"])
        self.assertTrue(decision.pending_pick(lifepath.character))
        regions = decision.options(lifepath.character)
        self.assertTrue(regions)
        lifepath.claim_option(regions[0]["id"])
        self.assertFalse(decision.pending_pick(lifepath.character))
        self.assertIn("region", decision.result)

    def test_imperial_clan_event_pick(self):
        # Imperial D5: the clan's own event table is offered alongside the
        # Imperial table's direct rows
        lifepath = start_free()
        pass_d1(lifepath)
        decision = lifepath.current
        lifepath.claim_option("Imperial|Imperial")
        pick_pending(lifepath, 0)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        decision = lifepath.current  # d3: clan, then family
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        pick_pending(lifepath)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        decision = lifepath.current  # d4
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        decision = lifepath.current  # d5
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        self.assertTrue(decision.pending_pick(lifepath.character))
        events = decision.options(lifepath.character)
        clan_events = [o for o in events if o["id"].startswith("clan|")]
        self.assertTrue(clan_events, "clan event rows must be offered")
        lifepath.claim_option(clan_events[0]["id"])
        self.assertIsNotNone(decision.result.get("clan_event_roll"))
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        data = lifepath.to_dict()
        replayed = Lifepath.from_dict(data)
        self.assertEqual(replayed.character.to_dict(),
                         lifepath.character.to_dict())


class TestFreeIconic(unittest.TestCase):
    def setUp(self):
        self.lifepath = start_free()
        pass_d1(self.lifepath)
        decision = self.lifepath.current
        self.lifepath.claim_option("Capitol|Capitol")
        pick_pending(self.lifepath, 0)
        self.lifepath.apply_current(fill_choices(decision, self.lifepath.character))
        for _ in range(2):  # d3, d4
            decision = self.lifepath.current
            self.lifepath.claim_option(
                decision.options(self.lifepath.character)[0]["id"])
            if decision.pending_pick(self.lifepath.character):
                pick_pending(self.lifepath)
            self.lifepath.apply_current(
                fill_choices(decision, self.lifepath.character))
        decision = self.lifepath.current  # d5
        self.lifepath.claim_option(
            decision.options(self.lifepath.character)[0]["id"])
        pick_pending(self.lifepath, 0)
        self.lifepath.apply_current(fill_choices(decision, self.lifepath.character))
        # one primary career so the hub offers the iconic career
        decision = self.lifepath.current
        self.lifepath.claim_option("career")
        self.lifepath.apply_current({})
        decision = self.lifepath.current
        self.lifepath.claim_option(
            decision.options(self.lifepath.character)[0]["id"])
        pick_pending(self.lifepath)
        self.lifepath.apply_current(fill_choices(decision, self.lifepath.character))

    def test_the_hub_offers_the_iconic_career(self):
        decision = self.lifepath.current
        self.assertEqual(decision.key, "hub")
        ids = {o["id"] for o in decision.options(self.lifepath.character)}
        self.assertIn("iconic", ids)

    def test_prerequisites_still_gate_the_options(self):
        self.lifepath.claim_option("iconic")
        self.lifepath.apply_current({})
        decision = self.lifepath.current
        self.assertEqual(decision.key, "iconic")
        options = decision.options(self.lifepath.character)
        self.assertTrue(options)
        # every offered career's prerequisites are met by construction of
        # the options list; an unoffered career must not be pickable
        offered = {o["id"].split("|")[0] for o in options}
        import tables
        from decisions.prerequisites import prereq_met
        for career in tables.iconic_careers():
            if career["career"] in offered:
                continue
            if career.get("heretic_entry"):
                continue
            prereqs = career["prerequisites"]
            met = all(prereq_met(self.lifepath.character, p) for p in prereqs)
            self.assertFalse(met, f"{career['career']} should not be offered")

    def test_no_entry_test_and_the_event_is_picked(self):
        self.lifepath.claim_option("iconic")
        self.lifepath.apply_current({})
        decision = self.lifepath.current
        options = decision.options(self.lifepath.character)
        self.lifepath.claim_option(options[0]["id"])
        # no test stage: the career event pick follows directly
        self.assertNotEqual(decision.result.get("stage"), "test")
        self.assertTrue(decision.pending_pick(self.lifepath.character))
        with self.assertRaises(DecisionError):
            decision.run_test(self.lifepath.character, {})
        pick_pending(self.lifepath)
        self.lifepath.apply_current(
            fill_choices(decision, self.lifepath.character))
        self.assertIsNotNone(self.lifepath.character.iconic_career)
        # replay is exact
        replayed = Lifepath.from_dict(self.lifepath.to_dict())
        self.assertEqual(replayed.character.to_dict(),
                         self.lifepath.character.to_dict())


class TestFreeConstraints(unittest.TestCase):
    """The constraints that are not about rolling keep applying."""

    def test_the_hub_enforces_the_career_count(self):
        lifepath = playthrough("Mishima|Mishima")
        # a finished character had exactly the hub-enforced minimum
        self.assertGreaterEqual(len(lifepath.character.careers), 2)
        self.assertLessEqual(len(lifepath.character.careers), 4)

    def test_bauhaus_lifelong_employment_still_locks_later_phases(self):
        lifepath = start_free()
        pass_d1(lifepath)
        decision = lifepath.current
        lifepath.claim_option("Bauhaus|Bauhaus")
        pick_pending(lifepath, 0)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        for _ in range(2):  # d3, d4
            decision = lifepath.current
            lifepath.claim_option(
                decision.options(lifepath.character)[0]["id"])
            lifepath.apply_current(fill_choices(decision, lifepath.character))
        decision = lifepath.current  # d5
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        pick_pending(lifepath, 0)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        # first career: pick a real career (not Unemployed)
        decision = lifepath.current
        lifepath.claim_option("career")
        lifepath.apply_current({})
        decision = lifepath.current
        options = decision.options(lifepath.character)
        named = next(o for o in options if o["id"].split("|")[-1] != "Unemployed")
        lifepath.claim_option(named["id"])
        pick_pending(lifepath)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        # second phase: the Bauhaus lock limits the options
        decision = lifepath.current
        lifepath.claim_option("career")
        lifepath.apply_current({})
        decision = lifepath.current
        ids = [o["id"] for o in decision.options(lifepath.character)]
        self.assertTrue(any(i.startswith("continue|") for i in ids))
        self.assertFalse(any(i.startswith("C|") for i in ids),
                         "column C picks are locked out by lifelong employment")

    def test_d8_has_no_life_point_conversions(self):
        lifepath = playthrough("Mishima|Mishima")
        # playthrough finished; rebuild to inspect d8 specs is not possible,
        # so run a fresh one and stop at d8
        lifepath = start_free()
        pass_d1(lifepath)
        decision = lifepath.current
        lifepath.claim_option("Mishima|Mishima")
        pick_pending(lifepath, 0)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        for _ in range(2):
            decision = lifepath.current
            lifepath.claim_option(
                decision.options(lifepath.character)[0]["id"])
            if decision.pending_pick(lifepath.character):
                pick_pending(lifepath)
            lifepath.apply_current(fill_choices(decision, lifepath.character))
        decision = lifepath.current
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        pick_pending(lifepath, 0)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        for _ in range(2):
            decision = lifepath.current
            lifepath.claim_option("career")
            lifepath.apply_current({})
            decision = lifepath.current
            lifepath.claim_option(
                decision.options(lifepath.character)[0]["id"])
            pick_pending(lifepath)
            lifepath.apply_current(fill_choices(decision, lifepath.character))
        decision = lifepath.current
        lifepath.claim_option("d8")
        lifepath.apply_current({})
        decision = lifepath.current
        self.assertEqual(decision.key, "d8")
        names = {s["name"] for s in decision.choices(lifepath.character)}
        self.assertNotIn("lp_cp", names)
        self.assertNotIn("lp_assets", names)
        self.assertNotIn("lp_skills", names)
        # the relationship is picked, not rolled
        extras = decision.extra_actions(lifepath.character)
        self.assertTrue(all(e["id"].startswith("relationship|") for e in extras))


class TestFreeOrganisations(unittest.TestCase):
    """Organisation joins keep working in the free method."""

    def _at_d5(self, faction_pick):
        lifepath = start_free()
        pass_d1(lifepath)
        decision = lifepath.current
        lifepath.claim_option(faction_pick)
        pick_pending(lifepath, 0)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        for _ in range(2):  # d3, d4
            decision = lifepath.current
            lifepath.claim_option(
                decision.options(lifepath.character)[0]["id"])
            if decision.pending_pick(lifepath.character):
                pick_pending(lifepath)
            lifepath.apply_current(fill_choices(decision, lifepath.character))
        return lifepath

    def test_brotherhood_apprentice_picks_its_own_event_table(self):
        lifepath = self._at_d5("Bauhaus|Bauhaus")
        decision = lifepath.current
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        self.assertTrue(decision.pending_pick(lifepath.character))
        join = next(e for e in decision.extra_actions(lifepath.character)
                    if e["id"] == "join_brotherhood")
        lifepath.run_extra_action(join["id"])
        self.assertTrue(decision.pending_pick(lifepath.character))
        self.assertEqual(lifepath.character.affiliation, "Brotherhood")
        events = decision.options(lifepath.character)
        self.assertTrue(events)
        lifepath.claim_option(events[0]["id"])
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        self.assertEqual(lifepath.character.brotherhood.rank, "Apprentice")
        replayed = Lifepath.from_dict(lifepath.to_dict())
        self.assertEqual(replayed.character.to_dict(),
                         lifepath.character.to_dict())

    def test_heretic_join_hides_life_point_extras(self):
        lifepath = self._at_d5("Capitol|Capitol")
        decision = lifepath.current
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        pick_pending(lifepath, 0)
        extras = decision.extra_actions(lifepath.character)
        self.assertTrue(all(e["lp"] == 0 for e in extras))
        join = next(e for e in extras if e["id"].startswith("join|"))
        lifepath.run_extra_action(join["id"])
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        self.assertEqual(lifepath.character.affiliation, "Heretic")
        replayed = Lifepath.from_dict(lifepath.to_dict())
        self.assertEqual(replayed.character.to_dict(),
                         lifepath.character.to_dict())

    def test_brotherhood_forbidden_career_is_not_offered(self):
        lifepath = self._at_d5("Mishima|Mishima")
        decision = lifepath.current
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        pick_pending(lifepath, 0)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        decision = lifepath.current
        self.assertEqual(decision.key, "hub")
        lifepath.claim_option("join_brotherhood_career")
        lifepath.apply_current({})
        self.assertEqual(lifepath.character.affiliation, "Brotherhood")
        decision = lifepath.current
        self.assertEqual(decision.key, "career")
        ids = [o["id"] for o in decision.options(lifepath.character)]
        self.assertFalse(any(i.split("|")[-1] == "Criminal" for i in ids))

    def test_mishima_persecution_die_is_recorded(self):
        lifepath = self._at_d5("Mishima|Mishima")
        decision = lifepath.current
        lifepath.claim_option(decision.options(lifepath.character)[0]["id"])
        self.assertTrue(decision.pending_pick(lifepath.character))
        pick_pending(lifepath, 0)
        self.assertIn("persecution_roll", decision.result)
        lifepath.apply_current(fill_choices(decision, lifepath.character))
        replayed = Lifepath.from_dict(lifepath.to_dict())
        self.assertEqual(replayed.character.to_dict(),
                         lifepath.character.to_dict())


class TestFreeSerialization(unittest.TestCase):
    def test_old_exports_without_the_flag_load_as_standard(self):
        lifepath = Lifepath(life_points=5)
        pass_d1(lifepath)
        data = lifepath.to_dict()
        del data["free"]
        loaded = Lifepath.from_dict(data)
        self.assertFalse(loaded.free)
        self.assertFalse(loaded.character.free)

    def test_the_free_flag_survives_the_round_trip(self):
        lifepath = playthrough("Capitol|Capitol", iconic=True)
        loaded = Lifepath.from_dict(lifepath.to_dict())
        self.assertTrue(loaded.free)
        self.assertEqual(loaded.character.to_dict(),
                         lifepath.character.to_dict())


class TestFreeWeb(unittest.TestCase):
    """The free method through the Flask routes."""

    def setUp(self):
        self.client = app.test_client()
        self.client.get("/free_character")
        self.lifepath = sessions.current

    def tearDown(self):
        sessions.current = None

    def test_the_d1_page_renders(self):
        response = self.client.get("/decision/d1")
        self.assertEqual(response.status_code, 200)
        self.assertIn("exactly 40", response.get_data(as_text=True))

    def test_the_pending_event_page_offers_the_table(self):
        values = {name: "5" for name in self.lifepath.character.attributes}
        self.client.post("/decision/d1", data={"action": "apply", **values})
        response = self.client.post(
            "/decision/d2",
            data={"action": "option", "option_id": "Mishima|Mishima"})
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Choose a faction event", body)
        # applying while the event is unpicked shows the rule message
        response = self.client.post("/decision/d2", data={"action": "apply"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Choose a faction event first",
                      response.get_data(as_text=True))
        # picking the event completes the step's result
        decision = self.lifepath.current
        event_id = decision.options(self.lifepath.character)[0]["id"]
        response = self.client.post(
            "/decision/d2",
            data={"action": "option", "option_id": event_id})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Choices", response.get_data(as_text=True))

    def test_rolling_is_not_offered_on_the_page(self):
        values = {name: "5" for name in self.lifepath.character.attributes}
        self.client.post("/decision/d1", data={"action": "apply", **values})
        response = self.client.get("/decision/d2")
        body = response.get_data(as_text=True)
        self.assertNotIn('value="roll"', body)
        self.assertIn("Choose freely", body)

    def test_a_whole_character_through_the_routes(self):
        values = {name: "5" for name in self.lifepath.character.attributes}
        self.client.post("/decision/d1", data={"action": "apply", **values})
        steps = 0
        while not self.lifepath.done and steps < 60:
            steps += 1
            decision = self.lifepath.current
            key = decision.key
            response = self.client.get(f"/decision/{key}")
            self.assertEqual(response.status_code, 200)
            if key == "hub":
                target = ("career" if len(self.lifepath.character.careers) < 2
                          else "d8")
                self.client.post("/decision/hub",
                                 data={"action": "option", "option_id": target})
            elif decision.result is None \
                    or decision.pending_pick(self.lifepath.character):
                options = decision.options(self.lifepath.character)
                if options:
                    self.client.post(
                        f"/decision/{key}",
                        data={"action": "option",
                              "option_id": options[0]["id"]})
                    if decision.pending_pick(self.lifepath.character):
                        options = decision.options(self.lifepath.character)
                        self.client.post(
                            f"/decision/{key}",
                            data={"action": "option",
                                  "option_id": options[0]["id"]})
            data = {"action": "apply"}
            data.update(fill_choices(decision, self.lifepath.character))
            response = self.client.post(f"/decision/{key}", data=data)
            self.assertIn(response.status_code, (200, 302))
        self.assertTrue(self.lifepath.done)
        self.assertEqual(self.client.get("/character").status_code, 200)
        self.assertEqual(self.client.get("/export").status_code, 200)


if __name__ == "__main__":
    unittest.main()
