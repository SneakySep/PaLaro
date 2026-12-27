# Launch checklist

Use this before pointing real customers at the self-serve deployment. Tick every
item or write down why it does not apply.

## Legal and business

- [ ] Terms, Privacy, and Refund pages reviewed by Philippine counsel.
- [ ] Business name, registered address, TIN, and receipt wording confirmed.
- [ ] `LEGAL_BUSINESS_NAME`, `LEGAL_BUSINESS_ADDRESS`,
      `LEGAL_BUSINESS_REGISTRATION`, and `LEGAL_BUSINESS_TIN` match the
      registration documents (or are intentionally left empty).
- [ ] `SUPPORT_EMAIL` is a monitored mailbox, not a placeholder.
- [ ] `TERMS_VERSION` and `PRIVACY_VERSION` match the published documents.
- [ ] Tax treatment confirmed with an accountant; `BILLING_TAX_INCLUSIVE` set
      accordingly.
- [ ] Refund path and chargeback contact are documented for support staff.
- [ ] 18+ and responsible-play copy is visible on marketing, signup, and legal
      pages.

## Infrastructure

- [ ] DNS `A`/`AAAA` records point at the VPS.
- [ ] Ports 80/443 open; 3000, 5432, and 8000 closed externally.
- [ ] `AUTH_COOKIE_SECURE=true`, `ADMIN_REQUIRE_2FA=true`, `ENABLE_DOCS=false`.
- [ ] `FIELD_ENCRYPTION_KEY` is set, stored with the database backup, and
      `scripts/encrypt_totp_secrets` has converted legacy rows.
- [ ] `.env.production` permissions are `600` and excluded from git.
- [ ] TLS certificate issued; HTTP redirects to HTTPS.
- [ ] `/health/live` and `/health/ready` return 200 through Caddy.
- [ ] Model artifacts copied and the board returns predictions.
- [ ] Daily odds cron installed and the admin scheduler health is green.
- [ ] One API worker (the rate limiter and live sync are in-process).

## Accounts and security

- [ ] First admin created with `scripts.create_admin`.
- [ ] Admin TOTP enrolled and recovery codes stored offline.
- [ ] Break-glass `reset_admin_2fa` procedure tested.
- [ ] Signup rate limit and Turnstile enabled.
- [ ] Password minimum is 10 characters; reset links expire in 4 hours.
- [ ] Session limits match the plan copy (1/2/3).
- [ ] Account export and delete tested with a throwaway account.
- [ ] Admin audit log shows the expected events after a test run.

## Email

- [ ] SMTP host, port, credentials, and from-address configured.
- [ ] Sending domain verified (SPF/DKIM/DMARC) with the provider.
- [ ] Verification, welcome, password-reset, and receipt emails arrive in Gmail
      and Outlook, not just spam folders.
- [ ] `email_outbox` has no stuck `queued` rows after the smoke test.
- [ ] Outbox cron installed and documented for queued/failed sends.

## Billing

- [ ] `GET /api/v1/admin/settings` reports the expected provider and currency.
- [ ] Plan prices are ₱299 / ₱799 / ₱1,999 for 30 days.
- [ ] Stripe webhook endpoint verified with a real test event.
- [ ] `python -m scripts.check_billing_sandbox` passes with test keys.
- [ ] Stripe subscription created, renewed, cancelled, and resumed in test mode.
- [ ] PayMongo GCash/Maya/QR Ph sandbox payment completes and grants access.
- [ ] `users.totp_secret` starts with `enc:v2:` after enrolling a test admin.
- [ ] Webhook replay is idempotent; a duplicate event does not double-grant.
- [ ] Failed payment leaves access unchanged and shows `past_due`.
- [ ] Refund issued from Admin → Revenue updates the payment and invoice.
- [ ] Billing portal opens and returns to the account page.
- [ ] Invoice numbers and hosted invoice links render.

## Product

- [ ] Landing page preview, metrics, plans, FAQ, and legal links render on
      mobile and desktop.
- [ ] `/pricing` comparison table matches plan features in the database.
- [ ] Signup requires terms + age confirmation and shows the waitlist when
      disabled.
- [ ] Verified but unpaid accounts can sign in but cannot read predictions.
- [ ] Expired accounts can renew without creating a new account, including when
      two-factor authentication is enabled.
- [ ] CSV exports are gated by the `export` feature and download correctly.
- [ ] Parlay limits match the plan (Starter none, Pro 6, Elite 10).
- [ ] Admin can extend, change plan, suspend, reactivate, reset, and revoke.

## Operations

- [ ] Nightly `pg_dump` runs and lands off the VPS.
- [ ] Restore tested on a scratch database.
- [ ] Email outbox cron runs every minute and clears queued messages.
- [ ] Closed-account purge cron runs daily and logs to
      `/var/log/palaro/account-purge.log`.
- [ ] Uptime Kuma probes `/health/ready` and alerts to a monitored channel.
- [ ] `LOG_JSON=true`, request IDs appear in logs, and failed/stale email or
      billing checks in Admin health are green.
- [ ] Error reporting (GlitchTip or equivalent) receives a deliberate test error.
- [ ] Disk, memory, and certificate alerts configured.
- [ ] API and web containers run as non-root users.
- [ ] Log rotation configured for Docker and Caddy.
- [ ] Rollback plan: previous image tag, `git checkout` commit, database backup
      timestamp, and who can execute it.

## Launch day

- [ ] Deploy from a clean `master` with CI green.
- [ ] Run the self-serve smoke test in `docs/deployment.md`.
- [ ] Create one real low-value payment and refund it.
- [ ] Watch webhook deliveries, API errors, and signup funnel for one hour.
- [ ] Announce only after the first real signup verifies and the first real
      payment grants access.
