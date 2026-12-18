"""The nine per-faction state objects and their shared export contract.

Each state is small, but each one owns rules the book states in prose: Fame
never goes below zero and a Criminal Record wipes it, Commendations are spent
and never go negative, a Vow or a firing is recorded once, a Gift can be
stripped, and Cartel property costs Maintenance every month. These tests pin
that behaviour and the export declarations (`_export_prefix`,
`_export_renames`, `_export_skip`, `_export_extra`) that keep the nine states
from colliding in `Character.to_dict()`.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from data_model import Character
from faction_state import (STATE_CLASSES, BrotherhoodState, CapitolState,
                           CartelState, HereticState, ImperialState,
                           MishimaState, WhitestarState, export_state)


class TestMishimaState(unittest.TestCase):
    def setUp(self):
        self.journal = []
        self.state = MishimaState(journal=self.journal)

    def test_persecution_is_recorded_and_logged(self):
        self.state.add_persecution("a samurai enemy")
        self.assertEqual(self.state.persecuted_reasons, ["a samurai enemy"])
        self.assertEqual(self.journal, ["Persecution: a samurai enemy"])

    def test_persecution_check_triggers_on_five_or_less(self):
        for roll in range(1, 6):
            self.assertTrue(self.state.check_persecution(roll), f"roll {roll}")
        for roll in (6, 20):
            self.assertFalse(self.state.check_persecution(roll), f"roll {roll}")
        self.assertEqual(self.journal, [])

    def test_immunity_averts_one_check_and_is_spent(self):
        self.state.persecution_immunity = 1
        self.assertFalse(self.state.check_persecution(1))
        self.assertEqual(self.state.persecution_immunity, 0)
        self.assertEqual(len(self.journal), 1)
        self.assertIn("averted by earlier favour", self.journal[0])
        # the favour is gone: the next low roll is a real persecution
        self.assertTrue(self.state.check_persecution(1))

    def test_immunity_does_not_stack(self):
        self.state.persecution_immunity = 2
        self.assertFalse(self.state.check_persecution(1))
        self.assertFalse(self.state.check_persecution(20))
        self.assertEqual(self.state.persecution_immunity, 0)


class TestCapitolState(unittest.TestCase):
    def setUp(self):
        self.journal = []
        self.state = CapitolState(journal=self.journal)

    def test_fame_rises_and_is_logged(self):
        self.state.add_fame(3)
        self.assertEqual(self.state.fame, 3)
        self.assertEqual(self.journal, ["Fame +3 (now 3)"])

    def test_fame_never_goes_below_zero(self):
        self.state.add_fame(2)
        self.state.add_fame(-10)
        self.assertEqual(self.state.fame, 0)
        self.assertEqual(self.journal[-1], "Fame -10 (now 0)")

    def test_zero_fame_change_is_not_logged(self):
        self.state.add_fame(0)
        self.assertEqual(self.journal, [])

    def test_criminal_record_wipes_fame_and_is_logged_once(self):
        self.state.add_fame(4)
        self.state.gain_criminal_record()
        self.assertTrue(self.state.criminal_record)
        self.assertEqual(self.state.fame, 0)
        self.assertEqual(len(self.journal), 2)
        self.state.gain_criminal_record()
        self.assertEqual(len(self.journal), 2)

    def test_expunge_only_logs_when_there_is_a_record(self):
        self.state.expunge_criminal_record()
        self.assertEqual(self.journal, [])
        self.state.gain_criminal_record()
        self.state.expunge_criminal_record()
        self.assertFalse(self.state.criminal_record)
        self.assertEqual(self.journal[-1], "Criminal Record expunged")

    def test_military_years_accumulate(self):
        self.state.add_military_years(2)
        self.state.add_military_years(3)
        self.assertEqual(self.state.military_years, 5)

    def test_wounds_shifts_accumulate_per_row(self):
        self.state.shift_wounds("torso", 2)
        self.state.shift_wounds("torso", -1)
        self.state.shift_wounds("head", 1)
        self.assertEqual(self.state.wounds_delta, {"torso": 1, "head": 1})


class TestWhitestarState(unittest.TestCase):
    def setUp(self):
        self.journal = []
        self.state = WhitestarState(journal=self.journal)

    def test_commendations_are_awarded_with_a_reason(self):
        self.state.add_commendations(2, "defending the stronghold")
        self.assertEqual(self.state.commendations, 2)
        self.assertEqual(self.journal,
                         ["Federation Commendations +2 (now 2): "
                          "defending the stronghold"])

    def test_commendations_never_go_below_zero(self):
        self.state.add_commendations(-3)
        self.assertEqual(self.state.commendations, 0)
        self.assertEqual(self.journal,
                         ["Federation Commendations -3 (now 0)"])

    def test_zero_change_is_not_logged(self):
        self.state.add_commendations(0, "nothing happened")
        self.assertEqual(self.journal, [])

    def test_criminal_record_restricts_the_career_columns_once(self):
        self.state.gain_criminal_record()
        self.state.gain_criminal_record()
        self.assertTrue(self.state.criminal_record)
        self.assertEqual(len(self.journal), 1)
        self.assertIn("Columns A and B", self.journal[0])

    def test_firing_is_recorded_once_but_logged_each_time(self):
        self.state.record_firing("Soldier")
        self.state.record_firing("Soldier")
        self.assertEqual(self.state.fired_careers, ["Soldier"])
        self.assertEqual(len(self.journal), 2)

    def test_firing_without_a_career_is_ignored(self):
        self.state.record_firing(None)
        self.state.record_firing("")
        self.assertEqual(self.state.fired_careers, [])
        self.assertEqual(self.journal, [])


class TestBrotherhoodState(unittest.TestCase):
    def setUp(self):
        self.journal = []
        self.state = BrotherhoodState(journal=self.journal)

    def test_a_vow_is_taken_once(self):
        self.state.take_vow("Poverty")
        self.state.take_vow("Poverty")
        self.assertEqual(self.state.vows, ["Poverty"])
        self.assertEqual(self.journal, ["Vow: Poverty"])

    def test_choosing_an_aspect_locks_it(self):
        self.state.choose_aspect("Aspect of Fire")
        self.assertEqual(self.state.aspect, "Aspect of Fire")
        self.assertTrue(self.state.aspect_locked)
        self.assertEqual(self.journal, ["Aspect of the Art: Aspect of Fire"])


class TestHereticState(unittest.TestCase):
    def setUp(self):
        self.journal = []
        self.state = HereticState(journal=self.journal)

    def test_joining_a_cult_enters_rank_one(self):
        self.state.join("Algeroth", "a war band")
        self.assertEqual(self.state.cult, "Algeroth")
        self.assertEqual(self.state.rank, 1)
        self.assertEqual(self.state.ally, "a war band")
        self.assertIn("Rank 1 (Acolyte)", self.journal[0])

    def test_a_nameless_gift_is_owed_instead_of_recorded(self):
        self.state.gain_gift(None)
        self.assertEqual(self.state.gifts, [])
        self.assertEqual(self.state.gifts_owed, 1)
        self.assertEqual(self.journal, ["Dark Gift granted (name one)"])

    def test_a_named_gift_is_recorded(self):
        self.state.gain_gift("Wings")
        self.assertEqual(self.state.gifts, ["Wings"])
        self.assertEqual(self.state.gifts_owed, 0)
        self.assertEqual(self.journal, ["Dark Gift: Wings"])

    def test_an_endowment_is_owed_until_rolled(self):
        self.state.gain_endowment(None)
        self.assertEqual(self.state.endowments_owed, 1)
        self.state.gain_endowment("Third Eye")
        self.assertEqual(self.state.endowments, ["Third Eye"])
        self.assertEqual(len(self.journal), 2)

    def test_boons_are_appended(self):
        self.state.add_boon("free contact")
        self.assertEqual(self.state.boons, ["free contact"])
        self.assertEqual(self.journal, ["Event boon: free contact"])

    def test_losing_a_gift_strips_the_newest(self):
        self.state.gain_gift("Wings")
        self.state.gain_gift("Third Eye")
        self.assertEqual(self.state.lose_gift(), "Third Eye")
        self.assertEqual(self.state.gifts, ["Wings"])
        self.assertEqual(self.journal[-1], "Dark Gift stripped: Third Eye")

    def test_losing_a_gift_with_none_named_is_logged(self):
        self.assertIsNone(self.state.lose_gift())
        self.assertEqual(self.journal, ["Dark Gift stripped: none named"])

    def test_safe_limit_rounds_half_mental_strength_up_and_adds_rank(self):
        character = Character()
        character.attributes["Mental Strength"] = 7
        self.state.rank = 2
        # ceil(7 / 2) + 2 = 4 + 2
        self.assertEqual(self.state.safe_limit(character), 6)

    def test_safe_limit_of_an_unjoined_heretic_is_half_mental_strength(self):
        character = Character()
        character.attributes["Mental Strength"] = 6
        self.assertEqual(self.state.safe_limit(character), 3)


class TestCartelState(unittest.TestCase):
    def setUp(self):
        self.journal = []
        self.state = CartelState(journal=self.journal)

    def test_property_is_recorded_with_cost_and_maintenance(self):
        self.state.add_property({"type": "Hab block", "cost": 4,
                                 "maintenance": 2})
        self.assertEqual(len(self.state.properties), 1)
        self.assertEqual(self.journal,
                         ["Cartel property: Hab block (Cost 4, "
                          "Maintenance 2/month)"])

    def test_service_is_recorded_with_its_profession(self):
        self.state.add_service({"profession": "lawyer", "cost": 3,
                                "maintenance": 1})
        self.assertIn("Cartel service: lawyer", self.journal[0])

    def test_security_is_recorded_with_its_difficulty(self):
        self.state.add_security({"upgrade": "reinforced door", "cost": 2,
                                 "difficulty": 12})
        self.assertIn("Site security: reinforced door", self.journal[0])
        self.assertIn("12 to fit", self.journal[0])

    def test_founding_a_micro_corp_is_logged(self):
        self.state.found_micro_corp()
        self.assertTrue(self.state.micro_corp)
        self.assertEqual(self.journal, ["Founded a micro-corp of your own"])

    def test_monthly_maintenance_sums_property_and_service(self):
        self.state.add_property({"type": "Hab block", "cost": 4,
                                 "maintenance": 2})
        self.state.add_service({"profession": "lawyer", "cost": 3,
                                "maintenance": 1})
        self.assertEqual(self.state.monthly_maintenance(), 3)

    def test_monthly_maintenance_tolerates_a_missing_number(self):
        # add_property() requires the number, but the sum reads defensively:
        # a hand-written or older entry without one must not break the sheet
        self.state.properties.append({"type": "Squat", "cost": 0})
        self.assertEqual(self.state.monthly_maintenance(), 0)

    def test_security_has_no_monthly_maintenance(self):
        self.state.add_security({"upgrade": "door", "cost": 2,
                                 "difficulty": 12})
        self.assertEqual(self.state.monthly_maintenance(), 0)


class TestImperialState(unittest.TestCase):
    def setUp(self):
        self.journal = []
        self.state = ImperialState(journal=self.journal)

    def test_setting_a_clan_records_the_core_family(self):
        self.state.set_clan("Von Hölle", "House Von Hölle", True)
        self.assertEqual(self.state.clan, "Von Hölle")
        self.assertEqual(self.state.family, "House Von Hölle")
        self.assertTrue(self.state.core_family)
        self.assertEqual(self.journal,
                         ["Clan Von Hölle, House Von Hölle (core family)"])

    def test_a_non_core_family_is_logged_plainly(self):
        self.state.set_clan("Kaine", "House Kaine", False)
        self.assertEqual(self.journal, ["Clan Kaine, House Kaine"])

    def test_the_imperial_criminal_record_is_logged_once(self):
        self.state.add_criminal_record()
        self.state.add_criminal_record()
        self.assertTrue(self.state.criminal_record)
        self.assertEqual(self.journal, ["Gained a Criminal Record"])


class TestExportState(unittest.TestCase):
    """The declarations `Character.to_dict()` relies on."""

    def test_journal_is_never_exported(self):
        journal = []
        for state_class in (MishimaState, CapitolState, WhitestarState,
                            BrotherhoodState, HereticState, CartelState,
                            ImperialState):
            state = state_class(journal=journal)
            self.assertNotIn("journal", export_state(state),
                             f"{state_class.__name__} exports its journal")

    def test_every_state_class_is_in_the_fold_list(self):
        self.assertEqual(len(STATE_CLASSES), 9)
        self.assertIn(BrotherhoodState, STATE_CLASSES)
        self.assertIn(ImperialState, STATE_CLASSES)

    def test_the_nine_states_never_share_a_key(self):
        seen: dict[str, str] = {}
        for state_class in STATE_CLASSES:
            state = state_class()
            for key in export_state(state):
                self.assertNotIn(key, seen,
                                 f"{key} exported by {state_class.__name__} "
                                 f"and {seen.get(key)}")
                seen[key] = state_class.__name__

    def test_values_are_copies(self):
        state = MishimaState()
        state.persecuted_reasons.append("a samurai enemy")
        exported = export_state(state)
        exported["persecuted_reasons"].append("mutated")
        self.assertEqual(state.persecuted_reasons, ["a samurai enemy"])

    def test_prefix_namespaces_a_whole_state(self):
        state = WhitestarState()
        self.assertIn("whitestar_commendations", export_state(state))
        self.assertNotIn("commendations", export_state(state))

    def test_renames_cover_only_the_colliding_fields(self):
        exported = export_state(HereticState())
        self.assertIn("heretic_rank", exported)
        self.assertNotIn("rank", exported)
        # the other fields keep their plain names
        self.assertIn("gifts", exported)

    def test_extra_keys_are_merged(self):
        state = CartelState()
        state.add_property({"type": "Hab block", "cost": 4, "maintenance": 2})
        self.assertEqual(export_state(state)["cartel_maintenance"], 2)

    def test_a_state_without_journal_exports_no_journal_line(self):
        from faction_state import BauhausState
        self.assertEqual(export_state(BauhausState()),
                         {"noble_house": None, "reserves": None,
                          "promotions": 0, "fired_careers": []})

    def test_only_the_documented_declarations_are_used(self):
        # the declarations are read with getattr, so a typo'd name would be
        # silently ignored; pin the exact spellings the module documents
        for state_class in STATE_CLASSES:
            for name in vars(state_class):
                if name.startswith("_export") and name not in (
                        "_export_prefix", "_export_renames", "_export_skip",
                        "_export_extra"):
                    self.fail(f"{state_class.__name__} declares {name}")


if __name__ == "__main__":
    unittest.main()
