"""Erase personal data for accounts closed more than 30 days ago.

Run daily from cron:

    python -m scripts.purge_deleted_accounts
"""

from __future__ import annotations

import argparse

from app.db.session import SessionLocal
from app.services.account_lifecycle import purge_deleted_accounts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args()

    with SessionLocal() as db:
        purged = purge_deleted_accounts(
            db,
            older_than_days=max(args.days, 1),
            limit=max(args.limit, 1),
        )
    print(f"purged {len(purged)} account(s): {', '.join(map(str, purged))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
