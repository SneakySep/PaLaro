"""Reset an administrator's TOTP enrollment (lockout recovery).

Usage:
    python -m scripts.reset_admin_2fa --email admin@example.com

This clears the stored TOTP secret and every active session. The next sign-in
uses the password, after which the account can enroll a new authenticator before
the admin workspace opens again. Only run it from a trusted shell with direct
database access; it is the break-glass path for a lost phone.
"""

from __future__ import annotations

import argparse

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.auth import User
from app.services.auth import revoke_all_sessions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()

    email = args.email.strip().lower()
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            print(f"No account found for {email}.")
            return 1
        if user.role != "admin":
            print(f"{email} is not an administrator.")
            return 1
        user.totp_secret = None
        user.totp_enabled_at = None
        user.totp_last_used_step = None
        db.commit()
        revoke_all_sessions(db, user.id)
        print(
            f"Two-factor reset for {email}. All sessions were revoked; "
            "sign in with the password and enroll a new authenticator."
        )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
