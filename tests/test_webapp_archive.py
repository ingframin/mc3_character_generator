"""The archive pages: browse, search, detail, edit, delete, load, export.

The blueprint is thin, but every route has a failure path that decides what
the player sees (a rule message, a redirect, a 404). These tests drive them
through Flask's test client against a throwaway database and check both the
status code and where the request ends up.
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
from flask import url_for
from lifepath import Lifepath
from webapp.app import app
from webapp.session import sessions


def make_lifepath(name: str = "Ann Example") -> Lifepath:
    lifepath = Lifepath()
    character = lifepath.character
    character.name = name
    character.faction = "Capitol"
    character.careers = ["Soldier"]
    character.age = 24
    return lifepath


def full_form(**overrides) -> dict:
    """The edit form always posts every editable field."""
    fields = {key: "" for key in archive.EDITABLE_FIELDS}
    fields.update({"name": "Ann Example", "faction": "Capitol", "age": "24",
                   "life_points": "5", "chronicle_points": "0",
                   "earnings_rating": "2"})
    fields.update(overrides)
    return fields


class ArchiveViewTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp(prefix="mc3_archive_web_")
        cls._saved = (archive.ARCHIVE_DIR, archive.DB_PATH)
        archive.ARCHIVE_DIR = os.path.join(cls._tmp, "archive")
        archive.DB_PATH = os.path.join(archive.ARCHIVE_DIR, "archive.db")

    @classmethod
    def tearDownClass(cls):
        archive.ARCHIVE_DIR, archive.DB_PATH = cls._saved
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def setUp(self):
        self.client = app.test_client()
        sessions.reset()
        with closing(archive.connect()) as con, con:
            for table in ("character_skills", "character_talents", "characters"):
                con.execute(f"DELETE FROM {table}")

    def tearDown(self):
        sessions.reset()


class TestListPage(ArchiveViewTestCase):
    def test_an_empty_archive_renders(self):
        response = self.client.get("/archive/")
        self.assertEqual(response.status_code, 200)

    def test_a_saved_character_is_listed(self):
        archive.save(make_lifepath("Ann Example"))
        body = self.client.get("/archive/").get_data(as_text=True)
        self.assertIn("Ann Example", body)

    def test_the_search_box_filters_the_list(self):
        archive.save(make_lifepath("Ann Example"))
        archive.save(make_lifepath("Bob Example"))
        body = self.client.get("/archive/?q=Bob").get_data(as_text=True)
        self.assertIn("Bob Example", body)
        self.assertNotIn("Ann Example", body)

    def test_the_faction_filter_is_applied(self):
        archive.save(make_lifepath("Ann Example"))
        body = self.client.get("/archive/?faction=Bauhaus").get_data(as_text=True)
        self.assertNotIn("Ann Example", body)


class TestDetailPage(ArchiveViewTestCase):
    def test_a_stored_character_renders(self):
        cid = archive.save(make_lifepath("Ann Example"))
        response = self.client.get(f"/archive/{cid}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Ann Example", response.get_data(as_text=True))

    def test_an_unknown_id_renders_the_list_with_the_message(self):
        response = self.client.get("/archive/9999")
        self.assertEqual(response.status_code, 200)
        self.assertIn("9999", response.get_data(as_text=True))


class TestSaveFromSheet(ArchiveViewTestCase):
    def test_without_a_session_it_goes_home(self):
        response = self.client.get("/archive/save")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/"))

    def test_the_current_character_is_archived_and_opened(self):
        sessions.current = make_lifepath("Ann Example")
        response = self.client.get("/archive/save")
        self.assertEqual(response.status_code, 302)
        rows = archive.list_characters()
        self.assertEqual(len(rows), 1)
        self.assertTrue(response.headers["Location"].endswith(f"/archive/{rows[0]['id']}"))


class TestEditPage(ArchiveViewTestCase):
    def setUp(self):
        super().setUp()
        self.cid = archive.save(make_lifepath("Ann Example"))

    def test_a_valid_edit_is_saved_and_redirected_to_the_detail_page(self):
        response = self.client.post(f"/archive/{self.cid}/edit",
                                    data=full_form(name="Beth Example",
                                                   age="31"))
        self.assertEqual(response.status_code, 302)
        row = archive.get(self.cid)
        self.assertEqual((row["name"], row["age"]), ("Beth Example", 31))

    def test_a_bad_number_re_renders_the_form_with_the_message(self):
        response = self.client.post(f"/archive/{self.cid}/edit",
                                    data=full_form(age="old"))
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("age must be a number.", body)
        self.assertEqual(archive.get(self.cid)["age"], 24)

    def test_a_rejected_edit_keeps_the_posted_values_in_the_form(self):
        response = self.client.post(f"/archive/{self.cid}/edit",
                                    data=full_form(name="Typed Name",
                                                   age="old"))
        body = response.get_data(as_text=True)
        self.assertIn("Typed Name", body)

    def test_editing_an_unknown_id_falls_back_to_the_list(self):
        response = self.client.post("/archive/9999/edit",
                                    data=full_form(name="Nobody"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/archive/"))


class TestDeletePage(ArchiveViewTestCase):
    def test_deleting_returns_to_the_list(self):
        cid = archive.save(make_lifepath())
        response = self.client.post(f"/archive/{cid}/delete")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/archive/"))
        self.assertEqual(archive.list_characters(), [])

    def test_deleting_an_unknown_id_still_returns_to_the_list(self):
        response = self.client.post("/archive/9999/delete")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/archive/"))


class TestLoadPage(ArchiveViewTestCase):
    def test_loading_opens_the_character_sheet(self):
        cid = archive.save(make_lifepath("Ann Example"))
        response = self.client.post(f"/archive/{cid}/load")
        self.assertEqual(response.status_code, 302)
        with app.test_request_context():
            self.assertEqual(response.headers["Location"],
                             url_for("character_sheet"))
        self.assertIsNotNone(sessions.current)
        self.assertEqual(sessions.current.character.name, "Ann Example")

    def test_loading_applies_the_archived_edits(self):
        cid = archive.save(make_lifepath("Ann Example"))
        archive.update(cid, {"name": "Renamed"})
        self.client.post(f"/archive/{cid}/load")
        self.assertEqual(sessions.current.character.name, "Renamed")

    def test_loading_an_unknown_id_returns_to_the_list(self):
        response = self.client.post("/archive/9999/load")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/archive/"))
        self.assertIsNone(sessions.current)


class TestExportPages(ArchiveViewTestCase):
    def setUp(self):
        super().setUp()
        self.cid = archive.save(make_lifepath("Ann Example"))

    def test_export_serves_the_stored_lifepath_json(self):
        response = self.client.get(f"/archive/{self.cid}/export")
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.get_data(as_text=True))
        self.assertIn("character", payload)
        self.assertEqual(payload["character"]["name"], "Ann Example")

    def test_export_names_the_download_after_the_character(self):
        response = self.client.get(f"/archive/{self.cid}/export")
        self.assertIn('filename="Ann_Example.json"',
                      response.headers["Content-Disposition"])

    def test_export_of_an_unknown_id_is_a_404(self):
        response = self.client.get("/archive/9999/export")
        self.assertEqual(response.status_code, 404)

    def test_pdf_export_serves_a_pdf(self):
        response = self.client.get(f"/archive/{self.cid}/export.pdf")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertTrue(response.get_data().startswith(b"%PDF"))

    def test_pdf_export_names_the_download_after_the_character(self):
        response = self.client.get(f"/archive/{self.cid}/export.pdf")
        self.assertIn('filename="Ann_Example.pdf"',
                      response.headers["Content-Disposition"])

    def test_pdf_export_of_an_unknown_id_is_a_404(self):
        response = self.client.get("/archive/9999/export.pdf")
        self.assertEqual(response.status_code, 404)


class TestStatsPage(ArchiveViewTestCase):
    def test_an_empty_archive_renders(self):
        self.assertEqual(self.client.get("/archive/stats").status_code, 200)

    def test_the_archived_characters_are_counted(self):
        archive.save(make_lifepath("Ann Example"))
        archive.save(make_lifepath("Bob Example"))
        body = self.client.get("/archive/stats").get_data(as_text=True)
        self.assertIn("Capitol", body)


class TestArchiveTemplatesStayInSync(unittest.TestCase):
    def test_the_edit_form_posts_every_editable_field(self):
        with open(os.path.join(tables.app_dir(), "templates",
                               "archive_detail.html"), encoding="utf-8") as fp:
            markup = fp.read()
        for key in archive.EDITABLE_FIELDS:
            self.assertIn(f'name="{key}"', markup, key)


if __name__ == "__main__":
    unittest.main()
