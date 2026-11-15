"""Resolve player display names across provider naming eras.

Box scores before 2025-26 carry full names (``Jayson Tatum``); newer V3 rows
are abbreviated (``J. Tatum``). The ``nba_api`` static player list is bundled
with the package (no network call) and maps ids to full names, so it is the
primary source. The longest spelling seen in our own box scores is the
fallback for players the static list does not know yet.
"""

from __future__ import annotations

import logging
from functools import lru_cache

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def nba_player_names() -> dict[int, str]:
    """The bundled ``nba_api`` id -> full-name directory."""
    try:
        from nba_api.stats.static import players as static_players

        return {
            int(player["id"]): str(player["full_name"])
            for player in static_players.get_players()
            if player.get("full_name")
        }
    except Exception:  # pragma: no cover - defensive: fall back to box scores
        logger.warning("nba_api static player directory unavailable", exc_info=True)
        return {}


def resolve_name(player_id: int, fallback: str | None = None) -> str:
    """Full name for a player id, falling back to our own longest spelling."""
    name = nba_player_names().get(int(player_id))
    if name:
        return name
    return (fallback or "").strip() or f"Player {player_id}"


def resolve_names(
    player_ids: list[int], fallbacks: dict[int, str] | None = None
) -> dict[int, str]:
    """Batch name resolution for one slate."""
    fallbacks = fallbacks or {}
    return {
        int(player_id): resolve_name(int(player_id), fallbacks.get(int(player_id)))
        for player_id in player_ids
    }
