"""Shared helpers for fetching box scores with transient-failure retries."""

from __future__ import annotations

import time

import requests

from data_pipeline.ingest.providers import DataProvider
from data_pipeline.ingest.schemas import BoxScore


def fetch_box_with_retry(
    provider: DataProvider,
    game_id: str,
    attempts: int = 5,
) -> BoxScore:
    """Fetch one box score, retrying transient failures with backoff.

    stats.nba.com intermittently rate-limits, briefly blocks rapid request
    bursts, or returns a malformed payload that makes the endpoint parser raise
    ``AttributeError`` (a ``None`` team-stats block). None of those are fatal
    for a single game, so retry the whole fetch rather than aborting the run.
    """
    delay = 2.0
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return provider.get_box_score(game_id)
        except (requests.exceptions.RequestException, AttributeError, KeyError) as exc:
            last = exc
            print(
                f"    retry {attempt + 1}/{attempts} for {game_id} "
                f"({exc.__class__.__name__}) ..."
            )
            time.sleep(delay)
            delay *= 2
    assert last is not None
    raise last
