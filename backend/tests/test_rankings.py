"""Tests for team power rankings and team-market suggestions."""

from __future__ import annotations

from datetime import date, timedelta

from app.models import Game, PlayerGameStat, Team
from app.services.market_predictor import _team_suggestions
from app.services.rankings import build_rankings, reset_rankings_cache


def _add_team(
    session, nba_id: int, abbr: str, conference: str, division: str
) -> int:
    team = Team(
        nba_id=nba_id,
        name=abbr,
        abbr=abbr,
        city=abbr,
        conference=conference,
        division=division,
    )
    session.add(team)
    session.flush()
    return team.id


def _add_game(
    session,
    nba_game_id: str,
    day: int,
    home: int,
    away: int,
    home_points: int,
    away_points: int,
) -> Game:
    game = Game(
        nba_game_id=nba_game_id,
        season=2026,
        game_date=date(2026, 10, 1) + timedelta(days=day),
        status="final",
        home_team_id=home,
        away_team_id=away,
        home_points=home_points,
        away_points=away_points,
    )
    session.add(game)
    session.flush()
    return game


def _add_box(session, game: Game, team_id: int, points: int) -> None:
    session.add(
        PlayerGameStat(
            game_id=game.id,
            team_id=team_id,
            player_name="P",
            nba_player_id=team_id * 100,
            minutes=240.0,
            points=points,
            rebounds=40,
            assists=20,
            turnovers=10,
            fg_made=38,
            fg_att=80,
            fg3_made=12,
            ft_made=10,
            ft_att=14,
        )
    )


def _seed(db_session) -> None:
    bos = _add_team(db_session, 1, "BOS", "East", "Atlantic")
    nyk = _add_team(db_session, 2, "NYK", "East", "Atlantic")
    lal = _add_team(db_session, 3, "LAL", "West", "Pacific")
    gsw = _add_team(db_session, 4, "GSW", "West", "Pacific")

    games = [
        ("G1", 0, bos, nyk, 115, 100),
        ("G2", 2, nyk, bos, 98, 112),
        ("G3", 4, bos, nyk, 120, 110),
        ("G4", 6, lal, gsw, 105, 103),
        ("G5", 8, gsw, lal, 95, 108),
        ("G6", 10, lal, gsw, 99, 101),
    ]
    for nba_game_id, day, home, away, home_points, away_points in games:
        game = _add_game(
            db_session, nba_game_id, day, home, away, home_points, away_points
        )
        _add_box(db_session, game, home, home_points)
        _add_box(db_session, game, away, away_points)
    db_session.commit()


def test_build_rankings_orders_and_reports_advanced_stats(db_session) -> None:
    _seed(db_session)
    reset_rankings_cache()
    rows = build_rankings(db_session, 2026)

    assert len(rows) == 4
    assert [row["rank"] for row in rows] == [1, 2, 3, 4]
    assert rows[0]["abbr"] == "BOS"
    assert rows[0]["wins"] == 3
    assert rows[0]["net_rating"] > rows[-1]["net_rating"]
    assert rows[0]["off_rating"] > 100
    assert rows[0]["pace"] > 0
    assert 0.30 < rows[0]["efg_pct"] < 0.70
    assert rows[0]["conference_rank"] == 1
    assert rows[0]["power_score"] >= rows[-1]["power_score"]
    assert isinstance(rows[0]["trend"], int)
    assert rows[0]["sos"] != 0 or len(rows) > 1


def test_build_rankings_caches_until_data_changes(db_session) -> None:
    _seed(db_session)
    reset_rankings_cache()
    first = build_rankings(db_session, 2026)
    second = build_rankings(db_session, 2026)
    assert first is second

    bos = db_session.query(Team).filter_by(abbr="BOS").one()
    nyk = db_session.query(Team).filter_by(abbr="NYK").one()
    _add_game(db_session, "G7", 12, bos.id, nyk.id, 130, 90)
    db_session.commit()

    third = build_rankings(db_session, 2026, force=True)
    assert third[0]["wins"] == 4


def _side(
    *,
    side: str,
    label: str,
    probability: float,
    price: float,
    ev: float,
) -> dict:
    return {
        "side": side,
        "label": label,
        "model_line": -4.5,
        "model_probability": probability,
        "fair_decimal": 2.0,
        "quotes": [],
        "best": {
            "sportsbook": "1xBet",
            "line": -4.5,
            "price": price,
            "implied_probability": 1.0 / price,
            "ev": ev,
            "captured_at": "2026-12-03T12:00:00+00:00",
        },
    }


def test_team_suggestions_pick_positive_ev_one_per_market() -> None:
    groups = [
        {
            "market": "moneyline",
            "label": "Moneyline",
            "model_line": None,
            "sides": [
                _side(side="home", label="BOS", probability=0.62, price=1.75, ev=0.085),
                _side(side="away", label="NYK", probability=0.38, price=2.05, ev=-0.1),
            ],
        },
        {
            "market": "spread",
            "label": "Point spread",
            "model_line": -4.5,
            "sides": [
                _side(side="home", label="BOS", probability=0.56, price=1.95, ev=0.09),
                _side(side="away", label="NYK", probability=0.44, price=1.90, ev=-0.2),
            ],
        },
    ]
    suggestions = _team_suggestions(groups)

    assert {item["market"] for item in suggestions} == {"moneyline", "spread"}
    assert all(item["bookmaker"] == "1xBet" for item in suggestions)
    assert all((item["ev"] or 0) > 0 for item in suggestions)


def test_team_suggestions_reject_market_disagreement() -> None:
    groups = [
        {
            "market": "moneyline",
            "label": "Moneyline",
            "model_line": None,
            "sides": [
                _side(side="home", label="CHI", probability=0.62, price=2.38, ev=0.12),
            ],
        },
        {
            "market": "spread",
            "label": "Point spread",
            "model_line": -9.0,
            "sides": [
                {
                    **_side(
                        side="home",
                        label="CHI",
                        probability=0.60,
                        price=1.95,
                        ev=0.10,
                    ),
                    "model_line": -9.0,
                    "best": {
                        "sportsbook": "1xBet",
                        "line": 3.5,
                        "price": 1.95,
                        "implied_probability": 0.513,
                        "ev": 0.10,
                        "captured_at": "2026-12-03T12:00:00+00:00",
                    },
                }
            ],
        },
    ]
    assert _team_suggestions(groups) == []


def test_team_suggestions_reject_extreme_probabilities() -> None:
    groups = [
        {
            "market": "moneyline",
            "label": "Moneyline",
            "model_line": None,
            "sides": [
                _side(side="home", label="BOS", probability=0.95, price=1.20, ev=0.20),
            ],
        }
    ]
    assert _team_suggestions(groups) == []
