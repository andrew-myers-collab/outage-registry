from datetime import date, timedelta

from support import TODAY, RegistryCase, registry, run


class TestMonths(RegistryCase):
    def test_month_end_clips(self):
        self.assertEqual(registry.add_months(date(2027, 1, 31), 1), date(2027, 2, 28))
        self.assertEqual(registry.add_months(date(2026, 8, 31), 1), date(2026, 9, 30))

    def test_leap_years(self):
        self.assertEqual(registry.add_months(date(2028, 1, 31), 1), date(2028, 2, 29))
        self.assertEqual(registry.add_months(date(2028, 2, 29), 12), date(2029, 2, 28))
        self.assertEqual(registry.add_months(date(2028, 2, 29), 48), date(2032, 2, 29))

    def test_year_rollover(self):
        self.assertEqual(registry.add_months(date(2026, 12, 15), 1), date(2027, 1, 15))
        self.assertEqual(registry.add_months(date(2026, 6, 15), 12), date(2027, 6, 15))

    def test_renew_updates_expiry(self):
        self.add(1, consent=TODAY - timedelta(days=20))
        code, out, _ = run("renew", "--db", self.db, "--code", "HH-0001",
                           "--consent-date", TODAY.isoformat(), "--months", 6)
        self.assertEqual(code, 0)
        self.assertEqual(self.sql("SELECT consent_date, consent_expires FROM household")[0],
                         ("2026-06-15", "2026-12-15"))

    def test_renew_unknown_code_and_months_range(self):
        code, _, _ = run("renew", "--db", self.db, "--code", "HH-0009", "--consent-date", TODAY.isoformat())
        self.assertEqual(code, 1)
        self.add(1)
        code, _, err = run("renew", "--db", self.db, "--code", "HH-0001",
                           "--consent-date", TODAY.isoformat(), "--months", 13)
        self.assertEqual((code, "PRV003" in err), (1, True))
