#!/usr/bin/env sh
# Host cron entry point for anonymizing closed accounts after 30 days.
#
# Install:
#   chmod +x /opt/palaro/deploy/palaro-purge.sh
#   crontab -e
#   15 4 * * * /opt/palaro/deploy/palaro-purge.sh

set -eu

ROOT=${PALARO_ROOT:-/opt/palaro}
LOG_DIR=${PALARO_LOG_DIR:-/var/log/palaro}
LOG="$LOG_DIR/account-purge.log"

mkdir -p "$LOG_DIR"
cd "$ROOT"

{
    printf '%s purging closed accounts\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    docker compose \
        --env-file "$ROOT/.env.production" \
        -f "$ROOT/docker-compose.prod.yml" \
        exec -T api python -m scripts.purge_deleted_accounts
    printf '%s finished account purge\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
} >> "$LOG" 2>&1