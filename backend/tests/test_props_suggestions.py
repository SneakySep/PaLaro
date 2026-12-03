"""Tests for the player-prop suggestion ranking."""

from __future__ import annotations

from app.services.player_predictor import (
    PlayerProps,
    PropMarket,
    _build_suggestions,
)


def _market(
    *,
    stat: str,
    projection: float,
    line: float,
    over: float,
    under: float,
    line_source: str = "book",
    over_price: float | None = None,
    under_price: float | None = None,
    bookmaker: str | None = "1xBet",
) -> PropMarket:
    return PropMarket(
        stat=stat,
        label=stat.title(),
        projection=projection,
        line=line,
        over_probability=over,
        under_probability=under,
        lines=[],
        line_source=line_source,
        book_line=line if line_source == "book" else None,
        book_over_price=over_price,
        book_under_price=under_price,
        bookmaker=bookmaker if line_source == "book" else None,
    )


def _player(
    player_id: int,
    name: str,
    *,
    play_probability: float = 0.95,
    projected_minutes: float = 30.0,
    markets: dict[str, PropMarket] | None = None,
) -> PlayerProps:
    return PlayerProps(
        player_id=player_id,
        name=name,
        team="AAA",
        opponent="BBB",
        is_home=True,
        play_probability=play_probability,
        projected_minutes=projected_minutes,
        markets=markets or {},
    )


def test_suggestions_rank_positive_ev_and_pick_one_per_player() -> None:
    players = [
        _player(
            1,
            "High Edge",
            markets={
                "points": _market(
                    stat="points",
                    projection=24.0,
                    line=22.5,
                    over=0.62,
                    under=0.38,
                    over_price=2.05,
                    under_price=1.82,
                )
            },
        ),
        _player(
            2,
            "Low Edge",
            markets={
                "rebounds": _market(
                    stat="rebounds",
                    projection=8.0,
                    line=7.5,
                    over=0.58,
                    under=0.42,
                    over_price=1.90,
                    under_price=1.92,
                )
            },
        ),
    ]
    suggestions = _build_suggestions(players)
    assert len(suggestions) == 2
    assert suggestions[0].name == "High Edge"
    assert suggestions[0].kind == "value"
    assert suggestions[0].ev is not None and suggestions[0].ev > 0.02
    assert len({item.player_id for item in suggestions}) == 2


def test_suggestions_filter_low_availability_and_low_minutes() -> None:
    players = [
        _player(
            1,
            "Bench",
            play_probability=0.5,
            markets={
                "points": _market(
                    stat="points",
                    projection=10.0,
                    line=9.5,
                    over=0.7,
                    under=0.3,
                    over_price=2.2,
                    under_price=1.7,
                )
            },
        )
    ]
    assert _build_suggestions(players) == []


def test_suggestions_fall_back_to_projections_without_book_lines() -> None:
    players = [
        _player(
            1,
            "Model Only",
            markets={
                "points": _market(
                    stat="points",
                    projection=19.5,
                    line=19.5,
                    over=0.55,
                    under=0.45,
                    line_source="model",
                )
            },
        )
    ]
    suggestions = _build_suggestions(players)
    assert len(suggestions) == 1
    assert suggestions[0].kind == "projection"
    assert suggestions[0].ev is None
    assert "Top projected" in suggestions[0].reason
