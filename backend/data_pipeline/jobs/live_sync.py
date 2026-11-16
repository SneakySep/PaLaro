"""Incremental live sync for completed games, schedules, and box scores.

The historical backfill is intentionally conservative and slow. This job is the
opposite: it runs frequently, refreshes only the dates that can still change,
and fills in player box scores as games go final. It is safe to run repeatedly
because every write goes through the idempotent :class:`PostgresWriter`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.models import Game, PlayerGameStat
from data_pipeline.ingest.providers import DataProvider
from data_pipeline.jobs.box_scores import fetch_box_with_retry
from data_pipeline.store.postgres_writer import PostgresWriter

logger = logging.getLogger(__name__)

EASTERN = ZoneInfo("America/New_York")
DEFAULT_LOOKBACK_DAYS = 2
DEFAULT_HORIZON_DAYS = 8
DEFAULT_BOX_BATCH = 40

#: Always refresh this many days ahead of today so upcoming slates and
#: postponements are picked up without re-fetching the whole horizon.
RECENT_FORWARD_DAYS = 2


@dataclass
class LiveSyncReport:
    """What one incremental sync pass touched."""

    today: str
    date_from: str
    date_to: str
    games_created: int = 0
    games_updated: int = 0
    season_games_created: int = 0
    season_games_updated: int = 0
    finals: int = 0
    box_scores_written: int = 0
    boxes_pending: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        """True when this pass wrote anything that could invalidate caches."""
        return bool(
            self.games_created
            or self.games_updated
            or self.season_games_created
            or self.season_games_updated
            or self.box_scores_written
        )

    def summary(self) -> str:
        return (
            f"live sync {self.date_from}..{self.date_to}: "
            f"games +{self.games_created}/~{self.games_updated}, "
            f"season +{self.season_games_created}/~{self.season_games_updated}, "
            f"finals={self.finals}, boxes={self.box_scores_written}, "
            f"pending={self.boxes_pending}, errors={len(self.errors)}"
        )


def nba_today() -> date:
    """The NBA's current game date (US Eastern), independent of server TZ."""
    return datetime.now(EASTERN).date()


def season_start_year(day: date) -> int:
    """Season label (its start year) for a date, e.g. 2026-11 -> 2026."""
    return day.year if day.month >= 7 else day.year - 1


def season_label(day: date) -> str:
    """nba_api season string, e.g. ``"2026-27"``."""
    start = season_start_year(day)
    return f"{start}-{str(start + 1)[-2:]}"


def sync_live(
    session: Session,
    provider: DataProvider,
    *,
    today: date | None = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    box_batch: int = DEFAULT_BOX_BATCH,
    reconcile_season: bool = False,
) -> LiveSyncReport:
    """Refresh recent results and fill missing box scores.

    ``reconcile_season`` additionally reads the current season's league game log
    once. That is the self-healing path after the API has been offline for more
    than ``lookback_days``: one request catches every completed game, instead of
    one scoreboard request per missed date.
    """
    today = today or nba_today()
    start = today - timedelta(days=max(0, lookback_days))
    recent_end = today + timedelta(days=RECENT_FORWARD_DAYS)
    horizon_end = today + timedelta(days=max(RECENT_FORWARD_DAYS, horizon_days))

    report = LiveSyncReport(
        today=today.isoformat(),
        date_from=start.isoformat(),
        date_to=horizon_end.isoformat(),
    )
    writer = PostgresWriter(session)

    # The recent window is always refreshed: these are the dates whose status,
    # score, or schedule can still change.
    for offset in range((recent_end - start).days + 1):
        game_date = start + timedelta(days=offset)
        try:
            games = provider.get_scoreboard(game_date.isoformat())
        except Exception as exc:  # one unavailable date must not kill the pass
            report.errors.append(
                f"scoreboard {game_date.isoformat()}: "
                f"{exc.__class__.__name__}: {exc}"
            )
            continue
        summary = writer.upsert_games(games)
        report.games_created += summary.created
        report.games_updated += summary.updated

    # Extend the future schedule only where the database has no games yet, so a
    # normal pass costs zero extra requests once the horizon is populated.
    existing_dates = set(
        session.scalars(
            select(Game.game_date)
            .where(Game.game_date > recent_end, Game.game_date <= horizon_end)
            .distinct()
        ).all()
    )
    for offset in range(RECENT_FORWARD_DAYS + 1, (horizon_end - today).days + 1):
        game_date = today + timedelta(days=offset)
        if game_date in existing_dates:
            continue
        try:
            games = provider.get_scoreboard(game_date.isoformat())
        except Exception as exc:
            report.errors.append(
                f"scoreboard {game_date.isoformat()}: "
                f"{exc.__class__.__name__}: {exc}"
            )
            continue
        summary = writer.upsert_games(games)
        report.games_created += summary.created
        report.games_updated += summary.updated

    # Reconcile the season from the league log. Only games before today are
    # accepted: a live game can appear in the log with a partial score, and we
    # never want to mark that final. Today's results come from the scoreboard.
    if reconcile_season:
        try:
            season_games = provider.get_team_game_log(season_label(today))
        except Exception as exc:
            report.errors.append(
                f"season log {season_label(today)}: "
                f"{exc.__class__.__name__}: {exc}"
            )
        else:
            cutoff = today.isoformat()
            season_games = [g for g in season_games if g["game_date"] < cutoff]
            summary = writer.upsert_games(season_games)
            report.season_games_created += summary.created
            report.season_games_updated += summary.updated

    # Make new finals visible to the next query (and to readers) before the
    # slower per-game box-score fetches begin.
    session.commit()

    report.finals = int(
        session.scalar(
            select(func.count(Game.id)).where(
                Game.status == "final",
                Game.game_date >= start,
                Game.game_date <= recent_end,
            )
        )
        or 0
    )

    # Newest first: a stuck/unpublished old box score must not block this
    # week's games. The batch cap keeps one pass from hammering stats.nba.com.
    missing = session.scalars(
        select(Game)
        .where(
            Game.status == "final",
            Game.season >= season_start_year(today),
            ~exists().where(PlayerGameStat.game_id == Game.id),
        )
        .order_by(Game.game_date.desc(), Game.id.desc())
        .limit(max(1, box_batch))
    ).all()

    for game in missing:
        try:
            box = fetch_box_with_retry(provider, game.nba_game_id)
        except Exception as exc:
            report.errors.append(
                f"box score {game.nba_game_id}: {exc.__class__.__name__}: {exc}"
            )
            continue
        if not box["player_lines"]:
            # The game is final but the provider has not published the box yet.
            # It will be retried on the next pass.
            report.boxes_pending += 1
            continue
        writer.upsert_box_scores([box])
        report.box_scores_written += 1

    if report.box_scores_written:
        session.commit()

    return report
