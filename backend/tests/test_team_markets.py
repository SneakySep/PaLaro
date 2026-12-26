"""Tests for team-market ingestion, selection, and model training."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.config import settings
from app.models import Game, Team, TeamMarketLine
from app.services.team_odds import load_team_quotes
from data_pipeline.ingest.odds import RawTeamQuote, is_half_point
from data_pipeline.ingest.providers.odds_api import parse_team_market_odds
from data_pipeline.ingest.providers.team_odds_csv import TeamCsvOddsProvider
from data_pipeline.jobs.odds_sync import sync_team_market_lines
from data_pipeline.training.market_model import TeamMarketArtifact
from data_pipeline.training.market_train import train_market_models

CAPTURED = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def _payload() -> list[dict]:
    return [
        {
            "id": "evt1",
            "commence_time": "2026-12-04T00:00:00Z",
            "home_team": "Boston Celtics",
            "away_team": "New York Knicks",
            "bookmakers": [
                {
                    "key": "onexbet",
                    "title": "1xBet",
                    "markets": [
                        {
                            "key": "h2h",
                            "last_update": "2026-12-03T11:59:00Z",
                            "outcomes": [
                                {"name": "Boston Celtics", "price": 1.72},
                                {"name": "New York Knicks", "price": 2.30},
                            ],
                        },
                        {
                            "key": "spreads",
                            "last_update": "2026-12-03T11:59:00Z",
                            "outcomes": [
                                {"name": "Boston Celtics", "price": 1.91, "point": -4.5},
                                {"name": "New York Knicks", "price": 1.95, "point": 4.5},
                            ],
                        },
                        {
                            "key": "totals",
                            "last_update": "2026-12-03T11:59:00Z",
                            "outcomes": [
                                {"name": "Over", "price": 1.90, "point": 221.5},
                                {"name": "Under", "price": 1.92, "point": 221.5},
                            ],
                        },
                    ],
                }
            ],
        }
    ]


def test_is_half_point_accepts_negative_spreads() -> None:
    assert is_half_point(-4.5)
    assert is_half_point(221.5)
    assert not is_half_point(-4.0)
    assert not is_half_point(0.0)


def test_parse_team_market_odds_flattens_sides() -> None:
    quotes = parse_team_market_odds(_payload())

    keys = {(quote.market, quote.side) for quote in quotes}
    assert keys == {
        ("moneyline", "home"),
        ("moneyline", "away"),
        ("spread", "home"),
        ("spread", "away"),
        ("total", "over"),
        ("total", "under"),
    }
    spread = next(q for q in quotes if q.market == "spread" and q.side == "home")
    assert spread.line == pytest.approx(-4.5)
    assert spread.price == pytest.approx(1.91)
    total = next(q for q in quotes if q.market == "total" and q.side == "over")
    assert total.line == pytest.approx(221.5)


def test_team_csv_provider_reads_local_book(tmp_path) -> None:
    path = tmp_path / "team.csv"
    path.write_text(
        "date,home_team,away_team,market,side,line,price,sportsbook\n"
        "2026-12-04,Boston Celtics,New York Knicks,moneyline,home,,1.72,1xBet\n"
        "2026-12-04,Boston Celtics,New York Knicks,spread,home,-4.5,1.91,1xBet\n"
        "2026-12-04,Boston Celtics,New York Knicks,total,over,221.5,1.90,1xBet\n",
        encoding="utf-8",
    )
    quotes = TeamCsvOddsProvider(path).fetch_team_quotes([date(2026, 12, 4)])
    assert len(quotes) == 3
    assert {quote.market for quote in quotes} == {"moneyline", "spread", "total"}
    assert quotes[0].sportsbook == "1xBet"


def test_parse_team_market_odds_filters_whole_lines() -> None:
    payload = _payload()
    payload[0]["bookmakers"][0]["markets"][1]["outcomes"][0]["point"] = -4.0
    quotes = parse_team_market_odds(payload)
    assert not any(
        quote.market == "spread" and quote.side == "home" for quote in quotes
    )


def _add_team(session, nba_id: int, name: str, abbr: str) -> int:
    team = Team(nba_id=nba_id, name=name, abbr=abbr, city=name, conference=None)
    session.add(team)
    session.flush()
    return team.id


class _FakeProvider:
    def __init__(self, quotes: list[RawTeamQuote]) -> None:
        self._quotes = quotes
        self.events_considered = 1
        self.events_requested = 1
        self.events_with_quotes = 1

    def fetch_team_quotes(self, dates, *, markets="h2h,spreads,totals"):
        return list(self._quotes)


def _seed_scheduled(db_session) -> Game:
    home = _add_team(db_session, 1, "Boston Celtics", "BOS")
    away = _add_team(db_session, 2, "New York Knicks", "NYK")
    game = Game(
        nba_game_id="G100",
        season=2026,
        game_date=date(2026, 12, 4),
        status="scheduled",
        home_team_id=home,
        away_team_id=away,
    )
    db_session.add(game)
    db_session.commit()
    return game


def test_sync_team_market_lines_is_idempotent(db_session) -> None:
    game = _seed_scheduled(db_session)
    quotes = [
        RawTeamQuote(
            event_id="evt1",
            game_date=date(2026, 12, 4),
            home_team="Boston Celtics",
            away_team="New York Knicks",
            market="moneyline",
            side="home",
            line=None,
            price=1.72,
            sportsbook="1xBet",
            captured_at=CAPTURED,
        ),
        RawTeamQuote(
            event_id="evt1",
            game_date=date(2026, 12, 4),
            home_team="Boston Celtics",
            away_team="New York Knicks",
            market="spread",
            side="home",
            line=-4.5,
            price=1.91,
            sportsbook="1xBet",
            captured_at=CAPTURED,
        ),
    ]
    report = sync_team_market_lines(
        db_session, _FakeProvider(quotes), [date(2026, 12, 4)]
    )
    assert report.stored == 2
    assert report.duplicates == 0

    again = sync_team_market_lines(
        db_session, _FakeProvider(quotes), [date(2026, 12, 4)]
    )
    assert again.stored == 0
    assert again.duplicates == 2
    assert db_session.query(TeamMarketLine).count() == 2
    assert game.id is not None


def test_sync_flips_reversed_event_sides(db_session) -> None:
    game = _seed_scheduled(db_session)
    quotes = [
        RawTeamQuote(
            event_id="evt1",
            game_date=date(2026, 12, 4),
            # The API lists the Knicks as home; our game has Boston at home.
            home_team="New York Knicks",
            away_team="Boston Celtics",
            market="moneyline",
            side="home",
            line=None,
            price=2.30,
            sportsbook="1xBet",
            captured_at=CAPTURED,
        )
    ]
    sync_team_market_lines(db_session, _FakeProvider(quotes), [date(2026, 12, 4)])
    row = db_session.query(TeamMarketLine).filter_by(game_id=game.id).one()
    assert row.side == "away"
    assert row.price == pytest.approx(2.30)


def test_load_team_quotes_prefers_line_closest_to_model(db_session) -> None:
    game = _seed_scheduled(db_session)
    db_session.add_all(
        [
            TeamMarketLine(
                game_id=game.id,
                sportsbook="1xBet",
                market="spread",
                side="home",
                line=-4.5,
                price=1.91,
                captured_at=CAPTURED,
            ),
            TeamMarketLine(
                game_id=game.id,
                sportsbook="1xBet",
                market="spread",
                side="home",
                line=-5.5,
                price=2.05,
                captured_at=CAPTURED,
            ),
        ]
    )
    db_session.commit()
    quotes = load_team_quotes(db_session, game.id, {("spread", "home"): -5.2})
    selected = quotes[("spread", "home")]
    assert len(selected) == 1
    assert selected[0].line == pytest.approx(-5.5)


def test_load_team_quotes_uses_configured_book_order(
    db_session, monkeypatch
) -> None:
    game = _seed_scheduled(db_session)
    monkeypatch.setattr(
        settings, "odds_team_bookmakers", "onexbet,betway,pinnacle"
    )
    db_session.add_all(
        [
            TeamMarketLine(
                game_id=game.id,
                sportsbook="Pinnacle",
                market="moneyline",
                side="home",
                line=None,
                price=1.70,
                captured_at=CAPTURED,
            ),
            TeamMarketLine(
                game_id=game.id,
                sportsbook="1xBet",
                market="moneyline",
                side="home",
                line=None,
                price=1.72,
                captured_at=CAPTURED,
            ),
        ]
    )
    db_session.commit()
    quotes = load_team_quotes(db_session, game.id, {("moneyline", "home"): None})
    assert [quote.sportsbook for quote in quotes[("moneyline", "home")]] == [
        "1xBet",
        "Pinnacle",
    ]


def test_cover_probability_is_fifty_fifty_on_the_model_line() -> None:
    artifact = TeamMarketArtifact(
        margin_model=None,  # type: ignore[arg-type]
        total_model=None,  # type: ignore[arg-type]
        feature_columns=["a"],
        version="test",
        margin_residual_std=10.0,
        total_residual_std=15.0,
    )
    assert artifact.cover_probability("spread", "home", -5.0, 5.0, 220.0) == pytest.approx(
        0.5
    )
    assert artifact.cover_probability("total", "over", 220.0, 0.0, 220.0) == pytest.approx(
        0.5
    )
    assert artifact.cover_probability("spread", "away", 5.0, 5.0, 220.0) == pytest.approx(
        0.5
    )


def _seed_training_games(db_session, n: int = 60) -> None:
    a, b, c = (
        _add_team(db_session, index, f"Team {abbr}", abbr)
        for index, abbr in enumerate(["AAA", "BBB", "CCC"], start=10)
    )
    teams = [a, b, c]
    base = date(2023, 10, 1)
    for k in range(n):
        home, away = teams[k % 3], teams[(k + 1) % 3]
        home_pts = 100 + (k % 9)
        away_pts = 95 + ((k * 3) % 8)
        db_session.add(
            Game(
                nba_game_id=f"T{k}",
                season=2023,
                game_date=base + timedelta(days=k),
                status="final",
                home_team_id=home,
                away_team_id=away,
                home_points=home_pts,
                away_points=away_pts,
            )
        )
    db_session.commit()


def test_train_market_models_end_to_end(db_session, tmp_path, monkeypatch) -> None:
    _seed_training_games(db_session)
    artifact_dir = tmp_path / "team_markets"
    monkeypatch.setattr(settings, "team_market_model_dir", str(artifact_dir))

    report = train_market_models(
        db_session,
        seasons=[2023],
        margin_params={"n_estimators": 40},
        total_params={"n_estimators": 40},
    )

    assert report.n_train > 0 and report.n_test > 0
    assert report.n_calibration == report.n_train
    assert report.n_refit > report.n_train
    assert report.trained_through
    assert report.margin.mae > 0
    assert report.total.mae > 0
    assert report.margin_residual_std > 0

    loaded = TeamMarketArtifact.load(artifact_dir)
    assert loaded.version == report.version
    assert loaded.margin_residual_std == pytest.approx(report.margin_residual_std)
    assert loaded.trained_through == report.trained_through
    assert loaded.window == 5
    assert loaded.feature_columns


def test_train_market_models_persists_custom_window(
    db_session, tmp_path, monkeypatch
) -> None:
    _seed_training_games(db_session)
    artifact_dir = tmp_path / "team_markets_window"
    monkeypatch.setattr(settings, "team_market_model_dir", str(artifact_dir))
    train_market_models(
        db_session,
        seasons=[2023],
        window=3,
        margin_params={"n_estimators": 20},
        total_params={"n_estimators": 20},
    )
    assert TeamMarketArtifact.load(artifact_dir).window == 3
