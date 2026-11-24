#!/usr/bin/env sh
# Host cron entry point for the Docker Compose deployment.
#
# Install:
#   chmod +x /opt/palaro/deploy/palaro-cron.sh
#   crontab -e
#   15 13 * * * /opt/palaro/deploy/palaro-cron.sh
#
# 13:15 UTC is morning in the US; adjust the schedule if you prefer local time.

set -eu

ROOT=${PALARO_ROOT:-/opt/palaro}
LOG_DIR=${PALARO_LOG_DIR:-/var/log/palaro}
LOG="$LOG_DIR/odds-snapshot.log"

mkdir -p "$LOG_DIR"
cd "$ROOT"

{
    printf '%s starting scheduled odds snapshot\n' \
        "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    docker compose \
        --env-file "$ROOT/.env.production" \
        -f "$ROOT/docker-compose.prod.yml" \
        exec -T -e PALARO_PYTHON=python api sh scripts/run_odds_snapshot.sh
    printf '%s finished scheduled odds snapshot\n' \
        "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} >> "$LOG" 2>&1
