"""Tests for the games and teams read APIs.

These cover the two contracts the dashboard relies on: an ``X-Total-Count``
header for pagination, and a team profile that defaults to the latest season
instead of mixing every season in the database.
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import get_db
from app.main import create_app
from app.models import Game, PlayerGameStat, Team
from app.services.rankings import reset_rankings_cache
from tests.conftest import install_test_auth


@pytest.fixture
def client(db_session):
    app = create_app()
    install_test_auth(app)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _seed(db_session) -> None:
    alpha = Team(
        nba_id=1,
        name="Alpha",
        abbr="AAA",
        city="Alpha City",
        conference="East",
        division="Atlantic",
    )
    beta = Team(
        nba_id=2,
        name="Beta",
        abbr="BBB",
        city="Beta City",
        conference="West",
        division="Pacific",
    )
    db_session.add_all([alpha, beta])
    db_session.flush()

    rows = [
        ("G1", 2023, date(2023, 10, 1), "final", 101, 99),
        ("G2", 2023, date(2023, 10, 2), "final", 95, 100),
        ("G3", 2024, date(2024, 10, 1), "final", 110, 100),
        ("G4", 2024, date(2024, 10, 2), "scheduled", None, None),
    ]
    for nba_game_id, season, game_date, status, home_points, away_points in rows:
        db_session.add(
            Game(
                nba_game_id=nba_game_id,
                season=season,
                game_date=game_date,
                status=status,
                home_team_id=alpha.id,
                away_team_id=beta.id,
                home_points=home_points,
                away_points=away_points,
            )
        )
    db_session.commit()


def _seed_box_score(db_session) -> None:
    game = db_session.scalar(select(Game).where(Game.nba_game_id == "G1"))
    alpha = db_session.scalar(select(Team).where(Team.abbr == "AAA"))
    beta = db_session.scalar(select(Team).where(Team.abbr == "BBB"))
    db_session.add_all(
        [
            PlayerGameStat(
                game_id=game.id,
                team_id=alpha.id,
                player_name="A. Guard",
                nba_player_id=900001,
                minutes=34.5,
                points=22,
                rebounds=5,
                assists=4,
                steals=2,
                blocks=1,
                turnovers=3,
                personal_fouls=2,
                fg_made=8,
                fg_att=15,
                fg3_made=3,
                fg3_att=7,
                ft_made=3,
                ft_att=4,
            ),
            PlayerGameStat(
                game_id=game.id,
                team_id=alpha.id,
                player_name="Bench Guard",
                nba_player_id=900002,
                minutes=0,
                points=0,
                rebounds=0,
                assists=0,
                steals=0,
                blocks=0,
                turnovers=0,
                personal_fouls=0,
                fg_made=0,
                fg_att=0,
                fg3_made=0,
                fg3_att=0,
                ft_made=0,
                ft_att=0,
            ),
            PlayerGameStat(
                game_id=game.id,
                team_id=beta.id,
                player_name="B. Wing",
                nba_player_id=900003,
                minutes=31.2,
                points=18,
                rebounds=7,
                assists=2,
                steals=1,
                blocks=0,
                turnovers=1,
                personal_fouls=3,
                fg_made=7,
                fg_att=14,
                fg3_made=2,
                fg3_att=5,
                ft_made=2,
                ft_att=2,
            ),
        ]
    )
    db_session.commit()


def test_game_detail_includes_market_lines(client, db_session, monkeypatch) -> None:
    _seed(db_session)
    from app.api.v1 import routes_games

    quote = {
        "sportsbook": "1xBet",
        "line": -4.5,
        "price": 1.91,
        "implied_probability": 0.5236,
        "ev": 0.0312,
        "captured_at": "2026-12-03T12:00:00+00:00",
    }
    markets = {
        "model_version": "test-markets",
        "trained_through": "2024-10-02",
        "generated_at": "2026-12-03T12:00:00+00:00",
        "margin": 4.2,
        "total": 221.5,
        "groups": [
            {
                "market": "moneyline",
                "label": "Moneyline",
                "model_line": None,
                "sides": [
                    {
                        "side": "home",
                        "label": "AAA",
                        "model_line": None,
                        "model_probability": 0.58,
                        "fair_decimal": 1.724,
                        "quotes": [quote],
                        "best": quote,
                    }
                ],
            }
        ],
    }
    monkeypatch.setattr(
        routes_games, "build_game_markets", lambda db, game: markets
    )

    response = client.get("/api/v1/games/G4")
    assert response.status_code == 200
    body = response.json()
    assert body["markets"]["model_version"] == "test-markets"
    assert body["markets"]["groups"][0]["market"] == "moneyline"
    assert body["markets"]["groups"][0]["sides"][0]["quotes"][0]["sportsbook"] == "1xBet"


def test_games_pagination_returns_total_header(client, db_session) -> None:
    _seed(db_session)

    first = client.get("/api/v1/games", params={"limit": 2, "offset": 0})
    assert first.status_code == 200
    assert len(first.json()) == 2
    assert first.headers["X-Total-Count"] == "4"

    second = client.get("/api/v1/games", params={"limit": 2, "offset": 2})
    assert second.status_code == 200
    assert len(second.json()) == 2
    assert second.headers["X-Total-Count"] == "4"

    # The two pages do not overlap and together cover the whole result set.
    ids = [g["game_id"] for g in first.json() + second.json()]
    assert sorted(ids) == ["G1", "G2", "G3", "G4"]


def test_games_total_respects_filters(client, db_session) -> None:
    _seed(db_session)

    r = client.get(
        "/api/v1/games",
        params={"status": "final", "team": "AAA", "limit": 1},
    )
    assert r.status_code == 200
    assert len(r.json()) == 1
    assert r.headers["X-Total-Count"] == "3"

    unknown = client.get("/api/v1/games", params={"team": "ZZZ"})
    assert unknown.status_code == 200
    assert unknown.json() == []
    assert unknown.headers["X-Total-Count"] == "0"


def test_game_detail_returns_player_box_score(client, db_session) -> None:
    _seed(db_session)
    _seed_box_score(db_session)

    r = client.get("/api/v1/games/G1")
    assert r.status_code == 200
    body = r.json()
    assert body["home_team"] == "AAA"
    assert body["home_name"] == "Alpha"
    assert body["away_name"] == "Beta"
    assert body["box_score"] is not None

    home = body["box_score"]["home"]
    assert [p["name"] for p in home] == ["A. Guard", "Bench Guard"]
    assert home[0]["did_play"] is True
    assert home[0]["pra"] == 31
    assert home[0]["fg3_made"] == 3
    assert home[1]["did_play"] is False
    assert home[1]["pra"] is None

    away = body["box_score"]["away"]
    assert [p["name"] for p in away] == ["B. Wing"]
    assert away[0]["pra"] == 27


def test_player_recent_games_returns_box_lines(client, db_session) -> None:
    _seed(db_session)
    _seed_box_score(db_session)

    r = client.get(
        "/api/v1/players/900001/recent",
        params={"season": 2023, "before": "2023-10-02", "limit": 5},
    )
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["game_id"] == "G1"
    assert rows[0]["opponent"] == "BBB"
    assert rows[0]["is_home"] is True
    assert rows[0]["minutes"] == pytest.approx(34.5)
    assert rows[0]["pra"] == 31


def test_game_detail_scheduled_has_no_box_score(client, db_session) -> None:
    _seed(db_session)

    r = client.get("/api/v1/games/G4")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "scheduled"
    assert body["box_score"] is None


def test_game_detail_unknown_game_is_a_clean_404(client) -> None:
    r = client.get("/api/v1/games/DOES-NOT-EXIST")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "game_not_found"


def test_rankings_endpoint_returns_power_table(client, db_session) -> None:
    _seed(db_session)
    reset_rankings_cache()

    r = client.get("/api/v1/rankings", params={"season": 2023})
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 2
    assert {row["abbr"] for row in rows} == {"AAA", "BBB"}
    assert rows[0]["rank"] == 1
    assert rows[0]["power_score"] >= rows[1]["power_score"]
    assert "net_rating" in rows[0]
    assert "power_score" in rows[0]

    east = client.get(
        "/api/v1/rankings", params={"season": 2023, "conference": "West"}
    )
    assert east.status_code == 200
    assert all(row["conference"] == "West" for row in east.json())


def test_team_detail_includes_ranking(client, db_session) -> None:
    _seed(db_session)
    reset_rankings_cache()

    r = client.get("/api/v1/teams/AAA", params={"season": 2023})
    assert r.status_code == 200
    body = r.json()
    assert body["ranking"]["abbr"] == "AAA"
    assert body["ranking"]["rank"] >= 1


def test_team_detail_defaults_to_latest_season(client, db_session) -> None:
    _seed(db_session)

    r = client.get("/api/v1/teams/AAA")
    assert r.status_code == 200
    body = r.json()
    assert body["season"] == 2024
    assert body["overall"]["games"] == 1
    assert [g["game_id"] for g in body["recent"]] == ["G3"]
    assert [g["game_id"] for g in body["upcoming"]] == ["G4"]


def test_team_detail_can_scope_or_combine_seasons(client, db_session) -> None:
    _seed(db_session)

    scoped = client.get("/api/v1/teams/AAA", params={"season": 2023})
    assert scoped.status_code == 200
    assert scoped.json()["season"] == 2023
    assert scoped.json()["overall"]["games"] == 2

    combined = client.get("/api/v1/teams/AAA", params={"all_seasons": True})
    assert combined.status_code == 200
    assert combined.json()["season"] is None
    assert combined.json()["overall"]["games"] == 3


def test_unknown_team_is_a_clean_404(client) -> None:
    r = client.get("/api/v1/teams/ZZZ")
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown team 'ZZZ'"
