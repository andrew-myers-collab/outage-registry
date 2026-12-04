"""Scanner tests. The planted defects (the samples/bad set) are built here in temporary databases."""
from support import RegistryCase, run

# Obviously fake values that match the PRV010 patterns.
FAKE = {
    "email": "nobody@example.invalid",
    "phone": "(555) 010-0199",
    "ssn": "000-00-0000",
    "street": "12 sample Rd",
    "name": "Sample Placeholder",
}


class TestScan(RegistryCase):
    def setUp(self):
        super().setUp()
        for n in range(1, 6):
            self.add(n, zone="Z03")
        self.sql("CREATE TABLE notes (body TEXT)")

    def plant(self, value):
        self.sql("INSERT INTO notes (body) VALUES (?)", (value,))

    def scan(self):
        return run("scan", "--db", self.db)

    def test_clean_db_has_no_findings(self):
        run("outage", "--db", self.db, "--zone", "Z03")
        code, out, _ = self.scan()
        self.assertEqual((code, out.strip()), (0, "scan: 0 findings"))

    def test_email_hit_never_prints_value(self):
        self.plant(FAKE["email"])
        code, out, _ = self.scan()
        self.assertEqual(code, 1)
        self.assertIn("finding: table=notes rowid=1 rule=email", out)
        self.assertNotIn("example", out)

    def test_phone_hit(self):
        self.plant(FAKE["phone"])
        code, out, _ = self.scan()
        self.assertEqual((code, "rule=phone" in out, "555" in out), (1, True, False))

    def test_ssn_and_street_hits(self):
        self.plant(FAKE["ssn"])
        self.plant(FAKE["street"])
        code, out, _ = self.scan()
        self.assertEqual(code, 1)
        self.assertIn("table=notes rowid=1 rule=ssn", out)
        self.assertIn("table=notes rowid=2 rule=street", out)
        self.assertIn("scan: 2 findings", out)

    def test_name_like_value_and_allowlist(self):
        self.plant("Demo Zone Household")
        self.assertEqual(self.scan()[0], 0)
        self.plant(FAKE["name"])
        code, out, _ = self.scan()
        self.assertEqual((code, "rowid=2 rule=name" in out), (1, True))

    def test_no_false_positives_on_codes_dates_hashes(self):
        for value in ["HH-0001", "REF-0001", "Z03", "OXY", "2026-06-15", "2026-06-15T10:00:00Z",
                      "0123456789" * 6 + "abcd", "outage zone=Z03 n=5", "One capital only"]:
            self.plant(value)
        code, out, _ = self.scan()
        self.assertEqual((code, out.strip()), (0, "scan: 0 findings"))

    def test_hit_in_household_cell_bypassing_checks(self):
        # A hand-edited file without CHECK constraints: drop and rebuild the table loosely.
        self.sql("DROP TABLE household")
        self.sql("CREATE TABLE household (code TEXT, zone TEXT)")
        self.sql("INSERT INTO household VALUES ('HH-0001', ?)", (FAKE["email"],))
        code, out, _ = self.scan()
        self.assertEqual((code, "table=household rowid=1 rule=email" in out), (1, True))
