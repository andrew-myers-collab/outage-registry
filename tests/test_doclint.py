import contextlib
import io
import os
import unittest

from support import ROOT
import doclint

with open(os.path.join(ROOT, "docs", "privacy-design.md"), encoding="utf-8") as f:
    DOC = f.read()


def rules(text):
    return {r for r, _ in doclint.lint_text(text)}


class TestDoclint(unittest.TestCase):
    def test_real_doc_passes(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = doclint.main([os.path.join(ROOT, "docs")])
        self.assertEqual((code, out.getvalue().strip()), (0, "doclint: 0 findings"))

    def test_doc001_and_doc002(self):
        self.assertIn("DOC001", rules(DOC.replace("## Retention", "## Keeping")))
        self.assertIn("DOC002", rules(DOC.replace("diagnosis", "condition")))

    def test_doc003_real_looking_data(self):
        self.assertEqual(rules(DOC + "\nwrite to nobody@example.invalid\n"), {"DOC003"})

    def test_doc004_status(self):
        undrafted = DOC.replace("Status: draft", "Status: final")
        self.assertIn("DOC004", rules(undrafted))
        signed = undrafted + "\nReviewed-by: Reviewer Role\nReview-date: 2026-12-01\n"
        self.assertNotIn("DOC004", rules(signed))
