"""Tests for the Dark Eden and Luna & Freelancers source book content.

Covers the 8 Dark Eden iconic careers, the 4 Luna iconic careers, the Luna
primary-career replacements (Cabbie, Engineer, Archaeologist, Luna PD
careers, Media PR Officer), and the new prerequisite forms they introduce.

Run from the repository root with the project virtualenv:

    .venv\\Scripts\\python -m unittest discover -s tests -v
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import tables
import decisions.d7_iconic_career as d7mod
from data_model import Character
from decisions.d7_iconic_career import D7IconicCareer
from decisions.career_luna import LunaCareers
from decisions.prerequisites import prereq_met


def strong_character(faction: str | None = None) -> Character:
    ch = Character(5, False)
    ch.faction = faction
    for attr in ch.attributes:
        ch.attributes[attr] = 8
    ch.careers.append("Corporate worker")
    return ch


def force_dice(d20_value, d6_value=1):
    return (mock.patch.object(d7mod, "d20", lambda: d20_value),
            mock.patch.object(d7mod, "d6", lambda: d6_value))


def auto_choices(decision, character) -> dict:
    """Answer every choice spec with its first option, one spec per round
    and re-reading the specs with the answers made so far: the iconic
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


# ---------------------------------------------------------------------------
# Dark Eden iconic careers
# ---------------------------------------------------------------------------

class TestDarkEdenIconicCareers(unittest.TestCase):

    DARK_EDEN_CAREERS = [
        "Seeker (Dark Eden)", "Watchman", "Earthwatch Sentinel",
        "Stosszahn Rider", "Conquistador Corsair", "Void Walker",
        "Kameleon", "Crescentian Prophet",
    ]

    def test_all_eight_careers_present(self):
        names = {c["career"] for c in tables.iconic_careers()}
        for name in self.DARK_EDEN_CAREERS:
            self.assertIn(name, names, f"Missing Dark Eden career: {name}")

    def test_no_name_collisions(self):
        """Every iconic career name must be unique (the pick lookup uses
        next(), so a duplicate name makes one career unreachable)."""
        names = [c["career"] for c in tables.iconic_careers()]
        self.assertEqual(len(names), len(set(names)),
                         f"Duplicate names: {set(n for n in names if names.count(n) > 1)}")

    def test_seeker_differs_from_heretic_seeker(self):
        """The Dark Eden Seeker (Brotherhood) and the Heretic Seeker (Dark
        Soul) share a name in the books; the Dark Eden one is disambiguated."""
        seekers = [c for c in tables.iconic_careers() if "Seeker" in c["career"]]
        self.assertEqual(len(seekers), 2)
        factions = {c.get("faction") for c in seekers}
        self.assertIn("Brotherhood", factions)
        self.assertIn("Heretic", factions)

    def test_faction_prerequisites_filter(self):
        """Each Dark Eden career is offered only to its own faction."""
        cases = [
            ("Seeker (Dark Eden)", "Brotherhood"),
            ("Watchman", "Brotherhood"),
            ("Earthwatch Sentinel", "Capitol"),
            ("Stosszahn Rider", "Bauhaus"),
            ("Conquistador Corsair", "Imperial"),
            ("Void Walker", "Mishima"),
            ("Kameleon", "Cybertronic"),
        ]
        for career_name, faction in cases:
            with self.subTest(career=career_name):
                career = next(c for c in tables.iconic_careers()
                              if c["career"] == career_name)
                self.assertIn(faction, career["prerequisites"])
                # a character of the wrong faction must not see it
                wrong = strong_character("Capitol" if faction != "Capitol" else "Mishima")
                dec = D7IconicCareer()
                self.assertNotIn(career_name,
                                 [o["id"] for o in dec.options(wrong)])

    def test_seeker_locks_aspect(self):
        """The Dark Eden Seeker must pick a single Aspect (like Inquisitor)."""
        career = next(c for c in tables.iconic_careers()
                      if c["career"] == "Seeker (Dark Eden)")
        self.assertIn("single Aspect", career["special"])

    def test_watchman_does_not_lock_aspect(self):
        """The Watchman may select from any Aspect (like the Mystic)."""
        career = next(c for c in tables.iconic_careers()
                      if c["career"] == "Watchman")
        self.assertNotIn("single Aspect", career["special"])

    def test_crescentian_prophet_requires_gm_permission(self):
        """Crescentian Born is not tracked; GM's Permission gates the career."""
        career = next(c for c in tables.iconic_careers()
                      if c["career"] == "Crescentian Prophet")
        self.assertIn("GM's Permission", career["prerequisites"])

    def test_earthwatch_sentinel_joinable(self):
        """A Capitol character with a Military career can join Earthwatch Sentinel."""
        ch = strong_character("Capitol")
        ch.careers.append("Military (basic)")
        # give Ranged Weapons Expertise 2
        ch.train_skill("Ranged Weapons", 2)
        dec = D7IconicCareer()
        self.assertIn("Earthwatch Sentinel",
                      [o["id"] for o in dec.options(ch)])

    def test_stosszahn_rider_military_or_rural(self):
        """Stosszahn Rider accepts either a Military or a Rural career."""
        career = next(c for c in tables.iconic_careers()
                      if c["career"] == "Stosszahn Rider")
        self.assertIn("Military or Rural career", career["prerequisites"])

        # Military path
        ch = strong_character("Bauhaus")
        ch.careers.append("Military (basic)")
        ch.train_skill("Animal Handling", 1)
        self.assertTrue(all(prereq_met(ch, p) for p in career["prerequisites"]))

        # Rural path
        ch2 = strong_character("Bauhaus")
        ch2.careers.append("Farmer/Frontiersman")
        ch2.train_skill("Animal Handling", 1)
        self.assertTrue(all(prereq_met(ch2, p) for p in career["prerequisites"]))

        # Neither path
        ch3 = strong_character("Bauhaus")
        ch3.train_skill("Animal Handling", 1)
        self.assertFalse(all(prereq_met(ch3, p) for p in career["prerequisites"]))

    def test_void_walker_excludes_martial_arts(self):
        """Void Walker requires NOT being a student of a martial arts school."""
        ch = strong_character("Mishima")
        ch.train_skill("Stealth", 1)
        ch.train_skill("Vacuum", 1)
        dec = D7IconicCareer()
        self.assertIn("Void Walker", [o["id"] for o in dec.options(ch)])

        ch.mishima.martial_arts_school = "Demon Hunter"
        dec2 = D7IconicCareer()
        self.assertNotIn("Void Walker", [o["id"] for o in dec2.options(ch)])

    def test_kameleon_requires_swi_pillar(self):
        """Kameleon is restricted to Cybertronic SWI."""
        ch = strong_character("Cybertronic")
        ch.cybertronic.pillar = "SWI"
        ch.train_skill("Athletics", 1)
        ch.train_skill("Stealth", 1)
        dec = D7IconicCareer()
        self.assertIn("Kameleon", [o["id"] for o in dec.options(ch)])

        ch2 = strong_character("Cybertronic")
        ch2.cybertronic.pillar = "AEM"
        ch2.train_skill("Athletics", 1)
        ch2.train_skill("Stealth", 1)
        dec2 = D7IconicCareer()
        self.assertNotIn("Kameleon", [o["id"] for o in dec2.options(ch2)])


# ---------------------------------------------------------------------------
# Luna iconic careers
# ---------------------------------------------------------------------------

class TestLunaIconicCareers(unittest.TestCase):

    LUNA_CAREERS = ["Badlander", "Sewerjack", "Badlands Ranger", "Internal Affairs"]

    def test_all_four_careers_present(self):
        names = {c["career"] for c in tables.iconic_careers()}
        for name in self.LUNA_CAREERS:
            self.assertIn(name, names, f"Missing Luna career: {name}")

    def test_badlander_no_prerequisites(self):
        """Badlander has no prerequisites — available to everyone."""
        career = next(c for c in tables.iconic_careers()
                      if c["career"] == "Badlander")
        self.assertEqual(career["prerequisites"], [])
        ch = strong_character()  # any faction
        dec = D7IconicCareer()
        self.assertIn("Badlander", [o["id"] for o in dec.options(ch)])

    def test_sewerjack_no_prerequisites(self):
        career = next(c for c in tables.iconic_careers()
                      if c["career"] == "Sewerjack")
        self.assertEqual(career["prerequisites"], [])

    def test_badlands_ranger_requires_survival(self):
        ch = strong_character()
        dec = D7IconicCareer()
        self.assertNotIn("Badlands Ranger", [o["id"] for o in dec.options(ch)])
        ch.train_skill("Survival", 1)
        dec2 = D7IconicCareer()
        self.assertIn("Badlands Ranger", [o["id"] for o in dec2.options(ch)])

    def test_internal_affairs_requires_observation(self):
        ch = strong_character()
        dec = D7IconicCareer()
        self.assertNotIn("Internal Affairs", [o["id"] for o in dec.options(ch)])
        ch.train_skill("Observation", 1)
        dec2 = D7IconicCareer()
        self.assertIn("Internal Affairs", [o["id"] for o in dec2.options(ch)])


# ---------------------------------------------------------------------------
# Luna primary-career replacements
# ---------------------------------------------------------------------------

class TestLunaCareers(unittest.TestCase):

    def test_table_has_four_replaced_careers(self):
        table = tables.career_variants_luna()
        self.assertIn("Corporate worker", table)
        self.assertIn("Medical (first responder)", table)
        self.assertIn("Media (reporter)", table)
        self.assertIn("Police (beat cop)", table)

    def test_cabbie_replaces_corporate_worker(self):
        table = tables.career_variants_luna()
        entries = table["Corporate worker"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["career"], "Cabbie")
        block = entries[0]["block"]
        self.assertIn("Pilot", block["mandatory skills"])
        self.assertEqual(block["earnings"], 1)

    def test_engineer_replaces_medical(self):
        table = tables.career_variants_luna()
        entries = table["Medical (first responder)"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["career"], "Engineer")
        self.assertEqual(entries[0]["block"]["earnings"], 3)

    def test_media_has_two_replacements(self):
        """Media (reporter) offers both Archaeologist and Media (PR Officer)."""
        table = tables.career_variants_luna()
        entries = table["Media (reporter)"]
        names = [e["career"] for e in entries]
        self.assertIn("Archaeologist", names)
        self.assertIn("Media (PR Officer)", names)

    def test_police_has_four_luna_pd_careers(self):
        table = tables.career_variants_luna()
        entries = table["Police (beat cop)"]
        names = [e["career"] for e in entries]
        self.assertEqual(len(entries), 4)
        self.assertIn("Police (Criminal Intelligence Officer)", names)
        self.assertIn("Police (Fire and Rescue Officer)", names)
        self.assertIn("Police (Riot Officer)", names)
        self.assertIn("Police (Tactical Services Officer)", names)

    def test_offer_sets_luna_variant(self):
        resolved = {"career": "Corporate worker"}
        LunaCareers.offer(resolved)
        self.assertEqual(resolved.get("luna_variant"), ["Cabbie"])

    def test_offer_ignores_unreplaced_careers(self):
        resolved = {"career": "Criminal"}
        LunaCareers.offer(resolved)
        self.assertIsNone(resolved.get("luna_variant"))

    def test_choice_specs_offer_original_and_replacement(self):
        result = {"career": "Corporate worker", "luna_variant": ["Cabbie"]}
        specs = LunaCareers.choice_specs(result)
        self.assertEqual(len(specs), 1)
        spec = specs[0]
        self.assertEqual(spec["name"], "luna_career")
        self.assertIn("Corporate worker", spec["options"])
        self.assertIn("Cabbie", spec["options"])

    def test_adopt_keeps_original_when_not_chosen(self):
        ch = strong_character()
        result = {"career": "Corporate worker", "luna_variant": ["Cabbie"]}
        row = {"career": "Corporate worker", "attribs": {},
               "mandatory skills": ["Lifestyle"], "elective skills": [],
               "signature skill": [], "earnings": 1}
        adopted = LunaCareers.adopt(ch, result, row, {"luna_career": "Corporate worker"})
        self.assertEqual(adopted["career"], "Corporate worker")

    def test_adopt_swaps_to_luna_career(self):
        ch = strong_character()
        result = {"career": "Corporate worker", "luna_variant": ["Cabbie"]}
        row = {"career": "Corporate worker", "attribs": {},
               "mandatory skills": ["Lifestyle"], "elective skills": [],
               "signature skill": [], "earnings": 1}
        adopted = LunaCareers.adopt(ch, result, row, {"luna_career": "Cabbie"})
        self.assertEqual(adopted["career"], "Cabbie")
        self.assertIn("Pilot", adopted["mandatory skills"])

    def test_adopt_rejects_unknown_choice(self):
        ch = strong_character()
        result = {"career": "Corporate worker", "luna_variant": ["Cabbie"]}
        row = {"career": "Corporate worker"}
        from errors import DecisionError
        with self.assertRaises(DecisionError):
            LunaCareers.adopt(ch, result, row, {"luna_career": "Unknown"})

    def test_no_affiliation_set(self):
        """Unlike the Cartel, taking a Luna career does not set an affiliation."""
        ch = strong_character()
        result = {"career": "Corporate worker", "luna_variant": ["Cabbie"]}
        row = {"career": "Corporate worker", "attribs": {},
               "mandatory skills": [], "elective skills": [],
               "signature skill": [], "earnings": 1}
        LunaCareers.adopt(ch, result, row, {"luna_career": "Cabbie"})
        self.assertIsNone(ch.affiliation)

    def test_skills_merged_from_both_careers(self):
        result = {"career": "Corporate worker", "luna_variant": ["Cabbie"]}
        skills = LunaCareers.skills(result, "mandatory skills")
        self.assertIn("Mechanics", skills)
        self.assertIn("Observation", skills)
        self.assertIn("Pilot", skills)

    def test_all_replacement_skills_are_valid(self):
        names = tables.skill_names()
        table = tables.career_variants_luna()
        for rolled, entries in table.items():
            for entry in entries:
                block = entry["block"]
                for key in ("mandatory skills", "elective skills", "signature skill"):
                    for skill in block.get(key, []):
                        self.assertIn(skill, names,
                                      f"{entry['career']}: {key} names {skill!r}")


# ---------------------------------------------------------------------------
# New prerequisite forms
# ---------------------------------------------------------------------------

class TestNewPrerequisites(unittest.TestCase):

    def test_military_or_rural_career(self):
        ch = Character(5, False)
        ch.careers.append("Military (basic)")
        self.assertTrue(prereq_met(ch, "Military or Rural career"))

        ch2 = Character(5, False)
        ch2.careers.append("Farmer/Frontiersman")
        self.assertTrue(prereq_met(ch2, "Military or Rural career"))

        ch3 = Character(5, False)
        ch3.careers.append("Corporate worker")
        self.assertFalse(prereq_met(ch3, "Military or Rural career"))


if __name__ == "__main__":
    unittest.main()
