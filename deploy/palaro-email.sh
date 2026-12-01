#!/usr/bin/env sh
# Host cron entry point for retrying queued transactional email.
#
# Install:
#   chmod +x /opt/palaro/deploy/palaro-email.sh
#   crontab -e
#   */5 * * * * /opt/palaro/deploy/palaro-email.sh

set -eu

ROOT=${PALARO_ROOT:-/opt/palaro}
LOG_DIR=${PALARO_LOG_DIR:-/var/log/palaro}
LOG="$LOG_DIR/email-outbox.log"

mkdir -p "$LOG_DIR"
cd "$ROOT"

{
    printf '%s flushing email outbox\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    docker compose \
        --env-file "$ROOT/.env.production" \
        -f "$ROOT/docker-compose.prod.yml" \
        exec -T api python -m scripts.flush_email
    printf '%s finished email outbox flush\n' \
        "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} >> "$LOG" 2>&1
