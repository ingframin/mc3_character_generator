"""The character sheet PDF.

`sheet_context()` is the only adapter between the character model and the
sheet template, so a wrong key there blanks a section of the printed sheet
without failing anywhere. `render_pdf()` is the last step of both frontends'
export, and nothing else exercises it.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import pdf_sheet
import tables
from data_model import Character


def character_with_a_talent() -> Character:
    character = Character()
    character.name = "Ann Example"
    tree = tables.talents()[0]
    character.talents.append(tree["talents"][0]["name"])
    return character


class TestSheetContext(unittest.TestCase):
    def setUp(self):
        self.character = character_with_a_talent()
        self.context = pdf_sheet.sheet_context(self.character)

    def test_the_character_is_passed_through(self):
        self.assertIs(self.context["c"], self.character)

    def test_every_attribute_is_listed_in_table_order(self):
        expected = [a["name"] for a in tables.attributes()]
        self.assertEqual([a["name"] for a in self.context["attributes"]],
                         expected)

    def test_each_attribute_carries_its_value(self):
        for block in self.context["attributes"]:
            self.assertEqual(block["value"],
                             self.character.attr(block["name"]))

    def test_every_attribute_lists_its_own_skills(self):
        for block, table_row in zip(self.context["attributes"],
                                    tables.attributes()):
            self.assertEqual([s["name"] for s in block["skills"]],
                             table_row["skills"])

    def test_an_untrained_skill_reads_as_zero_and_untrained(self):
        row = self.context["attributes"][0]["skills"][0]
        self.assertEqual((row["expertise"], row["focus"]), (0, 0))
        self.assertFalse(row["trained"])
        self.assertFalse(row["signature"])

    def test_a_trained_skill_carries_its_ranks(self):
        block = self.context["attributes"][0]
        name = block["skills"][0]["name"]
        self.character.train_skill(name, 2)
        self.character.train_skill(name, 1, assign="F")
        row = pdf_sheet.sheet_context(self.character)["attributes"][0]["skills"][0]
        self.assertEqual((row["expertise"], row["focus"]), (2, 1))
        self.assertTrue(row["trained"])

    def test_a_signature_skill_is_marked(self):
        block = self.context["attributes"][0]
        name = block["skills"][0]["name"]
        self.character.train_skill(name)
        self.character.nominate_signature(name)
        row = pdf_sheet.sheet_context(self.character)["attributes"][0]["skills"][0]
        self.assertTrue(row["signature"])

    def test_the_derived_statistics_are_included(self):
        self.assertEqual(set(self.context["derived"]),
                         {"ranged_bonus", "close_combat_bonus", "influence",
                          "mental_wounds", "wounds", "assets", "fame",
                          "criminal_record", "corruption_soak_delta"})

    def test_each_talent_names_its_skill(self):
        tree = tables.talents()[0]
        self.assertEqual(self.context["talents"],
                         [{"name": tree["talents"][0]["name"],
                           "skill": tree["skill"]}])

    def test_an_unknown_talent_has_no_skill(self):
        self.character.talents.append("Not A Talent")
        talents = pdf_sheet.sheet_context(self.character)["talents"]
        self.assertEqual(talents[-1], {"name": "Not A Talent", "skill": ""})

    def test_talents_are_paired_two_per_row(self):
        names = [t["name"] for tree in tables.talents()
                 for t in tree["talents"][:1]][:3]
        self.character.talents = names
        rows = pdf_sheet.sheet_context(self.character)["talent_rows"]
        self.assertEqual([len(row) for row in rows], [2, 1])
        self.assertEqual([t["name"] for row in rows for t in row], names)

    def test_a_character_without_talents_has_no_rows(self):
        context = pdf_sheet.sheet_context(Character())
        self.assertEqual(context["talents"], [])
        self.assertEqual(context["talent_rows"], [])


class TestPdfRendering(unittest.TestCase):
    def test_a_sheet_renders_to_a_pdf(self):
        data = pdf_sheet.render_pdf(character_with_a_talent())
        self.assertTrue(data.startswith(b"%PDF"), data[:8])
        self.assertGreater(len(data), 1000)

    def test_a_bare_character_renders_too(self):
        self.assertTrue(pdf_sheet.render_pdf(Character()).startswith(b"%PDF"))

    def test_html_to_pdf_converts_a_document(self):
        data = pdf_sheet.html_to_pdf("<html><body><p>hello</p></body></html>")
        self.assertTrue(data.startswith(b"%PDF"))

    def test_a_conversion_error_is_reported(self):
        failed = mock.Mock(err="broken markup")
        with mock.patch.object(pdf_sheet, "pisaDocument", return_value=failed):
            with self.assertRaises(RuntimeError) as caught:
                pdf_sheet.html_to_pdf("<html></html>")
        self.assertIn("broken markup", str(caught.exception))

    def test_the_sheet_template_is_rendered_not_reimplemented(self):
        # the context keys and the template go together: a template keyed
        # on a name the context does not provide renders an empty cell
        template = pdf_sheet._env.get_template("sheet_pdf.html")
        self.assertIn("<html", template.render(
            **pdf_sheet.sheet_context(Character())).lower())


if __name__ == "__main__":
    unittest.main()
