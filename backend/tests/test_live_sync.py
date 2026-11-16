"""Tests for the incremental live sync (scoreboards + missing box scores)."""

from __future__ import annotations

from datetime import date

from app.models import Game, PlayerGameStat
from app.services.player_predictor import _final_signature
from data_pipeline.jobs.live_sync import sync_live
from data_pipeline.store.postgres_writer import PostgresWriter

TEAM_A = {
    "nba_id": 1610612738,
    "name": "Boston Celtics",
    "abbr": "BOS",
    "city": "Boston",
    "conference": "East",
    "division": "Atlantic",
}

TEAM_B = {
    "nba_id": 1610612752,
    "name": "New York Knicks",
    "abbr": "NYK",
    "city": "New York",
    "conference": "East",
    "division": "Atlantic",
}

GAME_ID = "0022600300"
GAME = {
    "nba_game_id": GAME_ID,
    "season": 2026,
    "game_date": "2026-11-15",
    "status": "final",
    "home_abbr": "BOS",
    "away_abbr": "NYK",
    "home_points": 118,
    "away_points": 110,
}

BOX = {
    "nba_game_id": GAME_ID,
    "player_lines": [
        {
            "nba_game_id": GAME_ID,
            "team_abbr": "BOS",
            "player_name": "Jayson Tatum",
            "nba_player_id": 1628369,
            "minutes": 36.5,
            "points": 30,
            "rebounds": 8,
            "assists": 4,
            "steals": 1,
            "blocks": 0,
            "turnovers": 2,
            "personal_fouls": 3,
            "fg_made": 11,
            "fg_att": 20,
            "fg3_made": 4,
            "fg3_att": 8,
            "ft_made": 4,
            "ft_att": 5,
        }
    ],
}


class FakeProvider:
    """Minimal DataProvider stub with call recording."""

    def __init__(self, *, scoreboards=None, season_games=None, boxes=None):
        self.scoreboards = scoreboards or {}
        self.season_games = season_games or []
        self.boxes = boxes or {}
        self.scoreboard_calls: list[str] = []
        self.box_calls: list[str] = []
        self.season_calls: list[str] = []

    def get_scoreboard(self, game_date: str):
        self.scoreboard_calls.append(game_date)
        return self.scoreboards.get(game_date, [])

    def get_team_game_log(self, season: str):
        self.season_calls.append(season)
        return self.season_games

    def get_box_score(self, game_id: str):
        self.box_calls.append(game_id)
        return self.boxes.get(
            game_id, {"nba_game_id": game_id, "player_lines": []}
        )


def _seed_teams(session) -> None:
    writer = PostgresWriter(session)
    writer.upsert_teams([TEAM_A, TEAM_B])
    session.commit()


def test_sync_finalizes_game_and_fetches_box(db_session) -> None:
    _seed_teams(db_session)
    provider = FakeProvider(
        scoreboards={"2026-11-15": [GAME]},
        boxes={GAME_ID: BOX},
    )

    report = sync_live(
        db_session,
        provider,
        today=date(2026, 11, 16),
        lookback_days=2,
        horizon_days=3,
    )

    game = db_session.query(Game).filter_by(nba_game_id=GAME_ID).one()
    assert game.status == "final"
    assert game.home_points == 118
    assert db_session.query(PlayerGameStat).count() == 1
    assert report.games_created == 1
    assert report.finals == 1
    assert report.box_scores_written == 1
    assert report.boxes_pending == 0
    assert report.changed
    assert provider.box_calls == [GAME_ID]


def test_pending_box_is_retried_and_invalidates_dataset_key(db_session) -> None:
    _seed_teams(db_session)
    provider = FakeProvider(scoreboards={"2026-11-15": [GAME]})

    first = sync_live(
        db_session,
        provider,
        today=date(2026, 11, 16),
        lookback_days=2,
        horizon_days=3,
    )

    assert first.boxes_pending == 1
    assert first.box_scores_written == 0
    assert db_session.query(PlayerGameStat).count() == 0
    signature_without_box = _final_signature(db_session)

    provider.boxes[GAME_ID] = BOX
    second = sync_live(
        db_session,
        provider,
        today=date(2026, 11, 16),
        lookback_days=2,
        horizon_days=3,
    )

    assert second.box_scores_written == 1
    assert db_session.query(PlayerGameStat).count() == 1
    assert _final_signature(db_session) != signature_without_box


def test_stale_scoreboard_does_not_regress_a_final_game(db_session) -> None:
    _seed_teams(db_session)
    provider = FakeProvider(
        scoreboards={"2026-11-15": [GAME]},
        boxes={GAME_ID: BOX},
    )
    sync_live(
        db_session,
        provider,
        today=date(2026, 11, 16),
        lookback_days=2,
        horizon_days=3,
    )

    stale = dict(GAME, status="scheduled", home_points=None, away_points=None)
    provider.scoreboards["2026-11-15"] = [stale]
    sync_live(
        db_session,
        provider,
        today=date(2026, 11, 16),
        lookback_days=2,
        horizon_days=3,
    )

    game = db_session.query(Game).filter_by(nba_game_id=GAME_ID).one()
    assert game.status == "final"
    assert game.home_points == 118
    assert game.away_points == 110


def test_reconcile_season_adds_old_games_but_not_todays(db_session) -> None:
    _seed_teams(db_session)
    old_game = dict(
        GAME,
        nba_game_id="0022600010",
        game_date="2026-11-01",
    )
    todays_game = dict(
        GAME,
        nba_game_id="0022600011",
        game_date="2026-11-16",
    )
    provider = FakeProvider(season_games=[old_game, todays_game])

    report = sync_live(
        db_session,
        provider,
        today=date(2026, 11, 16),
        lookback_days=2,
        horizon_days=2,
        reconcile_season=True,
    )

    assert provider.season_calls == ["2026-27"]
    assert report.season_games_created == 1
    assert (
        db_session.query(Game).filter_by(nba_game_id="0022600010").count() == 1
    )
    # Today's league-log row is ignored; the scoreboard is authoritative for a
    # date that can still contain a live game.
    assert (
        db_session.query(Game).filter_by(nba_game_id="0022600011").count() == 0
    )


def test_scheduled_future_slate_is_created(db_session) -> None:
    _seed_teams(db_session)
    scheduled = dict(
        GAME,
        nba_game_id="0022600400",
        game_date="2026-11-18",
        status="scheduled",
        home_points=None,
        away_points=None,
    )
    provider = FakeProvider(scoreboards={"2026-11-18": [scheduled]})

    report = sync_live(
        db_session,
        provider,
        today=date(2026, 11, 16),
        lookback_days=2,
        horizon_days=3,
    )

    game = db_session.query(Game).filter_by(nba_game_id="0022600400").one()
    assert game.status == "scheduled"
    assert game.home_points is None
    assert report.games_created == 1
    assert "2026-11-18" in provider.scoreboard_calls
