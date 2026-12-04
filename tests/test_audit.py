import hashlib
import os

from support import TODAY, RegistryCase, run


class TestAudit(RegistryCase):
    def setUp(self):
        super().setUp()
        for n in range(1, 6):
            self.add(n, zone="Z03")

    def test_chain_valid(self):
        run("outage", "--db", self.db, "--zone", "Z03")
        run("withdraw", "--db", self.db, "--code", "HH-0005")
        code, out, _ = run("audit-verify", "--db", self.db)
        self.assertEqual((code, out.strip()), (0, f"audit: OK rows={self.audit_count()}"))

    def test_row_hash_formula(self):
        rows = self.sql("SELECT ts, actor, action, code_hash, prev_hash, row_hash FROM audit ORDER BY id")
        self.assertEqual(rows[0][4], "0" * 64)
        for ts, actor, action, chash, prev, rhash in rows:
            self.assertEqual(rhash, hashlib.sha256((prev + ts + actor + action + chash).encode()).hexdigest())

    def test_tampered_row_reports_first_bad_id(self):
        self.sql("UPDATE audit SET action='init' WHERE id=3")
        code, out, _ = run("audit-verify", "--db", self.db)
        self.assertEqual((code, out.strip()), (1, "audit: BAD first_bad_id=3"))

    def test_deleted_row_breaks_chain(self):
        self.sql("DELETE FROM audit WHERE id=2")
        code, out, _ = run("audit-verify", "--db", self.db)
        self.assertEqual((code, out.strip()), (1, "audit: BAD first_bad_id=3"))

    def test_prv006_every_data_command_appends_one_row(self):
        out = os.path.join(self.tmp, "c.csv")
        commands = [
            ["add", "--code", "HH-0009", "--zone", "Z03", "--device-class", "VENT", "--backup-hours", 2,
             "--contact-ref", "REF-0009", "--consent-date", TODAY.isoformat()],
            ["renew", "--code", "HH-0009", "--consent-date", TODAY.isoformat()],
            ["outage", "--zone", "Z03"],
            ["export-codes", "--out", out],
            ["scan"],
            ["purge"],
            ["withdraw", "--code", "HH-0009", "--actor", "COORD2"],
        ]
        for cmd in commands:
            before = self.audit_count()
            code, _, _ = run(cmd[0], "--db", self.db, *cmd[1:])
            self.assertEqual(code, 0, cmd[0])
            self.assertEqual(self.audit_count(), before + 1, cmd[0])
        self.assertEqual(self.sql("SELECT actor FROM audit ORDER BY id DESC LIMIT 1")[0][0], "COORD2")
        self.assertEqual(run("audit-verify", "--db", self.db)[0], 0)
