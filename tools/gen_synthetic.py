"""Build a synthetic demo registry. Every row is fake and has synthetic=1."""
import argparse
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import registry  # noqa: E402

SPREAD_DAYS = 425  # about 14 months of consent dates


def generate(path, n=40, seed=11, on=None):
    """Write n synthetic households to a new database at path."""
    on = on or date.today()
    rng = random.Random(seed)
    if os.path.exists(path):
        os.remove(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = registry.create_db(path, "GEN")
    for i in range(n):
        # Even spread back in time; rows older than 12 months are expired.
        offset = round(i * SPREAD_DAYS / max(n - 1, 1))
        consent = on - timedelta(days=offset)
        row = dict(
            code=f"HH-{i + 1:04d}",
            zone=f"Z{i % 5 + 1:02d}",
            device_class=rng.choice(registry.DEVICE_CLASSES),
            backup_hours=rng.randint(0, 48),
            contact_ref=f"REF-{i + 1:04d}",
            consent_date=consent.isoformat(),
            consent_expires=registry.add_months(consent, 12).isoformat(),
        )
        registry.insert_household(conn, row, "GEN")
    conn.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True)
    p.add_argument("--n", type=int, default=40)
    p.add_argument("--seed", type=int, default=11)
    a = p.parse_args(argv)
    if not 1 <= a.n <= 9999:
        p.error("--n must be 1 to 9999")
    generate(a.out, a.n, a.seed)
    print(f"gen_synthetic: wrote {a.n} synthetic households to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
