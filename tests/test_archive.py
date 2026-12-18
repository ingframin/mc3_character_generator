"""The SQLite character archive.

The archive keeps a full JSON export plus mirrored columns for searching, so
the two can drift apart: `update()` has to write an edited field to both, a
delete has to cascade to the skill and talent rows, and a search term has to
survive `%` and `_` without matching everything. These tests run against a
temporary database, so the real `src/archive/archive.db` is never touched.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import closing

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import archive
import tables
from errors import DecisionError
from lifepath import Lifepath


def make_lifepath(name: str = "Test Character", faction: str | None = "Capitol",
                  careers: list[str] | None = None) -> Lifepath:
    lifepath = Lifepath()
    character = lifepath.character
    character.name = name
    character.faction = faction
    character.careers = list(careers if careers is not None else ["Soldier"])
    character.age = 24
    character.life_points = 3
    return lifepath


class ArchiveTestCase(unittest.TestCase):
    """Points the store at a throwaway database for the duration of a class."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp(prefix="mc3_archive_")
        cls._saved = (archive.ARCHIVE_DIR, archive.DB_PATH)
        archive.ARCHIVE_DIR = os.path.join(cls._tmp, "archive")
        archive.DB_PATH = os.path.join(archive.ARCHIVE_DIR, "archive.db")

    @classmethod
    def tearDownClass(cls):
        archive.ARCHIVE_DIR, archive.DB_PATH = cls._saved
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def setUp(self):
        with closing(archive.connect()) as con, con:
            for table in ("character_skills", "character_talents", "characters"):
                con.execute(f"DELETE FROM {table}")


class TestSaveAndGet(ArchiveTestCase):
    def test_saving_returns_the_new_row_id(self):
        first = archive.save(make_lifepath())
        second = archive.save(make_lifepath("Another"))
        self.assertIsInstance(first, int)
        self.assertEqual(second, first + 1)

    def test_the_mirrored_columns_are_filled(self):
        lifepath = make_lifepath("Ann", "Bauhaus", ["Soldier", "Officer"])
        row = archive.get(archive.save(lifepath, tags="test, pc", notes="n"))
        self.assertEqual(row["name"], "Ann")
        self.assertEqual(row["faction"], "Bauhaus")
        self.assertEqual(row["careers_list"], ["Soldier", "Officer"])
        self.assertEqual(row["tags"], "test, pc")
        self.assertEqual(row["notes"], "n")
        self.assertEqual(row["age"], 24)
        self.assertEqual(row["life_points"], 3)

    def test_the_stored_json_is_the_full_lifepath_export(self):
        lifepath = make_lifepath("Ann")
        row = archive.get(archive.save(lifepath))
        self.assertEqual(row["json_data"], json.loads(json.dumps(
            lifepath.to_dict())))
        self.assertIn("history", row["json_data"])
        self.assertIn("character", row["json_data"])

    def test_an_unnamed_character_is_archived_as_unnamed(self):
        lifepath = make_lifepath("")
        self.assertEqual(archive.get(archive.save(lifepath))["name"], "Unnamed")
        shorter = make_lifepath("   ")
        self.assertEqual(archive.get(archive.save(shorter))["name"], "Unnamed")

    def test_a_name_argument_overrides_the_character_name(self):
        row = archive.get(archive.save(make_lifepath("Ann"), name="  Beth  "))
        self.assertEqual(row["name"], "Beth")

    def test_only_trained_skills_are_stored(self):
        lifepath = make_lifepath()
        trained = sorted(tables.skill_names())[0]
        untrained = sorted(tables.skill_names())[1]
        lifepath.character.train_skill(trained, 2)
        lifepath.character.skill(untrained)  # read-only: stores nothing
        row = archive.get(archive.save(lifepath))
        self.assertEqual([s["skill"] for s in row["skills"]], [trained])
        self.assertEqual(row["skills"][0]["expertise"], 2)

    def test_signature_is_stored_as_a_flag(self):
        lifepath = make_lifepath()
        name = sorted(tables.skill_names())[0]
        lifepath.character.train_skill(name)
        lifepath.character.nominate_signature(name)
        row = archive.get(archive.save(lifepath))
        self.assertEqual(row["skills"][0]["signature"], 1)

    def test_talents_are_stored_once_each(self):
        lifepath = make_lifepath()
        lifepath.character.talents.extend(["Tovarich of Whitestar", "Dodge",
                                           "Dodge"])
        row = archive.get(archive.save(lifepath))
        self.assertEqual(row["talents"],
                         ["Dodge", "Tovarich of Whitestar"])

    def test_done_is_recorded_from_the_lifepath(self):
        lifepath = make_lifepath()
        self.assertEqual(archive.get(archive.save(lifepath))["done"], 0)
        lifepath.done = True
        self.assertEqual(archive.get(archive.save(lifepath))["done"], 1)

    def test_an_unknown_id_is_a_rule_error(self):
        with self.assertRaises(DecisionError) as caught:
            archive.get(9999)
        self.assertIn("9999", str(caught.exception))

    def test_unreadable_json_is_reported_not_crashed(self):
        with closing(archive.connect()) as con, con:
            cur = con.execute(
                "INSERT INTO characters (name, json, created_at, updated_at)"
                " VALUES ('Broken', 'not json', 'now', 'now')")
            cid = cur.lastrowid
        with self.assertRaises(DecisionError) as caught:
            archive.get(cid)
        self.assertIn("unreadable", str(caught.exception))


class TestListing(ArchiveTestCase):
    def test_newest_first(self):
        for name in ("First", "Second", "Third"):
            archive.save(make_lifepath(name))
        self.assertEqual([row["name"] for row in archive.list_characters()],
                         ["Third", "Second", "First"])

    def test_an_empty_archive_lists_nothing(self):
        self.assertEqual(archive.list_characters(), [])

    def test_search_matches_the_name_case_insensitively(self):
        archive.save(make_lifepath("Ann Smith"))
        archive.save(make_lifepath("Bob Jones"))
        self.assertEqual([r["name"] for r in
                          archive.list_characters(search="ann")], ["Ann Smith"])

    def test_search_matches_a_skill(self):
        lifepath = make_lifepath("Skilled")
        lifepath.character.train_skill(sorted(tables.skill_names())[0])
        archive.save(lifepath)
        archive.save(make_lifepath("Unskilled"))
        found = archive.list_characters(search=sorted(tables.skill_names())[0])
        self.assertEqual([r["name"] for r in found], ["Skilled"])

    def test_search_matches_a_talent(self):
        lifepath = make_lifepath("Talented")
        lifepath.character.talents.append("Dodge")
        archive.save(lifepath)
        archive.save(make_lifepath("Plain"))
        self.assertEqual([r["name"] for r in
                          archive.list_characters(search="Dodge")], ["Talented"])

    def test_search_matches_a_career(self):
        archive.save(make_lifepath("Farmer", careers=["Farmer/Frontiersman"]))
        archive.save(make_lifepath("Soldier", careers=["Soldier"]))
        self.assertEqual([r["name"] for r in
                          archive.list_characters(search="Frontiersman")],
                         ["Farmer"])

    def test_a_wildcard_in_the_search_term_is_escaped(self):
        archive.save(make_lifepath("100% Legit"))
        archive.save(make_lifepath("Ordinary"))
        # an unescaped % would match every row
        self.assertEqual([r["name"] for r in
                          archive.list_characters(search="100%")],
                         ["100% Legit"])
        self.assertEqual([r["name"] for r in
                          archive.list_characters(search="%")],
                         ["100% Legit"])

    def test_an_underscore_in_the_search_term_is_escaped(self):
        archive.save(make_lifepath("a_b"))
        archive.save(make_lifepath("axb"))
        self.assertEqual([r["name"] for r in
                          archive.list_characters(search="a_b")], ["a_b"])

    def test_a_faction_filter_is_exact(self):
        archive.save(make_lifepath("Ann", "Capitol"))
        archive.save(make_lifepath("Bob", "Bauhaus"))
        self.assertEqual([r["name"] for r in
                          archive.list_characters(faction="Bauhaus")], ["Bob"])

    def test_search_and_faction_filter_combine(self):
        archive.save(make_lifepath("Ann", "Capitol"))
        archive.save(make_lifepath("Anna", "Bauhaus"))
        found = archive.list_characters(search="Ann", faction="Bauhaus")
        self.assertEqual([r["name"] for r in found], ["Anna"])

    def test_the_faction_filter_offers_the_table_factions(self):
        self.assertEqual(archive.faction_filter(),
                         [f["name"] for f in tables.factions()])


class TestUpdate(ArchiveTestCase):
    def setUp(self):
        super().setUp()
        self.cid = archive.save(make_lifepath("Ann"))

    def test_a_text_field_is_trimmed_and_mirrored_into_the_json(self):
        row = archive.update(self.cid, {"name": "  Beth  "})
        self.assertEqual(row["name"], "Beth")
        self.assertEqual(row["json_data"]["character"]["name"], "Beth")

    def test_an_integer_field_accepts_a_string(self):
        row = archive.update(self.cid, {"age": " 30 "})
        self.assertEqual(row["age"], 30)
        self.assertEqual(row["json_data"]["character"]["age"], 30)

    def test_an_empty_name_becomes_unnamed(self):
        self.assertEqual(archive.update(self.cid, {"name": "  "})["name"],
                         "Unnamed")

    def test_tags_and_notes_are_not_mirrored_into_the_json(self):
        row = archive.update(self.cid, {"tags": "pc", "notes": "a note"})
        character = row["json_data"]["character"]
        self.assertEqual(row["tags"], "pc")
        self.assertNotIn("pc", json.dumps(character))

    def test_an_unknown_field_is_refused(self):
        with self.assertRaises(DecisionError) as caught:
            archive.update(self.cid, {"id": 3})
        self.assertIn("id", str(caught.exception))

    def test_a_bad_number_is_refused_with_the_field_name(self):
        with self.assertRaises(DecisionError) as caught:
            archive.update(self.cid, {"age": "old"})
        self.assertEqual(str(caught.exception), "age must be a number.")

    def test_an_empty_update_is_refused(self):
        with self.assertRaises(DecisionError):
            archive.update(self.cid, {})

    def test_an_unknown_id_is_a_rule_error(self):
        with self.assertRaises(DecisionError):
            archive.update(9999, {"name": "Nobody"})

    def test_the_update_is_visible_in_the_list(self):
        archive.update(self.cid, {"faction": "Bauhaus"})
        self.assertEqual(archive.list_characters(faction="Bauhaus")[0]["name"],
                         "Ann")

    def test_applying_archive_columns_overlays_the_edits(self):
        lifepath = make_lifepath("Ann")
        row = archive.update(self.cid, {"name": "Beth", "age": "44"})
        archive.apply_archive_columns(lifepath.character, row)
        self.assertEqual(lifepath.character.name, "Beth")
        self.assertEqual(lifepath.character.age, 44)

    def test_applying_archive_columns_skips_missing_values(self):
        character = make_lifepath("Ann").character
        archive.apply_archive_columns(character, {"name": "Beth", "faction": None})
        self.assertEqual(character.name, "Beth")
        self.assertEqual(character.faction, "Capitol")


class TestDelete(ArchiveTestCase):
    def test_deleting_removes_the_row_and_its_children(self):
        lifepath = make_lifepath()
        name = sorted(tables.skill_names())[0]
        lifepath.character.train_skill(name)
        lifepath.character.talents.append("Dodge")
        cid = archive.save(lifepath)
        archive.delete(cid)
        self.assertEqual(archive.list_characters(), [])
        with closing(archive.connect()) as con:
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM character_skills").fetchone()[0],
                0)
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM character_talents").fetchone()[0],
                0)

    def test_deleting_an_unknown_id_is_a_rule_error(self):
        with self.assertRaises(DecisionError):
            archive.delete(9999)

    def test_other_characters_survive_a_delete(self):
        first = archive.save(make_lifepath("First"))
        archive.save(make_lifepath("Second"))
        archive.delete(first)
        self.assertEqual([r["name"] for r in archive.list_characters()],
                         ["Second"])


class TestStats(ArchiveTestCase):
    def test_an_empty_archive_has_zero_totals(self):
        stats = archive.stats()
        self.assertEqual(stats["total"], 0)
        self.assertEqual(stats["by_faction"], [])
        self.assertEqual(stats["avg_age"], 0)
        self.assertTrue(all(avg == 0 for _, avg in stats["avg_attributes"]))

    def test_totals_and_breakdowns(self):
        archive.save(make_lifepath("Ann", "Capitol"), tags="")
        archive.save(make_lifepath("Bob", "Capitol"))
        archive.save(make_lifepath("Cid", "Bauhaus"))
        stats = archive.stats()
        self.assertEqual(stats["total"], 3)
        self.assertEqual(dict(stats["by_faction"])["Capitol"], 2)
        self.assertEqual(dict(stats["by_faction"])["Bauhaus"], 1)
        self.assertEqual(stats["avg_age"], 24.0)

    def test_age_bands_cover_every_character(self):
        lifepath = make_lifepath()
        lifepath.character.age = 51
        archive.save(lifepath)
        archive.save(make_lifepath())
        bands = dict(archive.stats()["age_bands"])
        self.assertEqual(sum(bands.values()), 2)
        self.assertEqual(bands["50+"], 1)
        self.assertEqual(bands["20-29"], 1)

    def test_top_skills_carry_the_count_and_average_rank(self):
        for name, ranks in (("Ann", 2), ("Bob", 4)):
            lifepath = make_lifepath(name)
            lifepath.character.train_skill(sorted(tables.skill_names())[0], ranks)
            archive.save(lifepath)
        top = archive.stats()["top_skills"]
        self.assertEqual(len(top), 1)
        skill, count, avg = top[0]
        self.assertEqual((skill, count, avg),
                         (sorted(tables.skill_names())[0], 2, 3.0))

    def test_top_careers_count_the_json_array(self):
        archive.save(make_lifepath("Ann", careers=["Soldier"]))
        archive.save(make_lifepath("Bob", careers=["Soldier", "Officer"]))
        top = dict((name, n) for name, n in archive.stats()["top_careers"])
        self.assertEqual(top["Soldier"], 2)
        self.assertEqual(top["Officer"], 1)

    def test_average_attributes_come_from_the_stored_character(self):
        first = make_lifepath("Ann")
        second = make_lifepath("Bob")
        name = tables.attributes()[0]["name"]
        first.character.attributes[name] = 4
        second.character.attributes[name] = 8
        archive.save(first)
        archive.save(second)
        averages = dict(archive.stats()["avg_attributes"])
        self.assertEqual(averages[name], 6.0)


if __name__ == "__main__":
    unittest.main()
