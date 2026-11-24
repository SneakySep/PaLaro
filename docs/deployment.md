# PaLaro production deployment

PaLaro runs on one Linux VPS with Docker Compose, Caddy for TLS, and host cron
for the daily odds snapshot. This is the smallest setup that keeps Postgres
private, serves the API and Next.js on one origin, and renews certificates
automatically.

Windows Docker Desktop and Task Scheduler are local-development conveniences
only. The scheduled task requires an interactive session because Docker Desktop
does not run in session 0; production uses Linux cron instead.

```
Internet :80/:443
        │
      Caddy ── /api/*, /health, /docs* ──> api:8000 (FastAPI, 1 worker)
        │                                   │
        └── everything else ───────────────> web:3000 (Next.js)
                                            │
                                          db:5432 (Postgres, private)
```

Only Caddy publishes ports. Postgres and the app containers share the compose
network.

## 1. Prerequisites

- Ubuntu 24.04 (or another current Linux VPS) with a public IPv4 address.
- A DNS `A` record for the domain (and `AAAA` if using IPv6) pointing at the VPS.
- Docker Engine plus the Compose plugin:
  `curl -fsSL https://get.docker.com | sh`
- Ports `80` and `443` open in the provider firewall. Do not expose `5432`,
  `8000`, or `3000`.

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

- `PALARO_DOMAIN` and `PUBLIC_APP_URL` (same host, HTTPS).
- `POSTGRES_PASSWORD` and the matching, URL-encoded `DATABASE_URL`.
- `CORS_ORIGINS` (exact frontend origin).
- `ODDS_API_KEY` if the odds sync should call The Odds API.
- SMTP settings if invitations should be emailed.
- Stripe keys if self-service renewal is enabled.
- `AUTH_COOKIE_SECURE=true` and `ADMIN_REQUIRE_2FA=true`.

The admin/API containers read this file directly; Compose interpolation also
reads it through `--env-file`.

### Email

Any SMTP provider works. The invite UI shows a **Send email** checkbox only
when `SMTP_HOST` and `SMTP_FROM` are set, and the copyable activation link stays
available as a fallback if delivery fails.

| Provider | Host | Username | Password |
| --- | --- | --- | --- |
| Resend | `smtp.resend.com` | `resend` | API key |
| Postmark | `smtp.postmarkapp.com` | server token | server token |
| Amazon SES | `email-smtp.<region>.amazonaws.com` | SMTP username | SMTP password |

Port `587` with STARTTLS is the default. Verify the sending domain with the
provider before inviting customers.

### Stripe Checkout

Billing is feature-flagged: it stays disabled until both
`STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` are set. Access is granted only
by a signed webhook, never by the browser redirect.

1. In the Stripe dashboard, create the product/prices conceptually as one-time
   payments. PaLaro sends inline `price_data` from the `plans` table, so no
   Stripe Price IDs are required; the seeded amounts are $9, $29, and $79.
2. Add a webhook endpoint: `https://<domain>/api/v1/billing/webhook`.
3. Subscribe to:
   - `checkout.session.completed`
   - `checkout.session.async_payment_succeeded`
   - `checkout.session.async_payment_failed`
   - `checkout.session.expired`
4. Copy the endpoint's signing secret into `STRIPE_WEBHOOK_SECRET`.
5. Restart the API. `GET /api/v1/admin/settings` should report
   `billing_enabled: true`.

For local testing, `stripe listen --forward-to localhost:8000/api/v1/billing/webhook`
prints a different CLI signing secret; use that value in the local
`backend/.env`.

Each purchase adds `BILLING_ACCESS_DAYS` (30) days at the purchased tier, from
the later of now and the current expiry. Upgrades are allowed; downgrades are
admin-only. Suspended accounts are not reactivated by a purchase.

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
open, `https://<domain>/health` should return `{"status":"ok"}`.

### Model artifacts

The repository does not commit trained artifacts. Without them the prediction
endpoints return `503` by design. Copy the artifact directory from the machine
that trained the model:

```bash
rsync -av backend/ml/model_artifacts/ user@vps:/opt/palaro/backend/ml/model_artifacts/
```

The API container mounts `backend/ml/model_artifacts` read-only. Retrain or copy
new artifacts before restarting the API so the loader sees them.

### First administrator

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec api python -m scripts.create_admin \
  --email admin@example.com --name "Admin"
```

Sign in, open **Account**, set up the authenticator app, and only then open
**Admin**. TOTP is required for administrator routes. If the authenticator is
lost, use the break-glass reset from a trusted shell:

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec api python -m scripts.reset_admin_2fa --email admin@example.com
```

That clears TOTP and revokes all sessions; the next sign-in uses the password
and requires re-enrollment.

## 4. Daily odds snapshot (cron)

The script runs inside the API container so it shares the database connection
and Python environment. Its log and report are written to the bind-mounted
`backend/ml/reports/odds_sync/`, which is what the admin health panel reads.

```bash
chmod +x /opt/palaro/deploy/palaro-cron.sh
sudo crontab -e
```

Add one line (13:15 UTC is morning in the US):

```cron
15 13 * * * /opt/palaro/deploy/palaro-cron.sh
```

`deploy/palaro-cron.sh` writes to `/var/log/palaro/odds-snapshot.log`. The inner
`backend/scripts/run_odds_snapshot.sh` writes the same start/finish lines to
`backend/ml/reports/odds_sync/scheduler.log` that the admin health panel parses.
A scoreboard failure does not block the odds sync; a non-zero odds exit makes
the cron run fail visibly.

The wrapper uses `PALARO_SYNC_MAX_EVENTS` (default `2`) and
`PALARO_SYNC_MIN_CREDITS` (default `50`). Keep enough Odds API credits for the
month; the sync logs remaining credits after each run.

For a bare-metal install without Docker, use the same script directly:

```cron
15 13 * * * cd /opt/palaro/backend && ./scripts/run_odds_snapshot.sh
```

## 5. Backups

Dump nightly and copy off the VPS:

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml \
  exec -T db pg_dump -U palaro -d palaro -Fc > /var/backups/palaro-$(date +%F).dump
```

Restore into a fresh database with `pg_restore -U palaro -d palaro --clean`.
Back up `users`, `user_sessions`, `invites`, `entitlements`,
`checkout_sessions`, and `audit_events` along with the rest of the schema. A
database backup is also the recovery path for billing disputes; Stripe remains
the source of truth for payment objects.

## 6. Updates

```bash
cd /opt/palaro
git pull
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

Migrations run automatically. Rebuild the frontend whenever
`NEXT_PUBLIC_API_URL` or UI code changes; `NEXT_PUBLIC_*` values are baked into
the Next.js bundle at build time.

## 7. Troubleshooting

| Symptom | Check |
| --- | --- |
| Caddy certificate error | DNS points at the VPS; ports 80/443 are open |
| `502` from Caddy | `docker compose ... ps`; API healthcheck and `logs api` |
| Login works but admin is locked | Account → Two-factor: enroll, or run `reset_admin_2fa` |
| Invite email not sent | `SMTP_*` values; UI reports the provider error; copy the link |
| Billing button missing | `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` both set |
| Checkout paid but no access | Stripe webhook secret, endpoint URL, recent deliveries |
| Admin health says scheduler stale | cron entry, `/var/log/palaro/odds-snapshot.log`, API container running |
| Predictions return `503` | Model artifacts missing from `backend/ml/model_artifacts` |

Keep `ENABLE_DOCS=false` on the public origin. The API and frontend share one
origin behind Caddy, so credentialed cookies work without wildcard CORS.
