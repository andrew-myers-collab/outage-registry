WARNING: This registry is a planning aid for volunteers. It never replaces emergency services, a utility's medical baseline program, or medical advice. If a person is in danger, call emergency services.
DEMONSTRATION with synthetic data only. Do not enter real personal data.

# outage-registry

[![ci](https://github.com/andrew-myers-collab/outage-registry/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/outage-registry/actions/workflows/ci.yml)

## Problem

During a power outage, a neighborhood group may want to check on people who use powered medical devices. A list of such people is sensitive. This tool keeps a minimal, opt-in, expiring registry in one local SQLite file. It holds codes only, records consent with an expiry date, keeps a hash-chained audit log, and has a scanner that shows the file holds no names, phones, e-mails, or street addresses.

## Quick start

Python 3.10 or later. No packages to install.

```
python tools/gen_synthetic.py --out samples/demo.db
python registry.py outage --db samples/demo.db --zone Z03 --hours 6
python registry.py scan --db samples/demo.db
python -m unittest discover -s tests
```

## Commands

`python registry.py <command> --db registry.db [options]`. Every command accepts `--actor` (a role code such as `COORD1`; default `COORD1`).

| Command | What it does |
|---|---|
| `init` | Create the database, set file mode 0600 where supported, print the disk encryption reminder. |
| `add --code HH-0001 --zone Z03 --device-class OXY\|VENT\|CPAP\|PUMP\|OTHER --backup-hours N --contact-ref REF-0001 --consent-date YYYY-MM-DD [--months 12]` | Add a household after a recorded opt-in. |
| `renew --code C --consent-date D [--months 12]` | Record a new consent date. |
| `withdraw --code C` | Delete the row at once; the audit keeps only a salted code hash. |
| `outage --zone Z03 [--hours H] [--format text\|csv]` | Print the check-in sheet, lowest backup time first. |
| `purge [--today D]` | Delete rows whose consent expired. |
| `audit-verify` | Recompute the audit hash chain; report the first bad `id`. |
| `scan` | Run the PII scanner on every text cell; exit 1 on any hit. |
| `export-codes --out FILE [--columns code,zone]` | Write only `code,zone`. |

Exit codes: 0 ok; 1 rule failure or scan hit; 2 usage or file error.

## Schema

| Table | Column | Content |
|---|---|---|
| household | code | `HH-` plus 4 digits, primary key |
| household | zone | `Z` plus 2 digits; a coarse area, never a street |
| household | device_class | OXY, VENT, CPAP, PUMP, OTHER |
| household | backup_hours | 0 to 168 |
| household | contact_ref | `REF-` plus 4 digits; the real contact stays on paper |
| household | consent_date, consent_expires | ISO dates |
| household | synthetic | always 1 (`CHECK (synthetic = 1)`) |
| audit | id, ts, actor, action, code_hash, prev_hash, row_hash | `code_hash = sha256(salt + code)`; `row_hash = sha256(prev_hash + ts + actor + action + code_hash)` |
| meta | key, value | the random salt and the schema version |

## Data protection design

- Minimization: `add` has no option for a name, address, phone, e-mail, diagnosis, or device model, and no free-text field. Unknown options fail. Values that look like personal data fail with PRV002. `CHECK` constraints repeat the patterns in the database.
- Consent: the consent date must be in the last 30 days and not in the future. Consent expires after 12 months by default, with calendar-month arithmetic.
- Expiry: `outage` and `export-codes` skip expired rows and print `skipped_expired=N`. `purge` deletes them.
- Small zones: `outage` refuses a zone with fewer than 5 active rows (`zone too small`).
- Audit: each command that reads or changes household data appends one hash-chained audit row in the same transaction.
- No cloud: the tool has no network code. A test checks the source for network modules.

Full design: [docs/privacy-design.md](docs/privacy-design.md). Check it with `python tools/doclint.py docs`.

## Sample output

```
$ python registry.py outage --db samples/demo.db --zone Z03 --hours 6
zone=Z03 households=8 skipped_expired=1
code     zone  device_class  backup_hours_left  contact_ref
HH-0033  Z03   PUMP          0                  REF-0033
HH-0008  Z03   CPAP          3                  REF-0008
HH-0018  Z03   OXY           23                 REF-0018
HH-0028  Z03   VENT          26                 REF-0028
HH-0003  Z03   OTHER         31                 REF-0003
HH-0013  Z03   VENT          33                 REF-0013
HH-0023  Z03   OXY           36                 REF-0023
If a person is in danger, call emergency services first.

$ python registry.py scan --db samples/demo.db
scan: 0 findings
```

## Design notes

- Standard library only: `sqlite3`, `argparse`, `hashlib`, `csv`.
- Hex digests and the salt are skipped by the scanner, because their digit runs can look like phone numbers.
- The demo generator spreads consent dates over about 14 months back from the run date, so 6 of 40 rows are always expired and zone Z03 always has exactly 1 expired row.
- The planted defects for the scanner and the rules are built by the tests in temporary folders; see `samples/bad/README.md`.
- In CSV format, `outage` prints the summary line on stderr so that stdout stays a clean CSV.

## Limits

- No encryption in the tool. Put the file on a disk that uses operating-system disk encryption.
- Single user on one computer. No locking beyond SQLite transactions.
- The audit chain detects careless edits. A person with write access can rebuild the chain.
- The scanner uses simple patterns. It can miss names in other forms or scripts.
- No legal, medical, or privacy compliance claim. A privacy reviewer must decide which law applies.
- The `synthetic` column only allows 1. A real-use build is out of scope.

All data is synthetic.
