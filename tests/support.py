"""Shared test helpers. All databases live in temporary folders."""
import contextlib
import io
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import registry  # noqa: E402

TODAY = date(2026, 6, 15)


def run(*argv):
    """Run the CLI in process. Return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = registry.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


class RegistryCase(unittest.TestCase):
    """A test with a fixed 'today' and an initialized temporary database."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "t.db")
        patcher = mock.patch.object(registry, "today", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        code, _, _ = run("init", "--db", self.db)
        self.assertEqual(code, 0)

    def add(self, n, zone="Z01", hours=10, consent=None, device="OXY", **kw):
        consent = consent or TODAY - timedelta(days=1)
        return run("add", "--db", self.db, "--code", f"HH-{n:04d}", "--zone", zone,
                   "--device-class", device, "--backup-hours", hours,
                   "--contact-ref", f"REF-{n:04d}", "--consent-date", consent.isoformat(), *kw.get("extra", ()))

    def sql(self, query, args=()):
        conn = sqlite3.connect(self.db)
        try:
            rows = conn.execute(query, args).fetchall()
            conn.commit()
            return rows
        finally:
            conn.close()

    def expire(self, code):
        """Set a row's expiry to yesterday, as if consent ran out."""
        self.sql("UPDATE household SET consent_expires=? WHERE code=?",
                 ((TODAY - timedelta(days=1)).isoformat(), code))

    def audit_count(self):
        return self.sql("SELECT COUNT(*) FROM audit")[0][0]
