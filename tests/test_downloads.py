"""The download responses shared by the lifepath pages and the archive pages.

Both frontends used to build these responses themselves, including the file
name from the character's (player-editable) name and the failure page that
pasted an exception message into HTML.
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import pdf_sheet
from data_model import Character
from webapp.app import app
from webapp.downloads import download_name, json_download, pdf_download


class TestDownloadName(unittest.TestCase):
    def test_spaces_become_underscores(self):
        self.assertEqual(download_name("Ann Example"), "Ann_Example")

    def test_a_quote_or_separator_cannot_break_the_header(self):
        for name in ('Ann "the knife" Example', "a/b\\c", "a:b"):
            cleaned = download_name(name)
            self.assertNotIn('"', cleaned)
            self.assertNotIn("/", cleaned)
            self.assertNotIn("\\", cleaned)

    def test_path_traversal_is_stripped(self):
        self.assertEqual(download_name("../../etc/passwd"), "etc_passwd")

    def test_an_empty_name_falls_back(self):
        self.assertEqual(download_name(""), "character")
        self.assertEqual(download_name("   "), "character")
        self.assertEqual(download_name(None), "character")

    def test_the_fallback_can_be_chosen(self):
        self.assertEqual(download_name("", "sheet"), "sheet")

    def test_the_name_is_plain_ascii(self):
        self.assertEqual(download_name("Von Hölle"), "Von_Holle")
        self.assertEqual(download_name("日本"), "character")


class TestJsonDownload(unittest.TestCase):
    def test_the_body_is_the_payload_indented(self):
        payload = {"name": "Ann", "nested": {"a": 1}}
        response = json_download(payload, "Ann Example")
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(response.get_data(as_text=True),
                         json.dumps(payload, indent=2))

    def test_it_is_an_attachment_named_after_the_character(self):
        response = json_download({}, "Ann Example")
        self.assertEqual(response.headers["Content-Disposition"],
                         'attachment; filename="Ann_Example.json"')

    def test_an_unnamed_character_gets_the_fallback_name(self):
        response = json_download({}, "")
        self.assertIn('filename="character.json"',
                      response.headers["Content-Disposition"])


class TestPdfDownload(unittest.TestCase):
    def test_a_sheet_is_served_as_a_pdf_attachment(self):
        response = pdf_download(Character(), "Ann Example",
                                "http://example.test/character", "Back")
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertTrue(response.get_data().startswith(b"%PDF"))
        self.assertEqual(response.headers["Content-Disposition"],
                         'attachment; filename="Ann_Example.pdf"')

    def test_a_failure_is_a_page_with_the_message(self):
        failure = RuntimeError("reportlab is not installed")
        with mock.patch.object(pdf_sheet, "render_pdf", side_effect=failure):
            response = pdf_download(Character(), "Ann", "/character", "Back")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.mimetype, "text/html")
        self.assertIn("reportlab is not installed",
                      response.get_data(as_text=True))

    def test_the_failure_page_escapes_the_message(self):
        failure = RuntimeError("<script>alert(1)</script>")
        with mock.patch.object(pdf_sheet, "render_pdf", side_effect=failure):
            body = pdf_download(Character(), "Ann", "/character",
                                "Back").get_data(as_text=True)
        self.assertNotIn("<script>", body)
        self.assertIn("&lt;script&gt;", body)

    def test_the_failure_page_links_back(self):
        with mock.patch.object(pdf_sheet, "render_pdf",
                               side_effect=RuntimeError("broken")):
            body = pdf_download(Character(), "Ann", "/archive/3",
                                "Back to the archived character"
                                ).get_data(as_text=True)
        self.assertIn('href="/archive/3"', body)
        self.assertIn("Back to the archived character", body)

    def test_the_back_link_is_escaped_too(self):
        with mock.patch.object(pdf_sheet, "render_pdf",
                               side_effect=RuntimeError("broken")):
            body = pdf_download(Character(), "Ann", '/a"onmouseover="x',
                                "Back").get_data(as_text=True)
        self.assertNotIn('onmouseover="x"', body)


class TestTheRoutesUseTheSameHelper(unittest.TestCase):
    """Both frontends must hand out the same thing."""

    def setUp(self):
        self.client = app.test_client()
        from webapp.session import sessions
        sessions.reset()

    def tearDown(self):
        from webapp.session import sessions
        sessions.reset()

    def test_the_lifepath_export_uses_the_download_name(self):
        from webapp.session import sessions
        self.client.get("/standard_generation")
        sessions.current.character.name = 'Ann "the knife" Example'
        response = self.client.get("/export")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('"the knife"',
                         response.headers["Content-Disposition"])
        self.assertIn('filename="Ann_the_knife_Example.json"',
                      response.headers["Content-Disposition"])


if __name__ == "__main__":
    unittest.main()
