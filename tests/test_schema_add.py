import os
import sqlite3
import sys
from datetime import timedelta

from support import TODAY, RegistryCase, run


class TestSchema(RegistryCase):
    def test_init_creates_tables_and_reminder(self):
        tables = {r[0] for r in self.sql("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"household", "audit", "meta"} <= tables)
        db2 = os.path.join(self.tmp, "b.db")
        code, out, _ = run("init", "--db", db2)
        self.assertEqual(code, 0)
        self.assertIn("encrypted disk", out)

    def test_init_refuses_existing_file(self):
        code, _, err = run("init", "--db", self.db)
        self.assertEqual(code, 2)
        self.assertIn("file exists", err)

    def test_synthetic_check_constraint(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.sql("INSERT INTO household VALUES ('HH-0001','Z01','OXY',5,'REF-0001',"
                     "'2026-06-01','2027-06-01',0)")

    def test_file_mode_0600(self):
        if sys.platform.startswith("win"):
            self.skipTest("file mode 0600 is not supported on Windows")
        self.assertEqual(os.stat(self.db).st_mode & 0o777, 0o600)

    def test_missing_db_exits_2(self):
        code, _, _ = run("scan", "--db", os.path.join(self.tmp, "none.db"))
        self.assertEqual(code, 2)


class TestAdd(RegistryCase):
    def test_add_happy_path(self):
        code, out, _ = self.add(1, consent=TODAY)
        self.assertEqual(code, 0)
        row = self.sql("SELECT code, zone, consent_date, consent_expires, synthetic FROM household")[0]
        self.assertEqual(row, ("HH-0001", "Z01", "2026-06-15", "2027-06-15", 1))
        self.assertIn("consent_expires=2027-06-15", out)

    def test_prv001_unknown_option(self):
        code, _, _ = self.add(1, extra=["--note", "x"])
        self.assertEqual(code, 2)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM household")[0][0], 0)

    def test_prv001_no_abbreviation_or_free_text(self):
        code, _, _ = self.add(1, extra=["free", "text"])
        self.assertEqual(code, 2)

    def test_prv002_bad_code_pattern(self):
        code, _, err = run("add", "--db", self.db, "--code", "HH-12", "--zone", "Z01",
                           "--device-class", "OXY", "--backup-hours", 4, "--contact-ref", "REF-0001",
                           "--consent-date", TODAY.isoformat())
        self.assertEqual(code, 1)
        self.assertIn("PRV002", err)

    def _add_with(self, **over):
        args = {"--code": "HH-0001", "--zone": "Z01", "--contact-ref": "REF-0001"}
        args.update(over)
        flat = [x for kv in args.items() for x in kv]
        return run("add", "--db", self.db, *flat, "--device-class", "OXY", "--backup-hours", 4,
                   "--consent-date", TODAY.isoformat())

    def test_prv002_name_like_value(self):
        code, _, err = self._add_with(**{"--code": "Sample Placeholder"})
        self.assertEqual(code, 1)
        self.assertIn("PRV002 code looks like name", err)
        self.assertNotIn("Sample", err)

    def test_prv002_email_like_value(self):
        code, _, err = self._add_with(**{"--contact-ref": "nobody@example.invalid"})
        self.assertEqual((code, "looks like email" in err), (1, True))

    def test_prv002_phone_like_value(self):
        code, _, err = self._add_with(**{"--zone": "555-010-0199"})
        self.assertEqual((code, "looks like phone" in err), (1, True))

    def test_prv002_street_like_value(self):
        code, _, err = self._add_with(**{"--contact-ref": "12 Sample Rd"})
        self.assertEqual((code, "looks like street" in err), (1, True))

    def test_prv002_backup_hours_range(self):
        code, _, err = self.add(1, hours=169)
        self.assertEqual((code, "PRV002" in err), (1, True))

    def test_prv003_future_consent(self):
        code, _, err = self.add(1, consent=TODAY + timedelta(days=1))
        self.assertEqual((code, "PRV003" in err), (1, True))

    def test_prv003_consent_too_old(self):
        code, _, err = self.add(1, consent=TODAY - timedelta(days=31))
        self.assertEqual((code, "PRV003" in err), (1, True))
        self.assertEqual(self.add(2, consent=TODAY - timedelta(days=30))[0], 0)

    def test_bad_device_class_and_duplicate(self):
        self.assertEqual(self.add(1, device="TOASTER")[0], 2)
        self.assertEqual(self.add(1)[0], 0)
        self.assertEqual(self.add(1)[0], 1)
