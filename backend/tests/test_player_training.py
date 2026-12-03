"""Tests for the player-prop artifact and training orchestrator."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from app.models import Game, PlayerGameStat, Team
from data_pipeline.features.player_build import build_player_dataset
from data_pipeline.features.player_schemas import PROP_STATS
from data_pipeline.training.player_model import (
    PropModelArtifact,
    _cdf_from_quantiles,
    model_is_ready,
)
from data_pipeline.training.player_train import train_player_models


def _toy_artifact() -> PropModelArtifact:
    """A metadata-only bundle: enough to exercise pricing and simulation."""
    levels = [0.1, 0.5, 0.9]
    quantiles = {
        stat: {
            "all": [-2.0, 0.0, 2.0],
            "20_28": [-2.0, 0.0, 2.0],
        }
        for stat in PROP_STATS
    }
    return PropModelArtifact(
        availability=None,  # type: ignore[arg-type]
        minutes=None,  # type: ignore[arg-type]
        stat_models={},
        feature_columns=[],
        version="test",
        quantile_levels=levels,
        residual_quantiles=quantiles,
        correlation_stats=["points", "rebounds", "assists", "fg3_made"],
        correlation_matrix=[
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
    )


def test_quantile_cdf_interpolates_and_clamps() -> None:
    levels = [0.1, 0.5, 0.9]
    values = [-2.0, 0.0, 2.0]
    assert _cdf_from_quantiles(-3.0, values, levels) == 0.0
    assert _cdf_from_quantiles(-2.0, values, levels) == pytest.approx(0.1)
    assert _cdf_from_quantiles(0.0, values, levels) == pytest.approx(0.5)
    assert _cdf_from_quantiles(1.0, values, levels) == pytest.approx(0.7)
    assert _cdf_from_quantiles(3.0, values, levels) == 1.0


def test_over_probability_and_availability_adjustment() -> None:
    artifact = _toy_artifact()
    # threshold = line - projection = 10.5 - 10 = 0.5 -> CDF 0.6 -> over 0.4
    assert artifact.over_probability("points", 10.0, 10.5, 25) == pytest.approx(
        0.4
    )
    # Counting a DNP as an automatic under scales the conditional price.
    assert artifact.over_probability(
        "points", 10.0, 10.5, 25, play_probability=0.8, include_availability=True
    ) == pytest.approx(0.32)
    # Without the flag the availability number is ignored.
    assert artifact.over_probability(
        "points", 10.0, 10.5, 25, play_probability=0.1
    ) == pytest.approx(0.4)


def test_residual_bucket_falls_back_to_all() -> None:
    artifact = _toy_artifact()
    # The toy bundle has no 34+ bucket; the "all" distribution is used.
    assert artifact.residual_cdf("points", 1.0, "34_plus") == pytest.approx(0.7)


def test_simulation_is_coherent_and_seeded() -> None:
    artifact = _toy_artifact()
    means = {
        1: {"points": 20.0, "rebounds": 5.0, "assists": 3.0, "fg3_made": 2.0},
        2: {"points": 10.0, "rebounds": 8.0, "assists": 1.0, "fg3_made": 0.0},
    }
    minutes = {1: 30.0, 2: 15.0}
    first = artifact.simulate(means, minutes, draws=500, seed=11)
    second = artifact.simulate(means, minutes, draws=500, seed=11)

    for player, markets in first.items():
        assert set(markets) == {
            "points",
            "rebounds",
            "assists",
            "fg3_made",
            "pra",
        }
        assert len(markets["points"]) == 500
        assert np.all(markets["pra"] == pytest.approx(
            markets["points"] + markets["rebounds"] + markets["assists"]
        ))
        assert np.all(markets["points"] >= 0)
        for stat in markets:
            assert np.array_equal(markets[stat], second[player][stat])

    # With no availability flag every simulated player appeared.
    assert np.all(first[1]["points"] > 0)
    assert np.all(first[2]["rebounds"] > 0)


def test_simulation_can_mark_dnp_as_zero() -> None:
    artifact = _toy_artifact()
    means = {1: {"points": 20.0, "rebounds": 5.0, "assists": 3.0, "fg3_made": 2.0}}
    markets = artifact.simulate(
        means,
        {1: 30.0},
        {1: 0.0},
        draws=100,
        include_availability=True,
        seed=3,
    )
    assert np.all(markets[1]["points"] == 0)
    assert np.all(markets[1]["pra"] == 0)


def test_artifact_load_missing_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError, match="train_players"):
        PropModelArtifact.load(tmp_path / "absent")
    assert not model_is_ready(tmp_path / "absent")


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


def _seed_history(db_session, seasons=(2022, 2023, 2024, 2025), games: int = 8):
    a = _add_team(db_session, 1, "AAA")
    b = _add_team(db_session, 2, "BBB")
    rosters = {a: [1, 2, 3, 4], b: [5, 6, 7, 8]}
    game_number = 0
    for season in seasons:
        base = date(season, 10, 1)
        for index in range(games):
            game_number += 1
            home, away = (a, b) if index % 2 == 0 else (b, a)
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
            db_session.add(game)
            db_session.flush()
            for team, players in rosters.items():
                for slot, player_id in enumerate(players):
                    # Rotate a few DNPs through the roster so the availability
                    # model has both classes in every season.
                    dnp = (index + slot + season) % 9 == 0
                    minutes = 0.0 if dnp else 18.0 + 4.0 * slot + float(index % 3)
                    points = 0.0 if dnp else 6.0 + 3.0 * slot + float(index % 5)
                    db_session.add(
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
    db_session.commit()
    return a, b


def test_train_player_models_end_to_end(db_session, tmp_path) -> None:
    _seed_history(db_session)
    artifact_dir = tmp_path / "player_artifacts"
    report = train_player_models(
        db_session,
        artifact_dir=str(artifact_dir),
        availability_params={"n_estimators": 30, "max_depth": 2},
        regressor_params={"n_estimators": 30, "max_depth": 2},
    )

    assert report.train_seasons == [2022, 2023]
    assert report.validation_season == 2024
    assert report.test_season == 2025
    assert report.n_train > 0 and report.n_validation > 0 and report.n_test > 0
    assert report.refit_seasons == [2022, 2023, 2024, 2025]
    assert report.n_refit > report.n_train
    assert report.trained_through
    assert set(report.stats) == set(PROP_STATS)
    for metrics in (report.minutes, *report.stats.values()):
        assert np.isfinite(metrics["test"]["mae"])
    assert 0 <= report.availability["test"]["brier"] <= 1
    assert set(report.over_under) == set(PROP_STATS)

    assert model_is_ready(artifact_dir)
    loaded = PropModelArtifact.load(artifact_dir)
    assert loaded.version == report.version
    assert loaded.feature_columns
    assert loaded.quantile_levels
    assert loaded.trained_through == report.trained_through
    assert loaded.refit_seasons == report.refit_seasons
    assert set(loaded.residual_quantiles) == set(PROP_STATS)
    assert np.asarray(loaded.correlation_matrix).shape == (4, 4)
    assert report.artifact_dir == str(artifact_dir)

    frame = loaded.matrix(build_player_dataset(db_session).df.tail(5))
    predictions = loaded.predict_all(frame)
    assert set(predictions) == {"availability", "minutes", *PROP_STATS}
    assert all(len(values) == 5 for values in predictions.values())


def test_train_player_models_empty_data_raises(db_session, tmp_path) -> None:
    with pytest.raises(ValueError, match="no player rows"):
        train_player_models(
            db_session,
            artifact_dir=str(tmp_path / "none"),
            save=False,
        )
