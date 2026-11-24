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

### Administrator two-factor authentication

Administrator routes require TOTP. On the first sign-in, open **Account**, click
**Set up two-factor**, add the secret (or `otpauth://` URI) to Google
Authenticator, 1Password, Authy, or any standard TOTP app, and confirm a code.
The admin workspace unlocks immediately; subsequent sign-ins ask for the code
after the password.

TOTP cannot be disabled while `ADMIN_REQUIRE_2FA=true`. If the authenticator is
lost, use the break-glass command from a trusted shell:

```powershell
python -m scripts.reset_admin_2fa --email admin@example.com
```

It clears the secret and revokes every session. The next sign-in uses the
password, then requires re-enrollment before `/admin` opens again.

## Create and activate an account

1. Sign in as an administrator and open `/admin`.
2. Fill in the email, display name, plan, and access duration.
3. Submit **Create account**.
4. If SMTP is configured, leave **Email the activation link** checked; the API
   sends the link and still shows it in the result panel as a fallback. If
   delivery fails, the error is shown and the copyable link remains.
5. Copy the single-use activation link and send it to the customer if needed.
6. The customer opens `/activate?token=…`, chooses a password of at least 10
   characters, and is signed in automatically.

The raw invite token is shown only once. If it is lost, use **New invite link**
on the account row to issue another one. Invites expire after `AUTH_INVITE_HOURS`
(72 hours by default).

Email delivery is optional. Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`,
`SMTP_PASSWORD`, `SMTP_FROM`, and `PUBLIC_APP_URL` in `backend/.env` (or
`.env.production`) to enable the checkbox. Any provider works: Resend uses
`smtp.resend.com` with `resend` as the username and the API key as the password;
Postmark uses `smtp.postmarkapp.com` with the server token for both; SES uses the
regional SMTP endpoint and SMTP credentials. Without SMTP settings the UI keeps
the copyable link only and never reports a misleading send.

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

## Self-service billing

Billing is disabled until both `STRIPE_SECRET_KEY` and
`STRIPE_WEBHOOK_SECRET` are set. When enabled, the account page lists the
current and higher tiers and opens Stripe Checkout for a one-time 30-day
purchase. The success redirect is not trusted: access is granted only when a
signed `checkout.session.completed` or
`checkout.session.async_payment_succeeded` webhook arrives.

A completed purchase:

- adds `BILLING_ACCESS_DAYS` (30) days from the later of now and the current
  expiry;
- switches the account to the purchased tier;
- writes an `entitlements` row with source `stripe`, amount, and payment
  reference;
- leaves suspended accounts suspended and records an audit event.

Online checkout allows renewals and upgrades. Downgrades, expired accounts, and
special terms stay with the administrator. Stripe's dashboard remains the
source of truth for refunds and payment disputes; refunds do not automatically
remove an entitlement, so handle those manually. See
[`deployment.md`](deployment.md) for the webhook URL and event list.

## Security model

- Sessions are opaque random tokens. Only their SHA-256 digest is stored in
  `user_sessions`, so revoking a row revokes the session immediately.
- The browser holds the session in an HttpOnly `palaro_session` cookie. A
  readable `palaro_csrf` cookie plus the `X-CSRF-Token` header implements a
  double-submit CSRF check on mutations.
- Passwords use stdlib `scrypt` with a per-password salt.
- Failed logins are rate-limited per account (`AUTH_LOGIN_MAX_ATTEMPTS`,
  `AUTH_LOGIN_LOCK_MINUTES`).
- Administrators must enroll TOTP. Password sign-in creates a short-lived,
  unverified challenge that cannot access any protected route; the session only
  becomes usable after a valid code. Five bad codes revoke the challenge.
- Sessions expire after `AUTH_SESSION_DAYS` and idle out after
  `AUTH_SESSION_IDLE_DAYS`.
- Every `/api/v1` route except `auth/login`, `auth/activate`, and the signed
  Stripe webhook requires a valid, active session. `/health` remains public for
  monitoring.
- The Next.js `proxy.ts` redirect is only an optimization; FastAPI is the
  security boundary.

## Production checklist

- Deploy with [`deployment.md`](deployment.md): Docker Compose, Caddy TLS, and
  host cron. Do not rely on the Windows scheduled task in production.
- Serve both the frontend and API over HTTPS and set
  `AUTH_COOKIE_SECURE=true`.
- Set `CORS_ORIGINS` to the exact frontend origin; do not use `*` with
  credentialed requests.
- Set `ENABLE_DOCS=false` unless Swagger is behind its own access control.
- Keep `ADMIN_REQUIRE_2FA=true`, and test `scripts/reset_admin_2fa` before you
  need it.
- Configure SMTP and send a test invite; confirm the copyable link still works
  when the provider fails.
- Configure Stripe, add the signed webhook endpoint, and send a test-mode
  purchase through to an entitlement before going live.
- Keep `AUTH_*`, `SMTP_*`, and `STRIPE_*` values in `.env.production`; never
  commit real secrets.
- Back up Postgres, including the `users`, `user_sessions`, `invites`,
  `entitlements`, `checkout_sessions`, and `audit_events` tables.
- Review the audit log after support actions and periodically for unexpected
  admin activity.

## Nightly data pipeline

The auth layer only guards HTTP routes. Ingestion, training, and the scheduled
odds snapshot write to Postgres directly, so they are not affected by login
requirements and need no account or cookie.

### Production (Linux)

Use host cron to run the script inside the API container. It shares the
database connection and writes the report/log that the admin health panel
reads:

```bash
15 13 * * * /opt/palaro/deploy/palaro-cron.sh
```

See [`deployment.md`](deployment.md) for setup and logging.

### Local Windows development

The **PaLaro Odds Snapshot** Task Scheduler entry must run as
`Interactive`/`InteractiveToken`, not S4U, because Docker Desktop only runs in
the signed-in session. The PowerShell wrapper also skips the Docker preflight
for a non-local `DATABASE_URL` or `PALARO_SKIP_DOCKER_PREFLIGHT=1`, and can start
Docker Desktop when the engine is unreachable. Keep the virtual environment and
`backend/.env` in place when running it.
