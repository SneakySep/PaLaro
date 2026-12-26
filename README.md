# 🏀 PaLaro — NBA Game Prediction Platform

[![CI](https://github.com/SneakySep/PaLaro/actions/workflows/ci.yml/badge.svg)](https://github.com/SneakySep/PaLaro/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

PaLaro is a full-stack NBA game prediction platform for independent bettors in
the Philippines. An XGBoost model is trained on historical results and team
form, served through FastAPI, and presented in a wide, responsive Next.js
dashboard with explanations, team profiles, player props, a parlay builder, and
the full game archive. It runs as a self-serve SaaS: public marketing and legal
pages, open signup with email verification, monthly card subscriptions or
one-time e-wallet passes, and a 30-day access period on every plan.

![PaLaro dashboard](docs/screenshots/dashboard.jpg)

## Features

- **Self-serve accounts** — open signup with email verification, password
  reset, TOTP two-factor authentication, recovery codes, and session
  management. Sessions are opaque tokens stored hashed in Postgres, so access
  can be revoked immediately.
- **Tiered plans** — Starter, Pro, and Elite control props depth, alternate
  lines, parlay legs, archive range, CSV export, and concurrent sessions.
  Limits are enforced by the API on every request.
- **Monthly billing** — card subscriptions renew every 30 days through Stripe;
  GCash, Maya, and QR Ph one-time passes go through PayMongo. Signed webhooks
  grant access, invoices and receipts live in the account, and admins can
  refund, replay webhooks, and read revenue totals.
- **Admin workspace** — create comp accounts, extend, suspend, reactivate,
  re-plan, and reset accounts; issue activation links through any SMTP
  provider; inspect sessions, revenue, invoices, webhooks, waitlist, funnel,
  and an append-only audit trail. Administrator access requires TOTP.
- **Public site** — landing page, pricing comparison, free preview board, model
  scorecard, waitlist, and Terms, Privacy, and Refund pages.
- **Upcoming slate** — the next seven days of predictions, grouped by date, with
  home/away win probabilities and model metadata.
- **Player props** — per-player projections for points, rebounds, assists,
  threes, and PRA, with over/under probabilities at half-point lines (alternate
  lines on Pro and Elite) and an availability-adjusted view for each market.
- **Parlay builder** — combine player-prop legs (up to the plan's limit), price
  the joint outcome with a same-player correlation-aware Monte Carlo simulation,
  and compare fair odds against manual book odds for EV and Kelly sizing.
- **Explainable forecasts** — each prediction breaks down the feature
  contributions that moved the model toward the home or away side.
- **Browse the archive** — 3,800+ games filterable by status, team, season, and
  date range, with URL-synced filters and pagination.
- **Sticky filter rail** — on wide screens the filters stay in view; the team
  picker searches all 30 franchises and shows their official logos.
- **Team profiles** — season-aware records, home/away splits, streaks, recent
  form, and upcoming games for every team.
- **Team directory** — a searchable `/teams` page covering the whole league.
- **Official team identity** — all 30 primary logos are bundled locally, with a
  color/abbreviation fallback if an asset is unavailable.
- **Dark mode and accessibility** — keyboard command palette, focus-trapped
  drawer, visible focus states, semantic tabs, and reduced-motion support.
- **Responsive layout** — one column on phones, two on tablets, and three
  prediction columns in the 1440px wide desktop shell.

## Screenshots

| Browse games | Teams directory |
| --- | --- |
| ![Browse games with filter rail](docs/screenshots/browse.jpg) | ![NBA team directory](docs/screenshots/teams.jpg) |

| Team profile | Dark mode |
| --- | --- |
| ![Boston Celtics team profile](docs/screenshots/team-profile.jpg) | ![Dark mode dashboard](docs/screenshots/dark.jpg) |

![Player props board with a priced two-leg parlay](docs/screenshots/props.jpg)

## Stack

| Layer | Technology |
| --- | --- |
| ML / Data | Python, Pandas, Scikit-Learn, XGBoost |
| API | FastAPI + Uvicorn |
| Frontend | Next.js 16 (App Router), React 19, Tailwind CSS 4, Framer Motion, TanStack Query |
| Database | PostgreSQL 16 (Docker) |
| Auth | Opaque database sessions + HttpOnly cookies, scrypt password hashing, CSRF double-submit, TOTP admin 2FA with encrypted secrets |
| Billing | Stripe subscriptions + PayMongo e-wallet passes, signed webhooks |
| Email | Provider-agnostic SMTP (Resend, Postmark, SES, …) |
| Deployment | Docker Compose, Caddy TLS, host cron |
| Data ingestion | `nba_api` (stats.nba.com); provider abstraction for API-NBA/Sportradar |

## Monorepo layout

```
PaLaro/
├── backend/
│   ├── app/            # FastAPI app (API, DB, services)
│   ├── ml/             # trainer, inference wrapper, model artifacts
│   ├── data_pipeline/  # ingestion + feature engineering
│   ├── tests/
│   └── scripts/        # ingest.py, train.py, train_players.py, sync_scoreboard.py, sync_live.py
├── frontend/           # Next.js + Tailwind dashboard
├── docs/               # admin, deployment, and screenshot docs
├── deploy/             # production Caddyfile, env template, cron wrapper
├── docker-compose.yml  # local PostgreSQL
├── docker-compose.prod.yml  # VPS stack (db + api + web + Caddy)
└── Makefile            # dev shortcuts
```

## Quick start (Windows PowerShell)

The commands below use PowerShell. On macOS/Linux, use `cp` and activate the
virtual environment with `source .venv/bin/activate`.

```powershell
# 1. Environment files (never commit these)
Copy-Item .env.example .env
Copy-Item .env.example backend\.env
Copy-Item .env.example frontend\.env.local

# 2. Database (requires Docker)
docker compose up -d db

# 3. Backend
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
alembic upgrade head

# Create the first administrator (prompts for a password)
python -m scripts.create_admin --email admin@example.com --name "Admin"

uvicorn app.main:app --reload --port 8000

# 4. Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000` (frontend) and `http://localhost:8000/docs` (API).
The root page is the public marketing site; authenticated users land on
`/dashboard`. Sign in as the administrator you just created, then open **Admin**
from the account menu. Public signup is controlled by `SIGNUP_ENABLED` in
`backend/.env`; leave it `false` to keep the waitlist flow.

The root `.env` feeds Docker Compose; `backend/.env` feeds FastAPI; and
`frontend/.env.local` provides `NEXT_PUBLIC_API_URL` to Next.js. The frontend
falls back to `http://localhost:8000` if that variable is unset.

## Production deployment

The production stack runs on a single Linux VPS with Docker Compose, Caddy for
TLS, and host cron for the daily odds snapshot. Postgres and the app containers
stay on a private network; only ports 80/443 are published. SMTP, Turnstile,
Stripe, PayMongo, and 2FA are configured through
`deploy/env.production.example`. Set `FIELD_ENCRYPTION_KEY` to a long random
value before enabling secure cookies; the API refuses to start without it.

```bash
cp deploy/env.production.example .env.production
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

The API applies migrations on start. First-run setup, Stripe webhooks, SMTP
providers, cron, backups, and the 2FA recovery command are documented in
[`docs/deployment.md`](docs/deployment.md). Windows Docker Desktop and Task
Scheduler are only for local development; the Windows task needs an interactive
session because Docker Desktop cannot run in session 0.

## Accounts, plans, and access

Anyone can create an account at `/signup` when `SIGNUP_ENABLED=true`. Signup
requires terms and age confirmation, queues a verification email, and accepts an
optional Cloudflare Turnstile token. Unverified accounts are `pending_verification`
and cannot sign in. When signup is disabled, the page falls back to the waitlist.

Passwords are hashed with stdlib `scrypt`, and sessions are opaque random tokens
whose SHA-256 digests are stored in Postgres. Administrators can also create
comp accounts and issue single-use activation links from `/admin`; those still
redeem at `/activate?token=…`.

The API enforces access on every request:

- no session → `401`
- unverified, suspended, not-yet-started, or expired access → `403` with a
  machine-readable `code`
- a feature outside the plan → `403` with `code: "upgrade_required"`
- mutations without the CSRF header → `403`

Expired and scheduled accounts can still sign in, open `/account`, and renew;
they just cannot read predictions. The frontend's `proxy.ts` only performs an
optimistic redirect when the session cookie is absent. It is not the security
boundary; FastAPI is.

### Seeded tiers

These defaults are inserted by the SaaS migration and can be changed in the
`plans` table without a code deploy. Prices are PHP for one 30-day access
period, tax-inclusive by default.

| Plan | Price | Props | Alternate lines | Parlay | Archive | CSV | Sessions |
| --- | ---: | --- | --- | --- | --- | --- | ---: |
| Starter | ₱299 | 1 game/slate | — | — | Last 2 seasons | — | 1 |
| Pro | ₱799 | Full slate | Yes | 6 legs / 40k draws | Full | Slate | 2 |
| Elite | ₱1,999 | Full slate | Yes | 10 legs / 100k draws | Full | Full history | 3 |

Elite also includes priority support and early access instead of a public API.
Plan changes take effect on the next request, and suspension or password reset
revokes every session immediately.

### Billing

Set `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` to enable card checkout, or
the three `PAYMONGO_*` keys to enable GCash, Maya, and QR Ph. With
`BILLING_PROVIDER=manual`, or without provider keys, checkout is disabled and
administrators grant access by hand.

- **Card** creates a Stripe subscription that renews monthly. Customers can
  cancel or resume from the account page and open the Stripe billing portal.
- **GCash / Maya / QR Ph** creates a one-time 30-day pass through PayMongo.
- A verified webhook is the only thing that grants access; the success redirect
  is never trusted. Each payment adds `BILLING_ACCESS_DAYS` (30) from the later
  of now and the current expiry, switches the plan, and writes an `entitlements`
  row.
- Invoices are recorded locally with `PLR-######` numbers. Refunds are issued
  from **Admin → Revenue** and update the payment and invoice records.

See [`docs/deployment.md`](docs/deployment.md) for webhook endpoints, events,
and provider setup.

### Admin operations

From the **Admin** workspace you can create a comp account, choose its plan and
duration, extend or shorten access, switch plans, suspend or reactivate it,
reissue an activation link, reset a password, and revoke sessions. When SMTP is
configured, account creation and password reset can email the link while still
showing a copyable fallback. Every action is written to the audit log shown on
the same page.

The **Revenue** button opens the billing workspace: overview metrics, recent
payments with inline refunds, subscription filters, invoice history, webhook
replay, waitlist entries, and the signup funnel.

Administrator routes require TOTP two-factor authentication. On first sign-in,
open **Account**, set up an authenticator app, then return to **Admin**. TOTP
secrets are encrypted at rest with `FIELD_ENCRYPTION_KEY`; back that value up
with the database. The break-glass command for a lost authenticator is
`python -m scripts.reset_admin_2fa --email admin@example.com`; it clears TOTP
and revokes sessions.

From the command line:

```powershell
cd backend

# Create a new administrator (prompts for a password)
python -m scripts.create_admin --email admin@example.com --name "Admin"

# Promote an existing account to administrator
python -m scripts.create_admin --email admin@example.com --force
```

Production cookie settings live under `AUTH_*` in `backend/.env`. Set
`AUTH_COOKIE_SECURE=true` when both the frontend and API are served over HTTPS.
The API must be on the same site as the frontend (different ports are fine in
development) so the `SameSite=Lax` session cookie is sent.

For the full operational runbook — activation links, access states, plan
limits, the security model, and a production checklist — see
[`docs/admin.md`](docs/admin.md).

### Populate data (optional)

From `backend/`, with the virtual environment active:

```powershell
# Historical games + box scores (slow; stats.nba.com rate limits apply)
python -m scripts.ingest --season 2023-24

# Train the model artifact used by /predict
python -m scripts.train --season 2023

# Train player availability, minutes, and prop models (writes
# ml/model_artifacts/player/; defaults to a chronological split)
python -m scripts.train_players --train-season 2023 --train-season 2024 --validation-season 2025 --test-season 2026

# Train team margin and total models (writes ml/model_artifacts/team_markets/)
python -m scripts.train_markets

# Upcoming schedule for the next 7 days (feeds /predict/upcoming)
python -m scripts.sync_scoreboard --days 7
```

### Live updates

The backend keeps the archive current on its own. On startup (and every 10
minutes after) it refreshes the last two days of scoreboards, extends the
schedule eight days out, and fetches box scores for any game that just went
final. It also reconciles the whole current season from the league game log at
startup and every six hours, so a restart heals days missed while the server was
off. The dashboard polls props and browse data every five minutes.

The scheduler runs inside the FastAPI process and assumes a **single API
worker**. If you run multiple workers, set `LIVE_SYNC_ENABLED=false` and run the
standalone worker instead:

```powershell
# One repair pass (also useful from a cron/task scheduler)
python -m scripts.sync_live --once --reconcile-season

# Continuous worker, same behavior as the in-process scheduler
python -m scripts.sync_live --watch --interval 600
```

Settings (defaults shown): `LIVE_SYNC_ENABLED=true`,
`LIVE_SYNC_INTERVAL_SECONDS=600`, `LIVE_SYNC_INITIAL_DELAY_SECONDS=10`,
`LIVE_SYNC_LOOKBACK_DAYS=2`, `LIVE_SYNC_HORIZON_DAYS=8`,
`LIVE_SYNC_BOX_BATCH=40`, `LIVE_SYNC_RECONCILE_HOURS=6`. Box scores are fetched
newest-first and capped per pass; a game whose box score has not been published
yet is retried on a later pass. Only finals are accepted, so a live game's
partial stats never enter the props features.

The prediction endpoints return `503` until a trained artifact exists under
`ml/model_artifacts/`. The player-prop and parlay endpoints do the same until
`ml/model_artifacts/player/` contains a trained bundle.

> **Box scores require `BoxScoreTraditionalV3`.** stats.nba.com stopped
> publishing V2 box scores as of the 2025-26 season; V2 returns an empty frame
> (not an error) for those games. The provider uses V3, which also renamed every
> column (`personId`, `turnovers`, `reboundsTotal`).

> **Serving needs current form.** `/predict/upcoming` derives each team's recent
> form from its last final game using the rolling window persisted in the model
> artifact. If that game is older than `MAX_REST_DAYS` (30), or a core feature
> is missing, the game is skipped rather than scored on stale features — run
> the scoreboard sync and ingest the current season before expecting
> predictions. Missing optional box-score metrics are passed through as NaN
> (XGBoost handles missing values) so one incomplete box sync does not hide a
> game.

## Evaluation

A single chronological split gives one number from one arbitrary cutoff, which
is too noisy to trust. Use walk-forward (rolling-origin) validation instead: it
trains on everything before a cutoff, tests on the window after it, then rolls
forward.

```powershell
python -m data_pipeline.training.walk_forward --season 2023 --season 2024 --season 2025 --season 2026 --folds 5
```

Each fold reports accuracy, log-loss, ROC AUC, Brier score, expected calibration
error, and the always-pick-home baseline, so the spread across folds and the
edge over baseline are both visible. Each fold is calibrated the same way the
served model is: Platt scaling is fitted on chronological out-of-fold
predictions inside that fold's training window and applied to the untouched
test window. Reported results on four seasons (5 folds, 1,966 test games):

| Metric | Value |
| --- | --- |
| Accuracy | 0.627 ± 0.041 |
| ROC AUC | 0.668 ± 0.057 |
| Log loss | 0.644 |
| Brier score | 0.226 ± 0.014 |
| Expected calibration error | 0.034 |
| Baseline (always pick home) | 0.545 |
| Edge over baseline | +8.1 points |

The production trainer uses a chronological 80/20 split, early-stops on an inner
slice, and fits Platt scaling on chronological out-of-fold predictions from the
training period — the same model configuration that is served — so the
untouched test set is only used for evaluation. On the December 2026 refit the
untouched 786-game holdout scored `0.632` accuracy, `0.638` log loss, `0.687`
ROC AUC, `0.224` Brier, and `0.044` expected calibration error; the fitted Platt
slope/intercept (`1.111` / `-0.026`) are persisted in the artifact and applied at
serving. The shipped model is then refit on all 3,931 games through
`2026-12-02`, and `/model/metrics` exposes that cutoff. The feature window used
at training time is persisted too, and `/predict/upcoming` uses it (there is no
window override query parameter).

Predictions are point estimates. There is deliberately no confidence interval
on the response: the previous Wilson band was computed from a single sample and
returned roughly `[0.09, 0.97]` for every prediction, which conveys no real
information.

### Player props

Props use a two-stage design: an availability classifier and a minutes
regressor, followed by five XGBoost stat regressors trained on the same
zero-leakage rolling features. The 2023–24 seasons fit the evaluation models,
2025 supplies validation predictions, and 2026 is the holdout. Residual
quantiles and the copula correlations come from that out-of-sample validation,
while the artifact that ships is refit on all four seasons through
`2026-11-30`. Availability is priced separately and can optionally be overlaid
on parlay legs (a DNP settles every leg as a loss).

2026 holdout, compared with a trailing-average baseline:

| Target | Holdout MAE | Baseline MAE | Improvement |
| --- | --- | --- | --- |
| Minutes | 4.75 | 5.28 | +10.0% |
| Points | 4.54 | 4.76 | +4.6% |
| Rebounds | 1.86 | 1.94 | +3.7% |
| Assists | 1.33 | 1.38 | +3.4% |
| Threes | 0.91 | 0.91 | +0.9% |
| PRA | 5.91 | 6.28 | +5.8% |

Availability on the same holdout reaches ROC AUC `0.862`, log-loss `0.325`, and
Brier `0.103` against an `82.6%` play rate. Threes are the hardest market — the
model barely beats the baseline — so treat those probabilities as the least
reliable on the board.

### Parlay calibration

Training metrics evaluate each leg in isolation. The parlay endpoint predicts a
joint event, so `scripts.backtest_parlay` replays completed slates and settles
sampled parlays against real box scores:

```powershell
cd backend
python -m scripts.backtest_parlay --season 2026
python -m scripts.backtest_parlay --start 2026-10-20 --end 2026-11-16 `
  --samples-per-bucket 20 --output ml/reports/parlay.json
```

The replay builds every slate from point-in-time features (only games before the
fixture date), samples 2–6 leg parlays across same-player, same-game, and
cross-game compositions, and prices each leg through the serving artifact. It
reports Brier, log loss, Brier skill against the base rate, calibration slope,
ECE, and reliability bins for both the conditional price and the availability
overlay. Finals whose box scores have not been published yet are left out and
listed in the report.

2026 holdout (27 slates, 204 games, 4,284 sampled parlays, 5,000 draws):

| View | Mean quoted | Observed | Brier | BSS | Slope |
| --- | ---: | ---: | ---: | ---: | ---: |
| Joint, conditional on all players appearing | 12.45% | 12.3% | 0.095 | +0.114 | 1.01 |
| Joint, availability overlay (DNP = loss) | 6.88% | 5.8% | 0.050 | +0.084 | 0.92 |
| Legs, conditional | 50.0% | 50.0% | 0.24 | +0.02 to +0.12 | 0.90–1.21 |
| Legs, availability overlay | 42.1% | 37.0% | 0.219 | +0.060 | 1.05 |

Conditional joint prices are calibrated: across 2–6 legs the engine's 12.5%
parlays hit 12.3% of the time, and the calibration slope is 1.01. The
availability overlay is the weak point: 2-leg parlays quote 17.9% but hit
14.5%, because the availability model cannot see today's injury or rest news.
That is the expected consequence of pricing DNPs from historical form alone.

The replay also exposed a roster bug fixed alongside it: the candidate builder
used a player's all-time latest team, so a later trade could rewrite his team
in an earlier fixture. It now uses the team as of the fixture date and, once a
season has started, requires an appearance in the current season so departed
players are not listed.

### Sportsbook lines

The board can price against real sportsbook lines instead of synthesized
half-points. `prop_lines` stores one immutable snapshot per quote, so a moved
line or price becomes a new row rather than overwriting history. Rows are
loaded through one coherent bookmaker per slate (a configured preference, else
the most recently updated book), and the freshest snapshot wins before the line
nearest the model projection is chosen. That line becomes the market's primary
`line`; probabilities stay model-derived at that exact number.

Two ingestion paths share the same matching/persistence job:

```powershell
cd backend

# The Odds API. Set ODDS_API_KEY in backend/.env first.
python -m scripts.sync_odds --days 2
python -m scripts.sync_odds --date 2026-11-17 --max-events 8

# Offline/demo path: no key and no quota.
python -m scripts.sync_odds --csv data/odds/sample_tor_nyk_2026-11-17.csv
```

The Odds API bulk `/odds` endpoint does not include player props, so the sync
lists events (free) and requests the five prop markets per event. An event with
all five markets costs `markets × regions` credits — 5 credits with the default
one US region. The API does not charge for empty responses and charges only for
markets actually returned, so `--max-events` counts events that produced prop
quotes: the sync skips a game with no posted props and tries the next one
without spending extra credits. The key is sent in the `x-api-key` header, and
the client reports remaining, used, and last-request credits after each run.
Without a key, use the CSV importer; the committed sample is a working starting
point.

### Snapshot budget and scheduling

The free 500-credit plan supports about 100 event requests per month. A full
six-game slate costs 30 credits, so daily full-slate snapshots need a paid plan.
The recommended free-tier policy is two games per day, which costs about 300
credits per month at 5 credits each and leaves room for manual syncs:

```powershell
python -m scripts.sync_odds --days 1 --max-events 2 --min-credits 50 `
  --report-json ml/reports/odds_sync/latest.json
```

A live two-game run on 2026-11-18 considered 10 pregame events, requested 4 to
find 2 with posted props, returned 115 quotes with no unmatched games or
players, and spent 10 credits. It stored 57 new rows for ORL–PHI while
confirming 58 unchanged DEN–BOS quotes; the cross-game parlay endpoint then
priced the returned FanDuel legs at market odds. Verification and smoke-test
runs through 2026-11-19 used 55 credits in total, leaving 445.

`--max-events` and `--min-credits` default to `ODDS_SYNC_MAX_EVENTS` and
`ODDS_SYNC_MIN_CREDITS`. The sync lists events for free, skips in-play games,
rotates the selected window by date, and stops before spending below the
reserve.

#### Scheduling

**Production (Linux).** Host cron runs `deploy/palaro-cron.sh`, which executes
`backend/scripts/run_odds_snapshot.sh` inside the API container. The wrapper
refreshes the schedule seven days out, then runs the two-event snapshot with the
50-credit reserve, writing `latest.json` and `scheduler.log` under the
bind-mounted `backend/ml/reports/odds_sync/`. The API already waits for a
healthy database, so the Linux path has no Docker preflight. See
[`docs/deployment.md`](docs/deployment.md).

```cron
15 13 * * * /opt/palaro/deploy/palaro-cron.sh
```

**Windows development.** `backend/scripts/run_odds_snapshot.ps1` remains the
local entry point, but the `PaLaro Odds Snapshot` task must use an
**Interactive** principal: Docker Desktop only runs in the signed-in session, so
an S4U/session-0 task cannot start the database container. The wrapper:

1. logs the Windows identity and session,
2. skips the Docker preflight when `DATABASE_URL` points at a non-local host or
   `PALARO_SKIP_DOCKER_PREFLIGHT=1`,
3. otherwise starts Docker Desktop when the engine is unreachable (up to 180
   seconds) and waits for the `palaro-db` healthcheck,
4. refreshes the stored schedule seven days out, and
5. runs the two-event snapshot with the 50-credit reserve.

It writes the JSON report and an append-only `scheduler.log` under
`backend/ml/reports/odds_sync/`. The task runs daily at **22:00 local time**;
`WakeToRun` wakes the PC from sleep and `StartWhenAvailable` catches up after a
missed start. It only succeeds while the user is signed in and Docker Desktop is
running. This machine is UTC+8, so 22:00 local is 9 AM ET during EST and 10 AM
ET during EDT — after sportsbooks post game-day props. If the machine timezone
changes, adjust the trigger so it still lands in the US Eastern morning.

```powershell
# Run now, inspect the result, or pause the schedule
Start-ScheduledTask -TaskName "PaLaro Odds Snapshot"
Get-ScheduledTaskInfo -TaskName "PaLaro Odds Snapshot"
Disable-ScheduledTask -TaskName "PaLaro Odds Snapshot"

# Confirm the interactive principal and wake behavior
$t = Get-ScheduledTask -TaskName "PaLaro Odds Snapshot"
$t.Principal | Format-List UserId,LogonType,RunLevel
$t.Settings | Format-List WakeToRun,StartWhenAvailable
Select-String -Path backend\ml\reports\odds_sync\scheduler.log `
  -Pattern "starting odds snapshot as"
```

Running the wrapper manually with a date is useful for a controlled test:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File backend/scripts/run_odds_snapshot.ps1 -Date 2026-11-18
```

A morning run stores one pregame snapshot per selected game, not a true closing
line. Add a second pregame pass or historical odds later if closing-line value
becomes a goal.

CSV format (extra columns are ignored):

```csv
date,home_team,away_team,player,player_id,stat,line,over_price,under_price,sportsbook,captured_at
2026-11-17,TOR,NYK,Jalen Brunson,1628973,points,26.5,1.87,1.95,DraftKings,2026-11-17T17:00:00Z
```

`home_team`/`away_team` accept a full name or abbreviation, `stat` accepts
`points`, `rebounds`, `assists`, `fg3_made`, `pra`, or The Odds API market key,
and `player_id` is optional (name matching fills it in). An id is a hint rather
than a blind override: the sync validates it against the player directory and
the archive's most recent team, then falls back to name matching inside the
event's two teams. A quote whose name and team do not agree is reported as
unmatched instead of being attached to the wrong game. Lines must be positive
half-points: whole and quarter lines can push, and the simulation does not model
refunds. Prices are decimal odds above 1.00. Omitting `captured_at` stamps the
whole file with one import time, which keeps a batch in a single snapshot.
`data/odds/sample_finals_2026-11-16.csv` is an illustrative historical slate for
exercising the book replay; it is not a record of actual closing lines.

Each `GameProps` also carries a `suggestions` list: up to three
`value` leans ranked by EV against a real book line, filtered on availability
and minutes, with a `projection` fallback when no book line is available. The
game drawer shows these as **Model leans**, and tapping a projected player
loads that player's last five box-score lines from
`GET /api/v1/players/{player_id}/recent?season=&before=&limit=5`.

`POST /api/v1/parlay` reports a `book_price` per matched leg and combines them
into `book_odds` when every leg matched the same book; a typed `book_odds`
still overrides the market price. `GET /api/v1/props` exposes `line_source`
(`book` or `model`), `book_line`, `book_over_price`, `book_under_price`,
`bookmaker`, and `book_updated_at` per market.

To measure the market rather than the model's own lines, replay stored quotes:

```powershell
python -m scripts.backtest_parlay --season 2026 --book-lines --min-edge 0.02
```

The book replay restricts legs to player-markets a book actually priced and
reports flat 1-unit ROI for every parlay whose availability-overlay probability
beats the combined implied probability by at least `--min-edge`. A DNP leg is
settled as a loss, which is stricter than a book voiding the leg and repricing,
so a positive ROI here is a conservative result. Slates without stored lines are
listed in the report instead of being silently skipped.

### Team rankings and team leans

The **Rankings** page blends season net rating, last-10 form, strength of
schedule, and win rate into a 0–100 power score. It also shows standings,
offensive/defensive ratings, pace, and four-factor stats (eFG%, turnover rate,
free-throw rate, rebound rate). Team pages add the same ranking and advanced
profile next to the existing record splits.

`GET /api/v1/rankings?season=2026&conference=East` returns the table.
`GET /api/v1/teams/{abbr}` includes the team's ranking row.

Scheduled games also get **Team leans**: up to two moneyline/spread/total
suggestions where the model edge is positive but modest, and the model and book
agree on direction. Extreme disagreements are suppressed rather than presented
as value. The full model-vs-book table remains visible below the leans.

### Team markets

Team markets add model moneyline, point-spread, and totals projections beside
the current prices from **1xBet, Betway, and Pinnacle**. They are intentionally
separate from player props: the bulk odds endpoint is much cheaper, and the
models answer different questions.

```powershell
cd backend

# Train margin + total regressors (writes ml/model_artifacts/team_markets/)
python -m scripts.train_markets

# Sync upcoming team markets (3 credits for 3 markets, one region unit)
python -m scripts.sync_market_odds --days 8

# Fallback for a local book not covered by the API
python -m scripts.sync_market_odds --csv data/odds/team_sample.csv
```

CSV header:

```csv
date,home_team,away_team,market,side,line,price,sportsbook,captured_at
2026-12-04,BOS,NYK,moneyline,home,,1.72,1xBet,2026-12-03T17:00:00Z
2026-12-04,BOS,NYK,spread,home,-4.5,1.91,1xBet,2026-12-03T17:00:00Z
2026-12-04,BOS,NYK,total,over,221.5,1.90,1xBet,2026-12-03T17:00:00Z
```

The December 2026 refit scored a **12.60** margin MAE (baseline 13.80,
+8.7% skill, R² 0.123) and a **15.13** total MAE (baseline 15.83,
+4.4% skill, R² 0.084) on its untouched chronological holdout. The model is
directionally useful but noisy; the UI shows the disagreement rather than a
guaranteed edge.

The moneyline probability on the game card and in the market table is the same
blend of the win classifier and the margin regressor, and the spread is centred
on that blend's effective margin, so the win card, moneyline, and spread cannot
disagree with each other. When the win classifier is unavailable the margin
model's residual distribution supplies the probability directly.

`GET /api/v1/games/{game_id}` includes a `markets` block for scheduled games
with model lines, per-book quotes, implied probabilities, and EV. The block is
`null` when the margin/total artifact has not been trained. The sync stores
immutable snapshots and flips home/away sides when the odds provider lists a
fixture in the opposite orientation from our database.

The current Odds API plan does not include historical team-line snapshots, so
there is no historical ROI/backtest claim for these markets yet. The displayed
EV is a live model-vs-market comparison, not a proven return.

## API

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/health` | Liveness check (public) |
| GET | `/health/ready` | Liveness plus database check (public) |
| GET | `/api/v1/public/config` | Signup, legal, and billing capability flags (public) |
| GET | `/api/v1/public/plans` | Public plan catalog and features (public) |
| GET | `/api/v1/public/preview` | Free preview board for the current slate (public) |
| GET | `/api/v1/public/model` | Public model metrics (public) |
| POST | `/api/v1/public/waitlist` | Join the waitlist (public) |
| POST | `/api/v1/auth/signup` | Create an unverified account and queue a confirmation email (public) |
| POST | `/api/v1/auth/verify-email` | Redeem an email-verification token (public) |
| POST | `/api/v1/auth/resend-verification` | Send a fresh verification email (public) |
| POST | `/api/v1/auth/forgot-password` | Queue a password-reset link (public) |
| POST | `/api/v1/auth/reset-password` | Redeem a reset token and set a new password (public) |
| POST | `/api/v1/auth/login` | Sign in; sets session and CSRF cookies (public) |
| POST | `/api/v1/auth/activate` | Redeem an admin invite token and choose a password (public) |
| GET | `/api/v1/auth/me` | Current account, plan, and access window |
| POST | `/api/v1/auth/logout` | Revoke the current session |
| POST | `/api/v1/auth/change-password` | Change password and sign out other sessions |
| POST | `/api/v1/auth/accept-terms` | Record acceptance of the current terms or privacy version |
| POST | `/api/v1/auth/2fa/setup` | Start TOTP enrollment and return the secret/provisioning URI |
| POST | `/api/v1/auth/2fa/verify` | Complete a password login that is waiting for a TOTP code |
| POST | `/api/v1/auth/2fa/enable` | Confirm a code and enable TOTP |
| POST | `/api/v1/auth/2fa/disable` | Disable TOTP with password + code (admins cannot) |
| POST | `/api/v1/auth/2fa/recover` | Use a recovery code when the authenticator is lost (public) |
| POST | `/api/v1/auth/2fa/recovery-codes` | Regenerate TOTP recovery codes |
| GET | `/api/v1/auth/sessions` | List active sessions for the account |
| POST | `/api/v1/auth/sessions/{id}/revoke` | Revoke one session |
| GET | `/api/v1/auth/export` | Download the account as JSON |
| POST | `/api/v1/auth/delete` | Close the account and revoke every session |
| GET | `/api/v1/billing/plans` | Plans, prices, and enabled payment methods |
| GET | `/api/v1/billing/subscription` | Current subscription state |
| GET | `/api/v1/billing/invoices` | Invoice history |
| POST | `/api/v1/billing/checkout` | Start card or e-wallet checkout |
| POST | `/api/v1/billing/portal` | Open the Stripe billing portal |
| POST | `/api/v1/billing/cancel` | Cancel renewal at period end |
| POST | `/api/v1/billing/resume` | Resume a cancelled subscription |
| POST | `/api/v1/billing/webhook` | Signed Stripe webhook (public) |
| POST | `/api/v1/billing/webhook/paymongo` | Signed PayMongo webhook (public) |
| GET | `/api/v1/export/slate.csv` | Slate predictions as CSV (requires `export`) |
| GET | `/api/v1/export/games.csv` | Game archive as CSV (requires `export`) |
| GET | `/api/v1/export/props.csv` | Player props as CSV (requires `export`) |
| GET | `/api/v1/admin/settings` | Admin capability flags (email/billing configured) |
| GET | `/api/v1/admin/users` | List accounts (admin only) |
| POST | `/api/v1/admin/users` | Create a comp account and return a single-use invite link |
| GET | `/api/v1/admin/users/{id}` | Account detail with active sessions |
| POST | `/api/v1/admin/users/{id}/extend` | Add days or set an explicit expiry |
| POST | `/api/v1/admin/users/{id}/plan` | Change the account's plan |
| POST | `/api/v1/admin/users/{id}/suspend` | Suspend access and revoke sessions |
| POST | `/api/v1/admin/users/{id}/reactivate` | Restore access |
| POST | `/api/v1/admin/users/{id}/invite` | Issue a new activation link |
| POST | `/api/v1/admin/users/{id}/reset-password` | Revoke sessions and issue a reset link |
| POST | `/api/v1/admin/users/{id}/revoke-sessions` | Sign the account out everywhere |
| GET | `/api/v1/admin/revenue` | Revenue summary and recent payments |
| GET | `/api/v1/admin/subscriptions` | Subscription list with status filters |
| GET | `/api/v1/admin/invoices` | Invoice list |
| POST | `/api/v1/admin/payments/{id}/refund` | Refund a payment through its provider |
| GET | `/api/v1/admin/webhooks` | Received webhook events |
| POST | `/api/v1/admin/webhooks/{id}/replay` | Replay a stored webhook |
| GET | `/api/v1/admin/waitlist` | Waitlist signups |
| GET | `/api/v1/admin/funnel` | Signup and activation funnel |
| GET | `/api/v1/admin/plans` | Plans and feature limits |
| GET | `/api/v1/admin/audit` | Recent account and admin audit events |
| GET | `/api/v1/admin/health` | Slate, odds, scheduler, and model freshness |
| GET | `/api/v1/teams` | All known teams |
| GET | `/api/v1/teams/{abbr}` | Team profile; defaults to the latest season. Use `?season=2023` or `?all_seasons=true` to change the scope |
| GET | `/api/v1/games` | Games with optional `status`, `team`, `season`, `date_from`, `date_to`, `limit`, and `offset` filters |
| GET | `/api/v1/games/{game_id}` | Game detail, box score for finals, model/book market lines, and team leans for scheduled games |
| GET | `/api/v1/rankings?season=2026&conference=East` | Power rankings, standings, and advanced team stats |
| GET | `/api/v1/seasons` | Seasons present in the database, newest first, with game counts |
| GET | `/api/v1/model/metrics` | Metrics and version metadata for the loaded model artifact |
| GET | `/api/v1/predict/health` | Prediction-service health probe |
| GET | `/api/v1/predict/upcoming?days=7` | Predictions for scheduled games in the next 1–14 days |
| POST | `/api/v1/predict` | Score one game from a supplied feature vector |
| GET | `/api/v1/props?date=2026-11-16` | Player projections and over/under prices for a slate; defaults to the next scheduled date |
| GET | `/api/v1/props/dates` | Upcoming slate dates with scheduled game counts |
| GET | `/api/v1/props/health` | Player-prop model health and version |
| GET | `/api/v1/players/{player_id}/recent?season=2026&before=2026-12-03` | Recent player box-score lines for the drawer's form panel |
| POST | `/api/v1/parlay` | Joint probability, fair odds, EV, and Kelly for player-prop legs (plan-limited) |

Public endpoints are limited to `/health*`, `/api/v1/public/*`, signup and
password recovery, login/activate, and the signed billing webhooks. Everything
else requires a valid session, and unverified, suspended, scheduled, or expired
accounts are rejected with a machine-readable code. Admin routes additionally
require the `admin` role and an enrolled TOTP authenticator. Mutations must send
the readable `palaro_csrf` cookie value in the `X-CSRF-Token` header.

`GET /api/v1/games` returns the total number of matching rows in the
`X-Total-Count` header, so the dashboard can paginate without a second request.
Game results are ordered newest-first. Season filters older than the plan's
archive window return `403 upgrade_required`.

`POST /api/v1/predict` returns `game_id`, `home_team`, `away_team`,
`home_win_prob` (0–1), `model_version`, and feature explanations.

`POST /api/v1/parlay` accepts legs shaped like
`{"player_id": 1630532, "stat": "points", "line": 22.5, "direction": "over"}`
— stats are `points`, `rebounds`, `assists`, `fg3_made`, and `pra`, and lines
must be half-points. Pro allows up to 6 legs and Elite up to 10; Starter does not
include the calculator. It also accepts `date`, `include_availability`, optional
combined `book_odds`, and `draws` (2,000–100,000). Same-player legs are drawn
from a Gaussian copula fitted to out-of-sample residuals, so `pra` stays exactly
`points + rebounds + assists`; legs on different players are treated as
independent. The response includes `joint_probability`, `fair_decimal_odds`,
`expected_value`, `kelly_fraction`, per-leg probabilities, and — when stored
lines match — per-leg `book_price`, combined `book_odds` (source `market`), and
`bookmaker`. A supplied `book_odds` is echoed with source `manual` and takes
precedence over the market product.

Makefile shortcuts: `make db-up`, `make backend-run`, `make frontend-run`, and
`make setup`.

## Roadmap

1. Skeleton end-to-end (FastAPI ↔ Next.js wiring) ✅
2. DB schema + Alembic migrations ✅
3. Historical ingestion via `nba_api` ✅
4. Feature engineering (rolling, advanced metrics, contextual) ✅
5. XGBoost training + evaluation ✅
6. Prediction API ✅
7. Minimal animated UI ✅
8. Walk-forward validation ✅
9. Wide dashboard, team profiles/directory, and official logos ✅
10. Player props + parlay builder ✅
11. Real sportsbook prop lines + market-odds parlay pricing ✅
12. Self-serve accounts, tiered plans, and server-enforced access ✅
13. Stripe subscriptions + PayMongo e-wallet billing ✅
14. TOTP admin 2FA, SMTP, public site, and production deployment ✅
15. Team moneyline, spread, and total markets with model-vs-book lines ✅
16. In-game player view, recent form, and model-lean suggestions ✅
17. Power rankings, advanced team stats, and team-market leans ✅

## Prerequisites

- Node.js 18+ / 20+ (v24 used here)
- Python 3.11 / 3.12 recommended (XGBoost wheels). Python 3.14 may require a
  source build for the ML stack.
- Docker Desktop (for PostgreSQL)

## Development

CI runs ruff + pytest for the backend and lint + typecheck + build for the
frontend. Backend dependencies install from `backend/requirements.lock.txt` so
CI matches the versions that were tested; `requirements.txt` stays loose and is
the human-edited input.

```powershell
cd backend
ruff check .
pytest -q

cd ..\frontend
npm run lint
npx tsc --noEmit
npm run build
```

## Team logos and license

The source code is licensed under the [MIT License](LICENSE).

The 30 SVG logos under `frontend/public/team-logos/` are official NBA team
marks fetched from the NBA's public logo CDN. They are trademarks of their
respective teams and the NBA, included for team identification only, and are
**not** covered by the MIT license. See
[`frontend/public/team-logos/README.md`](frontend/public/team-logos/README.md)
for details.

NBA game data is retrieved through `nba_api`; use of that data is subject to
the applicable terms of the data provider.
