# PaLaro production deployment

PaLaro runs on one Linux VPS with Docker Compose, Caddy for TLS, and host cron
for the daily odds snapshot. Postgres stays private; the API and Next.js app
share one origin so session cookies and CSRF work without wildcard CORS.

```
Internet :80/:443
        │
      Caddy ── /api/*, /health, /docs* ──> api:8000 (FastAPI, 1 worker)
        │                                   │
        └── everything else ───────────────> web:3000 (Next.js)
                                            │
                                          db:5432 (Postgres, private)
```

Only Caddy publishes ports. The app is self-serve: public marketing and legal
pages, open signup with email verification, card subscriptions or one-time
e-wallet passes, and an account area for billing and data controls.

## 1. Prerequisites

- Ubuntu 24.04 (or another current Linux VPS) with a public IPv4 address.
- A DNS `A` record for the domain (and `AAAA` if using IPv6) pointing at the VPS.
- Docker Engine plus the Compose plugin:
  `curl -fsSL https://get.docker.com | sh`
- Ports `80` and `443` open in the provider firewall. Do not expose `5432`,
  `8000`, or `3000`.
- A domain you control, plus a support mailbox you actually monitor.

## 2. Check out and configure

```bash
sudo mkdir -p /opt/palaro
sudo chown "$USER":"$USER" /opt/palaro
git clone https://github.com/SneakySep/PaLaro.git /opt/palaro
cd /opt/palaro

cp deploy/env.production.example .env.production
chmod 600 .env.production
```

Edit `.env.production` and set at minimum:

- `PALARO_DOMAIN`, `PUBLIC_APP_URL`, `PUBLIC_APP_NAME`, `SUPPORT_EMAIL`.
- `POSTGRES_PASSWORD` and the matching, URL-encoded `DATABASE_URL`.
- `CORS_ORIGINS` (exact frontend origin).
- `AUTH_COOKIE_SECURE=true` and `ADMIN_REQUIRE_2FA=true`.
- `SIGNUP_ENABLED=true` only after SMTP and Turnstile are working.
- `TERMS_VERSION` / `PRIVACY_VERSION` after your legal review.
- SMTP settings so verification and reset emails actually arrive.
- Stripe and/or PayMongo keys if online checkout should be enabled.
- `ODDS_API_KEY` if the odds sync should call The Odds API.

The API container reads this file directly; Compose interpolation also reads it
through `--env-file`.

### Email

Self-serve signup, password reset, and receipts need working email delivery.
Any SMTP provider works. Leave `SMTP_HOST` empty only for an invite-only
deployment where an admin copies activation links by hand.

| Provider | Host | Username | Password |
| --- | --- | --- | --- |
| Resend | `smtp.resend.com` | `resend` | API key |
| Postmark | `smtp.postmarkapp.com` | server token | server token |
| Amazon SES | `email-smtp.<region>.amazonaws.com` | SMTP username | SMTP password |

Port `587` with STARTTLS is the default. Verify the sending domain with the
provider before opening signup. With `EMAIL_SEND_INLINE=false` (the default)
messages stay in `email_outbox` until the cron job sends them; set it to `true`
only if you also accept a best-effort SMTP attempt during the request. Failed
rows always stay in `email_outbox` for the retry job. Install it once on the
host:

```bash
chmod +x /opt/palaro/deploy/palaro-email.sh
sudo crontab -e
```

```cron
* * * * * /opt/palaro/deploy/palaro-email.sh
```

The job drains queued and failed rows up to five attempts and logs to
`/var/log/palaro/email-outbox.log`. Inspect `email_outbox.last_error` when a
customer reports a missing message.

### Turnstile

Create a Cloudflare Turnstile widget for the production hostname and set both
`TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY`. When both are present, signup,
resend-verification, and forgot-password require a valid token. The widget is
optional in development; leave both empty to disable the check.

### Encryption at rest

TOTP secrets are encrypted before they reach `users.totp_secret`.
`FIELD_ENCRYPTION_KEY` can be any long random string; the app derives a Fernet
key from it. The API refuses to start with `AUTH_COOKIE_SECURE=true` when the
setting is empty, so a production deploy cannot silently store secrets in
plaintext.

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put the value in `.env.production` and keep it with the other secrets. Back it
up with the database: changing or losing the key makes existing 2FA secrets
unreadable.

On an existing deployment, convert secrets created before the key was set:

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec api python -m scripts.encrypt_totp_secrets
```

New enrollments are encrypted automatically and the script is idempotent. If a
key is lost, administrators can recover with `scripts.reset_admin_2fa`; regular
users must use a recovery code or contact support.

### Legal pages

The app ships Terms, Privacy, and Refund pages at `/legal/*`. Review them with
Philippine counsel before launch, then set `TERMS_VERSION` and
`PRIVACY_VERSION` to the versions you actually published. Signup stores the
accepted versions. Keep the support address current; it appears on every page.

Once registration is complete, set `LEGAL_BUSINESS_NAME`,
`LEGAL_BUSINESS_ADDRESS`, `LEGAL_BUSINESS_REGISTRATION`, and
`LEGAL_BUSINESS_TIN`. They render in a details block on the Terms and Privacy
pages. Leaving them empty keeps the generic "details provided on receipts"
wording, so a pre-registration deployment does not display invented details.
Omit any value you do not want public.

### Billing

Prices live in the `plans` table and are seeded by the migration:
Starter ₱299, Pro ₱799, Elite ₱1,999 per 30-day access period. Card checkouts
create a Stripe subscription that renews monthly; GCash, Maya, and QR Ph create
one-time 30-day passes through PayMongo. Access is granted only by a verified
webhook, never by the browser redirect.

**Stripe**

1. Add a webhook endpoint: `https://<domain>/api/v1/billing/webhook`.
2. Subscribe to:
   - `checkout.session.completed`
   - `checkout.session.async_payment_succeeded`
   - `checkout.session.async_payment_failed`
   - `checkout.session.expired`
   - `customer.subscription.created`
   - `customer.subscription.updated`
   - `customer.subscription.deleted`
   - `customer.subscription.paused`
   - `customer.subscription.resumed`
   - `invoice.paid`
   - `invoice.payment_succeeded`
   - `invoice.payment_failed`
3. Set `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`.
4. Restart the API. `GET /api/v1/admin/revenue` should show live totals, and
   the account page should offer card checkout.

PaLaro sends inline `price_data`; no Stripe Price IDs are required. Stripe
remains the source of truth for payment objects. Use the Stripe CLI locally:
`stripe listen --forward-to localhost:8000/api/v1/billing/webhook` and put the
printed CLI signing secret in `backend/.env`.

**PayMongo**

1. Add a webhook endpoint: `https://<domain>/api/v1/billing/webhook/paymongo`.
2. Subscribe to `checkout_session.payment.paid`,
   `checkout_session.payment.failed`, `payment.paid`, and `payment.failed`.
3. Set `PAYMONGO_SECRET_KEY`, `PAYMONGO_PUBLIC_KEY`, and
   `PAYMONGO_WEBHOOK_SECRET`.
4. Set `BILLING_PROVIDER=paymongo` if e-wallets should be the default surface,
   or leave `stripe` and let both providers appear when both are configured.

`BILLING_PROVIDER=manual` keeps checkout disabled; admins can still create or
extend accounts from the admin workspace. Prices are shown in Philippine pesos
and are tax-inclusive by default (`BILLING_TAX_INCLUSIVE=true`). Confirm tax
treatment with your accountant before issuing receipts.

**Sandbox verification**

With test keys in `backend/.env`, run the checker from `backend/`:

```bash
python -m scripts.check_billing_sandbox
```

It refuses live keys, verifies both secret keys authenticate, and checks that
the Stripe webhook endpoint is registered with every event PaLaro handles.
PayMongo does not expose a webhook-list endpoint, so confirm its events in the
dashboard.

To exercise a real test-mode checkout through the same code path as the account
page:

```bash
python -m scripts.check_billing_sandbox \
  --create-checkout qa@example.com --provider stripe --method card
```

For local Stripe webhooks, run `stripe listen --forward-to
localhost:8000/api/v1/billing/webhook` and use the CLI signing secret. For
PayMongo, expose the API with a tunnel and register the webhook in test mode.
Complete the checkout with provider test credentials, then confirm the account
shows the new access window and the payment appears under Admin → Revenue.

## 3. Build and start

```bash
cd /opt/palaro
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

The API container runs `alembic upgrade head` before Uvicorn. Check status and
logs:

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml ps
docker compose --env-file .env.production -f docker-compose.prod.yml logs -f api
```

Caddy requests a certificate on first start. Once DNS resolves and ports are
open:

```bash
curl -fsS https://<domain>/health/live
curl -fsS https://<domain>/health/ready
```

`/health/live` only proves the process is up; `/health/ready` also checks the
database. Use `/health/ready` for external monitoring.

### Model artifacts

The repository does not commit trained artifacts. Without them the prediction
endpoints return `503` by design. Copy the artifact directory from the machine
that trained the model:

```bash
rsync -av backend/ml/model_artifacts/ user@vps:/opt/palaro/backend/ml/model_artifacts/
```

The API container mounts `backend/ml/model_artifacts` read-only. Retrain or copy
new artifacts before restarting the API so the loader sees them. The public
landing page reads the model scorecard from the training report; missing
artifacts show a dash instead of a number.

### First administrator

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec api python -m scripts.create_admin \
  --email admin@example.com --name "Admin"
```

Sign in, open **Account**, set up the authenticator app, then open **Admin**.
TOTP is required for administrator routes. Save the recovery codes. If the
authenticator is lost, use the break-glass reset from a trusted shell:

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec api python -m scripts.reset_admin_2fa --email admin@example.com
```

That clears TOTP and revokes all sessions; the next sign-in uses the password
and requires re-enrollment.

### Self-serve smoke test

Before announcing the launch, run this on the production origin:

1. Open `/` and `/pricing`; confirm the preview board and model metrics load.
2. Create an account with a real mailbox you control. Confirm the verification
   email arrives and the link activates the account.
3. Sign in with the verified account. The dashboard should be locked but the
   account page should open.
4. Complete a sandbox or low-value checkout. Confirm the webhook grants access,
   the invoice appears under Account → Billing, and predictions unlock.
5. Cancel the card subscription and confirm access remains until the period
   ends. Resume it again.
6. Download the JSON account export. Delete a throwaway account and confirm
   sign-in stops.
7. Submit the waitlist form while `SIGNUP_ENABLED=false` in a staging copy.

## 4. Daily odds snapshot (cron)

The script runs inside the API container so it shares the database connection
and Python environment. Its log and report are written to the bind-mounted
`backend/ml/reports/odds_sync/`, which is what the admin health panel reads.
The API container runs as uid `10001`, so make the host directory writable by
that uid once:

```bash
chmod +x /opt/palaro/deploy/palaro-cron.sh
sudo crontab -e
```

Add one line (13:15 UTC is morning in the US):

```cron
15 13 * * * /opt/palaro/deploy/palaro-cron.sh
```

```bash
sudo mkdir -p /opt/palaro/backend/ml/reports/odds_sync
sudo chown -R 10001:10001 /opt/palaro/backend/ml/reports
```

`deploy/palaro-cron.sh` writes to `/var/log/palaro/odds-snapshot.log`. The inner
`backend/scripts/run_odds_snapshot.sh` writes the same start/finish lines to
`backend/ml/reports/odds_sync/scheduler.log` that the admin health panel parses.
A scoreboard failure does not block the odds sync; a non-zero odds exit makes
the cron run fail visibly.

Install the email retry job from the previous section as well. Cron does not
retry a failed wrapper automatically, so watch `/var/log/palaro/email-outbox.log`
and the admin email outbox for repeated failures.

### Closed-account purge

Accounts closed through the account page are anonymized after 30 days. Billing
and tax rows keep their foreign key, but the email, name, password hash, TOTP
secret, IP, UTM fields, sessions, recovery codes, analytics events, and queued
email are erased. Install the daily job once:

```bash
chmod +x /opt/palaro/deploy/palaro-purge.sh
sudo crontab -e
```

```cron
15 4 * * * /opt/palaro/deploy/palaro-purge.sh
```

The job logs to `/var/log/palaro/account-purge.log`. It is idempotent and skips
accounts already anonymized, so a missed run is safe to catch up.

The wrapper uses `PALARO_SYNC_MAX_EVENTS` (default `2`) and
`PALARO_SYNC_MIN_CREDITS` (default `50`). Keep enough Odds API credits for the
month; the sync logs remaining credits after each run.

For a bare-metal install without Docker, use the same script directly:

```cron
15 13 * * * cd /opt/palaro/backend && ./scripts/run_odds_snapshot.sh
```

## 5. Backups

Dump nightly and copy off the VPS. Keep `.env.production` and the Caddy data
volume in the same offsite set; losing either makes a restore painful.

```bash
install -d -m 700 /var/backups/palaro
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec -T db pg_dump -U palaro -d palaro -Fc \
  > /var/backups/palaro/palaro-$(date +%F).dump
```

Restore into a fresh database with `pg_restore -U palaro -d palaro --clean`.
Back up `users`, `user_sessions`, `invites`, `entitlements`,
`checkout_sessions`, `subscriptions`, `invoices`, `payments`, `refunds`,
`webhook_events`, `email_outbox`, and `audit_events` along with the rest of the
schema. A database backup is also the recovery path for billing disputes;
Stripe and PayMongo remain the source of truth for payment objects.

Test the restore quarterly on a scratch database. A backup you have never
restored is only a hope.

## 6. Monitoring and retention

- **Uptime Kuma** (self-hosted, separate container or host): probe
  `https://<domain>/health/ready` every minute and alert to email/Telegram.
  `/health/live` skips database access for process-level checks.
- **Admin health panel**: the Admin overview polls `/api/v1/admin/health` every
  minute for slate, odds, scheduler, model, account, email outbox, and billing
  status. Email shows an error when queued mail is older than
  `EMAIL_STUCK_MINUTES` or SMTP is unconfigured; billing shows an error for
  failed webhooks and a warning for stale webhooks, `past_due` subscriptions,
  or failed refunds.
- **Logs**: the API logs one line per request with method, path, status,
  duration, client IP, and `X-Request-ID` (echoed on responses). Health probes
  log at DEBUG, 4xx at WARNING, 5xx at ERROR, and slow requests
  (`SLOW_REQUEST_MS`) at WARNING. Set `LOG_JSON=true` to emit one JSON object
  per line for a log shipper. `docker compose logs` is ephemeral by default,
  so ship API and Caddy logs to a file or log service and rotate them. Keep
  audit events long enough for billing and security investigations.
- **Error tracking (optional)**: GlitchTip/Sentry-compatible SDK integration
  is not bundled; if you add one, scrub passwords, cookies, session tokens, and
  payment payloads before sending events.
- **Umami** (self-hosted, optional): the backend already records funnel events
  in `analytics_events`; the admin Funnel tab reads them. If you add client
  analytics, keep it privacy-respecting and disclose it in the Privacy Policy.
- **Alerts to wire** (from logs or Admin health): failed webhooks, `past_due`
  subscriptions, stale email outbox (`email_outbox` queued/failed rows),
  `/health/ready` failures, disk above 80%, and certificate expiry.
- **Containers**: the API image runs as unprivileged uid `10001` (`palaro`) and
  the web image as the `nextjs` user. Bind-mounted model/report directories
  must stay readable by uid `10001`; keep `.env.production` mode `600`.

## 7. Updates

```bash
cd /opt/palaro
git pull
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

Migrations run automatically. Rebuild the frontend whenever
`NEXT_PUBLIC_API_URL` or UI code changes; `NEXT_PUBLIC_*` values are baked into
the Next.js bundle at build time. Check `/health/ready`, sign in, and open one
paid page after every deploy.

## 8. Troubleshooting

| Symptom | Check |
| --- | --- |
| Caddy certificate error | DNS points at the VPS; ports 80/443 are open |
| `502` from Caddy | `docker compose ... ps`; API healthcheck and `logs api` |
| `/health/ready` fails | Postgres container, `DATABASE_URL`, disk space |
| Signup says "Sign-ups are not open yet" | `SIGNUP_ENABLED=true` and restart |
| Verification email never arrives | `SMTP_*`, provider domain verification, `email_outbox.last_error` |
| Turnstile always fails | site/secret key pair, hostname allowlist, clock skew |
| Login works but admin is locked | Account → Two-factor: enroll, or run `reset_admin_2fa` |
| Billing button missing | provider keys incomplete; `GET /api/v1/admin/settings` |
| Checkout paid but no access | webhook secret, endpoint URL, Admin → Revenue → Webhooks |
| Refund fails | provider key permissions; refund amount above remaining balance |
| Admin health says scheduler stale | cron entry, `/var/log/palaro/odds-snapshot.log`, API container running |
| Predictions return `503` | Model artifacts missing from `backend/ml/model_artifacts` |

Keep `ENABLE_DOCS=false` on the public origin. The API and frontend share one
origin behind Caddy, so credentialed cookies work without wildcard CORS.
