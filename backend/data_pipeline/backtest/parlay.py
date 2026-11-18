"""Replay completed slates and measure parlay calibration.

The live endpoint prices a parlay by Monte Carlo: one Gaussian copula per
player, independent across players, with an optional availability overlay.
This module replays completed slates through exactly those probabilities and
settles each sampled parlay against the real box score. It answers the
question the training report cannot: *when the engine says 8%, does the parlay
happen 8% of the time?*

Design choices that keep the replay honest:

* **Point in time.** ``build_slate_context`` receives completed games as
  fixtures, and the feature builder only reads rows before each fixture date.
  A backtest on 2026 never sees a 2026 result in its features.
* **Same arithmetic as serving.** Leg probabilities come from
  ``PropModelArtifact.over_probability``; joint probabilities come from the
  same copula simulation with the same seed. The independent-players
  assumption is kept, because that is what the product currently quotes.
* **Settlement respects availability.** The conditional report counts only
  players who appeared. The availability report counts a DNP as a loss, which
  is the endpoint's overlay semantics.

Run from ``backend/``::

    python -m scripts.backtest_parlay
"""

from __future__ import annotations

import math
import warnings
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Game, PlayerGameStat
from app.services.odds import BookBoard, load_book_board
from app.services.player_predictor import (
    SlateContext,
    default_prop_line,
    get_player_artifact,
    load_slate_context,
    slate_projections,
)
from data_pipeline.features.player_schemas import PROP_STATS

COMPOSITIONS: tuple[str, ...] = ("same_player", "same_game", "cross_game")

_LEG_BIN_EDGES = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
_JOINT_BIN_EDGES = (
    0.0,
    0.005,
    0.01,
    0.02,
    0.05,
    0.10,
    0.20,
    0.40,
    0.60,
    0.80,
    1.0,
)
_LOG_LOSS_EPS = 1e-4
_ROI_EDGE_BANDS: tuple[tuple[float, float], ...] = (
    (0.0, 0.05),
    (0.05, 0.10),
    (0.10, 0.20),
    (0.20, math.inf),
)


# -- report models ----------------------------------------------------------


@dataclass
class ReliabilityBin:
    lower: float
    upper: float
    n: int
    mean_prediction: float
    observed: float


@dataclass
class CalibrationMetrics:
    n: int
    base_rate: float
    mean_prediction: float
    brier: float
    log_loss: float
    brier_skill: float | None
    calibration_slope: float | None
    calibration_intercept: float | None
    ece: float
    bins: list[ReliabilityBin] = field(default_factory=list)


@dataclass
class MetricsGroup:
    scope: str
    keys: dict[str, str | int]
    metrics: CalibrationMetrics


@dataclass
class BacktestConfig:
    start: date | None = None
    end: date | None = None
    season: int | None = None
    leg_counts: tuple[int, ...] = (2, 3, 4, 5, 6)
    samples_per_bucket: int = 12
    draws: int = 5_000
    seed: int = 17
    stats: tuple[str, ...] = tuple(PROP_STATS)
    use_book_lines: bool = False
    min_edge: float = 0.02


@dataclass
class RoiGroup:
    """Flat-stake results for the parlays that cleared an edge threshold."""

    scope: str
    keys: dict[str, str | int]
    n: int
    wins: int
    dnps: int
    played: int
    hit_rate: float
    mean_model: float
    mean_implied: float
    mean_edge: float
    roi: float
    calibration: CalibrationMetrics


@dataclass
class ValueBet:
    date: date
    composition: str
    legs: int
    bookmaker: str
    price: float
    model_probability: float
    implied_probability: float
    edge: float
    won: bool
    dnp: bool


@dataclass
class BacktestReport:
    generated_at: str
    model_version: str
    window: dict[str, str | int]
    config: dict[str, Any]
    dates: int
    games: int
    samples: int
    joint: dict[str, list[MetricsGroup]]
    legs: dict[str, list[MetricsGroup]]
    skipped_games: list[str] = field(default_factory=list)
    bookmakers: list[str] = field(default_factory=list)
    book_slates: int = 0
    book_quotes: int = 0
    book_priced: int = 0
    book_skipped: list[str] = field(default_factory=list)
    book: list[RoiGroup] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# -- calibration math -------------------------------------------------------


def _clip(probabilities: np.ndarray) -> np.ndarray:
    return np.clip(np.asarray(probabilities, dtype=float), _LOG_LOSS_EPS, 1 - _LOG_LOSS_EPS)


def _logit(probabilities: np.ndarray) -> np.ndarray:
    p = _clip(probabilities)
    return np.log(p / (1.0 - p))


def _calibration_fit(
    probabilities: np.ndarray, outcomes: np.ndarray
) -> tuple[float | None, float | None]:
    """Slope and intercept from regressing the outcome on logit(probability).

    A slope of 1 means quoted odds need no adjustment; below 1 means the model
    is overconfident, above 1 means it is underconfident.
    """
    if len(outcomes) < 20 or np.unique(outcomes).size < 2:
        return None, None
    x = _logit(probabilities).reshape(-1, 1)
    model = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1_000)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model.fit(x, outcomes)
    except (ValueError, FloatingPointError):
        return None, None
    return float(model.coef_[0, 0]), float(model.intercept_[0])


def _reliability_bins(
    probabilities: np.ndarray, outcomes: np.ndarray, edges: Sequence[float]
) -> list[ReliabilityBin]:
    bins: list[ReliabilityBin] = []
    for lower, upper in pairwise(edges):
        if lower == edges[0]:
            mask = (probabilities >= lower) & (probabilities <= upper)
        else:
            mask = (probabilities > lower) & (probabilities <= upper)
        count = int(mask.sum())
        if count == 0:
            continue
        bins.append(
            ReliabilityBin(
                lower=float(lower),
                upper=float(upper),
                n=count,
                mean_prediction=float(probabilities[mask].mean()),
                observed=float(outcomes[mask].mean()),
            )
        )
    return bins


def calibration_metrics(
    probabilities: Iterable[float],
    outcomes: Iterable[bool],
    *,
    edges: Sequence[float] = _LEG_BIN_EDGES,
) -> CalibrationMetrics:
    """Brier, log loss, base-rate skill, slope, and reliability bins."""
    p = np.asarray(list(probabilities), dtype=float)
    y = np.asarray(list(outcomes), dtype=bool)
    if p.size == 0:
        return CalibrationMetrics(
            n=0,
            base_rate=float("nan"),
            mean_prediction=float("nan"),
            brier=float("nan"),
            log_loss=float("nan"),
            brier_skill=None,
            calibration_slope=None,
            calibration_intercept=None,
            ece=float("nan"),
        )

    base = float(y.mean())
    brier = float(np.mean((p - y.astype(float)) ** 2))
    clipped = _clip(p)
    log_loss = float(
        -np.mean(
            y.astype(float) * np.log(clipped)
            + (1.0 - y.astype(float)) * np.log(1.0 - clipped)
        )
    )
    base_brier = base * (1.0 - base)
    brier_skill = (1.0 - brier / base_brier) if base_brier > 0 else None
    slope, intercept = _calibration_fit(p, y)
    bins = _reliability_bins(p, y, edges)
    ece = float(
        sum(bin_.n / p.size * abs(bin_.observed - bin_.mean_prediction) for bin_ in bins)
    )

    return CalibrationMetrics(
        n=int(p.size),
        base_rate=base,
        mean_prediction=float(p.mean()),
        brier=brier,
        log_loss=log_loss,
        brier_skill=brier_skill,
        calibration_slope=slope,
        calibration_intercept=intercept,
        ece=ece,
        bins=bins,
    )


# -- candidate pool ---------------------------------------------------------


@dataclass(frozen=True)
class LegSpec:
    player_id: int
    game_db_id: int
    stat: str
    line: float
    direction: str
    conditional_probability: float
    play_probability: float
    price: float | None = None
    bookmaker: str | None = None


@dataclass(frozen=True)
class LegOption:
    stat: str
    line: float
    over_probability: float
    over_price: float | None = None
    under_price: float | None = None
    bookmaker: str | None = None


@dataclass(frozen=True)
class PlayerOption:
    player_id: int
    game_db_id: int
    play_probability: float
    legs: dict[str, LegOption]


@dataclass
class SlatePool:
    date: date
    players: dict[int, PlayerOption]
    by_game: dict[int, list[int]]


def _slate_pool(
    context: SlateContext,
    stats: Sequence[str],
    board: BookBoard | None = None,
) -> SlatePool:
    """Candidate legs for one slate.

    With ``board`` the pool is restricted to player-markets the books actually
    priced, so a book-line replay never mixes synthesized lines into the
    market comparison. Without it every player gets a half-point line around
    the model projection, which is the serving default.
    """
    players: dict[int, PlayerOption] = {}
    by_game: dict[int, list[int]] = defaultdict(list)
    for player_id, index in context.player_rows.items():
        row = context.features.iloc[index]
        minutes = (
            float(row["min_avg_10"]) if pd.notna(row["min_avg_10"]) else float("nan")
        )
        options: dict[str, LegOption] = {}
        for stat in stats:
            projection = float(context.predictions[stat][index])
            if board is not None:
                quote = board.quotes.get((int(player_id), stat))
                if quote is None:
                    continue
                options[stat] = LegOption(
                    stat=stat,
                    line=quote.line,
                    over_probability=float(
                        context.artifact.over_probability(
                            stat, projection, quote.line, minutes
                        )
                    ),
                    over_price=quote.over_price,
                    under_price=quote.under_price,
                    bookmaker=quote.sportsbook,
                )
                continue
            line = default_prop_line(projection)
            options[stat] = LegOption(
                stat=stat,
                line=line,
                over_probability=float(
                    context.artifact.over_probability(stat, projection, line, minutes)
                ),
            )
        if not options:
            continue
        game_db_id = int(row["game_id"])
        players[int(player_id)] = PlayerOption(
            player_id=int(player_id),
            game_db_id=game_db_id,
            play_probability=float(context.predictions["availability"][index]),
            legs=options,
        )
        by_game[game_db_id].append(int(player_id))
    return SlatePool(date=context.target, players=players, by_game=dict(by_game))


def _make_leg(player: PlayerOption, stat: str, rng: np.random.Generator) -> LegSpec:
    option = player.legs[stat]
    over = bool(rng.integers(0, 2))
    return LegSpec(
        player_id=player.player_id,
        game_db_id=player.game_db_id,
        stat=stat,
        line=option.line,
        direction="over" if over else "under",
        conditional_probability=(
            option.over_probability if over else 1.0 - option.over_probability
        ),
        play_probability=player.play_probability,
        price=option.over_price if over else option.under_price,
        bookmaker=option.bookmaker,
    )


def _can_sample(pool: SlatePool, composition: str, leg_count: int) -> bool:
    if composition == "same_player":
        return any(len(player.legs) >= leg_count for player in pool.players.values())
    if composition == "same_game":
        return any(len(players) >= leg_count for players in pool.by_game.values())
    return len(pool.by_game) >= leg_count


def sample_legs(
    pool: SlatePool, composition: str, leg_count: int, rng: np.random.Generator
) -> tuple[LegSpec, ...] | None:
    """Draw one leg set with a fixed structural composition."""
    if not _can_sample(pool, composition, leg_count):
        return None

    if composition == "same_player":
        eligible = [
            player for player in pool.players.values() if len(player.legs) >= leg_count
        ]
        player = eligible[int(rng.integers(0, len(eligible)))]
        stats = sorted(player.legs)
        chosen = rng.choice(len(stats), size=leg_count, replace=False)
        return tuple(_make_leg(player, stats[int(index)], rng) for index in sorted(chosen))

    if composition == "same_game":
        eligible_games = [
            game_id
            for game_id, players in pool.by_game.items()
            if len(players) >= leg_count
        ]
        game_id = eligible_games[int(rng.integers(0, len(eligible_games)))]
        player_ids = rng.choice(
            np.asarray(pool.by_game[game_id]), size=leg_count, replace=False
        )
        legs = []
        for player_id in player_ids:
            player = pool.players[int(player_id)]
            stat = sorted(player.legs)[int(rng.integers(0, len(player.legs)))]
            legs.append(_make_leg(player, stat, rng))
        return tuple(legs)

    eligible_games = [game_id for game_id, players in pool.by_game.items() if players]
    chosen_games = rng.choice(
        np.asarray(eligible_games), size=leg_count, replace=False
    )
    legs = []
    for game_id in chosen_games:
        player_id = pool.by_game[int(game_id)][
            int(rng.integers(0, len(pool.by_game[int(game_id)])))
        ]
        player = pool.players[int(player_id)]
        stat = sorted(player.legs)[int(rng.integers(0, len(player.legs)))]
        legs.append(_make_leg(player, stat, rng))
    return tuple(legs)


# -- settlement -------------------------------------------------------------


@dataclass(frozen=True)
class ActualLine:
    played: bool
    points: float
    rebounds: float
    assists: float
    fg3_made: float

    def value(self, stat: str) -> float:
        if stat == "pra":
            return self.points + self.rebounds + self.assists
        return float(getattr(self, stat))


def load_actuals(
    session: Session, game_db_ids: Sequence[int]
) -> dict[tuple[int, int], ActualLine]:
    """One actual box-score line per player and game."""
    if not game_db_ids:
        return {}
    rows = session.execute(
        select(
            PlayerGameStat.nba_player_id,
            PlayerGameStat.game_id,
            PlayerGameStat.minutes,
            PlayerGameStat.points,
            PlayerGameStat.rebounds,
            PlayerGameStat.assists,
            PlayerGameStat.fg3_made,
        ).where(PlayerGameStat.game_id.in_(list(game_db_ids)))
    ).all()
    actuals: dict[tuple[int, int], ActualLine] = {}
    for player_id, game_id, minutes, points, rebounds, assists, fg3_made in rows:
        played = minutes is not None and float(minutes) > 0
        actuals[(int(player_id), int(game_id))] = ActualLine(
            played=played,
            points=float(points or 0.0),
            rebounds=float(rebounds or 0.0),
            assists=float(assists or 0.0),
            fg3_made=float(fg3_made or 0.0),
        )
    return actuals


@dataclass(frozen=True)
class Sample:
    date: date
    composition: str
    legs: tuple[LegSpec, ...]
    joint_conditional: float
    joint_availability: float
    realized_conditional: bool | None
    realized_availability: bool
    leg_hits: tuple[bool | None, ...]


@dataclass(frozen=True)
class Settlement:
    joint_conditional: float
    joint_availability: float
    realized_conditional: bool | None
    realized_availability: bool
    leg_hits: tuple[bool | None, ...]


def _hit_vector(
    simulation: dict[int, dict[str, np.ndarray]],
    leg: LegSpec,
    cache: dict[tuple[int, str, float, str], np.ndarray],
) -> np.ndarray:
    key = (leg.player_id, leg.stat, leg.line, leg.direction)
    cached = cache.get(key)
    if cached is not None:
        return cached
    values = simulation[leg.player_id][leg.stat]
    hit = values > leg.line if leg.direction == "over" else values < leg.line
    cache[key] = hit
    return hit


def _settle(
    legs: tuple[LegSpec, ...],
    simulation: dict[int, dict[str, np.ndarray]],
    actuals: dict[tuple[int, int], ActualLine],
    hit_cache: dict[tuple[int, str, float, str], np.ndarray],
) -> Settlement:
    hits: list[bool | None] = []
    for leg in legs:
        actual = actuals.get((leg.player_id, leg.game_db_id))
        if actual is None or not actual.played:
            hits.append(None)
            continue
        value = actual.value(leg.stat)
        hits.append(value > leg.line if leg.direction == "over" else value < leg.line)

    vectors = [_hit_vector(simulation, leg, hit_cache) for leg in legs]
    joint_conditional = float(np.mean(np.logical_and.reduce(vectors)))
    availability_factor = float(
        np.prod([leg.play_probability for leg in legs], dtype=float)
    )
    realized_availability = all(hit is True for hit in hits)
    realized_conditional = (
        all(hit is True for hit in hits)
        if all(hit is not None for hit in hits)
        else None
    )
    return Settlement(
        joint_conditional=joint_conditional,
        joint_availability=joint_conditional * availability_factor,
        realized_conditional=realized_conditional,
        realized_availability=realized_availability,
        leg_hits=tuple(hits),
    )


# -- replay -----------------------------------------------------------------


def _season_for(game_date: date) -> int:
    return game_date.year if game_date.month >= 7 else game_date.year - 1


def completed_dates(
    session: Session,
    *,
    start: date | None = None,
    end: date | None = None,
    season: int | None = None,
) -> list[date]:
    stmt = select(Game.game_date).where(
        Game.status == "final",
        Game.home_points.is_not(None),
        Game.away_points.is_not(None),
    )
    if season is not None:
        stmt = stmt.where(Game.season == season)
    if start is not None:
        stmt = stmt.where(Game.game_date >= start)
    if end is not None:
        stmt = stmt.where(Game.game_date <= end)
    rows = session.execute(stmt.distinct().order_by(Game.game_date)).scalars().all()
    return [row for row in rows if row is not None]


def _resolve_window(
    session: Session, config: BacktestConfig
) -> tuple[list[date], int]:
    season = config.season
    if config.start is None and config.end is None and season is None:
        season = _season_for(datetime.now(UTC).date())
    dates = completed_dates(
        session, start=config.start, end=config.end, season=season
    )
    if not dates:
        detail = f" for season {season}" if season is not None else ""
        raise ValueError(f"no completed games to replay{detail}")
    if season is None:
        season = _season_for(dates[-1])
    return dates, season


def run_backtest(session: Session, config: BacktestConfig | None = None) -> BacktestReport:
    """Replay completed slates and return leg/joint calibration groups."""
    config = config or BacktestConfig()
    dates, season = _resolve_window(session, config)
    artifact = get_player_artifact()
    samples: list[Sample] = []
    value_bets: list[ValueBet] = []
    game_count = 0
    sampled_dates: set[date] = set()
    skipped_games: list[str] = []
    bookmakers: set[str] = set()
    book_skipped: list[str] = []
    book_slates = 0
    book_quotes = 0
    book_priced = 0

    for target in dates:
        context = load_slate_context(
            session, target, status="final", use_cache=False
        )
        board: BookBoard | None = None
        if config.use_book_lines:
            # The archive stores a date, not a tip-off time, so accept every
            # quote captured through the morning after the game. Books stop
            # quoting once a game starts, so this is a generous pre-game
            # window rather than a deliberate look-ahead.
            cutoff = datetime.combine(
                target + timedelta(days=1), time(12, 0), tzinfo=UTC
            )
            board = load_book_board(
                session,
                context.games_by_id,
                slate_projections(context),
                before=cutoff,
            )
            if board.bookmaker is None:
                book_skipped.append(target.isoformat())
                continue
        pool = _slate_pool(context, config.stats, board)
        if not pool.players:
            continue
        game_ids = set(pool.by_game)
        with_stats = {
            int(game_id)
            for game_id in session.execute(
                select(PlayerGameStat.game_id)
                .where(PlayerGameStat.game_id.in_(list(game_ids)))
                .distinct()
            ).scalars()
        }
        # A final without a published box score would settle every player as a
        # DNP and poison the availability numbers. Leave that game out (not the
        # whole slate); rerun the replay once its stats land.
        incomplete = game_ids - with_stats
        if incomplete:
            for game_id in sorted(incomplete):
                game = context.games_by_id.get(game_id)
                label = game.game_id if game is not None else str(game_id)
                skipped_games.append(f"{target.isoformat()}:{label}")
            pool.players = {
                player_id: player
                for player_id, player in pool.players.items()
                if player.game_db_id not in incomplete
            }
            pool.by_game = {
                game_id: players
                for game_id, players in pool.by_game.items()
                if game_id not in incomplete
            }
            if not pool.players:
                continue
        game_count += len(pool.by_game)
        if board is not None and board.bookmaker is not None:
            book_slates += 1
            bookmakers.add(board.bookmaker)
            book_quotes += sum(
                len(player.legs) for player in pool.players.values()
            )
        actuals = load_actuals(session, list(pool.by_game))
        means = {
            player_id: {
                stat: float(context.predictions[stat][context.player_rows[player_id]])
                for stat in config.stats
            }
            for player_id in pool.players
        }
        trailing = {
            player_id: (
                float(context.features.iloc[index]["min_avg_10"])
                if pd.notna(context.features.iloc[index]["min_avg_10"])
                else float("nan")
            )
            for player_id, index in context.player_rows.items()
            if player_id in pool.players
        }
        simulation = context.artifact.simulate(
            means,
            trailing,
            draws=config.draws,
            include_availability=False,
            seed=config.seed + target.toordinal(),
        )
        hit_cache: dict[tuple[int, str, float, str], np.ndarray] = {}
        rng = np.random.default_rng(config.seed + target.toordinal() * 31)
        sample_count_before = len(samples)

        for leg_count in config.leg_counts:
            for composition in COMPOSITIONS:
                if not _can_sample(pool, composition, leg_count):
                    continue
                for _ in range(config.samples_per_bucket):
                    legs = sample_legs(pool, composition, leg_count, rng)
                    if legs is None:
                        continue
                    settled = _settle(legs, simulation, actuals, hit_cache)
                    sample = Sample(
                        date=target,
                        composition=composition,
                        legs=legs,
                        joint_conditional=settled.joint_conditional,
                        joint_availability=settled.joint_availability,
                        realized_conditional=settled.realized_conditional,
                        realized_availability=settled.realized_availability,
                        leg_hits=settled.leg_hits,
                    )
                    samples.append(sample)
                    if all(leg.price is not None for leg in legs):
                        book_priced += 1
                        bet = _value_bet(sample, config.min_edge)
                        if bet is not None:
                            value_bets.append(bet)
        if len(samples) > sample_count_before:
            sampled_dates.add(target)

    joint = {
        "conditional": _joint_groups(samples, availability=False),
        "availability": _joint_groups(samples, availability=True),
    }
    legs = {
        "conditional": _leg_groups(samples, availability=False),
        "availability": _leg_groups(samples, availability=True),
    }
    if not samples:
        if config.use_book_lines and book_skipped:
            raise ValueError(
                "no parlay samples were generated with book lines; "
                f"{len(book_skipped)} completed slates had no stored quotes "
                "(run scripts.sync_odds first or widen the window)"
            )
        raise ValueError(
            "no parlay samples were generated; check the window, leg counts, "
            "and that the slates have box scores"
        )
    return BacktestReport(
        generated_at=datetime.now(UTC).isoformat(),
        model_version=artifact.version,
        window={
            "start": dates[0].isoformat(),
            "end": dates[-1].isoformat(),
            "season": season,
        },
        config={
            "leg_counts": list(config.leg_counts),
            "samples_per_bucket": config.samples_per_bucket,
            "draws": config.draws,
            "seed": config.seed,
            "stats": list(config.stats),
            "book_lines": config.use_book_lines,
            "min_edge": config.min_edge,
        },
        dates=len(sampled_dates),
        games=game_count,
        samples=len(samples),
        joint=joint,
        legs=legs,
        skipped_games=skipped_games,
        bookmakers=sorted(bookmakers),
        book_slates=book_slates,
        book_quotes=book_quotes,
        book_priced=book_priced,
        book_skipped=book_skipped,
        book=_book_groups(value_bets),
    )


# -- grouping ---------------------------------------------------------------


def _joint_groups(samples: Sequence[Sample], *, availability: bool) -> list[MetricsGroup]:
    rows: list[tuple[str, dict[str, str | int], list[float], list[bool]]] = []

    def add(scope: str, keys: dict[str, str | int], subset: Sequence[Sample]) -> None:
        probabilities: list[float] = []
        outcomes: list[bool] = []
        for sample in subset:
            if availability:
                probabilities.append(sample.joint_availability)
                outcomes.append(sample.realized_availability)
            else:
                if sample.realized_conditional is None:
                    continue
                probabilities.append(sample.joint_conditional)
                outcomes.append(sample.realized_conditional)
        if probabilities:
            rows.append((scope, keys, probabilities, outcomes))

    add("overall", {}, samples)

    by_composition: dict[str, list[Sample]] = defaultdict(list)
    by_legs: dict[int, list[Sample]] = defaultdict(list)
    by_both: dict[tuple[str, int], list[Sample]] = defaultdict(list)
    for sample in samples:
        by_composition[sample.composition].append(sample)
        by_legs[len(sample.legs)].append(sample)
        by_both[(sample.composition, len(sample.legs))].append(sample)

    for composition, subset in sorted(by_composition.items()):
        add("composition", {"composition": composition}, subset)
    for leg_count, subset in sorted(by_legs.items()):
        add("leg_count", {"legs": leg_count}, subset)
    for (composition, leg_count), subset in sorted(by_both.items()):
        add(
            "composition_leg_count",
            {"composition": composition, "legs": leg_count},
            subset,
        )

    return [
        MetricsGroup(
            scope=scope,
            keys=keys,
            metrics=calibration_metrics(probabilities, outcomes, edges=_JOINT_BIN_EDGES),
        )
        for scope, keys, probabilities, outcomes in rows
    ]


def _leg_groups(samples: Sequence[Sample], *, availability: bool) -> list[MetricsGroup]:
    records: list[tuple[str, str, str, float, bool]] = []
    for sample in samples:
        for leg, hit in zip(sample.legs, sample.leg_hits, strict=True):
            if availability:
                records.append(
                    (
                        sample.composition,
                        leg.stat,
                        leg.direction,
                        leg.play_probability * leg.conditional_probability,
                        hit is True,
                    )
                )
            elif hit is not None:
                records.append(
                    (
                        sample.composition,
                        leg.stat,
                        leg.direction,
                        leg.conditional_probability,
                        hit,
                    )
                )

    def add(
        scope: str,
        keys: dict[str, str | int],
        predicate,
    ) -> MetricsGroup | None:
        selected = [record for record in records if predicate(record)]
        if not selected:
            return None
        return MetricsGroup(
            scope=scope,
            keys=keys,
            metrics=calibration_metrics(
                [record[3] for record in selected],
                [record[4] for record in selected],
            ),
        )

    groups: list[MetricsGroup | None] = [add("overall", {}, lambda record: True)]
    compositions = sorted({record[0] for record in records})
    stats = sorted({record[1] for record in records})
    directions = sorted({record[2] for record in records})
    for composition in compositions:
        groups.append(
            add(
                "composition",
                {"composition": composition},
                lambda record, value=composition: record[0] == value,
            )
        )
    for stat in stats:
        groups.append(
            add("stat", {"stat": stat}, lambda record, value=stat: record[1] == value)
        )
    for direction in directions:
        groups.append(
            add(
                "direction",
                {"direction": direction},
                lambda record, value=direction: record[2] == value,
            )
        )
    for stat in stats:
        for direction in directions:
            groups.append(
                add(
                    "stat_direction",
                    {"stat": stat, "direction": direction},
                    lambda record, s=stat, d=direction: record[1] == s
                    and record[2] == d,
                )
            )
    return [group for group in groups if group is not None]


# -- book-line value bets ---------------------------------------------------


def _value_bet(sample: Sample, min_edge: float) -> ValueBet | None:
    """Turn one replay sample into a flat 1-unit bet when the price is generous.

    The model probability is the availability-overlay joint: a DNP settles the
    parlay as a loss. That is stricter than a sportsbook, which voids a DNP leg
    and reprices the rest, so a positive ROI here is a conservative result.
    """
    prices = [leg.price for leg in sample.legs]
    if any(price is None for price in prices):
        return None
    price = float(np.prod([float(price) for price in prices], dtype=float))
    if not math.isfinite(price) or price <= 1.0:
        return None
    implied = 1.0 / price
    edge = sample.joint_availability - implied
    if edge < min_edge:
        return None
    return ValueBet(
        date=sample.date,
        composition=sample.composition,
        legs=len(sample.legs),
        bookmaker=next(
            (leg.bookmaker for leg in sample.legs if leg.bookmaker), ""
        ),
        price=price,
        model_probability=sample.joint_availability,
        implied_probability=implied,
        edge=edge,
        won=sample.realized_availability,
        dnp=any(hit is None for hit in sample.leg_hits),
    )


def _roi_group(
    scope: str, keys: dict[str, str | int], bets: Sequence[ValueBet]
) -> RoiGroup | None:
    if not bets:
        return None
    n = len(bets)
    wins = sum(1 for bet in bets if bet.won)
    dnps = sum(1 for bet in bets if bet.dnp)
    played = n - dnps
    pnl = [
        (bet.price - 1.0) if bet.won else -1.0
        for bet in bets
    ]
    return RoiGroup(
        scope=scope,
        keys=keys,
        n=n,
        wins=wins,
        dnps=dnps,
        played=played,
        hit_rate=(wins / played) if played else float("nan"),
        mean_model=float(np.mean([bet.model_probability for bet in bets])),
        mean_implied=float(np.mean([bet.implied_probability for bet in bets])),
        mean_edge=float(np.mean([bet.edge for bet in bets])),
        roi=float(np.mean(pnl)),
        calibration=calibration_metrics(
            [bet.model_probability for bet in bets],
            [bet.won for bet in bets],
            edges=_JOINT_BIN_EDGES,
        ),
    )


def _book_groups(bets: Sequence[ValueBet]) -> list[RoiGroup]:
    if not bets:
        return []
    groups: list[RoiGroup | None] = [_roi_group("overall", {}, bets)]

    by_legs: dict[int, list[ValueBet]] = defaultdict(list)
    by_composition: dict[str, list[ValueBet]] = defaultdict(list)
    by_book: dict[str, list[ValueBet]] = defaultdict(list)
    for bet in bets:
        by_legs[bet.legs].append(bet)
        by_composition[bet.composition].append(bet)
        by_book[bet.bookmaker or "-"].append(bet)

    for leg_count, subset in sorted(by_legs.items()):
        groups.append(_roi_group("leg_count", {"legs": leg_count}, subset))
    for composition, subset in sorted(by_composition.items()):
        groups.append(
            _roi_group("composition", {"composition": composition}, subset)
        )
    if len(by_book) > 1:
        for bookmaker, subset in sorted(by_book.items()):
            groups.append(_roi_group("bookmaker", {"book": bookmaker}, subset))
    for lower, upper in _ROI_EDGE_BANDS:
        subset = [
            bet
            for bet in bets
            if bet.edge >= lower and bet.edge < upper
        ]
        if not subset:
            continue
        label = (
            f"{lower:.2f}+" if math.isinf(upper) else f"{lower:.2f}-{upper:.2f}"
        )
        groups.append(_roi_group("edge", {"edge": label}, subset))
    return [group for group in groups if group is not None]


# -- rendering --------------------------------------------------------------


def _fmt(value: float | None, digits: int = 4) -> str:
    if value is None or not math.isfinite(value):
        return "-"
    return f"{value:.{digits}f}"


def _group_label(group: MetricsGroup | RoiGroup) -> str:
    if not group.keys:
        return "overall"
    return " | ".join(f"{key}={value}" for key, value in group.keys.items())


def _table(groups: Sequence[MetricsGroup], *, title: str) -> list[str]:
    lines = [
        f"### {title}",
        "",
        "| Group | n | Mean p | Observed | Brier | Log loss | BSS | Slope | ECE |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for group in groups:
        metrics = group.metrics
        lines.append(
            "| "
            + " | ".join(
                [
                    _group_label(group),
                    str(metrics.n),
                    _fmt(metrics.mean_prediction),
                    _fmt(metrics.base_rate, 3),
                    _fmt(metrics.brier),
                    _fmt(metrics.log_loss),
                    _fmt(metrics.brier_skill, 3),
                    _fmt(metrics.calibration_slope, 2),
                    _fmt(metrics.ece),
                ]
            )
            + " |"
        )
    lines.append("")
    return lines


def _roi_table(groups: Sequence[RoiGroup]) -> list[str]:
    lines = [
        "| Group | Bets | Won | DNP | Hit (played) | Mean model | Mean implied "
        "| Mean edge | ROI | Brier | BSS |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for group in groups:
        metrics = group.calibration
        lines.append(
            "| "
            + " | ".join(
                [
                    _group_label(group),
                    str(group.n),
                    str(group.wins),
                    str(group.dnps),
                    _fmt(group.hit_rate, 3),
                    _fmt(group.mean_model, 3),
                    _fmt(group.mean_implied, 3),
                    _fmt(group.mean_edge, 3),
                    f"{group.roi * 100:+.1f}%",
                    _fmt(metrics.brier),
                    _fmt(metrics.brier_skill, 3),
                ]
            )
            + " |"
        )
    lines.append("")
    return lines


def render_markdown(report: BacktestReport) -> str:
    """Compact human-readable report with the tables that matter most."""
    window = report.window
    line_source = (
        "sportsbook quotes" if report.config.get("book_lines") else "model half-point grid"
    )
    lines = [
        "# Parlay calibration backtest",
        "",
        f"- Model: `{report.model_version}`",
        f"- Window: {window['start']} -> {window['end']} "
        f"(season {window['season']})",
        f"- Slates: {report.dates} | games: {report.games} | samples: {report.samples}",
        f"- Draws per slate: {report.config['draws']} | seed: {report.config['seed']}",
        f"- Lines: {line_source}",
    ]
    if report.skipped_games:
        lines.append(
            "- Skipped games without box scores: "
            + ", ".join(report.skipped_games)
        )
    lines += [
        "",
        "`Mean p` is the engine's average probability; `Observed` is the realized "
        "hit rate. `BSS` is the Brier skill score against the base rate "
        "(positive is better than always quoting the base rate). `Slope` is the "
        "calibration slope on logit(p); 1.0 is ideal, below 1 is overconfident.",
        "",
    ]

    joint_availability = [
        group
        for group in report.joint["availability"]
        if group.scope in {"overall", "composition", "leg_count"}
    ]
    lines += _table(joint_availability, title="Joint parlay - availability overlay")
    joint_conditional = [
        group
        for group in report.joint["conditional"]
        if group.scope in {"overall", "composition", "leg_count"}
    ]
    lines += _table(
        joint_conditional,
        title="Joint parlay - conditional on every player appearing",
    )
    lines += _table(
        [
            group
            for group in report.legs["availability"]
            if group.scope in {"overall", "stat", "direction"}
        ],
        title="Legs - availability overlay",
    )
    lines += _table(
        [group for group in report.legs["conditional"] if group.scope == "stat"],
        title="Legs - conditional on the player appearing",
    )

    if report.config.get("book_lines"):
        lines += [
            "## Book lines",
            "",
            f"- Slates with a book board: {report.book_slates} | "
            f"player-market quotes: {report.book_quotes} | "
            f"priced parlays: {report.book_priced}",
        ]
        if report.bookmakers:
            lines.append(f"- Books: {', '.join(report.bookmakers)}")
        if report.book_skipped:
            shown = ", ".join(report.book_skipped[:8])
            extra = len(report.book_skipped) - 8
            if extra > 0:
                shown += f", … and {extra} more"
            lines.append(f"- Slates skipped without lines: {shown}")
        lines += [
            "",
            "Every sampled parlay whose legs all matched one book's quotes was "
            "priced as the product of the leg prices. A flat 1-unit bet is placed "
            "when the availability-overlay probability exceeds the implied "
            f"probability by at least {report.config['min_edge']:.2f}. A DNP leg "
            "settles the bet as a loss, which is stricter than a book voiding the "
            "leg.",
            "",
        ]
        if report.book:
            lines += _roi_table(report.book)
        else:
            lines += [
                "No parlay cleared the edge threshold, so there is no ROI to "
                "report.",
                "",
            ]

    overall = next(
        (
            group
            for group in report.joint["availability"]
            if group.scope == "overall"
        ),
        None,
    )
    if overall is not None and overall.metrics.bins:
        lines += [
            "### Joint reliability - availability overlay",
            "",
            "| Bin | n | Mean p | Observed | Gap |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
        for bin_ in overall.metrics.bins:
            lines.append(
                f"| {bin_.lower:.3f}-{bin_.upper:.3f} | {bin_.n} | "
                f"{bin_.mean_prediction:.4f} | {bin_.observed:.4f} | "
                f"{bin_.observed - bin_.mean_prediction:+.4f} |"
            )
        lines.append("")
    return "\n".join(lines)
