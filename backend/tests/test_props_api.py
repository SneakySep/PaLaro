"""API tests for the player-prop slate and parlay endpoints.

The prop routes are only meaningful when a trained bundle exists, so the fixture
seeds a small multi-season history, trains a real (tiny) artifact, and points
the service at it. That keeps the tests honest: they exercise the same feature
builder, model artifact, and simulation path the production routes use.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.db.session import get_db
from app.main import create_app
from app.models import Game, PlayerGameStat, PropLine, Team
from app.services.player_predictor import clear_player_caches
from data_pipeline.features.player_schemas import PROP_STATS
from data_pipeline.training.player_train import train_player_models
from tests.conftest import install_test_auth

SCHEDULED_DATE = date(2025, 10, 20)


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


def _seed_history(session, seasons=(2023, 2024, 2025), games: int = 5) -> None:
    """Two teams, eight players, and one scheduled game after the last final."""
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
                    # Rotate DNPs through the roster so the availability model
                    # sees both classes in every season.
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
    session.add(
        Game(
            nba_game_id="S1",
            season=2025,
            game_date=SCHEDULED_DATE,
            status="scheduled",
            home_team_id=alpha,
            away_team_id=beta,
            home_points=None,
            away_points=None,
        )
    )
    session.commit()


@pytest.fixture
def trained_client(db_session, tmp_path, monkeypatch):
    """A client backed by a real, freshly trained prop bundle."""
    _seed_history(db_session)
    artifact_dir = tmp_path / "player_artifacts"
    report = train_player_models(
        db_session,
        artifact_dir=str(artifact_dir),
        availability_params={"n_estimators": 20, "max_depth": 2},
        regressor_params={"n_estimators": 20, "max_depth": 2},
    )
    monkeypatch.setattr(settings, "player_model_dir", str(artifact_dir))
    clear_player_caches()
    app = create_app()
    install_test_auth(app)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as client:
        yield client, report
    app.dependency_overrides.clear()
    clear_player_caches()


def _slate(client: TestClient) -> dict:
    response = client.get("/api/v1/props", params={"date": SCHEDULED_DATE.isoformat()})
    assert response.status_code == 200, response.text
    return response.json()


def _parlay(client: TestClient, legs: list[dict], **overrides):
    payload = {
        "legs": legs,
        "date": SCHEDULED_DATE.isoformat(),
        "draws": 5_000,
        **overrides,
    }
    return client.post("/api/v1/parlay", json=payload)


def test_props_dates_and_slate_contract(trained_client) -> None:
    client, report = trained_client

    dates = client.get("/api/v1/props/dates")
    assert dates.status_code == 200
    assert dates.json()["dates"] == [
        {"date": SCHEDULED_DATE.isoformat(), "games": 1}
    ]

    body = _slate(client)
    assert body["date"] == SCHEDULED_DATE.isoformat()
    assert body["model_version"] == report.version
    assert body["generated_at"]
    assert len(body["games"]) == 1

    game = body["games"][0]
    assert game["game_id"] == "S1"
    assert (game["home_team"], game["away_team"]) == ("AAA", "BBB")
    assert game["home_name"] == "Team AAA"
    # Every player who appeared for either team in the trailing window is a
    # candidate, not just the eight who played the last game.
    assert len(game["players"]) == 8
    assert {player["team"] for player in game["players"]} == {"AAA", "BBB"}

    for player in game["players"]:
        assert player["opponent"] in {"AAA", "BBB"}
        assert player["opponent"] != player["team"]
        assert 0.0 <= player["play_probability"] <= 1.0
        assert player["projected_minutes"] >= 0.0
        assert set(player["markets"]) == set(PROP_STATS)

        for market in player["markets"].values():
            assert market["stat"] in PROP_STATS
            assert market["label"]
            assert market["projection"] >= 0.0
            assert len(market["lines"]) == 5
            assert market["line"] in {line["line"] for line in market["lines"]}
            for line in market["lines"]:
                assert line["line"] > 0
                assert line["line"] * 2 == round(line["line"] * 2)
                assert 0.0 <= line["over_probability"] <= 1.0
                assert line["over_probability"] + line["under_probability"] == (
                    pytest.approx(1.0, abs=0.002)
                )
            # A DNP loses either side, so the two availability-adjusted prices
            # sum to the play probability rather than to 1.
            assert (
                market["over_probability_with_availability"]
                + market["under_probability_with_availability"]
            ) == pytest.approx(player["play_probability"], abs=0.002)

    # The default date is the next scheduled slate, and the game filter is exact.
    default_body = client.get("/api/v1/props").json()
    assert default_body["date"] == SCHEDULED_DATE.isoformat()
    filtered = client.get(
        "/api/v1/props",
        params={"date": SCHEDULED_DATE.isoformat(), "game_id": "S1"},
    )
    assert filtered.status_code == 200
    assert len(filtered.json()["games"]) == 1
    empty = client.get(
        "/api/v1/props",
        params={"date": SCHEDULED_DATE.isoformat(), "game_id": "missing"},
    )
    assert empty.status_code == 200
    assert empty.json()["games"] == []

    missing = client.get("/api/v1/props", params={"date": "2030-01-01"})
    assert missing.status_code == 404


def test_props_health_reports_artifact_version(trained_client) -> None:
    client, report = trained_client
    response = client.get("/api/v1/props/health")
    assert response.status_code == 200
    body = response.json()
    assert body["model_ready"] is True
    assert body["model_version"] == report.version


def test_props_return_503_without_artifacts(
    db_session, tmp_path, monkeypatch
) -> None:
    _seed_history(db_session)
    monkeypatch.setattr(settings, "player_model_dir", str(tmp_path / "absent"))
    clear_player_caches()
    app = create_app()
    install_test_auth(app)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/props", params={"date": SCHEDULED_DATE.isoformat()}
        )
        assert response.status_code == 503
        assert "train_players" in response.json()["detail"]

        health = client.get("/api/v1/props/health")
        assert health.status_code == 200
        assert health.json()["model_ready"] is False
    app.dependency_overrides.clear()
    clear_player_caches()


def test_parlay_prices_legs_and_ev(trained_client) -> None:
    client, _ = trained_client
    game = _slate(client)["games"][0]
    first, second = game["players"][0], game["players"][1]
    legs = [
        {
            "player_id": first["player_id"],
            "stat": "points",
            "line": first["markets"]["points"]["line"],
            "direction": "over",
        },
        {
            "player_id": second["player_id"],
            "stat": "pra",
            "line": second["markets"]["pra"]["line"],
            "direction": "over",
        },
    ]

    response = _parlay(client, legs, book_odds=2.5)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["n_legs"] == 2
    assert body["draws"] == 5_000
    assert body["include_availability"] is False
    assert body["legs"][0]["player_name"]
    assert body["legs"][0]["conditional_probability"] == pytest.approx(
        body["legs"][0]["probability"], abs=1e-6
    )
    assert 0.0 < body["joint_probability"] < 1.0
    assert body["fair_decimal_odds"] == pytest.approx(
        1.0 / body["joint_probability"], rel=0.01
    )
    assert body["expected_value"] == pytest.approx(
        body["joint_probability"] * 2.5 - 1.0, abs=1e-3
    )
    assert body["kelly_fraction"] >= 0.0
    assert body["kelly_fraction"] == pytest.approx(
        max(0.0, (body["joint_probability"] * 2.5 - 1.0) / 1.5), abs=1e-3
    )

    # A book price that is worse than fair must produce a negative EV and no
    # recommended stake, rather than a negative Kelly fraction.
    poor = _parlay(client, legs, book_odds=1.01).json()
    assert poor["expected_value"] < 0
    assert poor["kelly_fraction"] == 0.0


def test_props_and_parlay_use_sportsbook_lines(trained_client, db_session) -> None:
    client, _ = trained_client
    game = db_session.execute(
        select(Game).where(Game.nba_game_id == "S1")
    ).scalar_one()
    captured = datetime(2025, 10, 20, 12, 0, tzinfo=UTC)
    for player_id, stat, line, over, under in (
        (1, "points", 20.5, 1.87, 1.95),
        (2, "points", 15.5, 2.10, 1.75),
    ):
        db_session.add(
            PropLine(
                game_id=game.id,
                nba_player_id=player_id,
                player_name=f"Player {player_id}",
                stat=stat,
                line=line,
                over_price=over,
                under_price=under,
                sportsbook="DraftKings",
                captured_at=captured,
            )
        )
    db_session.commit()

    players = {player["player_id"]: player for player in _slate(client)["games"][0]["players"]}
    market = players[1]["markets"]["points"]
    assert market["line_source"] == "book"
    assert market["line"] == 20.5
    assert market["book_line"] == 20.5
    assert market["book_over_price"] == 1.87
    assert market["book_under_price"] == 1.95
    assert market["bookmaker"] == "DraftKings"
    assert market["book_updated_at"] is not None
    # The alternative-line grid is anchored at the real line.
    assert [line["line"] for line in market["lines"]] == [
        18.5,
        19.5,
        20.5,
        21.5,
        22.5,
    ]
    # A market the book did not price keeps the synthesized model line.
    assert players[1]["markets"]["rebounds"]["line_source"] == "model"
    assert players[1]["markets"]["rebounds"]["book_line"] is None

    legs = [
        {"player_id": 1, "stat": "points", "line": 20.5, "direction": "over"},
        {"player_id": 2, "stat": "points", "line": 15.5, "direction": "over"},
    ]
    priced = _parlay(client, legs).json()
    assert priced["book_odds_source"] == "market"
    assert priced["bookmaker"] == "DraftKings"
    assert priced["book_odds"] == pytest.approx(3.927)
    assert priced["legs"][0]["book_price"] == 1.87
    assert priced["legs"][1]["book_price"] == 2.10
    assert priced["expected_value"] == pytest.approx(
        priced["joint_probability"] * 3.927 - 1.0, abs=1e-3
    )

    # A manual price overrides the product of the leg prices.
    manual = _parlay(client, legs, book_odds=5.0).json()
    assert manual["book_odds_source"] == "manual"
    assert manual["book_odds"] == 5.0
    assert manual["bookmaker"] is None


def test_parlay_availability_overlay_is_dnp_as_loss(trained_client) -> None:
    client, _ = trained_client
    game = _slate(client)["games"][0]
    first = game["players"][0]
    under = {
        "player_id": first["player_id"],
        "stat": "points",
        "line": first["markets"]["points"]["line"],
        "direction": "under",
    }

    conditional = _parlay(client, [under]).json()
    overlay = _parlay(client, [under], include_availability=True).json()

    assert overlay["include_availability"] is True
    # A DNP loses an under too, so the overlay scales (rather than complements)
    # both sides by the same play probability.
    assert overlay["legs"][0]["probability"] == pytest.approx(
        overlay["legs"][0]["play_probability"]
        * overlay["legs"][0]["conditional_probability"],
        abs=0.001,
    )
    assert overlay["joint_probability"] == pytest.approx(
        conditional["joint_probability"] * overlay["legs"][0]["play_probability"],
        abs=0.002,
    )

    # With two players, every leg's player has to appear.
    second = game["players"][1]
    legs = [
        {
            "player_id": first["player_id"],
            "stat": "points",
            "line": first["markets"]["points"]["line"],
            "direction": "over",
        },
        {
            "player_id": second["player_id"],
            "stat": "rebounds",
            "line": second["markets"]["rebounds"]["line"],
            "direction": "under",
        },
    ]
    base = _parlay(client, legs).json()
    adjusted = _parlay(client, legs, include_availability=True).json()
    factor = (
        adjusted["legs"][0]["play_probability"]
        * adjusted["legs"][1]["play_probability"]
    )
    assert adjusted["joint_probability"] == pytest.approx(
        base["joint_probability"] * factor, abs=0.003
    )


def test_parlay_same_player_legs_are_correlated(trained_client) -> None:
    client, _ = trained_client
    first = _slate(client)["games"][0]["players"][0]
    legs = [
        {
            "player_id": first["player_id"],
            "stat": "points",
            "line": first["markets"]["points"]["line"],
            "direction": "over",
        },
        {
            "player_id": first["player_id"],
            "stat": "pra",
            "line": first["markets"]["pra"]["line"],
            "direction": "over",
        },
    ]
    body = _parlay(client, legs, draws=20_000).json()
    independent = (
        body["legs"][0]["probability"] * body["legs"][1]["probability"]
    )
    # PRA contains points, so the copula must preserve a strong positive
    # dependence instead of treating the legs as independent.
    assert body["joint_probability"] > independent


def test_parlay_rejects_duplicate_and_invalid_legs(trained_client) -> None:
    client, _ = trained_client
    game = _slate(client)["games"][0]
    first = game["players"][0]
    line = first["markets"]["points"]["line"]
    valid = {
        "player_id": first["player_id"],
        "stat": "points",
        "line": line,
        "direction": "over",
    }

    duplicate = _parlay(client, [valid, dict(valid, line=line + 1.0)])
    assert duplicate.status_code == 400
    assert "duplicate" in duplicate.json()["detail"]

    unknown = _parlay(
        client, [dict(valid, player_id=999_999, line=line)]
    )
    assert unknown.status_code == 400
    assert "not on the" in unknown.json()["detail"]

    bad_stat = _parlay(client, [dict(valid, stat="turnovers")])
    assert bad_stat.status_code == 422

    whole_line = client.post(
        "/api/v1/parlay",
        json={
            "legs": [dict(valid, line=float(int(line)))],
            "date": SCHEDULED_DATE.isoformat(),
        },
    )
    assert whole_line.status_code == 422

    too_many = _parlay(
        client,
        [
            dict(valid, player_id=player_id)
            for player_id in range(8)
            for _ in range(2)
        ],
    )
    assert too_many.status_code == 422

    no_legs = client.post(
        "/api/v1/parlay",
        json={"legs": [], "date": SCHEDULED_DATE.isoformat()},
    )
    assert no_legs.status_code == 422
