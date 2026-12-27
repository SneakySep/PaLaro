# PaLaro administration guide

PaLaro is a self-serve SaaS for individual NBA bettors in the Philippines.
Customers sign up at `/signup`, verify their email, and buy a 30-day plan with a
card subscription or a GCash/Maya/QR Ph one-time pass. Administrators still
create comp accounts, adjust access, issue refunds, and watch revenue and
delivery health.

The admin workspace has two surfaces:

- **Users** — accounts, plans, access windows, invites, sessions, and audit.
- **Revenue** — overview, subscriptions, invoices, webhooks, waitlist, and the
  signup funnel. Open it from the **Revenue** button in the Users workspace.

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
after the password. Store the recovery codes offline. TOTP secrets are encrypted
at rest with `FIELD_ENCRYPTION_KEY`; back that value up with the database, because
changing it invalidates every enrolled secret.

TOTP cannot be disabled while `ADMIN_REQUIRE_2FA=true`. If the authenticator is
lost, use the break-glass command from a trusted shell:

```powershell
python -m scripts.reset_admin_2fa --email admin@example.com
```

It clears the secret and revokes every session. The next sign-in uses the
password, then requires re-enrollment before `/admin` opens again.

## The self-serve account lifecycle

1. A visitor opens `/signup`, accepts the Terms and confirms they are 18+.
2. The API creates an unverified account and queues a verification email.
   `SIGNUP_ENABLED=false` shows the waitlist instead.
3. The customer opens `/verify-email?token=…`. The account becomes
   `inactive` — verified, signed in, but with no paid plan yet.
4. They choose a plan on `/pricing` or `/account`. Card checkout creates a
   Stripe subscription; GCash, Maya, and QR Ph create a PayMongo one-time
   payment. The success redirect does not grant access.
5. A verified webhook activates the 30-day access window and switches the plan.
6. The account page exposes invoices, renewal, cancellation, resume, the Stripe
   portal, JSON export, and account closure.

Expired and scheduled accounts can still sign in and reach `/account` and
billing; prediction routes return `403` until they renew. Suspended and
unverified accounts are rejected at sign-in or on the first protected request.

## Create and activate a comp account

Use this for staff, partners, giveaways, and support replacements.

1. Sign in as an administrator and open `/admin`.
2. Fill in the email, display name, plan, and access duration.
3. Submit **Create account**.
4. If SMTP is configured, leave **Email the activation link** checked; the API
   queues the link and still shows it in the result panel as a fallback. If
   inline sending fails, the error is shown and the copyable link remains.
5. Copy the single-use activation link and send it to the customer if needed.
6. The customer opens `/activate?token=…`, chooses a password of at least 10
   characters, and is signed in automatically.

The raw invite token is shown only once. If it is lost, use **New invite link**
on the account row to issue another one. Invites expire after `AUTH_INVITE_HOURS`
(72 hours by default).

Email delivery is optional for comp accounts. Set `SMTP_HOST`, `SMTP_PORT`,
`SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, and `PUBLIC_APP_URL` in
`backend/.env` (or `.env.production`) to enable it. Any provider works: Resend
uses `smtp.resend.com` with `resend` as the username and the API key as the
password; Postmark uses `smtp.postmarkapp.com` with the server token for both;
SES uses the regional SMTP endpoint and SMTP credentials.

## Manage an existing account

From the **Users** workspace you can:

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
| `pending_verification` | Signup completed, email not confirmed | `403 email_unverified` |
| `inactive` | Verified account with no paid plan or access window | Billing and account only |
| `active` | Inside the access window | Normal access |
| `scheduled` | `access_starts_at` is in the future | `403 access_not_started` |
| `expired` | `access_expires_at` has passed | `403 access_expired` |
| `suspended` | Administrator suspended the account | `403 account_suspended` |
| `deleted` | Account closed by the customer or an admin | Sign-in rejected |

Suspension also revokes every session, so the next request is treated as
signed out. Expiry does not delete the session; the customer can still renew
from the account page. A verified account with no plan sees the plan picker
instead of predictions.

## Plan limits

Plan features live in the `plans` table (`features` JSON column) and are seeded
by the SaaS migration. The defaults are:

| Plan | Price | Props | Alternate lines | Parlay | Archive | Export | Sessions |
| --- | ---: | --- | --- | --- | --- | --- | ---: |
| Starter | ₱299 | 1 game/slate | No | No | Recent | No | 1 |
| Pro | ₱799 | Full slate | Yes | 6 legs / 40k draws | Full | Slate | 2 |
| Elite | ₱1,999 | Full slate | Yes | 10 legs / 100k draws | Full | Full history | 3 |

Elite also includes priority support and early access. CSV exports are gated by
the `export` feature; the `api_access` and `alerts` flags remain in the JSON for
compatibility but are not sold. Feature changes take effect on the next request
and do not require a deploy; update the JSON in the `plans` table if prices or
limits change.

## Billing operations

Billing is enabled when at least one provider is configured:

- **Stripe** needs `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`. Card
  checkout creates a recurring monthly subscription. Customers cancel or resume
  from `/account`; the Stripe portal handles payment-method updates.
- **PayMongo** needs `PAYMONGO_SECRET_KEY`, `PAYMONGO_PUBLIC_KEY`, and
  `PAYMONGO_WEBHOOK_SECRET`. GCash, Maya, and QR Ph are one-time 30-day passes.
- **Manual** (`BILLING_PROVIDER=manual` or no keys) disables checkout; admins
  extend or activate accounts by hand.

A completed purchase:

- adds `BILLING_ACCESS_DAYS` (30) days from the later of now and the current
  expiry;
- switches the account to the purchased tier;
- writes an `entitlements` row with the provider, amount, and payment reference;
- leaves suspended accounts suspended and records an audit event.

Access is granted only by a verified webhook, never by the browser redirect.
Every webhook is stored in `webhook_events`; duplicates are idempotent, and the
**Webhooks** tab can replay a stored event after fixing a handler or secret.

### Revenue workspace

- **Overview** — gross collected, refunds, net, active subscriptions, past-due
  subscriptions, and the most recent payments.
- **Subscriptions** — filter by status (`active`, `past_due`, `cancelled`,
  `incomplete`) and inspect the linked account and plan.
- **Invoices** — local invoice numbers, totals, status, and hosted invoice links.
- **Payments** — refund a payment inline. The refund is sent to the provider and
  the payment and invoice records are updated. Refunds do not automatically
  revoke access; decide case by case.
- **Webhooks** — delivery status, event type, and replay.
- **Waitlist** — signups captured while `SIGNUP_ENABLED=false`.
- **Funnel** — page, signup, verification, checkout, and payment events from
  `analytics_events`.

Stripe and PayMongo remain the source of truth for money movement. Reconcile
the local payment and invoice tables against the provider dashboard weekly, and
keep the audit log for disputes.

### Invoices and tax

Invoices are issued in PHP and are tax-inclusive by default
(`BILLING_TAX_INCLUSIVE=true`). Confirm the correct treatment, receipt wording,
and BIR requirements with an accountant before launch. The invoice number is
local (`PLR-######`); provider receipt IDs are stored alongside it.

## Email delivery

Signup verification, password reset, welcome, receipt, and admin invite emails
are written to `email_outbox` before sending. By default
(`EMAIL_SEND_INLINE=false`) the request only queues them and the flush script
sends them; with `EMAIL_SEND_INLINE=true` the request also attempts delivery
immediately and failures remain `failed` for retry. Check
`email_outbox.last_error` first when a customer says nothing arrived, then
verify SPF/DKIM/DMARC and the provider's suppression list.

## Security model

- Sessions are opaque random tokens. Only their SHA-256 digest is stored in
  `user_sessions`, so revoking a row revokes the session immediately.
- The browser holds the session in an HttpOnly `palaro_session` cookie. A
  readable `palaro_csrf` cookie plus the `X-CSRF-Token` header implements a
  double-submit CSRF check on mutations.
- Passwords use stdlib `scrypt` with a per-password salt and a 10-character
  minimum.
- Failed logins are rate-limited per account (`AUTH_LOGIN_MAX_ATTEMPTS`,
  `AUTH_LOGIN_LOCK_MINUTES`).
- Administrators must enroll TOTP. Password sign-in creates a short-lived,
  unverified challenge that cannot access any protected route; the session only
  becomes usable after a valid code. Five bad codes revoke the challenge.
- Sessions expire after `AUTH_SESSION_DAYS` and idle out after
  `AUTH_SESSION_IDLE_DAYS`.
- Public routes are limited to health, `/public/*`, signup and password
  recovery, login/activate, the waitlist, and the signed billing webhooks.
  Everything else requires a session; admin routes require both the `admin`
  role and TOTP.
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
- Keep `ADMIN_REQUIRE_2FA=true`, and test `scripts.reset_admin_2fa` before you
  need it.
- Configure SMTP, send a verification email to Gmail and Outlook, and confirm
  `email_outbox` drains.
- Configure Turnstile before opening signup, or accept the additional spam risk.
- Configure Stripe and/or PayMongo, add both signed webhook endpoints, and run a
  test payment through to an entitlement.
- Back up Postgres, including `users`, `user_sessions`, `invites`,
  `entitlements`, `checkout_sessions`, `subscriptions`, `invoices`, `payments`,
  `refunds`, `webhook_events`, `email_outbox`, and `audit_events`.
- Review the audit log after support actions and periodically for unexpected
  admin activity.
- Use [`launch-checklist.md`](launch-checklist.md) before announcing.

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
