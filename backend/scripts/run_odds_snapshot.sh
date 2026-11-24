#!/usr/bin/env sh
# Daily odds snapshot for a bare-metal Linux host or the API container.
#
# Cron (host example):
#   15 13 * * * cd /opt/palaro/backend && ./scripts/run_odds_snapshot.sh
#
# In the Docker deployment, deploy/palaro-cron.sh runs this inside the API
# container with PALARO_PYTHON=python. Docker preflight is intentionally absent:
# production uses the compose/private network and the API already waits for a
# healthy database.

set -u

BACKEND_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd) || exit 1
cd "$BACKEND_DIR" || exit 1

PYTHON=${PALARO_PYTHON:-"$BACKEND_DIR/.venv/bin/python"}
REPORT_DIR="$BACKEND_DIR/ml/reports/odds_sync"
LOG="$REPORT_DIR/scheduler.log"
MAX_EVENTS=${PALARO_SYNC_MAX_EVENTS:-2}
MIN_CREDITS=${PALARO_SYNC_MIN_CREDITS:-50}

mkdir -p "$REPORT_DIR" || exit 1

log() {
    printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >> "$LOG"
}

IDENTITY=$(id -un 2>/dev/null || echo unknown)
HOST=$(hostname 2>/dev/null || echo host)
log "starting odds snapshot as $IDENTITY on $HOST"

scoreboard_status=0
{
    "$PYTHON" -m scripts.sync_scoreboard --days 7
} >> "$LOG" 2>&1 || scoreboard_status=$?

odds_status=0
{
    "$PYTHON" -m scripts.sync_odds \
        --days 1 \
        --max-events "$MAX_EVENTS" \
        --min-credits "$MIN_CREDITS" \
        --report-json "$REPORT_DIR/latest.json"
} >> "$LOG" 2>&1 || odds_status=$?

log "finished scoreboard=$scoreboard_status odds=$odds_status"
exit "$odds_status"
