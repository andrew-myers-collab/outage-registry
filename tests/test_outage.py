import csv
import io

from support import RegistryCase, run


class TestOutage(RegistryCase):
    def setUp(self):
        super().setUp()
        for n, hours in [(1, 12), (2, 3), (3, 0), (4, 3), (5, 40), (6, 8)]:
            self.add(n, zone="Z03", hours=hours)
        self.add(7, zone="Z04")

    def sheet(self, *extra):
        code, out, err = run("outage", "--db", self.db, "--zone", "Z03", "--format", "csv", *extra)
        self.assertEqual(code, 0)
        return list(csv.reader(io.StringIO(out))), err

    def test_order_by_hours_left_then_code(self):
        rows, _ = self.sheet()
        self.assertEqual(rows[0], ["code", "zone", "device_class", "backup_hours_left", "contact_ref"])
        self.assertEqual([r[0] for r in rows[1:]],
                         ["HH-0003", "HH-0002", "HH-0004", "HH-0006", "HH-0001", "HH-0005"])

    def test_hours_left_math(self):
        rows, _ = self.sheet("--hours", 10)
        left = {r[0]: int(r[3]) for r in rows[1:]}
        self.assertEqual(left, {"HH-0001": 2, "HH-0002": 0, "HH-0003": 0, "HH-0004": 0,
                                "HH-0005": 30, "HH-0006": 0})

    def test_prv004_skips_expired(self):
        self.expire("HH-0005")
        rows, err = self.sheet()
        self.assertIn("zone=Z03 households=6 skipped_expired=1", err)
        self.assertNotIn("HH-0005", [r[0] for r in rows])

    def test_text_format_summary(self):
        code, out, _ = run("outage", "--db", self.db, "--zone", "Z03", "--hours", 6)
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "zone=Z03 households=6 skipped_expired=0")
        self.assertTrue(lines[1].startswith("code"))
        self.assertTrue(lines[2].startswith("HH-0002") or lines[2].startswith("HH-0003"))

    def test_prv009_zone_too_small(self):
        for n in (20, 21, 22):
            self.add(n, zone="Z07")
        code, out, _ = run("outage", "--db", self.db, "--zone", "Z07")
        self.assertEqual(code, 1)
        self.assertIn("zone too small", out)
        self.assertNotIn("HH-", out)

    def test_prv009_counts_active_rows_only(self):
        self.expire("HH-0001")
        self.expire("HH-0002")
        code, out, _ = run("outage", "--db", self.db, "--zone", "Z03")
        self.assertEqual((code, "zone too small" in out), (1, True))

    def test_negative_hours_is_usage_error(self):
        self.assertEqual(run("outage", "--db", self.db, "--zone", "Z03", "--hours", -1)[0], 2)
