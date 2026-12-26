"""Tests for team-market predictions, artifact caching, and win-prob unification."""

from __future__ import annotations

import os
from datetime import date, timedelta
from statistics import NormalDist

import numpy as np
import pytest

from app.core.config import settings
from app.models import Game, Team
from app.services import market_predictor as market_mod
from app.services import predictor as predictor_mod
from app.services import upcoming as upcoming_mod
from app.services.market_predictor import (
    MarketModelNotReadyError,
    build_game_markets,
    get_market_artifact,
    reset_market_artifact_cache,
)
from app.services.upcoming import upcoming_predictions
from app.services.win_probability import blend_win_probability
from data_pipeline.features.schemas import FEATURE_COLUMNS
from data_pipeline.training.market_model import TeamMarketArtifact


class _FakeRegressor:
    def __init__(self, value: float) -> None:
        self.value = value
        self.frames = []

    def predict(self, frame):
        self.frames.append(frame.copy())
        return np.full(len(frame), self.value, dtype=float)


class _StubWinModel:
    def predict_proba(self, frame):
        return np.array([[0.25, 0.75]])


def _win_artifact(window: int = 5):
    return type(
        "StubArtifact",
        (),
        {
            "model": _StubWinModel(),
            "feature_columns": list(FEATURE_COLUMNS),
            "version": "win-test",
            "metrics": {},
            "window": window,
            "calibrate_probability": staticmethod(lambda probability: probability),
        },
    )()


def _market_artifact(
    margin: float = 4.0, total: float = 220.0, *, window: int = 5
) -> TeamMarketArtifact:
    return TeamMarketArtifact(
        margin_model=_FakeRegressor(margin),  # type: ignore[arg-type]
        total_model=_FakeRegressor(total),  # type: ignore[arg-type]
        feature_columns=list(FEATURE_COLUMNS),
        version="market-test",
        metrics={},
        margin_residual_std=12.0,
        total_residual_std=18.0,
        trained_through="2023-10-06",
        window=window,
    )


def _add_team(session, abbr: str, nba_id: int) -> int:
    team = Team(
        nba_id=nba_id, name=f"Team {abbr}", abbr=abbr, city="City", conference=None
    )
    session.add(team)
    session.flush()
    return team.id


def _seed_history_and_slate(session) -> tuple[int, Game]:
    """Six finals for AAA/BBB (ending 2023-10-06) plus one scheduled game."""
    home_id = _add_team(session, "AAA", 1)
    away_id = _add_team(session, "BBB", 2)
    base = date(2023, 10, 1)
    for k in range(6):
        a_home = k % 2 == 0
        home, away = (home_id, away_id) if a_home else (away_id, home_id)
        home_pts, away_pts = (100, 90) if a_home else (95, 105)
        session.add(
            Game(
                nba_game_id=f"G{k}",
                season=2023,
                game_date=base + timedelta(days=k),
                status="final",
                home_team_id=home,
                away_team_id=away,
                home_points=home_pts,
                away_points=away_pts,
            )
        )
    game = Game(
        nba_game_id="G6",
        season=2023,
        game_date=date(2023, 10, 8),
        status="scheduled",
        home_team_id=home_id,
        away_team_id=away_id,
    )
    session.add(game)
    session.commit()
    return home_id, game


def test_upcoming_card_matches_market_moneyline_probability(
    db_session, monkeypatch
) -> None:
    _seed_history_and_slate(db_session)
    win_artifact = _win_artifact()
    market_artifact = _market_artifact()
    monkeypatch.setattr(predictor_mod, "get_artifact", lambda: win_artifact)
    monkeypatch.setattr(upcoming_mod, "get_artifact", lambda: win_artifact)
    monkeypatch.setattr(
        upcoming_mod, "_market_artifact_or_none", lambda: market_artifact
    )
    monkeypatch.setattr(market_mod, "get_market_artifact", lambda: market_artifact)

    card = upcoming_predictions(db_session, days=7, today=date(2023, 10, 7))
    assert len(card) == 1
    game = db_session.query(Game).filter_by(nba_game_id="G6").one()
    markets = build_game_markets(db_session, game)
    assert markets is not None

    expected_prob, expected_margin = blend_win_probability(0.75, 4.0, 12.0)
    assert card[0].home_win_prob == pytest.approx(round(expected_prob, 4))
    moneyline = markets["groups"][0]
    assert moneyline["sides"][0]["model_probability"] == pytest.approx(
        card[0].home_win_prob
    )
    assert moneyline["sides"][1]["model_probability"] == pytest.approx(
        round(1.0 - expected_prob, 4), abs=1e-4
    )
    assert markets["margin"] == pytest.approx(round(expected_margin, 2))
    # The spread is centred on the same effective margin as the moneyline.
    spread = markets["groups"][1]
    assert spread["model_line"] == pytest.approx(round(-expected_margin, 2))
    # Unified probability differs from both raw inputs on this disagreement.
    margin_only = float(NormalDist().cdf(4.0 / 12.0))
    assert abs(card[0].home_win_prob - 0.75) > 1e-3
    assert abs(card[0].home_win_prob - margin_only) > 1e-3


def test_build_game_markets_uses_market_artifact_window(
    db_session, monkeypatch
) -> None:
    _seed_history_and_slate(db_session)
    market_artifact = _market_artifact(window=3)
    monkeypatch.setattr(market_mod, "get_market_artifact", lambda: market_artifact)
    monkeypatch.setattr(market_mod, "_classifier_win_probability", lambda *_: 0.6)
    game = db_session.query(Game).filter_by(nba_game_id="G6").one()

    markets = build_game_markets(db_session, game)
    assert markets is not None
    frame = market_artifact.margin_model.frames[0]
    # AAA's lagged 3-game scoring average (see test_upcoming seed math).
    assert frame.iloc[0]["home_roll_pts_for"] == pytest.approx(305.0 / 3.0)


def test_market_moneyline_falls_back_to_margin_distribution(
    db_session, monkeypatch
) -> None:
    _seed_history_and_slate(db_session)
    market_artifact = _market_artifact()
    monkeypatch.setattr(market_mod, "get_market_artifact", lambda: market_artifact)
    monkeypatch.setattr(market_mod, "_classifier_win_probability", lambda *_: None)
    game = db_session.query(Game).filter_by(nba_game_id="G6").one()

    markets = build_game_markets(db_session, game)
    assert markets is not None
    expected, _ = blend_win_probability(None, 4.0, 12.0)
    assert markets["groups"][0]["sides"][0]["model_probability"] == pytest.approx(
        round(expected, 4)
    )


def test_get_market_artifact_reloads_when_any_file_changes(
    tmp_path, monkeypatch
) -> None:
    directory = tmp_path / "team_markets"
    directory.mkdir()
    for name in ("artifact.json", "margin.ubj", "total.ubj"):
        (directory / name).write_text("v1", encoding="utf-8")
    monkeypatch.setattr(settings, "team_market_model_dir", str(directory))

    calls: list[str] = []

    def fake_load(cls, directory_arg):
        calls.append(str(directory_arg))
        version = (directory / "artifact.json").read_text(encoding="utf-8")
        return type("FakeMarketArtifact", (), {"version": version})()

    reset_market_artifact_cache()
    try:
        monkeypatch.setattr(TeamMarketArtifact, "load", classmethod(fake_load))
        first = get_market_artifact()
        again = get_market_artifact()
        assert first is again
        assert len(calls) == 1

        # Rewriting the metadata alone must invalidate the cache.
        (directory / "artifact.json").write_text("v2", encoding="utf-8")
        second = get_market_artifact()
        assert second.version == "v2"
        assert len(calls) == 2

        # Touching either model file must invalidate it too.
        stat = (directory / "margin.ubj").stat()
        os.utime(
            directory / "margin.ubj",
            ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000),
        )
        third = get_market_artifact()
        assert third.version == "v2"
        assert len(calls) == 3

        stat = (directory / "total.ubj").stat()
        os.utime(
            directory / "total.ubj",
            ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000),
        )
        fourth = get_market_artifact()
        assert fourth.version == "v2"
        assert len(calls) == 4

        (directory / "total.ubj").unlink()
        with pytest.raises(MarketModelNotReadyError):
            get_market_artifact()
    finally:
        reset_market_artifact_cache()
