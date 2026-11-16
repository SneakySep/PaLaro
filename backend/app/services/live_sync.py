"""In-process scheduler for the incremental live data sync."""

from __future__ import annotations

import asyncio
import logging
import time

from app.core.config import settings
from app.db.session import SessionLocal
from app.services.player_predictor import clear_player_caches
from data_pipeline.ingest.providers import NBA_APIProvider
from data_pipeline.jobs.live_sync import LiveSyncReport, sync_live

logger = logging.getLogger(__name__)


def run_sync_pass(*, reconcile_season: bool) -> LiveSyncReport:
    """Run one blocking sync pass with its own database session."""
    session = SessionLocal()
    try:
        provider = NBA_APIProvider()
        report = sync_live(
            session,
            provider,
            lookback_days=settings.live_sync_lookback_days,
            horizon_days=settings.live_sync_horizon_days,
            box_batch=settings.live_sync_box_batch,
            reconcile_season=reconcile_season,
        )
        if report.changed:
            # A new final game or box score changes the feature snapshot key
            # anyway; dropping the caches also catches stat corrections.
            clear_player_caches()
        return report
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


async def run_live_sync_loop() -> None:
    """Refresh results every ``live_sync_interval_seconds`` until cancelled."""
    interval = max(60, settings.live_sync_interval_seconds)
    initial_delay = max(0, settings.live_sync_initial_delay_seconds)
    reconcile_every = max(1, settings.live_sync_reconcile_hours) * 3600
    last_reconcile: float | None = None

    if initial_delay:
        await asyncio.sleep(initial_delay)

    while True:
        started = time.monotonic()
        reconcile = last_reconcile is None or started - last_reconcile >= reconcile_every
        try:
            report = await asyncio.to_thread(
                run_sync_pass, reconcile_season=reconcile
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("live sync pass failed; retrying next interval")
        else:
            if reconcile:
                last_reconcile = started
            elapsed = time.monotonic() - started
            logger.info("%s (%.1fs)", report.summary(), elapsed)
            for error in report.errors:
                logger.warning("live sync: %s", error)
        await asyncio.sleep(interval)
