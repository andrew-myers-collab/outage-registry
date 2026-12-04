"""Lint the privacy design document. Usage: python tools/doclint.py docs"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from registry import SCAN_RULES  # noqa: E402

HEADINGS = ["Purpose", "Data we hold", "Data we never hold", "Consent and withdrawal", "Retention",
            "Access", "Audit", "Risks and mitigations", "Review checklist", "References"]
NEVER_WORDS = ["name", "address", "phone", "diagnosis"]


def section(text, title):
    """Return the body under '## title' up to the next '## ' heading."""
    m = re.search(rf"^## {re.escape(title)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def lint_text(text):
    """Return a list of (rule, message) findings."""
    out = []
    found = [h for h in re.findall(r"^## (.+?)\s*$", text, re.M) if h in HEADINGS]
    if found != HEADINGS:  # DOC001
        missing = [h for h in HEADINGS if h not in found]
        out.append(("DOC001", f"headings missing or out of order: {missing or 'order'}"))
    body = section(text, "Data we never hold").lower()
    for word in NEVER_WORDS:  # DOC002
        if word not in body:
            out.append(("DOC002", f"'Data we never hold' does not name '{word}'"))
    for rule, rx in SCAN_RULES.items():  # DOC003
        for lineno, line in enumerate(text.splitlines(), 1):
            if rx.search(line):
                out.append(("DOC003", f"line {lineno} looks like real data (rule {rule})"))
    draft = re.search(r"^Status: draft\s*$", text, re.M)
    signed = re.search(r"^Reviewed-by: \S.*$", text, re.M) and re.search(
        r"^Review-date: \d{4}-\d{2}-\d{2}\s*$", text, re.M)
    if not draft and not signed:  # DOC004
        out.append(("DOC004", "needs 'Status: draft' or 'Reviewed-by:' and 'Review-date:'"))
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or not os.path.isdir(argv[0]):
        print("usage: python tools/doclint.py <docs-dir>", file=sys.stderr)
        return 2
    total = 0
    for name in sorted(os.listdir(argv[0])):
        if name.endswith(".md"):
            with open(os.path.join(argv[0], name), encoding="utf-8") as f:
                for rule, msg in lint_text(f.read()):
                    print(f"{rule} {name}: {msg}")
                    total += 1
    print(f"doclint: {total} findings")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
