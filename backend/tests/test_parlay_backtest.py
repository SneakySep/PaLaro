"""Tests for the point-in-time parlay calibration replay."""

from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime, time, timedelta

import numpy as np
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models import Game, PlayerGameStat, PropLine, Team
from app.services.parlay import ParlayLeg, ParlayRequest, price_context
from app.services.player_predictor import (
    clear_player_caches,
    default_prop_line,
    load_slate_context,
)
from data_pipeline.backtest.parlay import (
    BacktestConfig,
    LegOption,
    PlayerOption,
    SlatePool,
    calibration_metrics,
    run_backtest,
    sample_legs,
)
from data_pipeline.training.player_train import train_player_models

_BACKTEST_SEASON = 2025


def _add_team(session, nba_id: int, abbr: str) -> int:
    team = Team(
        nba_id=nba_id,
        name=f"Team {abbr}",
        abbr=abbr,
        city="City",
        conference=None,
    )
    session.add(team)
    session.flush()
    return team.id


def _seed_history(session, seasons=(2023, 2024, 2025), games: int = 6) -> None:
    """Two teams, eight players, and enough seasons for a train/val/test split."""
    alpha = _add_team(session, 1, "AAA")
    beta = _add_team(session, 2, "BBB")
    rosters = {alpha: [1, 2, 3, 4], beta: [5, 6, 7, 8]}
    game_number = 0
    for season in seasons:
        base = date(season, 10, 1)
        for index in range(games):
            game_number += 1
            home, away = (alpha, beta) if index % 2 == 0 else (beta, alpha)
            game = Game(
                nba_game_id=f"G{game_number}",
                season=season,
                game_date=base + timedelta(days=index * 2),
                status="final",
                home_team_id=home,
                away_team_id=away,
                home_points=100 + index,
                away_points=95 + index,
            )
            session.add(game)
            session.flush()
            for team, players in rosters.items():
                for slot, player_id in enumerate(players):
                    dnp = (index + slot + season) % 7 == 0
                    minutes = 0.0 if dnp else 18.0 + 4.0 * slot + float(index % 3)
                    points = 0.0 if dnp else 6.0 + 3.0 * slot + float(index % 5)
                    session.add(
                        PlayerGameStat(
                            game_id=game.id,
                            team_id=team,
                            player_name=f"Player {player_id}",
                            nba_player_id=player_id,
                            minutes=minutes,
                            points=points,
                            rebounds=0.0 if dnp else 2.0 + slot + 0.1 * index,
                            assists=0.0 if dnp else 1.0 + 0.5 * slot + 0.1 * index,
                            steals=0,
                            blocks=0,
                            turnovers=0 if dnp else 1,
                            personal_fouls=0 if dnp else 2,
                            fg_made=0 if dnp else 4,
                            fg_att=0 if dnp else 9,
                            fg3_made=0.0 if dnp else 1.0 + 0.2 * slot,
                            fg3_att=0 if dnp else 3,
                            ft_made=0 if dnp else 2,
                            ft_att=0 if dnp else 2,
                        )
                    )
    session.commit()


@pytest.fixture
def backtest_session(db_session, tmp_path, monkeypatch):
    _seed_history(db_session)
    artifact_dir = tmp_path / "backtest_artifacts"
    train_player_models(
        db_session,
        artifact_dir=str(artifact_dir),
        availability_params={"n_estimators": 20, "max_depth": 2},
        regressor_params={"n_estimators": 20, "max_depth": 2},
    )
    monkeypatch.setattr(settings, "player_model_dir", str(artifact_dir))
    clear_player_caches()
    try:
        yield db_session
    finally:
        clear_player_caches()


def test_calibration_metrics_are_well_formed() -> None:
    probabilities = [0.2] * 100 + [0.8] * 100
    outcomes = [True] * 20 + [False] * 80 + [True] * 80 + [False] * 20
    metrics = calibration_metrics(probabilities, outcomes)

    assert metrics.n == 200
    assert metrics.base_rate == pytest.approx(0.5)
    assert metrics.mean_prediction == pytest.approx(0.5)
    # Within each bin the forecast is constant, so Brier is p(1-p).
    assert metrics.brier == pytest.approx(0.16)
    assert metrics.brier_skill == pytest.approx(0.36)
    assert metrics.ece == pytest.approx(0.0, abs=1e-12)
    assert metrics.calibration_slope is not None
    assert len(metrics.bins) == 2


def test_calibration_metrics_ignore_empty_input() -> None:
    metrics = calibration_metrics([], [])
    assert metrics.n == 0
    assert metrics.brier_skill is None
    assert metrics.calibration_slope is None


def _pool() -> SlatePool:
    players: dict[int, PlayerOption] = {}
    by_game: dict[int, list[int]] = {}
    player_id = 1
    for game_id in (10, 11, 12):
        by_game[game_id] = []
        for _ in range(2):
            players[player_id] = PlayerOption(
                player_id=player_id,
                game_db_id=game_id,
                play_probability=0.9,
                legs={
                    stat: LegOption(stat=stat, line=10.5, over_probability=0.5)
                    for stat in ("points", "rebounds", "assists", "fg3_made", "pra")
                },
            )
            by_game[game_id].append(player_id)
            player_id += 1
    return SlatePool(date=date(2026, 1, 1), players=players, by_game=by_game)


def test_sampling_respects_each_composition() -> None:
    pool = _pool()
    rng = np.random.default_rng(5)

    same_player = sample_legs(pool, "same_player", 3, rng)
    assert same_player is not None
    assert len(same_player) == 3
    assert len({leg.player_id for leg in same_player}) == 1
    assert len({leg.stat for leg in same_player}) == 3

    same_game = sample_legs(pool, "same_game", 2, rng)
    assert same_game is not None
    assert len({leg.game_db_id for leg in same_game}) == 1
    assert len({leg.player_id for leg in same_game}) == 2

    cross_game = sample_legs(pool, "cross_game", 3, rng)
    assert cross_game is not None
    assert len({leg.game_db_id for leg in cross_game}) == 3
    assert len({leg.player_id for leg in cross_game}) == 3

    # A game only has two players, so a four-leg same-game parlay is impossible.
    assert sample_legs(pool, "same_game", 4, rng) is None


def test_run_backtest_reports_leg_and_joint_calibration(backtest_session) -> None:
    report = run_backtest(
        backtest_session,
        BacktestConfig(
            season=_BACKTEST_SEASON,
            leg_counts=(2, 3),
            samples_per_bucket=2,
            draws=800,
            seed=3,
        ),
    )

    assert report.dates == 6
    assert report.samples > 0
    assert report.skipped_games == []
    assert report.window["season"] == _BACKTEST_SEASON
    assert report.model_version

    for mode in ("conditional", "availability"):
        joint = {group.scope: group for group in report.joint[mode]}
        legs = {group.scope: group for group in report.legs[mode]}
        assert joint["overall"].metrics.n > 0
        assert joint["composition"].metrics.n > 0
        assert legs["overall"].metrics.n > 0
        assert legs["stat"].metrics.n > 0

    payload = json.dumps(report.to_dict())
    assert report.model_version in payload
    assert "legs" in payload and "joint" in payload


def _seed_book_lines(session) -> None:
    games = (
        session.execute(
            select(Game)
            .where(Game.season == _BACKTEST_SEASON)
            .order_by(Game.game_date)
        )
        .scalars()
        .all()
    )
    lines = (
        ("points", 15.5),
        ("rebounds", 5.5),
        ("assists", 3.5),
        ("fg3_made", 1.5),
        ("pra", 24.5),
    )
    for game in games:
        captured = datetime.combine(game.game_date, time(12, 0), tzinfo=UTC)
        for player_id in range(1, 9):
            for stat, line in lines:
                session.add(
                    PropLine(
                        game_id=game.id,
                        nba_player_id=player_id,
                        player_name=f"Player {player_id}",
                        stat=stat,
                        line=line,
                        over_price=3.0,
                        under_price=3.0,
                        sportsbook="Book A",
                        captured_at=captured,
                    )
                )
    session.commit()


def test_run_backtest_measures_book_line_roi(backtest_session) -> None:
    _seed_book_lines(backtest_session)

    report = run_backtest(
        backtest_session,
        BacktestConfig(
            season=_BACKTEST_SEASON,
            leg_counts=(2,),
            samples_per_bucket=3,
            draws=800,
            seed=3,
            use_book_lines=True,
            min_edge=-1.0,
        ),
    )

    assert report.dates == 6
    assert report.book_slates == 6
    assert report.book_skipped == []
    assert report.bookmakers == ["Book A"]
    assert report.book_quotes == 6 * 8 * 5
    # Every sampled parlay matched a stored line, and a generous price means
    # every one clears the edge filter.
    assert report.book_priced == report.samples
    overall = next(group for group in report.book if group.scope == "overall")
    assert overall.n == report.samples
    assert overall.wins <= overall.n
    assert overall.dnps <= overall.n
    assert overall.played == overall.n - overall.dnps
    assert overall.calibration.n == overall.n
    assert math.isfinite(overall.roi)
    # Two 3.00 legs combine to 9.00, i.e. an 11.1% implied probability.
    assert overall.mean_implied == pytest.approx(1.0 / 9.0)

    payload = json.dumps(report.to_dict())
    assert "book_priced" in payload


def test_price_context_prices_a_historical_slate(backtest_session) -> None:
    context = load_slate_context(
        backtest_session,
        date(2025, 10, 5),
        status="final",
        use_cache=False,
    )
    assert context.games
    player_id = next(iter(context.player_rows))
    index = context.player_rows[player_id]
    projection = float(context.predictions["points"][index])
    line = default_prop_line(projection)

    priced = price_context(
        context,
        ParlayRequest(
            legs=[
                ParlayLeg(
                    player_id=player_id,
                    stat="points",
                    line=line,
                    direction="over",
                )
            ],
            draws=2_000,
        ),
    )

    assert priced.n_legs == 1
    assert 0.0 <= priced.joint_probability <= 1.0
    assert priced.legs[0].line == line
    assert priced.date == "2025-10-05"
