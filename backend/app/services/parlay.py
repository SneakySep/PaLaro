"""Parlay pricing: joint probability for a set of player-prop legs.

Legs on the same player are simulated together through a Gaussian copula fit to
out-of-sample residuals, so a points leg and a PRA leg move together and PRA is
always the exact sum of its components. Legs on different players (and across
games) are independent — the conservative assumption when no teammate/opponent
correlation prior is available. Availability is an optional overlay: a DNP
settles every leg as a loss.
"""

from __future__ import annotations

import math
from datetime import date as date_type

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, field_validator

from app.services.odds import BookBoard, load_book_board
from app.services.player_directory import resolve_names
from app.services.player_predictor import (
    SlateContext,
    SlateNotFoundError,
    load_slate_context,
    slate_projections,
)
from data_pipeline.features.player_schemas import PROP_STAT_LABELS, PROP_STATS

DEFAULT_DRAWS = 40_000
MAX_LEGS = 10


class ParlayValidationError(ValueError):
    """The requested leg set cannot be priced as-is."""


class ParlayLeg(BaseModel):
    player_id: int
    stat: str
    line: float
    direction: str = "over"

    @field_validator("stat")
    @classmethod
    def _valid_stat(cls, value: str) -> str:
        if value not in PROP_STATS:
            raise ValueError(
                f"stat must be one of {sorted(PROP_STATS)}, got {value!r}"
            )
        return value

    @field_validator("direction")
    @classmethod
    def _valid_direction(cls, value: str) -> str:
        lowered = value.lower()
        if lowered not in {"over", "under"}:
            raise ValueError("direction must be 'over' or 'under'")
        return lowered

    @field_validator("line")
    @classmethod
    def _half_line(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("line must be positive")
        scaled = value * 2.0
        nearest = round(scaled)
        # Only .5 lines are supported: `scaled` must be an odd integer, which
        # rejects both whole numbers (24.0) and quarter lines (24.25).
        if not math.isclose(scaled, nearest, abs_tol=1e-9) or nearest % 2 == 0:
            raise ValueError("line must be a half-point line (e.g. 24.5)")
        return float(value)


class ParlayRequest(BaseModel):
    legs: list[ParlayLeg] = Field(min_length=1, max_length=MAX_LEGS)
    # ``date_type`` avoids the field name shadowing the type while Pydantic
    # resolves the postponed annotation.
    date: date_type | None = None
    include_availability: bool = False
    book_odds: float | None = Field(
        default=None,
        gt=1.0,
        description="Combined decimal odds for the whole parlay (optional).",
    )
    draws: int = Field(default=DEFAULT_DRAWS, ge=2_000, le=100_000)


class ParlayLegOut(BaseModel):
    player_id: int
    player_name: str
    team: str
    opponent: str
    stat: str
    stat_label: str
    line: float
    direction: str
    projection: float
    probability: float
    conditional_probability: float
    play_probability: float
    book_price: float | None = None
    bookmaker: str | None = None


class ParlayResponse(BaseModel):
    date: str
    model_version: str
    n_legs: int
    draws: int
    include_availability: bool
    joint_probability: float
    fair_decimal_odds: float | None
    book_odds: float | None
    book_odds_source: str | None = None
    bookmaker: str | None = None
    expected_value: float | None
    kelly_fraction: float | None
    legs: list[ParlayLegOut]


def _leg_context(
    context: SlateContext, player_id: int
) -> tuple[int, pd.Series, str, str, str]:
    index = context.player_rows.get(int(player_id))
    if index is None:
        raise ParlayValidationError(
            f"player {player_id} is not on the {context.target.isoformat()} slate"
        )
    row = context.features.iloc[index]
    game = context.games_by_id[int(row["game_id"])]
    team_id = int(row["team_id"])
    is_home = team_id == game.home_team_id
    fallback = {int(player_id): str(row["player_name"])}
    name = resolve_names([int(player_id)], fallback)[int(player_id)]
    return (
        index,
        row,
        name,
        game.home_abbr if is_home else game.away_abbr,
        game.away_abbr if is_home else game.home_abbr,
    )


def price_parlay(session, request: ParlayRequest) -> ParlayResponse:
    """Load the requested slate and price the legs against it."""
    try:
        context = load_slate_context(session, request.date)
    except SlateNotFoundError as exc:
        raise ParlayValidationError(str(exc)) from exc
    board = load_book_board(
        session,
        context.games_by_id,
        slate_projections(context),
    )
    return price_context(context, request, board)


def price_context(
    context: SlateContext,
    request: ParlayRequest,
    book_board: BookBoard | None = None,
) -> ParlayResponse:
    """Simulate the requested legs against an existing slate snapshot.

    Split out from :func:`price_parlay` so historical replays can build a
    point-in-time ``SlateContext`` and price it through exactly the same
    arithmetic the live endpoint uses. ``book_board`` is optional: when the
    requested line matches a stored shot, its price supplies the EV input and
    the leg reports the book price that produced it.
    """
    seen: set[tuple[int, str]] = set()
    for leg in request.legs:
        key = (int(leg.player_id), leg.stat)
        if key in seen:
            raise ParlayValidationError(
                f"duplicate leg for player {leg.player_id} / {leg.stat}"
            )
        seen.add(key)

    player_ids = sorted({int(leg.player_id) for leg in request.legs})
    rows: dict[int, tuple[int, pd.Series, str, str, str]] = {
        player_id: _leg_context(context, player_id) for player_id in player_ids
    }
    trailing = {
        player_id: (
            float(data[1]["min_avg_10"])
            if pd.notna(data[1]["min_avg_10"])
            else float("nan")
        )
        for player_id, data in rows.items()
    }
    play_probabilities = {
        player_id: float(context.predictions["availability"][data[0]])
        for player_id, data in rows.items()
    }
    means = {
        player_id: {
            stat: float(context.predictions[stat][data[0]])
            for stat in PROP_STATS
        }
        for player_id, data in rows.items()
    }

    # Simulate box scores conditional on every player appearing. Availability is
    # applied afterwards as a settlement overlay so a DNP is a loss on either
    # side of every leg (rather than an automatic under win).
    simulation = context.artifact.simulate(
        means,
        trailing,
        draws=request.draws,
        include_availability=False,
        seed=17,
    )

    legs_out: list[ParlayLegOut] = []
    outcomes: list[np.ndarray] = []
    book_prices: list[float] = []
    bookmaker: str | None = None
    for leg in request.legs:
        index, _, name, team, opponent = rows[int(leg.player_id)]
        projection = float(context.predictions[leg.stat][index])
        play_probability = play_probabilities[int(leg.player_id)]
        conditional_over = context.artifact.over_probability(
            leg.stat, projection, leg.line, trailing[int(leg.player_id)]
        )
        if leg.direction == "over":
            conditional = conditional_over
        else:
            conditional = 1.0 - conditional_over

        probability = (
            play_probability * conditional
            if request.include_availability
            else conditional
        )

        book_price = None
        if book_board is not None:
            quote = book_board.quote(int(leg.player_id), leg.stat, leg.line)
            if quote is not None:
                book_price = quote.price(leg.direction)
                book_prices.append(book_price)
                bookmaker = quote.sportsbook

        simulated = simulation[int(leg.player_id)][leg.stat]
        outcomes.append(
            simulated > leg.line
            if leg.direction == "over"
            else simulated < leg.line
        )
        legs_out.append(
            ParlayLegOut(
                player_id=int(leg.player_id),
                player_name=name,
                team=team,
                opponent=opponent,
                stat=leg.stat,
                stat_label=PROP_STAT_LABELS[leg.stat],
                line=leg.line,
                direction=leg.direction,
                projection=float(round(projection, 1)),
                probability=float(round(probability, 4)),
                conditional_probability=float(round(conditional, 4)),
                play_probability=float(round(play_probability, 3)),
                book_price=book_price,
                bookmaker=quote.sportsbook if book_price is not None else None,
            )
        )

    joint_conditional = float(np.mean(np.logical_and.reduce(outcomes)))
    # Every player in the parlay has to appear for any leg to settle as a win.
    # Availability is independent of the box score and of other players, so the
    # DNP overlay multiplies the conditional joint by the product of play
    # probabilities.
    availability_factor = (
        float(np.prod([play_probabilities[player_id] for player_id in player_ids]))
        if request.include_availability
        else 1.0
    )
    joint = joint_conditional * availability_factor
    fair_odds = (1.0 / joint) if joint > 0 else None

    # A manual price always wins. Otherwise, if every leg matched a stored line
    # at the same bookmaker, the combined market price is the product of the
    # leg prices and can be used for EV/Kelly directly.
    market_odds = (
        float(np.prod(book_prices, dtype=float))
        if len(book_prices) == len(legs_out) and legs_out
        else None
    )
    resolved_odds = request.book_odds if request.book_odds is not None else market_odds
    if request.book_odds is not None:
        odds_source = "manual"
    elif market_odds is not None:
        odds_source = "market"
    else:
        odds_source = None

    expected_value = None
    kelly = None
    if resolved_odds is not None:
        expected_value = joint * resolved_odds - 1.0
        kelly = max(0.0, (joint * resolved_odds - 1.0) / (resolved_odds - 1.0))

    return ParlayResponse(
        date=context.target.isoformat(),
        model_version=context.model_version,
        n_legs=len(legs_out),
        draws=request.draws,
        include_availability=request.include_availability,
        joint_probability=float(round(joint, 4)),
        fair_decimal_odds=(
            float(round(fair_odds, 3)) if fair_odds is not None else None
        ),
        book_odds=(
            float(round(resolved_odds, 3)) if resolved_odds is not None else None
        ),
        book_odds_source=odds_source,
        bookmaker=bookmaker if odds_source == "market" else None,
        expected_value=(
            float(round(expected_value, 4)) if expected_value is not None else None
        ),
        kelly_fraction=(
            float(round(kelly, 4)) if kelly is not None else None
        ),
        legs=legs_out,
    )
