# Privacy design: outage-registry

Status: draft

This document describes what the tool does. It does not claim legal, medical, or privacy compliance. A person who knows privacy law in the intended place must review it before any real use.

## Purpose

During a power outage, a small volunteer group may want to check on households that use powered medical devices. The tool keeps a minimal, opt-in, expiring list of coded households on one local computer. It is a planning aid. It never replaces emergency services, a utility's medical baseline program, or medical advice.

## Data we hold

- `code`: an opaque household code, pattern `HH-` plus four digits.
- `zone`: a coarse area code, pattern `Z` plus two digits. A zone must hold at least 25 households in the real world. A zone is never a street.
- `device_class`: one of OXY, VENT, CPAP, PUMP, OTHER.
- `backup_hours`: the backup power time in whole hours, 0 to 168.
- `contact_ref`: an opaque reference, pattern `REF-` plus four digits. The real contact detail stays on paper, outside the tool.
- `consent_date` and `consent_expires`.
- An audit log that holds a salted hash of the code, never the code itself.

## Data we never hold

The tool never holds a name, a street address, a phone number, an e-mail address, a diagnosis, or a device make and model. The `add` command has no option for these items and no free-text field. Pattern checks (rule PRV002) refuse values that look like a name, phone, e-mail, SSN, or street address. Database `CHECK` constraints repeat the patterns.

## Consent and withdrawal

- The coordinator records opt-in on paper first, then runs `add` with the consent date.
- `add` refuses a consent date in the future or older than 30 days (PRV003).
- Consent expires after 12 months by default (`--months` 1 to 12). The expiry uses calendar months and clips to the last day of the month.
- `renew` records a new consent date.
- `withdraw` deletes the row at once. The same transaction writes an audit entry with the code hash only (PRV005).

## Retention

- `outage` and `export-codes` skip expired rows and report the count (PRV004).
- `purge` deletes rows whose consent expired before today. The audit row holds the count only (PRV007).
- Run `purge` at least once a month.

## Access

- One or two trusted coordinators use one local computer.
- The tool has no network code, no cloud, no e-mail, and no SMS.
- `init` sets file mode 0600 where the operating system supports it (PRV011).
- The tool has no encryption code. Put the database on a disk that uses operating-system disk encryption.
- `export-codes` writes only `code` and `zone` (PRV008).
- `outage` refuses a zone with fewer than 5 active rows, to avoid singling out one household (PRV009).

## Audit

- Each command that reads or changes household data appends one audit row in the same transaction (PRV006).
- Each row stores `prev_hash` and `row_hash`, where `row_hash` is SHA-256 of `prev_hash + ts + actor + action + code_hash`.
- `audit-verify` recomputes the chain and reports the first bad `id`.
- The actor is a role code, not a person.
- The chain detects edits by a careless user. A person with write access can rebuild the whole chain, so it does not prove intent.

## Risks and mitigations

- Lost or stolen computer: use disk encryption and a screen lock; the file holds codes only.
- Re-identification by a small zone: the zone floor of 5 and coarse zones.
- A coordinator types personal data by mistake: pattern checks, `CHECK` constraints, and `scan` (PRV010).
- The scanner can miss names in other forms or scripts: a person reviews the data each month.
- Stale data: consent expiry and monthly `purge`.
- Paper contact list exposure: the group decides who holds it and where it is kept.

## Review checklist

- [ ] A privacy reviewer confirms the design and which laws apply.
- [ ] The consent wording and the paper opt-in process are plain and voluntary.
- [ ] The group names who holds the paper contact list.
- [ ] The zone floor and the retention period suit the group.
- [ ] `scan` gives 0 findings and `audit-verify` passes.
- [ ] The disk encryption advice is tested on the real computer.
- [ ] The incident process for a lost laptop exists.

## References

- NIST Privacy Framework Version 1.0, published 2020-01-16. Version 1.1 had an initial public draft in April 2025; the reviewer must check for a final release. The tool uses the ideas of data minimization and disassociated processing, without a claim of alignment.
- SQLite documentation (sqlite.org): CHECK constraints and transactions.
- No health privacy regulation is cited as met. The reviewer decides which law applies.
