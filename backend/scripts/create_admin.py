"""Create or promote a PaLaro administrator.

Usage:
    python -m scripts.create_admin --email admin@example.com --name "Admin"

The password is prompted interactively unless ``--password`` is supplied. Keep
this script off any public surface; it talks to the database directly.
"""

from __future__ import annotations

import argparse
import getpass
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.security import PasswordPolicyError, hash_password
from app.db.session import SessionLocal
from app.models.auth import User
from app.services.plans import ensure_default_plans


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", default="Administrator")
    parser.add_argument("--password", default=None)
    parser.add_argument(
        "--force",
        action="store_true",
        help="promote an existing account instead of failing",
    )
    args = parser.parse_args()

    email = args.email.strip().lower()
    password = args.password
    if password is None:
        password = getpass.getpass("Admin password: ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            print("Passwords do not match.")
            return 1
    try:
        password_hash = hash_password(password)
    except PasswordPolicyError as exc:
        print(exc)
        return 1

    db = SessionLocal()
    try:
        plans = ensure_default_plans(db)
        elite = next((plan for plan in plans if plan.key == "elite"), None)
        if elite is None:
            print("Elite plan is missing; run the auth migration first.")
            return 1

        user = db.scalar(select(User).where(User.email == email))
        if user is not None and not args.force:
            print(
                f"{email} already exists. Re-run with --force to promote it."
            )
            return 1
        if user is None:
            user = User(
                email=email,
                name=args.name.strip(),
                role="admin",
                status="active",
                plan_id=elite.id,
                access_starts_at=datetime.now(UTC),
                access_expires_at=None,
            )
            db.add(user)
        else:
            user.role = "admin"
            user.status = "active"
            user.plan_id = elite.id
            user.access_expires_at = None
        user.password_hash = password_hash
        user.failed_attempts = 0
        user.locked_until = None
        user.must_change_password = False
        db.commit()
        db.refresh(user)
        print(f"Admin ready: {user.email} (id={user.id})")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
