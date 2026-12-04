"""Opt-in outage check-in registry that holds coded data only.

Standard library only. No network code. See docs/privacy-design.md.
"""
import argparse
import csv
import hashlib
import os
import re
import secrets
import sqlite3
import sys
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

CODE_RE = re.compile(r"HH-\d{4}")
ZONE_RE = re.compile(r"Z\d{2}")
REF_RE = re.compile(r"REF-\d{4}")
ACTOR_RE = re.compile(r"[A-Z][A-Z0-9]{1,11}")
DEVICE_CLASSES = ("OXY", "VENT", "CPAP", "PUMP", "OTHER")
ZONE_FLOOR = 5
MAX_CONSENT_AGE_DAYS = 30
MAX_MONTHS = 12
GENESIS = "0" * 64
EXPORT_COLUMNS = ("code", "zone")

# PRV010 rules. A finding names the rule, never the value.
SCAN_RULES = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "phone": re.compile(r"\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}"),
    "ssn": re.compile(r"\d{3}-\d{2}-\d{4}"),
    "street": re.compile(r"\d+\s+\w+\s+(St|Ave|Rd|Blvd|Ln|Dr)\b"),
}
NAME_ALLOW = {"Household", "Demo", "Zone"}
CAP_RUN = re.compile(r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+")
# Hex digests and the salt are machine values; skip them so digit runs do not look like phones.
HEX_CELL = re.compile(r"[0-9a-f]{32}|[0-9a-f]{64}")

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE household (
    code TEXT PRIMARY KEY CHECK (code GLOB 'HH-[0-9][0-9][0-9][0-9]'),
    zone TEXT NOT NULL CHECK (zone GLOB 'Z[0-9][0-9]'),
    device_class TEXT NOT NULL CHECK (device_class IN ('OXY','VENT','CPAP','PUMP','OTHER')),
    backup_hours INTEGER NOT NULL CHECK (backup_hours BETWEEN 0 AND 168),
    contact_ref TEXT NOT NULL CHECK (contact_ref GLOB 'REF-[0-9][0-9][0-9][0-9]'),
    consent_date TEXT NOT NULL,
    consent_expires TEXT NOT NULL,
    synthetic INTEGER NOT NULL CHECK (synthetic = 1)
);
CREATE TABLE audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    row_hash TEXT NOT NULL
);
"""


class RuleError(Exception):
    """A rule failure. Exit code 1."""


class UsageError(Exception):
    """A usage or file error. Exit code 2."""


def today():
    return date.today()


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def add_months(d, months):
    """Calendar-month arithmetic, clipped to the last day of the month."""
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, monthrange(year, month)[1]))


def pii_rules(text):
    """Return the PRV010 rule names that match the text."""
    hits = [name for name, rx in SCAN_RULES.items() if rx.search(text)]
    for run in CAP_RUN.findall(text):
        if sum(word not in NAME_ALLOW for word in run.split()) >= 2:
            hits.append("name")
            break
    return hits


def check_value(field, value, pattern):
    """PRV002: refuse PII-like values, then enforce the field pattern."""
    hits = pii_rules(value)
    if hits:
        raise RuleError(f"PRV002 {field} looks like {hits[0]}; use a code")
    if not pattern.fullmatch(value):
        raise RuleError(f"PRV002 {field} must match {pattern.pattern}")


def parse_date(text, field):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise UsageError(f"{field} must be YYYY-MM-DD")


def check_consent(consent, months):
    """PRV003: consent date in the window, months in range. Return the expiry date."""
    now = today()
    if consent > now:
        raise RuleError("PRV003 consent date is in the future")
    if consent < now - timedelta(days=MAX_CONSENT_AGE_DAYS):
        raise RuleError(f"PRV003 consent date is older than {MAX_CONSENT_AGE_DAYS} days")
    if not 1 <= months <= MAX_MONTHS:
        raise RuleError(f"PRV003 months must be 1 to {MAX_MONTHS}")
    return add_months(consent, months)


# ---------- database ----------

def connect(path):
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


def open_db(path):
    if not os.path.isfile(path):
        raise UsageError(f"no such database: {path}")
    conn = connect(path)
    try:
        conn.execute("SELECT value FROM meta WHERE key='salt'").fetchone()[0]
    except (sqlite3.DatabaseError, TypeError):
        conn.close()
        raise UsageError(f"not a registry database: {path}")
    _OPEN.append(conn)  # main() closes it
    return conn


_OPEN = []


class transaction:
    """BEGIN IMMEDIATE ... COMMIT, or ROLLBACK on any error."""

    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        return False


def code_hash(conn, code):
    salt = conn.execute("SELECT value FROM meta WHERE key='salt'").fetchone()[0]
    return sha256(salt + code)


def row_hash(prev_hash, ts, actor, action, chash):
    return sha256(prev_hash + ts + actor + action + chash)


def append_audit(conn, actor, action, code=None):
    """PRV006: append one chained audit row. Call inside a transaction."""
    chash = code_hash(conn, code) if code else ""
    last = conn.execute("SELECT row_hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
    prev = last[0] if last else GENESIS
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT INTO audit (ts, actor, action, code_hash, prev_hash, row_hash) VALUES (?,?,?,?,?,?)",
        (ts, actor, action, chash, prev, row_hash(prev, ts, actor, action, chash)),
    )


def create_db(path, actor):
    if os.path.exists(path):
        raise UsageError(f"file exists: {path}")
    conn = connect(path)
    conn.executescript(SCHEMA)
    with transaction(conn):
        conn.execute("INSERT INTO meta VALUES ('salt', ?)", (secrets.token_hex(16),))
        conn.execute("INSERT INTO meta VALUES ('schema_version', '1')")
        append_audit(conn, actor, "init")
    try:
        os.chmod(path, 0o600)  # PRV011; Windows keeps only the read-only flag
    except OSError:
        pass
    return conn


def insert_household(conn, row, actor):
    """Insert one household and its audit row in one transaction."""
    with transaction(conn):
        try:
            conn.execute(
                "INSERT INTO household (code, zone, device_class, backup_hours, contact_ref,"
                " consent_date, consent_expires, synthetic) VALUES (?,?,?,?,?,?,?,1)",
                (row["code"], row["zone"], row["device_class"], row["backup_hours"],
                 row["contact_ref"], row["consent_date"], row["consent_expires"]),
            )
        except sqlite3.IntegrityError:
            raise RuleError(f"code already exists: {row['code']}")
        append_audit(conn, actor, "add", row["code"])


def split_active(conn, where, args):
    """Return (active rows, expired count) for a query. PRV004."""
    rows = conn.execute(f"SELECT * FROM household WHERE {where}", args).fetchall()
    now = today().isoformat()
    active = [r for r in rows if r["consent_expires"] >= now]
    return rows, active, len(rows) - len(active)


def scan_db(conn):
    """PRV010: return (table, rowid, rule) for every hit in every text cell."""
    findings = []
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    for table in tables:
        for row in conn.execute(f'SELECT rowid, * FROM "{table}"'):
            rowid, cells = row[0], row[1:]
            rules = set()
            for cell in cells:
                if isinstance(cell, str) and not HEX_CELL.fullmatch(cell):
                    rules.update(pii_rules(cell))
            findings += [(table, rowid, rule) for rule in sorted(rules)]
    return findings


def verify_chain(conn):
    """Return (rows checked, first bad id or None)."""
    prev, n = GENESIS, 0
    for r in conn.execute("SELECT * FROM audit ORDER BY id"):
        n += 1
        expect = row_hash(r["prev_hash"], r["ts"], r["actor"], r["action"], r["code_hash"])
        if r["prev_hash"] != prev or r["row_hash"] != expect:
            return n, r["id"]
        prev = r["row_hash"]
    return n, None


# ---------- commands ----------

def cmd_init(a):
    create_db(a.db, a.actor).close()
    print(f"init: created {a.db}")
    print("reminder: keep this file on an encrypted disk (operating-system disk encryption)")
    return 0


def cmd_add(a):
    check_value("code", a.code, CODE_RE)
    check_value("zone", a.zone, ZONE_RE)
    check_value("contact_ref", a.contact_ref, REF_RE)
    if not 0 <= a.backup_hours <= 168:
        raise RuleError("PRV002 backup_hours must be 0 to 168")
    consent = parse_date(a.consent_date, "consent-date")
    expires = check_consent(consent, a.months)
    conn = open_db(a.db)
    row = dict(code=a.code, zone=a.zone, device_class=a.device_class, backup_hours=a.backup_hours,
               contact_ref=a.contact_ref, consent_date=consent.isoformat(),
               consent_expires=expires.isoformat())
    insert_household(conn, row, a.actor)
    print(f"add: {a.code} consent_expires={expires.isoformat()}")
    return 0


def cmd_renew(a):
    check_value("code", a.code, CODE_RE)
    consent = parse_date(a.consent_date, "consent-date")
    expires = check_consent(consent, a.months)
    conn = open_db(a.db)
    with transaction(conn):
        cur = conn.execute("UPDATE household SET consent_date=?, consent_expires=? WHERE code=?",
                           (consent.isoformat(), expires.isoformat(), a.code))
        if cur.rowcount == 0:
            raise RuleError(f"no record for {a.code}")
        append_audit(conn, a.actor, "renew", a.code)
    print(f"renew: {a.code} consent_expires={expires.isoformat()}")
    return 0


def cmd_withdraw(a):
    check_value("code", a.code, CODE_RE)
    conn = open_db(a.db)
    with transaction(conn):  # PRV005: delete and audit together
        cur = conn.execute("DELETE FROM household WHERE code=?", (a.code,))
        if cur.rowcount == 0:
            raise RuleError(f"PRV005 no record for {a.code}")
        append_audit(conn, a.actor, "withdraw", a.code)
    print(f"withdraw: {a.code} deleted")
    return 0


def cmd_outage(a):
    check_value("zone", a.zone, ZONE_RE)
    if a.hours < 0:
        raise UsageError("--hours must be 0 or more")
    conn = open_db(a.db)
    with transaction(conn):
        rows, active, skipped = split_active(conn, "zone=?", (a.zone,))
        if len(active) < ZONE_FLOOR:  # PRV009
            append_audit(conn, a.actor, f"outage zone={a.zone} refused")
            refused = True
        else:
            append_audit(conn, a.actor, f"outage zone={a.zone} n={len(active)}")
            refused = False
    summary = f"zone={a.zone} households={len(rows)} skipped_expired={skipped}"
    if refused:
        print("zone too small")
        return 1
    sheet = sorted(
        ([r["code"], r["zone"], r["device_class"], max(0, r["backup_hours"] - a.hours), r["contact_ref"]]
         for r in active),
        key=lambda s: (s[3], s[0]),
    )
    header = ["code", "zone", "device_class", "backup_hours_left", "contact_ref"]
    if a.format == "csv":
        print(summary, file=sys.stderr)  # keep stdout a clean CSV
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(header)
        w.writerows(sheet)
    else:
        print(summary)
        fmt = "{:<9}{:<6}{:<14}{:<19}{}"
        print(fmt.format(*header))
        for s in sheet:
            print(fmt.format(*s))
        print("If a person is in danger, call emergency services first.")
    return 0


def cmd_purge(a):
    cutoff = parse_date(a.today, "today") if a.today else today()
    conn = open_db(a.db)
    with transaction(conn):  # PRV007
        n = conn.execute("DELETE FROM household WHERE consent_expires < ?", (cutoff.isoformat(),)).rowcount
        append_audit(conn, a.actor, f"purge count={n}")
    print(f"purge: deleted {n}")
    return 0


def cmd_audit_verify(a):
    conn = open_db(a.db)
    n, bad = verify_chain(conn)
    if bad is not None:
        print(f"audit: BAD first_bad_id={bad}")
        return 1
    print(f"audit: OK rows={n}")
    return 0


def cmd_scan(a):
    conn = open_db(a.db)
    with transaction(conn):
        findings = scan_db(conn)
        append_audit(conn, a.actor, f"scan findings={len(findings)}")
    for table, rowid, rule in findings:
        print(f"finding: table={table} rowid={rowid} rule={rule}")
    print(f"scan: {len(findings)} findings")
    return 1 if findings else 0


def cmd_export_codes(a):
    cols = [c.strip() for c in a.columns.split(",")]
    if not cols or any(c not in EXPORT_COLUMNS for c in cols):  # PRV008
        raise UsageError("PRV008 export allows only the columns code,zone")
    conn = open_db(a.db)
    with transaction(conn):
        _, active, skipped = split_active(conn, "1=1", ())
        try:
            with open(a.out, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(cols)
                w.writerows([r[c] for c in cols] for r in sorted(active, key=lambda r: r["code"]))
        except OSError as e:
            raise UsageError(f"cannot write {a.out}: {e.strerror}")
        append_audit(conn, a.actor, f"export-codes n={len(active)}")
    print(f"skipped_expired={skipped}")
    print(f"export: wrote {len(active)} rows to {a.out}")
    return 0


def actor_type(value):
    if not ACTOR_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("must be a role code such as COORD1")
    return value


def build_parser():
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument("--db", required=True)
    common.add_argument("--actor", type=actor_type, default="COORD1")
    p = argparse.ArgumentParser(prog="registry.py", allow_abbrev=False,
                                description="Opt-in outage check-in registry (codes only).")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name, func):
        sp = sub.add_parser(name, parents=[common], allow_abbrev=False)
        sp.set_defaults(func=func)
        return sp

    add("init", cmd_init)
    sp = add("add", cmd_add)
    sp.add_argument("--code", required=True)
    sp.add_argument("--zone", required=True)
    sp.add_argument("--device-class", required=True, choices=DEVICE_CLASSES)
    sp.add_argument("--backup-hours", required=True, type=int)
    sp.add_argument("--contact-ref", required=True)
    sp.add_argument("--consent-date", required=True)
    sp.add_argument("--months", type=int, default=12)
    sp = add("renew", cmd_renew)
    sp.add_argument("--code", required=True)
    sp.add_argument("--consent-date", required=True)
    sp.add_argument("--months", type=int, default=12)
    sp = add("withdraw", cmd_withdraw)
    sp.add_argument("--code", required=True)
    sp = add("outage", cmd_outage)
    sp.add_argument("--zone", required=True)
    sp.add_argument("--hours", type=int, default=0)
    sp.add_argument("--format", choices=("text", "csv"), default="text")
    sp = add("purge", cmd_purge)
    sp.add_argument("--today")
    add("audit-verify", cmd_audit_verify)
    add("scan", cmd_scan)
    sp = add("export-codes", cmd_export_codes)
    sp.add_argument("--out", required=True)
    sp.add_argument("--columns", default="code,zone")
    return p


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:  # argparse exits 2 on bad usage (PRV001)
        return e.code if isinstance(e.code, int) else 2
    try:
        return args.func(args)
    except RuleError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except sqlite3.DatabaseError as e:
        print(f"error: database: {e}", file=sys.stderr)
        return 2
    finally:
        while _OPEN:
            _OPEN.pop().close()


if __name__ == "__main__":
    sys.exit(main())
