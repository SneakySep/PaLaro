"""Build model lines and sportsbook comparisons for one game."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session
from xgboost.core import XGBoostError

from app.core.config import settings
from app.models import Game
from app.services.predictor import FeatureMismatchError, PredictRequest, predict
from app.services.team_odds import TeamBookQuote, load_team_quotes
from app.services.win_probability import blend_win_probability
from data_pipeline.features.build import load_final_games, team_appearances
from data_pipeline.features.schemas import BOX_METRIC_COLUMNS
from data_pipeline.training.market_model import TeamMarketArtifact

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_CACHE: TeamMarketArtifact | None = None
_CACHE_KEY: tuple[str, int, int, int] | None = None


class MarketModelNotReadyError(RuntimeError):
    """Raised when the margin/total artifact has not been trained yet."""


def _artifact_key(directory: str | Path) -> tuple[str, int, int, int]:
    """Identify the artifact by directory plus each file's mtime."""
    base = Path(directory)
    files = (base / "artifact.json", base / "margin.ubj", base / "total.ubj")
    try:
        mtimes = tuple(int(path.stat().st_mtime_ns) for path in files)
    except OSError as exc:
        raise MarketModelNotReadyError(
            f"team market model not ready at {directory}; run scripts.train_markets"
        ) from exc
    return (str(base), mtimes[0], mtimes[1], mtimes[2])


def get_market_artifact() -> TeamMarketArtifact:
    """Load the market artifact, reloading when any bundled file changes."""
    global _CACHE, _CACHE_KEY
    directory = settings.team_market_model_dir
    key = _artifact_key(directory)
    with _LOCK:
        if _CACHE is not None and _CACHE_KEY == key:
            return _CACHE
        try:
            artifact = TeamMarketArtifact.load(directory)
        except (FileNotFoundError, OSError, ValueError, XGBoostError) as exc:
            _CACHE = None
            _CACHE_KEY = None
            raise MarketModelNotReadyError(
                f"team market model not ready at {directory}; run scripts.train_markets"
            ) from exc
        _CACHE = artifact
        _CACHE_KEY = key
        return artifact


def reset_market_artifact_cache() -> None:
    """Clear the cached artifact (used by tests and after retraining)."""
    global _CACHE, _CACHE_KEY
    with _LOCK:
        _CACHE = None
        _CACHE_KEY = None


def model_is_ready(directory: str | Path | None = None) -> bool:
    directory = Path(directory or settings.team_market_model_dir)
    return (directory / "artifact.json").exists()


def _classifier_win_probability(
    features: dict[str, float],
    game: Game,
) -> float | None:
    """Win-model home probability, or ``None`` when it cannot score the game."""
    try:
        response = predict(
            PredictRequest(
                game_id=game.nba_game_id,
                home_team=game.home_team.abbr,
                away_team=game.away_team.abbr,
                features=features,
            )
        )
    except (FeatureMismatchError, FileNotFoundError, RuntimeError):
        return None
    return float(response.home_win_prob)


def _quote_payload(
    quote: TeamBookQuote,
    probability: float,
) -> dict:
    implied = 1.0 / quote.price if quote.price > 1.0 else 1.0
    ev = probability * (quote.price - 1.0) - (1.0 - probability)
    return {
        "sportsbook": quote.sportsbook,
        "line": round(quote.line, 2) if quote.line is not None else None,
        "price": round(quote.price, 3),
        "implied_probability": round(implied, 4),
        "ev": round(ev, 4),
        "captured_at": quote.captured_at.isoformat(),
    }


def _side_payload(
    *,
    side: str,
    label: str,
    market: str,
    model_line: float | None,
    margin: float,
    total: float,
    quotes: list[TeamBookQuote],
    moneyline_probability: float | None,
    artifact: TeamMarketArtifact,
) -> dict:
    priced: list[tuple[dict, float]] = []
    for quote in quotes:
        if market == "moneyline":
            probability = (
                moneyline_probability
                if moneyline_probability is not None
                else 0.5
            )
        else:
            point = quote.line if quote.line is not None else model_line
            if point is None:
                continue
            probability = artifact.cover_probability(
                market, side, float(point), margin, total
            )
        priced.append((_quote_payload(quote, probability), probability))

    if priced:
        best, model_probability = max(
            priced, key=lambda item: item[0]["ev"]
        )
    elif market == "moneyline" and moneyline_probability is not None:
        model_probability = moneyline_probability
        best = None
    else:
        model_probability = None
        best = None

    return {
        "side": side,
        "label": label,
        "model_line": round(model_line, 2) if model_line is not None else None,
        "model_probability": (
            round(model_probability, 4) if model_probability is not None else None
        ),
        "fair_decimal": (
            round(1.0 / model_probability, 3)
            if model_probability is not None and model_probability > 0
            else None
        ),
        "quotes": [item[0] for item in priced],
        "best": best,
    }


def _team_suggestions(groups: list[dict]) -> list[dict]:
    """Pick up to two positive-EV team leans, one per market."""
    candidates: list[dict] = []
    for group in groups:
        market = group["market"]
        best_for_market: dict | None = None
        for side in group["sides"]:
            best = side.get("best")
            probability = side.get("model_probability")
            if best is None or probability is None:
                continue
            low, high = (
                (0.30, 0.75) if market == "moneyline" else (0.52, 0.85)
            )
            if not low <= probability <= high:
                continue
            ev = best.get("ev") or 0.0
            # The margin/total models are noisy. Keep only modest edges where
            # the model and the market at least agree on the direction.
            if ev < 0.02 or ev > 0.15:
                continue
            if market == "moneyline":
                implied = best.get("implied_probability")
                if implied is None or (probability >= 0.5) != (implied >= 0.5):
                    continue
            else:
                model_line = side.get("model_line")
                book_line = best.get("line")
                if model_line is None or book_line is None:
                    continue
                if market == "spread" and model_line * book_line < 0:
                    continue
                if market == "total" and abs(model_line - book_line) > 6.0:
                    continue
            suggestion = {
                "market": market,
                "label": group["label"],
                "side": side["side"],
                "side_label": side["label"],
                "line": best.get("line"),
                "model_probability": probability,
                "book_price": best.get("price"),
                "bookmaker": best.get("sportsbook"),
                "ev": best.get("ev"),
                "reason": (
                    f"Model {probability:.1%} {side['label']} vs book "
                    f"{best.get('implied_probability', 0.0):.1%} implied"
                ),
            }
            if best_for_market is None or (suggestion["ev"] or 0) > (
                best_for_market["ev"] or 0
            ):
                best_for_market = suggestion
        if best_for_market is not None:
            candidates.append(best_for_market)
    candidates.sort(key=lambda item: (-(item["ev"] or 0.0), item["label"]))
    return candidates[:2]


def build_game_markets(session: Session, game: Game) -> dict | None:
    """Return model lines plus book quotes, or ``None`` when not ready."""
    try:
        artifact = get_market_artifact()
    except MarketModelNotReadyError:
        return None

    games = load_final_games(session, None)
    if games.empty:
        return None
    appearances = team_appearances(games)
    from app.services.upcoming import (  # local import avoids a service cycle
        _features_for_game,
        _team_box_form,
        _team_current_form,
    )

    window = int(getattr(artifact, "window", 5))
    form = _team_current_form(appearances, window)
    needs_box = any(
        column in artifact.feature_columns for column in BOX_METRIC_COLUMNS
    )
    box_form = (
        _team_box_form(session, games, appearances, window)
        if needs_box
        else pd.DataFrame()
    )
    features = _features_for_game(
        game,
        form,
        box_form,
        list(BOX_METRIC_COLUMNS),
        artifact.feature_columns,
    )
    if features is None:
        return None

    frame = pd.DataFrame([features], columns=artifact.feature_columns)
    margin_model, total = artifact.predict(frame)
    classifier_probability = _classifier_win_probability(features, game)
    home_probability, margin = blend_win_probability(
        classifier_probability,
        margin_model,
        artifact.margin_residual_std,
    )
    away_probability = 1.0 - home_probability

    targets: dict[tuple[str, str], float | None] = {
        ("moneyline", "home"): None,
        ("moneyline", "away"): None,
        ("spread", "home"): -margin,
        ("spread", "away"): margin,
        ("total", "over"): total,
        ("total", "under"): total,
    }
    quotes = load_team_quotes(session, game.id, targets)

    home_label = game.home_team.abbr
    away_label = game.away_team.abbr
    groups = [
        {
            "market": "moneyline",
            "label": "Moneyline",
            "model_line": None,
            "sides": [
                _side_payload(
                    side="home",
                    label=home_label,
                    market="moneyline",
                    model_line=None,
                    margin=margin,
                    total=total,
                    quotes=quotes.get(("moneyline", "home"), []),
                    moneyline_probability=home_probability,
                    artifact=artifact,
                ),
                _side_payload(
                    side="away",
                    label=away_label,
                    market="moneyline",
                    model_line=None,
                    margin=margin,
                    total=total,
                    quotes=quotes.get(("moneyline", "away"), []),
                    moneyline_probability=away_probability,
                    artifact=artifact,
                ),
            ],
        },
        {
            "market": "spread",
            "label": "Point spread",
            "model_line": round(-margin, 2),
            "sides": [
                _side_payload(
                    side="home",
                    label=home_label,
                    market="spread",
                    model_line=-margin,
                    margin=margin,
                    total=total,
                    quotes=quotes.get(("spread", "home"), []),
                    moneyline_probability=None,
                    artifact=artifact,
                ),
                _side_payload(
                    side="away",
                    label=away_label,
                    market="spread",
                    model_line=margin,
                    margin=margin,
                    total=total,
                    quotes=quotes.get(("spread", "away"), []),
                    moneyline_probability=None,
                    artifact=artifact,
                ),
            ],
        },
        {
            "market": "total",
            "label": "Total points",
            "model_line": round(total, 2),
            "sides": [
                _side_payload(
                    side="over",
                    label="Over",
                    market="total",
                    model_line=total,
                    margin=margin,
                    total=total,
                    quotes=quotes.get(("total", "over"), []),
                    moneyline_probability=None,
                    artifact=artifact,
                ),
                _side_payload(
                    side="under",
                    label="Under",
                    market="total",
                    model_line=total,
                    margin=margin,
                    total=total,
                    quotes=quotes.get(("total", "under"), []),
                    moneyline_probability=None,
                    artifact=artifact,
                ),
            ],
        },
    ]

    return {
        "model_version": artifact.version,
        "trained_through": artifact.trained_through,
        "generated_at": datetime.now(UTC).isoformat(),
        "margin": round(margin, 2),
        "total": round(total, 2),
        "groups": groups,
        "team_suggestions": _team_suggestions(groups),
    }


__all__ = [
    "MarketModelNotReadyError",
    "build_game_markets",
    "get_market_artifact",
    "model_is_ready",
    "reset_market_artifact_cache",
]
