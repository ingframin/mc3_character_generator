"""The desktop entry point: the end-to-end self-test and browser detection.

`desktop_app.py` is the only entry point the test suite did not touch, and it
is the one a player double-clicks. `--selftest` drives a complete character
through the webapp (rolls, picks, sheet, JSON export, PDF), so running it in a
subprocess is the cheapest full-stack smoke test available; the browser
detection is tested directly, since a wrong path there means the app exits
instead of opening.
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import tables


class TestSelfTest(unittest.TestCase):
    """The real command, run the way the documentation says to run it."""

    def test_it_completes_a_character(self):
        result = subprocess.run(
            [sys.executable, os.path.join("src", "desktop_app.py"),
             "--selftest"],
            cwd=ROOT, capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        line = next((ln for ln in result.stdout.splitlines()
                     if ln.startswith("selftest OK:")), None)
        self.assertIsNotNone(line, result.stdout[-2000:])

    def test_the_reported_character_is_a_real_one(self):
        result = subprocess.run(
            [sys.executable, os.path.join("src", "desktop_app.py"),
             "--selftest"],
            cwd=ROOT, capture_output=True, text=True, timeout=180)
        line = next(ln for ln in result.stdout.splitlines()
                    if ln.startswith("selftest OK:"))
        factions = {faction["name"] for faction in tables.factions()}
        match = re.match(
            r"selftest OK: (?P<name>.*), faction (?P<faction>\w+), "
            r"age (?P<age>\d+), careers: (?P<careers>.*)$", line)
        self.assertIsNotNone(match, line)
        self.assertIn(match.group("faction"), factions)
        self.assertGreaterEqual(int(match.group("age")), 16)
        self.assertTrue(match.group("careers"))


class DesktopTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # importing registers /close on the shared Flask app and sets
        # DESKTOP_MODE, which only home.html reads
        import desktop_app
        cls.desktop = desktop_app

    def tearDown(self):
        self.desktop.app.config["DESKTOP_MODE"] = True


class TestDesktopApp(DesktopTestCase):
    def test_the_close_route_is_registered(self):
        self.assertIn("/close", {rule.rule for rule in self.desktop.app.url_map
                                 .iter_rules()})

    def test_the_window_mode_is_on(self):
        self.assertTrue(self.desktop.app.config["DESKTOP_MODE"])

    def test_the_home_page_offers_the_close_button(self):
        body = self.desktop.app.test_client().get("/").get_data(as_text=True)
        self.assertIn("Close", body)


class TestBrowserCandidates(DesktopTestCase):
    def test_every_supported_browser_is_a_candidate(self):
        candidates = self.desktop._browser_candidates()
        names = {os.path.basename(path) for path in candidates}
        self.assertEqual(names, {"msedge.exe", "chrome.exe", "brave.exe"})

    def test_machine_wide_installs_are_looked_up_from_the_environment(self):
        with mock.patch.dict(os.environ, {"ProgramFiles": r"D:\Apps"},
                             clear=False):
            candidates = self.desktop._browser_candidates()
        self.assertTrue(any(path.startswith(os.path.join(r"D:\Apps", "Google"))
                            for path in candidates),
                        candidates)

    def test_per_user_install_paths_are_added(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": r"D:\Local"},
                             clear=False):
            candidates = self.desktop._browser_candidates()
        per_user = [path for path in candidates if path.startswith(r"D:\Local")]
        self.assertEqual(len(per_user), 3, per_user)

    def test_without_a_local_app_data_folder_there_are_no_per_user_paths(self):
        environment = {key: value for key, value in os.environ.items()
                       if key != "LOCALAPPDATA"}
        with mock.patch.dict(os.environ, environment, clear=True):
            self.assertEqual(len(self.desktop._browser_candidates()), 5)


class TestFindBrowser(DesktopTestCase):
    def test_a_found_browser_is_returned(self):
        existing = self.desktop._browser_candidates()[0]
        with mock.patch.object(self.desktop.sys, "platform", "win32"), \
                mock.patch.object(self.desktop.os.path, "isfile",
                                  side_effect=lambda path: path == existing):
            self.assertEqual(self.desktop.find_browser(), existing)

    def test_a_missing_browser_stops_with_an_actionable_message(self):
        with mock.patch.object(self.desktop.sys, "platform", "win32"), \
                mock.patch.object(self.desktop.os.path, "isfile",
                                  return_value=False), \
                mock.patch.object(self.desktop.sys, "frozen", False,
                                  create=True):
            with self.assertRaises(SystemExit) as caught:
                self.desktop.find_browser()
        message = str(caught.exception)
        for word in ("Edge", "Chrome", "Brave"):
            self.assertIn(word, message)

    def test_other_platforms_leave_detection_to_flaskwebgui(self):
        with mock.patch.object(self.desktop.sys, "platform", "linux"):
            self.assertIsNone(self.desktop.find_browser())

    def test_a_frozen_build_reports_to_a_file_instead_of_a_console(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(self.desktop.sys, "platform", "win32"), \
                    mock.patch.object(self.desktop.os.path, "isfile",
                                      return_value=False), \
                    mock.patch.object(self.desktop.sys, "frozen", True,
                                      create=True), \
                    mock.patch.object(tables, "app_dir", return_value=tmp):
                with self.assertRaises(SystemExit):
                    self.desktop.find_browser()
            written = os.path.join(tmp, "browser_error.txt")
            self.assertTrue(os.path.isfile(written))
            with open(written, encoding="utf-8") as handle:
                self.assertIn("Edge", handle.read())


class TestSelfTestHelper(unittest.TestCase):
    """The self-test as a function: no subprocess, no window."""

    def test_the_helper_returns_a_summary_line(self):
        from desktop_app import _selftest
        from webapp.session import sessions
        try:
            summary = _selftest()
        finally:
            sessions.reset()
        self.assertTrue(summary.startswith("selftest OK: "), summary)
        self.assertNotIn("None", summary)


if __name__ == "__main__":
    unittest.main()
