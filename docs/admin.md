# PaLaro administration guide

PaLaro is invite-only. There is no public sign-up page and no registration
endpoint: an administrator creates every account, chooses its plan, and sets the
access window. This guide covers the day-to-day operations and the production
settings that protect them.

## Bootstrap the first administrator

Run this once from `backend/` with the virtual environment active and the
database reachable:

```powershell
python -m scripts.create_admin --email admin@example.com --name "Admin"
```

The password is prompted without echo. To promote an existing account instead,
add `--force`:

```powershell
python -m scripts.create_admin --email admin@example.com --force
```

The script talks to the database directly, so keep it off any public surface.
The resulting account is an `admin` with unlimited access; it can sign in at
`/login` and open **Admin** from the account menu.

## Create and activate an account

1. Sign in as an administrator and open `/admin`.
2. Fill in the email, display name, plan, and access duration.
3. Submit **Create account**.
4. Copy the single-use activation link shown in the result panel and send it to
   the customer.
5. The customer opens `/activate?token=…`, chooses a password of at least 10
   characters, and is signed in automatically.

The raw invite token is shown only once. If it is lost, use **New invite link**
on the account row to issue another one. Invites expire after `AUTH_INVITE_HOURS`
(72 hours by default).

## Manage an existing account

From `/admin` you can:

- **Change plan** — switch between Starter, Pro, and Elite. The new limits apply
  on the next API request; no re-login is required.
- **Extend access** — add a number of days to the current expiry, or set an
  explicit expiry timestamp.
- **Suspend** — block sign-in and revoke every active session immediately.
- **Reactivate** — restore access without changing the expiry.
- **Reset password** — revoke sessions and issue a fresh activation link.
- **Revoke sessions** — sign the account out everywhere without changing the
  password.
- **New invite link** — issue another activation link for an unactivated or
  reactivated account.

Every action is appended to the audit log on the same page. Audit entries record
the actor, target, action, IP address, and relevant details.

## Access states

The API computes the effective status on every request:

| State | Meaning | API result |
| --- | --- | --- |
| `pending` | Invite created, password not chosen yet | `403 activation_required` |
| `active` | Inside the access window | Normal access |
| `scheduled` | `access_starts_at` is in the future | `403 access_not_started` |
| `expired` | `access_expires_at` has passed | `403 access_expired` |
| `suspended` | Administrator suspended the account | `403 account_suspended` |

Suspension also revokes every session, so the next request is treated as
signed out. Expiry does not delete the session, but the API refuses every
protected request until an administrator extends the account.

## Plan limits

Plan features live in the `plans` table (`features` JSON column) and are seeded
by the auth migration. The defaults are:

| Plan | Price | Props | Alternate lines | Parlay | Archive | Export | Sessions |
| --- | ---: | --- | --- | --- | --- | --- | ---: |
| Starter | $9 | 1 game/slate | No | No | Recent | No | 1 |
| Pro | $29 | Full slate | Yes | 6 legs / 40k draws | Full | Slate | 2 |
| Elite | $79 | Full slate | Yes | 10 legs / 100k draws | Full | History | 3 |

Elite also enables API access and alerts. Feature changes take effect on the
next request and do not require a deploy; update the JSON in the `plans` table
if prices or limits change.

## Security model

- Sessions are opaque random tokens. Only their SHA-256 digest is stored in
  `user_sessions`, so revoking a row revokes the session immediately.
- The browser holds the session in an HttpOnly `palaro_session` cookie. A
  readable `palaro_csrf` cookie plus the `X-CSRF-Token` header implements a
  double-submit CSRF check on mutations.
- Passwords use stdlib `scrypt` with a per-password salt.
- Failed logins are rate-limited per account (`AUTH_LOGIN_MAX_ATTEMPTS`,
  `AUTH_LOGIN_LOCK_MINUTES`).
- Sessions expire after `AUTH_SESSION_DAYS` and idle out after
  `AUTH_SESSION_IDLE_DAYS`.
- Every `/api/v1` route except `auth/login` and `auth/activate` requires a
  valid, active session. `/health` remains public for monitoring.
- The Next.js `proxy.ts` redirect is only an optimization; FastAPI is the
  security boundary.

## Production checklist

- Serve both the frontend and API over HTTPS and set
  `AUTH_COOKIE_SECURE=true`.
- Set `CORS_ORIGINS` to the exact frontend origin; do not use `*` with
  credentialed requests.
- Set `ENABLE_DOCS=false` unless Swagger is behind its own access control.
- Keep `AUTH_*` values in `backend/.env`; never commit real `.env` files.
- Back up Postgres, including the `users`, `user_sessions`, `invites`,
  `entitlements`, and `audit_events` tables.
- Review the audit log after support actions and periodically for unexpected
  admin activity.

## Nightly data pipeline

The auth layer only guards HTTP routes. Ingestion, training, and the scheduled
**PaLaro Odds Snapshot** task write to Postgres directly, so they are not
affected by login requirements and need no account or cookie. Keep the task's
Python environment and `backend/.env` in place when deploying.
