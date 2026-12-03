"""Serve player projections for an upcoming slate.

The heavy part — five seasons of zero-leakage features — is built once and
cached until a new final game lands. A slate request then only computes the
upcoming rows (one per candidate player) and scores them with the persisted
:class:`PropModelArtifact`. The parlay endpoint reuses the same slate context,
so a leg can never be priced against a different feature snapshot than the card
the user picked it from.
"""

from __future__ import annotations

import logging
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.models import Game, PlayerGameStat
from app.services.odds import BookBoard, BookQuote, load_book_board
from app.services.player_directory import resolve_names
from data_pipeline.features.player_build import (
    PlayerDataset,
    build_player_dataset,
    upcoming_player_features,
)
from data_pipeline.features.player_schemas import (
    PROP_STAT_LABELS,
    PROP_STATS,
)
from data_pipeline.training.player_model import PropModelArtifact, model_is_ready

logger = logging.getLogger(__name__)


class PlayerModelNotReadyError(RuntimeError):
    """Raised when the prop artifacts have not been trained/generated yet."""


class SlateNotFoundError(LookupError):
    """Raised when there is no upcoming slate to price."""


# -- response models --------------------------------------------------------


class PropLine(BaseModel):
    line: float
    over_probability: float
    under_probability: float


class PropMarket(BaseModel):
    stat: str
    label: str
    projection: float
    line: float
    over_probability: float
    under_probability: float
    over_probability_with_availability: float | None = None
    under_probability_with_availability: float | None = None
    lines: list[PropLine]
    # Set when a sportsbook line is available. ``line`` then equals
    # ``book_line`` and the probabilities are the model's price at that line.
    line_source: str = "model"
    book_line: float | None = None
    book_over_price: float | None = None
    book_under_price: float | None = None
    bookmaker: str | None = None
    book_updated_at: str | None = None


class PlayerProps(BaseModel):
    player_id: int
    name: str
    team: str
    opponent: str
    is_home: bool
    play_probability: float
    projected_minutes: float
    markets: dict[str, PropMarket]


class PlayerSuggestion(BaseModel):
    """A model lean or spotlight for one player market."""

    kind: str  # "value" when a book price exists, "projection" otherwise
    player_id: int
    name: str
    team: str
    opponent: str
    stat: str
    label: str
    direction: str  # over | under
    line: float | None = None
    projection: float
    model_probability: float
    implied_probability: float | None = None
    book_price: float | None = None
    bookmaker: str | None = None
    ev: float | None = None
    play_probability: float
    projected_minutes: float
    reason: str


class GameProps(BaseModel):
    game_id: str
    date: str
    home_team: str
    away_team: str
    home_name: str
    away_name: str
    players: list[PlayerProps]
    suggestions: list[PlayerSuggestion] = Field(default_factory=list)


class PropsSlate(BaseModel):
    date: str
    model_version: str
    generated_at: str
    games: list[GameProps]


class PropDate(BaseModel):
    date: str
    games: int


class PropDates(BaseModel):
    dates: list[PropDate]


# -- internal slate state ---------------------------------------------------


@dataclass(frozen=True)
class GameInfo:
    db_id: int
    game_id: str
    date: date
    home_team_id: int
    away_team_id: int
    home_abbr: str
    away_abbr: str
    home_name: str
    away_name: str


@dataclass
class SlateContext:
    target: date
    model_version: str
    games: list[GameInfo]
    features: pd.DataFrame
    predictions: dict[str, np.ndarray]
    artifact: PropModelArtifact
    games_by_id: dict[int, GameInfo] = field(default_factory=dict)
    player_rows: dict[int, int] = field(default_factory=dict)


_CACHE_LOCK = threading.Lock()
_DATASET_CACHE: dict[tuple, PlayerDataset] = {}
_SLATE_CACHE: OrderedDict[tuple, SlateContext] = OrderedDict()
_ARTIFACT_CACHE: dict[tuple[str, int], PropModelArtifact] = {}

_SLATE_CACHE_SIZE = 6
_PROB_DIGITS = 3


def clear_player_caches() -> None:
    """Drop every in-process cache (used by tests and after a retrain)."""
    with _CACHE_LOCK:
        _DATASET_CACHE.clear()
        _SLATE_CACHE.clear()
        _ARTIFACT_CACHE.clear()


def _round(value: float, digits: int = _PROB_DIGITS) -> float:
    return float(round(float(value), digits))


def _final_signature(
    session: Session,
) -> tuple[int, int, str, int, int]:
    """Identity of the completed-game snapshot the feature frame was built on.

    Box-score rows are part of the key: a game can become final a few seconds
    before its player stats are published/inserted. Without the stat count, a
    props request in that window could cache a dataset with the new final game
    but without its players, and the later box-score write would not invalidate
    it.
    """
    count, max_id, latest = session.execute(
        select(
            func.count(Game.id),
            func.max(Game.id),
            func.max(Game.game_date),
        ).where(
            Game.status == "final",
            Game.home_points.is_not(None),
            Game.away_points.is_not(None),
        )
    ).one()
    stat_count, max_stat_id = session.execute(
        select(
            func.count(PlayerGameStat.id),
            func.max(PlayerGameStat.id),
        )
    ).one()
    return (
        int(count or 0),
        int(max_id or 0),
        str(latest or ""),
        int(stat_count or 0),
        int(max_stat_id or 0),
    )


def get_player_dataset(session: Session) -> PlayerDataset:
    """The full featurised history, cached until a new final game appears."""
    key = _final_signature(session)
    with _CACHE_LOCK:
        cached = _DATASET_CACHE.get(key)
    if cached is not None:
        return cached

    dataset = build_player_dataset(session)
    with _CACHE_LOCK:
        _DATASET_CACHE.clear()
        _DATASET_CACHE[key] = dataset
    return dataset


def get_player_artifact() -> PropModelArtifact:
    """Load the model bundle, reloading when its metadata file changes."""
    directory = Path(settings.player_model_dir)
    metadata = directory / "artifact.json"
    if not metadata.exists() or not model_is_ready(directory):
        raise PlayerModelNotReadyError(
            "player prop models are not available — run "
            "`python -m scripts.train_players`"
        )
    key = (str(directory.resolve()), metadata.stat().st_mtime_ns)
    with _CACHE_LOCK:
        cached = _ARTIFACT_CACHE.get(key)
    if cached is not None:
        return cached

    artifact = PropModelArtifact.load(directory)
    with _CACHE_LOCK:
        _ARTIFACT_CACHE.clear()
        _ARTIFACT_CACHE[key] = artifact
    return artifact


def available_dates(session: Session) -> PropDates:
    """Upcoming slate dates with game counts, earliest first."""
    rows = session.execute(
        select(Game.game_date, func.count(Game.id))
        .where(Game.status == "scheduled")
        .group_by(Game.game_date)
        .order_by(Game.game_date)
    ).all()
    return PropDates(
        dates=[
            PropDate(date=game_date.isoformat(), games=int(count))
            for game_date, count in rows
        ]
    )


def default_slate_date(session: Session) -> date | None:
    """The next date with scheduled games."""
    return session.scalar(
        select(func.min(Game.game_date)).where(Game.status == "scheduled")
    )


def _load_games(
    session: Session, target: date, status: str = "scheduled"
) -> list[GameInfo]:
    games = session.execute(
        select(Game)
        .options(joinedload(Game.home_team), joinedload(Game.away_team))
        .where(Game.status == status, Game.game_date == target)
        .order_by(Game.home_team_id, Game.id)
    ).scalars().all()
    return [
        GameInfo(
            db_id=game.id,
            game_id=game.nba_game_id,
            date=game.game_date,
            home_team_id=game.home_team_id,
            away_team_id=game.away_team_id,
            home_abbr=game.home_team.abbr,
            away_abbr=game.away_team.abbr,
            home_name=game.home_team.name,
            away_name=game.away_team.name,
        )
        for game in games
    ]


def _season_for(game_date: date) -> int:
    """NBA season start year (October 2026 -> 2026)."""
    return game_date.year if game_date.month >= 7 else game_date.year - 1


def _fixtures(games: list[GameInfo]) -> pd.DataFrame:
    rows: list[dict] = []
    for game in games:
        for team_id, opponent_id, is_home in (
            (game.home_team_id, game.away_team_id, 1.0),
            (game.away_team_id, game.home_team_id, 0.0),
        ):
            rows.append(
                {
                    "game_id": game.db_id,
                    "nba_game_id": game.game_id,
                    "season": _season_for(game.date),
                    "game_date": pd.Timestamp(game.date),
                    "team_id": team_id,
                    "opponent_team_id": opponent_id,
                    "is_home": is_home,
                }
            )
    return pd.DataFrame(rows)


def build_slate_context(
    target: date,
    games: list[GameInfo],
    dataset: PlayerDataset,
    artifact: PropModelArtifact,
) -> SlateContext:
    """Score point-in-time features for an arbitrary set of fixtures.

    Used by :func:`load_slate_context` for upcoming games and by the historical
    parlay replay, which supplies completed games and a full-history dataset.
    Either way ``upcoming_player_features`` only reads rows before each fixture
    date, so the snapshot stays leakage-free.
    """
    fixtures = _fixtures(games)
    features = upcoming_player_features(dataset, fixtures)
    if not features.empty:
        features = features.reset_index(drop=True)
        predictions = artifact.predict_all(features)
    else:
        predictions = {}

    return SlateContext(
        target=target,
        model_version=artifact.version,
        games=games,
        features=features,
        predictions=predictions,
        artifact=artifact,
        games_by_id={game.db_id: game for game in games},
        player_rows=(
            {}
            if features.empty
            else {
                int(row.player_id): int(index)
                for index, row in features.iterrows()
            }
        ),
    )


def load_slate_context(
    session: Session,
    target: date | None = None,
    *,
    status: str = "scheduled",
    use_cache: bool = True,
) -> SlateContext:
    """Build (or reuse) the feature/prediction snapshot for one slate.

    ``status="final"`` replays a completed slate. The feature builder filters
    every history slice to dates before the fixture, so the full current
    dataset can be reused without leaking results into the replay.
    """
    resolved = target or default_slate_date(session)
    if resolved is None:
        raise SlateNotFoundError("no upcoming games are scheduled")

    artifact = get_player_artifact()
    signature = _final_signature(session)
    cache_key = (signature, resolved.isoformat(), artifact.version, status)
    if use_cache:
        with _CACHE_LOCK:
            cached = _SLATE_CACHE.get(cache_key)
            if cached is not None:
                _SLATE_CACHE.move_to_end(cache_key)
                return cached

    games = _load_games(session, resolved, status)
    if not games:
        raise SlateNotFoundError(
            f"no {status} games on {resolved.isoformat()}"
        )

    dataset = get_player_dataset(session)
    context = build_slate_context(resolved, games, dataset, artifact)
    if use_cache:
        with _CACHE_LOCK:
            _SLATE_CACHE[cache_key] = context
            while len(_SLATE_CACHE) > _SLATE_CACHE_SIZE:
                _SLATE_CACHE.popitem(last=False)
    return context


def default_prop_line(projection: float) -> float:
    """The UI's primary half-point line for a projection."""
    return max(0.5, math.floor(projection) + 0.5)


def _line_grid(
    projection: float, anchor: float | None = None
) -> tuple[list[float], float]:
    """Five consecutive half-point lines with the center in the grid.

    When a sportsbook line exists it becomes the center, so the board's primary
    line and the simulated alternative lines stay anchored to the real market.
    """
    center = float(anchor) if anchor is not None else default_prop_line(projection)
    start = max(0.5, center - 2.0)
    lines = [start + offset for offset in range(5)]
    return lines, center


def _market(
    artifact: PropModelArtifact,
    stat: str,
    projection: float,
    trailing_minutes: float,
    play_probability: float,
    book: BookQuote | None = None,
) -> PropMarket:
    lines, default_line = _line_grid(
        projection, anchor=book.line if book is not None else None
    )
    prices: list[PropLine] = []
    for line in lines:
        over = artifact.over_probability(
            stat, projection, line, trailing_minutes
        )
        prices.append(
            PropLine(
                line=line,
                over_probability=_round(over),
                under_probability=_round(1.0 - over),
            )
        )

    default_over = artifact.over_probability(
        stat, projection, default_line, trailing_minutes
    )
    play = float(np.clip(play_probability, 0.0, 1.0))
    # With the availability overlay a DNP is a loss on either side, so both
    # prices are scaled by the chance the player appears.
    return PropMarket(
        stat=stat,
        label=PROP_STAT_LABELS[stat],
        projection=_round(projection, 1),
        line=default_line,
        over_probability=_round(default_over),
        under_probability=_round(1.0 - default_over),
        over_probability_with_availability=_round(play * default_over),
        under_probability_with_availability=_round(play * (1.0 - default_over)),
        lines=prices,
        line_source="book" if book is not None else "model",
        book_line=book.line if book is not None else None,
        book_over_price=book.over_price if book is not None else None,
        book_under_price=book.under_price if book is not None else None,
        bookmaker=book.sportsbook if book is not None else None,
        book_updated_at=(
            book.captured_at.isoformat() if book is not None else None
        ),
    )


def _player_props(
    context: SlateContext,
    index: int,
    names: dict[int, str],
    book_quotes: dict[str, BookQuote] | None = None,
) -> PlayerProps:
    row = context.features.iloc[index]
    game = context.games_by_id[int(row["game_id"])]
    team_id = int(row["team_id"])
    is_home = team_id == game.home_team_id
    player_id = int(row["player_id"])
    trailing = float(row["min_avg_10"]) if pd.notna(row["min_avg_10"]) else float("nan")
    play_probability = float(context.predictions["availability"][index])
    book_quotes = book_quotes or {}

    markets = {
        stat: _market(
            context.artifact,
            stat,
            float(context.predictions[stat][index]),
            trailing,
            play_probability,
            book=book_quotes.get(stat),
        )
        for stat in PROP_STATS
    }
    return PlayerProps(
        player_id=player_id,
        name=names[player_id],
        team=game.home_abbr if is_home else game.away_abbr,
        opponent=game.away_abbr if is_home else game.home_abbr,
        is_home=is_home,
        play_probability=_round(play_probability),
        projected_minutes=_round(float(context.predictions["minutes"][index]), 1),
        markets=markets,
    )


def slate_projections(context: SlateContext) -> dict[tuple[int, str], float]:
    """Player/stat projection map, keyed for book-line selection."""
    return {
        (int(player_id), stat): float(context.predictions[stat][index])
        for player_id, index in context.player_rows.items()
        for stat in PROP_STATS
    }


def _suggestion_reason(
    direction: str,
    probability: float,
    implied: float,
    ev: float,
) -> str:
    return (
        f"Model {probability:.1%} {direction} vs book {implied:.1%} "
        f"implied · {ev:+.1%} EV"
    )


def _build_suggestions(players: list[PlayerProps]) -> list[PlayerSuggestion]:
    """Rank a small, explainable set of player-prop leans.

    A value lean needs a real book line, a plausible availability/minutes
    profile, a non-extreme model probability, and positive EV. If no book-backed
    lean clears those filters, fall back to the top projected scorer so the
    section still gives the user something useful without implying value.
    """
    candidates: list[PlayerSuggestion] = []
    for player in players:
        if player.play_probability < 0.75 or player.projected_minutes < 15:
            continue
        best: PlayerSuggestion | None = None
        for stat, market in player.markets.items():
            if market.line_source != "book":
                continue
            line = market.book_line if market.book_line is not None else market.line
            for direction, probability, price in (
                ("over", market.over_probability, market.book_over_price),
                ("under", market.under_probability, market.book_under_price),
            ):
                if price is None or price <= 1.0:
                    continue
                if not 0.55 <= probability <= 0.90:
                    continue
                implied = 1.0 / price
                ev = probability * (price - 1.0) - (1.0 - probability)
                if ev < 0.02:
                    continue
                suggestion = PlayerSuggestion(
                    kind="value",
                    player_id=player.player_id,
                    name=player.name,
                    team=player.team,
                    opponent=player.opponent,
                    stat=stat,
                    label=market.label,
                    direction=direction,
                    line=line,
                    projection=market.projection,
                    model_probability=_round(probability),
                    implied_probability=_round(implied),
                    book_price=price,
                    bookmaker=market.bookmaker,
                    ev=_round(ev),
                    play_probability=player.play_probability,
                    projected_minutes=player.projected_minutes,
                    reason=_suggestion_reason(direction, probability, implied, ev),
                )
                if best is None or (suggestion.ev or 0.0) > (best.ev or 0.0):
                    best = suggestion
        if best is not None:
            candidates.append(best)

    candidates.sort(key=lambda item: (-(item.ev or 0.0), item.name))
    if candidates:
        return candidates[:3]

    fallback: list[PlayerSuggestion] = []
    for player in players:
        if player.play_probability < 0.75 or player.projected_minutes < 10:
            continue
        stat = "points" if "points" in player.markets else next(
            iter(player.markets), None
        )
        if stat is None:
            continue
        market = player.markets[stat]
        fallback.append(
            PlayerSuggestion(
                kind="projection",
                player_id=player.player_id,
                name=player.name,
                team=player.team,
                opponent=player.opponent,
                stat=stat,
                label=market.label,
                direction="over",
                line=market.line,
                projection=market.projection,
                model_probability=market.over_probability,
                play_probability=player.play_probability,
                projected_minutes=player.projected_minutes,
                reason=(
                    f"Top projected {market.label.lower()} · "
                    f"{player.projected_minutes:.1f} min"
                ),
            )
        )
    fallback.sort(key=lambda item: (-item.projection, item.name))
    return fallback[:3]


def render_slate(
    context: SlateContext, book_board: BookBoard | None = None
) -> PropsSlate:
    """Turn a slate context into the API response."""
    if context.features.empty:
        players_by_game: dict[int, list[int]] = {}
        names: dict[int, str] = {}
    else:
        fallbacks = {
            int(row.player_id): str(row.player_name)
            for row in context.features.itertuples(index=False)
        }
        names = resolve_names(list(fallbacks), fallbacks)
        players_by_game = {}
        for index, row in context.features.iterrows():
            players_by_game.setdefault(int(row["game_id"]), []).append(int(index))

    quotes_by_player: dict[int, dict[str, BookQuote]] = {}
    if book_board is not None:
        for (player_id, stat), quote in book_board.quotes.items():
            quotes_by_player.setdefault(player_id, {})[stat] = quote

    games: list[GameProps] = []
    for game in context.games:
        indexes = players_by_game.get(game.db_id, [])
        players = [
            _player_props(
                context,
                index,
                names,
                quotes_by_player.get(int(context.features.iloc[index]["player_id"])),
            )
            for index in indexes
        ]
        players.sort(
            key=lambda player: (-player.projected_minutes, player.name)
        )
        games.append(
            GameProps(
                game_id=game.game_id,
                date=game.date.isoformat(),
                home_team=game.home_abbr,
                away_team=game.away_abbr,
                home_name=game.home_name,
                away_name=game.away_name,
                players=players,
                suggestions=_build_suggestions(players),
            )
        )
    games.sort(key=lambda game: (game.home_team, game.away_team))
    return PropsSlate(
        date=context.target.isoformat(),
        model_version=context.model_version,
        generated_at=datetime.now(UTC).isoformat(),
        games=games,
    )


def build_slate(session: Session, target: date | None = None) -> PropsSlate:
    """Projection card for a date (defaults to the next scheduled slate)."""
    context = load_slate_context(session, target)
    board = load_book_board(
        session,
        context.games_by_id,
        slate_projections(context),
    )
    return render_slate(context, board)


def player_market_lines(context: SlateContext, player_id: int) -> dict[str, float]:
    """The default line per market for a player (used by the parlay UI/tests)."""
    index = context.player_rows.get(int(player_id))
    if index is None:
        return {}
    return {
        stat: _line_grid(float(context.predictions[stat][index]))[1]
        for stat in PROP_STATS
    }


__all__ = [
    "GameInfo",
    "GameProps",
    "PlayerModelNotReadyError",
    "PlayerProps",
    "PropDate",
    "PropDates",
    "PropLine",
    "PropMarket",
    "PropsSlate",
    "SlateContext",
    "SlateNotFoundError",
    "available_dates",
    "build_slate",
    "clear_player_caches",
    "default_slate_date",
    "get_player_artifact",
    "get_player_dataset",
    "load_slate_context",
    "player_market_lines",
    "render_slate",
]
