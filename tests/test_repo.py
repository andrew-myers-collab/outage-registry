"""Repository hygiene and demo checks."""
import ast
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import date

from support import ROOT, run
import gen_synthetic

LOCAL = {"registry", "doclint", "gen_synthetic", "support"}


def py_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(base, f)


class TestRepo(unittest.TestCase):
    def test_no_network_words_in_source(self):
        for path in py_files():
            if os.path.basename(path) == "test_repo.py":
                continue
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for word in ("socket", "http", "urllib", "smtplib"):
                self.assertNotIn(word, text, f"{word} in {path}")

    def test_only_stdlib_imports(self):
        for path in py_files():
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for name in names:
                    top = name.split(".")[0]
                    ok = top in sys.stdlib_module_names or top in LOCAL or top.startswith("test_")
                    self.assertTrue(ok, f"{top} in {path}")

    def test_no_db_files_except_demo(self):
        found = []
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d != ".git"]
            found += [os.path.relpath(os.path.join(base, f), ROOT).replace("\\", "/")
                      for f in files if f.endswith((".db", ".sqlite", ".sqlite3"))]
        self.assertTrue(set(found) <= {"samples/demo.db"}, found)

    def test_readme_license_gitignore(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertTrue(lines[0].startswith("WARNING:"))
        for phrase in ("planning aid for volunteers", "emergency services", "medical baseline program",
                       "medical advice"):
            self.assertIn(phrase, lines[0])
        self.assertEqual(lines[1], "DEMONSTRATION with synthetic data only. Do not enter real personal data.")
        with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as f:
            lic = f.read()
        self.assertIn("MIT License", lic)
        self.assertIn("2026 Andrew Myers", lic)
        with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as f:
            ignore = f.read().splitlines()
        self.assertIn("*.db", ignore)
        self.assertIn("!samples/demo.db", ignore)


class TestSynthetic(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = os.path.join(self.tmp, "demo.db")
        gen_synthetic.generate(self.db, 40, 11, on=date.today())

    def test_generated_rows(self):
        conn = sqlite3.connect(self.db)
        rows = conn.execute("SELECT code, zone, backup_hours, contact_ref, synthetic, consent_expires"
                            " FROM household").fetchall()
        conn.close()
        self.assertEqual(len(rows), 40)
        self.assertTrue(all(re.fullmatch(r"HH-\d{4}", r[0]) and r[4] == 1 for r in rows))
        self.assertTrue(all(0 <= r[2] <= 48 for r in rows))
        zones = [r[1] for r in rows]
        self.assertEqual({z: zones.count(z) for z in set(zones)}, {f"Z0{i}": 8 for i in range(1, 6)})
        expired = sum(r[5] < date.today().isoformat() for r in rows)
        self.assertEqual(expired, 6)

    def test_demo_commands(self):
        code, out, _ = run("outage", "--db", self.db, "--zone", "Z03", "--hours", 6)
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[0], "zone=Z03 households=8 skipped_expired=1")
        self.assertEqual(len([l for l in out.splitlines() if l.startswith("HH-")]), 7)
        code, out, _ = run("scan", "--db", self.db)
        self.assertEqual((code, out.strip()), (0, "scan: 0 findings"))
        self.assertEqual(run("audit-verify", "--db", self.db)[0], 0)

    def test_committed_demo_db_is_synthetic(self):
        path = os.path.join(ROOT, "samples", "demo.db")
        if not os.path.exists(path):
            self.skipTest("samples/demo.db not generated yet")
        conn = sqlite3.connect(path)
        rows = conn.execute("SELECT code, synthetic FROM household").fetchall()
        conn.close()
        self.assertTrue(rows)
        self.assertTrue(all(re.fullmatch(r"HH-\d{4}", c) and s == 1 for c, s in rows))
