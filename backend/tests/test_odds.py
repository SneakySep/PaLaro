"""Tests for sportsbook prop-line ingestion, matching, and board selection."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Game, PlayerGameStat, PropLine, Team
from app.services.odds import load_book_board
from data_pipeline.ingest.odds import RawPropQuote, is_priceable_line
from data_pipeline.ingest.providers.odds_api import parse_event_odds
from data_pipeline.ingest.providers.odds_csv import CsvOddsError, CsvOddsProvider
from data_pipeline.jobs.odds_sync import normalize_name, sync_prop_lines

_GAME_DATE = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)


def _quote(
    player: str = "Player 1",
    *,
    game_date: date | None = None,
    home_team: str = "AAA",
    away_team: str = "BBB",
    line: float = 20.5,
    stat: str = "points",
    sportsbook: str = "Book A",
    captured_at: datetime = _GAME_DATE,
    over: float = 1.9,
    under: float = 1.9,
    player_id: int | None = None,
) -> RawPropQuote:
    return RawPropQuote(
        event_id="event-1",
        game_date=game_date or _GAME_DATE.date(),
        home_team=home_team,
        away_team=away_team,
        player_name=player,
        stat=stat,
        line=line,
        over_price=over,
        under_price=under,
        sportsbook=sportsbook,
        captured_at=captured_at,
        nba_player_id=player_id,
    )


def test_priceable_lines_are_positive_half_points() -> None:
    assert is_priceable_line(20.5)
    assert is_priceable_line(0.5)
    assert not is_priceable_line(20.0)
    assert not is_priceable_line(20.25)
    assert not is_priceable_line(0.0)
    assert not is_priceable_line(-1.5)
    assert not is_priceable_line(float("nan"))


def test_parse_event_odds_keeps_paired_half_lines() -> None:
    payload = {
        "id": "evt-1",
        "commence_time": "2026-01-10T00:30:00Z",
        "home_team": "Atlanta Hawks",
        "away_team": "Boston Celtics",
        "bookmakers": [
            {
                "key": "draftkings",
                "title": "DraftKings",
                "markets": [
                    {
                        "key": "player_points",
                        "last_update": "2026-01-09T18:00:00Z",
                        "outcomes": [
                            {"name": "Over", "description": "Jayson Tatum", "price": 1.87, "point": 28.5},
                            {"name": "Under", "description": "Jayson Tatum", "price": 1.95, "point": 28.5},
                            # A whole line would need push handling; drop it.
                            {"name": "Over", "description": "Jaylen Brown", "price": 1.9, "point": 24.0},
                            {"name": "Under", "description": "Jaylen Brown", "price": 1.9, "point": 24.0},
                            # An unpaired side is not a tradable quote.
                            {"name": "Over", "description": "Derrick White", "price": 1.8, "point": 17.5},
                        ],
                    }
                ],
            }
        ],
    }

    quotes = parse_event_odds(payload)

    assert len(quotes) == 1
    quote = quotes[0]
    assert quote.player_name == "Jayson Tatum"
    assert quote.stat == "points"
    assert quote.line == 28.5
    assert quote.over_price == 1.87
    assert quote.under_price == 1.95
    assert quote.sportsbook == "DraftKings"
    assert quote.game_date.isoformat() == "2026-01-09"
    assert quote.captured_at == datetime(2026, 1, 9, 18, 0, tzinfo=UTC)


def test_parse_event_odds_ignores_unknown_markets() -> None:
    payload = {
        "id": "evt-1",
        "commence_time": "2026-01-10T00:30:00Z",
        "home_team": "Home",
        "away_team": "Away",
        "bookmakers": [
            {
                "title": "Book",
                "markets": [
                    {
                        "key": "player_turnovers",
                        "outcomes": [
                            {"name": "Over", "description": "A", "price": 1.9, "point": 3.5},
                            {"name": "Under", "description": "A", "price": 1.9, "point": 3.5},
                        ],
                    }
                ],
            }
        ],
    }
    assert parse_event_odds(payload) == []


def test_csv_provider_parses_aliases_and_filters_dates(tmp_path) -> None:
    path = tmp_path / "lines.csv"
    path.write_text(
        "date,home_team,away_team,player,stat,line,over_price,under_price,"
        "sportsbook,player_id\n"
        "2026-01-10,AAA,BBB,Player 1,player_points,20.5,1.9,1.95,Book A,\n"
        "2026-01-10,AAA,BBB,Player 1,pra,34.5,2.1,1.75,Book A,1\n"
        "2026-01-11,AAA,BBB,Player 1,points,21.5,1.8,2.0,Book A,\n",
        encoding="utf-8",
    )

    quotes = CsvOddsProvider(path).fetch_quotes([_GAME_DATE.date()])

    assert len(quotes) == 2
    points, pra = quotes
    assert points.stat == "points"
    assert points.sportsbook == "Book A"
    assert points.nba_player_id is None
    assert pra.stat == "pra"
    assert pra.nba_player_id == 1
    # The file omits captured_at, so both rows share one import snapshot.
    assert points.captured_at == pra.captured_at
    assert points.captured_at.tzinfo is not None


def test_csv_provider_rejects_whole_lines(tmp_path) -> None:
    path = tmp_path / "lines.csv"
    path.write_text(
        "date,home_team,away_team,player,stat,line,over_price,under_price\n"
        "2026-01-10,AAA,BBB,Player 1,points,20,1.9,1.95\n",
        encoding="utf-8",
    )
    with pytest.raises(CsvOddsError, match="half-point"):
        CsvOddsProvider(path).fetch_quotes([])


def _seed_stat(session, game, team, player_id: int, name: str) -> None:
    session.add(
        PlayerGameStat(
            game_id=game.id,
            team_id=team.id,
            player_name=name,
            nba_player_id=player_id,
            minutes=30.0,
            points=22.0,
            rebounds=5.0,
            assists=4.0,
            steals=0,
            blocks=0,
            turnovers=2,
            personal_fouls=2,
            fg_made=8,
            fg_att=15,
            fg3_made=2.0,
            fg3_att=5,
            ft_made=4,
            ft_att=4,
        )
    )


def _seed_game(session) -> Game:
    home = Team(nba_id=1, name="Team AAA", abbr="AAA", city="City")
    away = Team(nba_id=2, name="Team BBB", abbr="BBB", city="City")
    session.add_all([home, away])
    session.flush()
    game = Game(
        nba_game_id="G20260110",
        season=2026,
        game_date=_GAME_DATE.date(),
        status="scheduled",
        home_team_id=home.id,
        away_team_id=away.id,
        home_points=None,
        away_points=None,
    )
    session.add(game)
    session.flush()
    _seed_stat(session, game, home, 1, "Player 1")
    session.commit()
    return game


class _StaticProvider:
    def __init__(self, quotes: list[RawPropQuote]) -> None:
        self.quotes = quotes

    def fetch_quotes(self, dates) -> list[RawPropQuote]:
        return list(self.quotes)


def test_sync_prop_lines_matches_and_is_idempotent(db_session) -> None:
    game = _seed_game(db_session)
    provider = _StaticProvider([_quote("Player 1"), _quote("Nobody Here")])

    first = sync_prop_lines(db_session, provider, [_GAME_DATE.date()])
    assert (first.quotes, first.stored, first.duplicates) == (2, 1, 0)
    assert first.unmatched_players == 1
    assert first.unmatched_player_names == ["Nobody Here"]

    stored = db_session.execute(select(PropLine)).scalars().all()
    assert len(stored) == 1
    row = stored[0]
    assert row.game_id == game.id
    assert row.nba_player_id == 1
    assert row.stat == "points"
    assert row.line == 20.5
    assert row.sportsbook == "Book A"

    second = sync_prop_lines(db_session, provider, [_GAME_DATE.date()])
    assert (second.stored, second.duplicates) == (0, 1)


def test_sync_prop_lines_records_a_line_reversion(db_session) -> None:
    _seed_game(db_session)

    first = sync_prop_lines(
        db_session,
        _StaticProvider([_quote("Player 1", line=20.5)]),
        [_GAME_DATE.date()],
    )
    assert (first.stored, first.duplicates) == (1, 0)

    second = sync_prop_lines(
        db_session,
        _StaticProvider(
            [
                _quote(
                    "Player 1",
                    line=22.5,
                    captured_at=_GAME_DATE + timedelta(hours=1),
                )
            ]
        ),
        [_GAME_DATE.date()],
    )
    assert (second.stored, second.duplicates) == (1, 0)

    third = sync_prop_lines(
        db_session,
        _StaticProvider(
            [
                _quote(
                    "Player 1",
                    line=20.5,
                    captured_at=_GAME_DATE + timedelta(hours=2),
                )
            ]
        ),
        [_GAME_DATE.date()],
    )
    assert (third.stored, third.duplicates) == (1, 0)

    rows = (
        db_session.execute(select(PropLine).order_by(PropLine.captured_at))
        .scalars()
        .all()
    )
    assert [row.line for row in rows] == [20.5, 22.5, 20.5]


def test_sync_prop_lines_keeps_alternate_lines_idempotent(db_session) -> None:
    _seed_game(db_session)
    provider = _StaticProvider(
        [
            _quote("Player 1", line=20.5),
            _quote("Player 1", line=21.5),
        ]
    )

    first = sync_prop_lines(db_session, provider, [_GAME_DATE.date()])
    second = sync_prop_lines(db_session, provider, [_GAME_DATE.date()])

    assert (first.stored, first.duplicates) == (2, 0)
    assert (second.stored, second.duplicates) == (0, 2)
    assert len(db_session.execute(select(PropLine)).scalars().all()) == 2


def test_sync_prop_lines_reports_provider_metrics_on_an_empty_run(
    db_session,
) -> None:
    class _QuotaProvider(_StaticProvider):
        events_considered = 3
        events_requested = 2
        events_with_quotes = 1
        quota_remaining = 42
        quota_used = 8
        quota_last_cost = 5

    report = sync_prop_lines(
        db_session,
        _QuotaProvider([]),
        [_GAME_DATE.date()],
    )

    assert report.quotes == 0
    assert report.events_considered == 3
    assert report.events_requested == 2
    assert report.events_with_quotes == 1
    assert report.quota_remaining == 42
    assert report.quota_used == 8
    assert report.quota_last_cost == 5


def test_sync_prop_lines_repairs_an_invalid_id_by_name(db_session) -> None:
    _seed_game(db_session)
    provider = _StaticProvider([_quote("Player 1", player_id=999999)])

    report = sync_prop_lines(db_session, provider, [_GAME_DATE.date()])

    assert (report.stored, report.unmatched_players) == (1, 0)
    row = db_session.execute(select(PropLine)).scalars().one()
    assert row.nba_player_id == 1


def test_sync_prop_lines_rejects_a_player_from_another_game(db_session) -> None:
    _seed_game(db_session)
    other_home = Team(nba_id=3, name="Team CCC", abbr="CCC", city="City")
    other_away = Team(nba_id=4, name="Team DDD", abbr="DDD", city="City")
    db_session.add_all([other_home, other_away])
    db_session.flush()
    other_game = Game(
        nba_game_id="G20260105",
        season=2026,
        game_date=_GAME_DATE.date() - timedelta(days=5),
        status="final",
        home_team_id=other_home.id,
        away_team_id=other_away.id,
        home_points=100,
        away_points=99,
    )
    db_session.add(other_game)
    db_session.flush()
    _seed_stat(db_session, other_game, other_home, 2, "Player 2")
    db_session.commit()

    report = sync_prop_lines(
        db_session,
        _StaticProvider([_quote("Player 2", player_id=2)]),
        [_GAME_DATE.date()],
    )

    assert report.stored == 0
    assert report.unmatched_players == 1
    assert report.unmatched_player_names == ["Player 2"]


def test_sync_prop_lines_uses_the_team_as_of_each_game_date(db_session) -> None:
    game = _seed_game(db_session)
    home = db_session.get(Team, game.home_team_id)
    _seed_stat(db_session, game, home, 3, "Player 3")

    feb_home = Team(nba_id=5, name="Team CCC", abbr="CCC", city="City")
    feb_away = Team(nba_id=6, name="Team DDD", abbr="DDD", city="City")
    db_session.add_all([feb_home, feb_away])
    db_session.flush()
    feb_game = Game(
        nba_game_id="G20260205",
        season=2026,
        game_date=date(2026, 2, 5),
        status="final",
        home_team_id=feb_home.id,
        away_team_id=feb_away.id,
        home_points=110,
        away_points=100,
    )
    db_session.add(feb_game)
    db_session.flush()
    _seed_stat(db_session, feb_game, feb_home, 3, "Player 3")
    db_session.commit()

    provider = _StaticProvider(
        [
            _quote("Player 3", player_id=3),
            _quote(
                "Player 3",
                player_id=3,
                game_date=date(2026, 2, 5),
                home_team="CCC",
                away_team="DDD",
            ),
        ]
    )

    report = sync_prop_lines(
        db_session, provider, [game.game_date, feb_game.game_date]
    )

    # Player 3 moved from AAA to CCC between the two games. Resolving teams as
    # of each quote's date keeps the January quote instead of judging it by the
    # February roster.
    assert report.stored == 2
    rows = db_session.execute(select(PropLine)).scalars().all()
    assert {row.game_id for row in rows} == {game.id, feb_game.id}


def test_sync_prop_lines_reports_unmatched_games(db_session) -> None:
    _seed_game(db_session)
    quote = RawPropQuote(
        event_id="other",
        game_date=_GAME_DATE.date(),
        home_team="Los Angeles Lakers",
        away_team="Boston Celtics",
        player_name="Player 1",
        stat="points",
        line=20.5,
        over_price=1.9,
        under_price=1.9,
        sportsbook="Book A",
        captured_at=_GAME_DATE,
    )

    report = sync_prop_lines(
        db_session, _StaticProvider([quote]), [_GAME_DATE.date()]
    )

    assert report.stored == 0
    assert report.unmatched_games == 1
    assert report.unmatched_game_labels


def test_normalize_name_handles_accents_and_suffixes() -> None:
    assert normalize_name("Nikola Jokić") == "nikola jokic"
    assert normalize_name("Marvin Bagley III") == "marvin bagley"
    assert normalize_name("D'Angelo Russell") == "dangelo russell"


def _add_line(
    session,
    game_id: int,
    player_id: int,
    *,
    stat: str = "points",
    line: float = 20.5,
    sportsbook: str = "Book A",
    captured_at: datetime = _GAME_DATE,
    over: float = 1.87,
    under: float = 1.95,
) -> None:
    session.add(
        PropLine(
            game_id=game_id,
            nba_player_id=player_id,
            player_name=f"Player {player_id}",
            stat=stat,
            line=line,
            over_price=over,
            under_price=under,
            sportsbook=sportsbook,
            captured_at=captured_at,
        )
    )
    session.commit()


def test_book_board_uses_one_book_and_nearest_projection(db_session) -> None:
    game = _seed_game(db_session)
    _add_line(db_session, game.id, 1, line=20.5, sportsbook="Book A")
    _add_line(db_session, game.id, 1, stat="rebounds", line=5.5, sportsbook="Book A")
    _add_line(
        db_session, game.id, 2, line=30.5, sportsbook="Book A", captured_at=_GAME_DATE - timedelta(hours=1)
    )
    _add_line(db_session, game.id, 1, line=25.5, sportsbook="Book B")

    board = load_book_board(
        db_session,
        [game.id],
        {(1, "points"): 21.0, (1, "rebounds"): 5.0, (2, "points"): 20.0},
    )

    assert board.bookmaker == "Book A"
    # 20.5 is closer to the 21.0 projection than 25.5, and Book B is not mixed
    # into Book A's board.
    quote = board.quote(1, "points", 20.5)
    assert quote is not None
    assert quote.sportsbook == "Book A"
    assert quote.over_price == 1.87
    assert board.quote(1, "points", 25.5) is None


def test_book_board_respects_preferred_book(db_session) -> None:
    game = _seed_game(db_session)
    _add_line(db_session, game.id, 1, line=20.5, sportsbook="Book A")
    _add_line(
        db_session,
        game.id,
        1,
        line=21.5,
        sportsbook="FanDuel",
        captured_at=_GAME_DATE + timedelta(minutes=5),
    )

    board = load_book_board(
        db_session, [game.id], {(1, "points"): 20.5}, preferred_book="fanduel"
    )

    assert board.bookmaker == "FanDuel"
    assert board.quote(1, "points", 21.5) is not None


def test_book_board_prefers_the_freshest_line_snapshot(db_session) -> None:
    game = _seed_game(db_session)
    # The stale 20.5 is closer to the projection, but the book moved to 23.5.
    _add_line(
        db_session, game.id, 1, line=20.5, captured_at=_GAME_DATE - timedelta(hours=2)
    )
    _add_line(db_session, game.id, 1, line=23.5, captured_at=_GAME_DATE)

    board = load_book_board(db_session, [game.id], {(1, "points"): 21.0})

    assert board.quote(1, "points", 23.5) is not None
    assert board.quote(1, "points", 20.5) is None
