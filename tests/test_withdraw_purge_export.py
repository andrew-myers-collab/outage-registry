import hashlib
import os
from datetime import timedelta

from support import TODAY, RegistryCase, run


class TestWithdraw(RegistryCase):
    def test_withdraw_deletes_and_audits_hash_only(self):
        self.add(1)
        code, _, _ = run("withdraw", "--db", self.db, "--code", "HH-0001")
        self.assertEqual(code, 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM household")[0][0], 0)
        salt = self.sql("SELECT value FROM meta WHERE key='salt'")[0][0]
        last = self.sql("SELECT action, code_hash FROM audit ORDER BY id DESC LIMIT 1")[0]
        self.assertEqual(last, ("withdraw", hashlib.sha256((salt + "HH-0001").encode()).hexdigest()))
        dump = repr(self.sql("SELECT * FROM audit"))
        self.assertNotIn("HH-0001", dump)

    def test_prv005_second_withdraw_exits_1(self):
        self.add(1)
        self.assertEqual(run("withdraw", "--db", self.db, "--code", "HH-0001")[0], 0)
        code, _, err = run("withdraw", "--db", self.db, "--code", "HH-0001")
        self.assertEqual((code, "PRV005" in err), (1, True))

    def test_failed_withdraw_writes_no_audit(self):
        before = self.audit_count()
        run("withdraw", "--db", self.db, "--code", "HH-0042")
        self.assertEqual(self.audit_count(), before)


class TestPurge(RegistryCase):
    def setUp(self):
        super().setUp()
        for n in range(1, 4):
            self.add(n)
        self.expire("HH-0002")

    def test_purge_deletes_expired_only(self):
        code, out, _ = run("purge", "--db", self.db)
        self.assertEqual((code, out.strip()), (0, "purge: deleted 1"))
        self.assertEqual([r[0] for r in self.sql("SELECT code FROM household ORDER BY code")],
                         ["HH-0001", "HH-0003"])

    def test_purge_today_option_and_count_only_audit(self):
        later = (TODAY + timedelta(days=400)).isoformat()
        code, out, _ = run("purge", "--db", self.db, "--today", later)
        self.assertEqual((code, out.strip()), (0, "purge: deleted 3"))
        last = self.sql("SELECT action, code_hash FROM audit ORDER BY id DESC LIMIT 1")[0]
        self.assertEqual(last, ("purge count=3", ""))

    def test_purge_bad_date_is_usage_error(self):
        self.assertEqual(run("purge", "--db", self.db, "--today", "June 1")[0], 2)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM household")[0][0], 3)


class TestExport(RegistryCase):
    def setUp(self):
        super().setUp()
        self.add(1, zone="Z02")
        self.add(2, zone="Z03")
        self.expire("HH-0002")
        self.out = os.path.join(self.tmp, "codes.csv")

    def test_export_writes_code_zone_only(self):
        code, out, _ = run("export-codes", "--db", self.db, "--out", self.out)
        self.assertEqual(code, 0)
        self.assertIn("skipped_expired=1", out)
        with open(self.out, encoding="utf-8") as f:
            self.assertEqual(f.read(), "code,zone\nHH-0001,Z02\n")

    def test_prv008_other_column_exits_2(self):
        code, _, err = run("export-codes", "--db", self.db, "--out", self.out, "--columns", "code,contact_ref")
        self.assertEqual((code, "PRV008" in err), (2, True))
        self.assertFalse(os.path.exists(self.out))
