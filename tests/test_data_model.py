"""The cross-cutting book rules that live on Character.

Training caps, signature skills, Life point spending, the earnings floors and
the status helpers are read by nearly every decision, so an error here shows
up as a silently wrong sheet rather than a crash. These tests pin each rule on
its own, with no decisions involved.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
from data_model import Character, Skill
from errors import DecisionError


def some_skill(exclude: int = 0) -> str:
    return sorted(tables.skill_names())[exclude]


class TestAttributes(unittest.TestCase):
    def setUp(self):
        self.character = Character()

    def test_attributes_come_from_the_table(self):
        expected = {a["name"]: a["value"] for a in tables.attributes()}
        self.assertEqual(self.character.attributes, expected)

    def test_raise_attribute_adds_one_by_default(self):
        before = self.character.attr("Physique")
        self.character.raise_attribute("Physique")
        self.assertEqual(self.character.attr("Physique"), before + 1)

    def test_raise_attribute_refuses_an_unknown_name(self):
        with self.assertRaises(DecisionError):
            self.character.raise_attribute("Charisma")

    def test_attr_of_an_unknown_name_is_a_key_error(self):
        with self.assertRaises(KeyError):
            self.character.attr("Charisma")


class TestSkillReads(unittest.TestCase):
    def setUp(self):
        self.character = Character()

    def test_reading_an_untrained_skill_does_not_store_it(self):
        skill = self.character.skill(some_skill())
        self.assertEqual((skill.expertise, skill.focus), (0, 0))
        self.assertFalse(skill.signature)
        self.assertEqual(self.character.skills, {})

    def test_reading_an_unknown_skill_is_a_rule_error(self):
        with self.assertRaises(DecisionError):
            self.character.skill("Not A Skill")

    def test_training_stores_the_entry(self):
        name = some_skill()
        self.character.train_skill(name)
        self.assertIn(name, self.character.skills)


class TestTraining(unittest.TestCase):
    def setUp(self):
        self.character = Character()
        self.name = some_skill()

    def test_the_first_rank_always_goes_to_expertise(self):
        # even when the caller asks for Focus
        self.character.train_skill(self.name, 1, assign="F")
        skill = self.character.skills[self.name]
        self.assertEqual((skill.expertise, skill.focus), (1, 0))

    def test_later_ranks_follow_the_assignment(self):
        self.character.train_skill(self.name, 1)
        self.character.train_skill(self.name, 1, assign="F")
        skill = self.character.skills[self.name]
        self.assertEqual((skill.expertise, skill.focus), (1, 1))

    def test_focus_stops_at_the_cap_and_then_expertise_grows(self):
        self.character.train_skill(self.name, 1)
        applied = self.character.train_skill(self.name, 4, assign="F")
        skill = self.character.skills[self.name]
        # focus caps at 3, the rest spills into expertise
        self.assertEqual(skill.focus, 3)
        self.assertEqual(skill.expertise, 2)
        self.assertEqual(applied, 4)

    def test_a_rank_past_both_caps_is_lost_and_noted(self):
        # 0/0 fills exactly 6 ranks (3 expertise + 3 focus), so the 7th is lost
        self.assertEqual(self.character.train_skill(self.name, 7), 6)
        skill = self.character.skills[self.name]
        self.assertEqual((skill.expertise, skill.focus), (3, 3))
        lost = [note for note in self.character.notes
                if "training rank lost" in note]
        self.assertEqual(lost, [f"{self.name}: training rank lost (at cap)"])

    def test_only_one_note_is_written_however_many_ranks_are_lost(self):
        self.character.train_skill(self.name, 20)
        self.assertEqual(len(self.character.notes), 1)

    def test_the_rank_count_returned_is_what_was_applied(self):
        applied = self.character.train_skill(self.name, 10)
        self.assertEqual(applied, 6)  # 3 expertise + 3 focus

    def test_training_an_unknown_skill_is_a_rule_error(self):
        with self.assertRaises(DecisionError):
            self.character.train_skill("Not A Skill")


class TestBumpFromZero(unittest.TestCase):
    def setUp(self):
        self.character = Character()
        self.name = some_skill()

    def test_the_default_target_is_expertise(self):
        self.character.bump_skill_from_zero(self.name)
        self.assertEqual(self.character.skills[self.name].expertise, 1)

    def test_focus_can_be_raised_first(self):
        self.character.bump_skill_from_zero(self.name, "F")
        skill = self.character.skills[self.name]
        self.assertEqual((skill.expertise, skill.focus), (0, 1))

    def test_bumping_a_rank_that_is_already_there_is_refused(self):
        # the guard is per dimension: each target refuses only its own rank
        self.character.train_skill(self.name)
        with self.assertRaises(DecisionError):
            self.character.bump_skill_from_zero(self.name)
        self.character.bump_skill_from_zero(self.name, "F")
        with self.assertRaises(DecisionError):
            self.character.bump_skill_from_zero(self.name, "F")


class TestSignatureSkills(unittest.TestCase):
    def setUp(self):
        self.character = Character()
        self.names = sorted(tables.skill_names())[:4]

    def test_a_signature_skill_needs_expertise(self):
        with self.assertRaises(DecisionError):
            self.character.nominate_signature(self.names[0])

    def test_nominating_grants_a_rank_and_raises_the_cap(self):
        name = self.names[0]
        self.character.train_skill(name)
        self.character.nominate_signature(name)
        skill = self.character.skills[name]
        self.assertTrue(skill.signature)
        self.assertEqual(skill.expertise, 2)

    def test_a_skill_can_only_be_nominated_once(self):
        name = self.names[0]
        self.character.train_skill(name)
        self.character.nominate_signature(name)
        with self.assertRaises(DecisionError):
            self.character.nominate_signature(name)

    def test_three_signature_skills_are_the_maximum(self):
        for name in self.names[:3]:
            self.character.train_skill(name)
            self.character.nominate_signature(name)
        self.assertEqual(len(self.character.signature_skills()), 3)
        self.character.train_skill(self.names[3])
        with self.assertRaises(DecisionError) as caught:
            self.character.nominate_signature(self.names[3])
        self.assertIn("three", str(caught.exception))

    def test_a_signature_skill_trains_to_five(self):
        name = self.names[0]
        self.character.train_skill(name)
        self.character.nominate_signature(name)
        self.character.train_skill(name, 20)
        skill = self.character.skills[name]
        self.assertEqual((skill.expertise, skill.focus), (5, 5))

    def test_a_plain_skill_trains_to_three(self):
        name = self.names[1]
        self.character.train_skill(name, 6)
        skill = self.character.skills[name]
        self.assertEqual((skill.expertise, skill.focus), (3, 3))


class TestLifePoints(unittest.TestCase):
    def setUp(self):
        self.character = Character(life_points=3)

    def test_spending_reduces_the_pool(self):
        self.character.spend_lp(2)
        self.assertEqual(self.character.life_points, 1)

    def test_spending_more_than_available_is_refused(self):
        with self.assertRaises(DecisionError) as caught:
            self.character.spend_lp(4, "an education")
        self.assertEqual(str(caught.exception),
                         "Not enough Life points (3 left) for an education")
        self.assertEqual(self.character.life_points, 3)

    def test_spending_exactly_what_is_left_is_allowed(self):
        self.character.spend_lp(3)
        self.assertEqual(self.character.life_points, 0)


class TestEarnings(unittest.TestCase):
    def setUp(self):
        self.character = Character()

    def test_the_floor_never_lowers_the_rating(self):
        self.character.earnings_floor(4)
        self.character.earnings_floor(2)
        self.assertEqual(self.character.earnings_rating, 4)

    def test_adjusting_awards_and_keeps_the_rating_non_negative(self):
        self.character.adjust_earnings(3)
        self.assertEqual(self.character.earnings_rating, 3)
        self.character.adjust_earnings(-5)
        self.assertEqual(self.character.earnings_rating, 0)

    def test_adjusting_honours_a_cap(self):
        self.character.adjust_earnings(9, cap=4)
        self.assertEqual(self.character.earnings_rating, 4)

    def test_capping_only_lowers(self):
        self.character.earnings_floor(2)
        self.character.cap_earnings(5)
        self.assertEqual(self.character.earnings_rating, 2)
        self.character.cap_earnings(1)
        self.assertEqual(self.character.earnings_rating, 1)


class TestBookkeepingLists(unittest.TestCase):
    def setUp(self):
        self.character = Character()

    def test_languages_equipment_and_traits_are_deduplicated(self):
        for add in (self.character.add_language,
                    self.character.add_equipment,
                    self.character.add_trait):
            add("Thing")
            add("Thing")
        self.assertEqual(self.character.languages, ["Thing"])
        self.assertEqual(self.character.equipment, ["Thing"])
        self.assertEqual(self.character.traits, ["Thing"])

    def test_empty_equipment_and_traits_are_ignored(self):
        self.character.add_equipment("")
        self.character.add_trait("")
        self.assertEqual(self.character.equipment, [])
        self.assertEqual(self.character.traits, [])

    def test_assets_and_log_are_appended(self):
        self.character.add_assets("a flat")
        self.character.log("something happened")
        self.assertEqual(self.character.asset_notes, ["a flat"])
        self.assertIn("something happened", self.character.background)

    def test_log_records_into_the_state_journals_too(self):
        # the states append to the same list, so the sheet shows one timeline
        self.character.capitol.add_fame(1)
        self.assertIn("Fame +1 (now 1)", self.character.background)


class TestStatusHelpers(unittest.TestCase):
    def setUp(self):
        self.character = Character()

    def test_a_status_change_is_logged_once(self):
        self.character.set_status("Working Middle")
        self.character.set_status("Working Middle")
        changed = [line for line in self.character.background
                   if "Social status changed" in line]
        self.assertEqual(len(changed), 1)
        self.assertIn("None -> Working Middle", changed[0])

    def test_status_rank_uses_the_faction_ladder(self):
        self.character.faction = "Capitol"
        self.character.social_status = "Capitalist Class"
        self.assertEqual(self.character.status_rank(), 5)

    def test_status_rank_of_an_unknown_status_is_minus_one(self):
        self.character.faction = "Capitol"
        self.character.social_status = "Landed Gentry"
        self.assertEqual(self.character.status_rank(), -1)

    def test_caste_is_derived_from_the_status(self):
        self.character.social_status = "Samurai Lord"
        self.assertEqual(self.character.caste, "samurai")
        self.character.social_status = "Commoner: Worker"
        self.assertEqual(self.character.caste, "commoner")
        self.character.social_status = "Working Middle"
        self.assertIsNone(self.character.caste)

    def test_nobility_is_a_bauhaus_question(self):
        self.character.social_status = "Noble: Great House"
        self.assertTrue(self.character.is_noble())
        self.character.social_status = "Capitalist Class"
        self.assertFalse(self.character.is_noble())

    def test_shifting_moves_along_the_caste_ladder(self):
        self.character.social_status = "Samurai (Low Shareholder)"
        self.character.shift_status(1)
        self.assertEqual(self.character.social_status,
                         "Samurai (High Shareholder)")

    def test_shifting_is_clamped_at_both_ends(self):
        self.character.social_status = "Samurai Lord"
        self.character.shift_status(3)
        self.assertEqual(self.character.social_status, "Samurai Lord")
        self.character.social_status = "Samurai: Ronin/Life"
        self.character.shift_status(-3)
        self.assertEqual(self.character.social_status, "Samurai: Ronin/Life")

    def test_shifting_an_off_ladder_status_does_nothing(self):
        self.character.social_status = "Working Middle"
        self.character.shift_status(1)
        self.assertEqual(self.character.social_status, "Working Middle")

    def test_demoting_walks_the_bauhaus_ladder_to_thrall(self):
        self.character.social_status = "Commoner"
        self.character.demote_status()
        self.assertEqual(self.character.social_status, "Thrall")
        self.character.demote_status()
        self.assertEqual(self.character.social_status, "Thrall")

    def test_demoting_off_the_ladder_does_nothing(self):
        self.character.social_status = "Elite"
        self.character.demote_status()
        self.assertEqual(self.character.social_status, "Elite")


class TestAffiliationAndClan(unittest.TestCase):
    def setUp(self):
        self.character = Character()

    def test_the_event_faction_falls_back_to_the_birth_faction(self):
        self.character.faction = "Bauhaus"
        self.assertEqual(self.character.event_faction, "Bauhaus")

    def test_an_affiliation_replaces_the_event_faction(self):
        self.character.faction = "Bauhaus"
        self.character.adopt_affiliation("Brotherhood")
        self.assertEqual(self.character.event_faction, "Brotherhood")

    def test_adopting_the_same_affiliation_twice_logs_once(self):
        self.character.adopt_affiliation("Cartel")
        self.character.adopt_affiliation("Cartel")
        self.assertEqual(len([line for line in self.character.background
                              if line.startswith("Affiliation:")]), 1)

    def test_clan_is_the_imperial_clan(self):
        self.assertIsNone(self.character.clan)
        self.character.imperial.set_clan("Von Hölle", "House", True)
        self.assertEqual(self.character.clan, "Von Hölle")


class TestFreshCharacter(unittest.TestCase):
    def test_a_fresh_character_has_no_skills_or_talents(self):
        character = Character()
        self.assertEqual(character.skills, {})
        self.assertEqual(character.talents, [])
        self.assertEqual(character.careers, [])

    def test_a_fresh_skill_defaults(self):
        skill = Skill("Physique")
        self.assertEqual((skill.expertise, skill.focus, skill.signature),
                         (0, 0, False))


if __name__ == "__main__":
    unittest.main()
