"""Retry queued transactional email from the outbox.

Run from cron every few minutes so a transient SMTP failure does not leave
verification or password-reset messages stranded:

    python -m scripts.flush_email
"""

from __future__ import annotations

import argparse

from app.db.session import SessionLocal
from app.services.mail import flush_outbox


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--max-attempts", type=int, default=5)
    args = parser.parse_args()

    with SessionLocal() as db:
        result = flush_outbox(
            db,
            limit=max(args.limit, 1),
            max_attempts=max(args.max_attempts, 1),
        )
    print(
        f"email outbox: sent={result['sent']} failed={result['failed']} "
        f"skipped={result['skipped']}",
        flush=True,
    )
    return 1 if result["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
