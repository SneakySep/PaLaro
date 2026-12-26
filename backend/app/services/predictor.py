"""Prediction service: load the persisted :class:`ModelArtifact` and serve win odds.

The route layer stays thin; all model I/O, input alignment, and probability
math live here so they can be unit-tested in isolation and reused by any caller.
"""

from __future__ import annotations

import logging
import math
import threading
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, field_validator
from xgboost.core import XGBoostError

from app.core.config import settings
from app.services.explain import Contribution, explain
from data_pipeline.training.model import ModelArtifact

logger = logging.getLogger(__name__)


class PredictRequest(BaseModel):
    """Body for a single game prediction.

    ``features`` is a name-keyed dict of the *engineered* feature values. The
    server maps them onto the trained ``feature_columns`` (reordering, ignoring
    extras, rejecting missing) so the model sees exactly the same columns it
    was trained on — no drift.

    NaN is accepted and passed through to XGBoost, which learns a missing-value
    branch for every split. Training features already contain NaNs (for example
    when a game has no box score), so rejecting them at serving time would be
    stricter than training and would drop otherwise scoreable games.
    """

    game_id: str
    home_team: str
    away_team: str
    features: dict[str, float]

    @field_validator("features")
    @classmethod
    def validate_features(cls, v: dict[str, float]) -> dict[str, float]:
        """Reject infinite values; NaN is allowed (XGBoost handles missing)."""
        for key, val in v.items():
            if not isinstance(val, (int, float)):
                raise ValueError(f"feature '{key}' must be numeric, got {type(val).__name__}")
            if math.isinf(val):
                raise ValueError(f"feature '{key}' must be finite or NaN, got {val}")
        return v


class PredictionResponse(BaseModel):
    """Shape the frontend expects for a game prediction.

    Deliberately carries no confidence interval. The previous Wilson interval
    was computed from a single sample (``n=1``), so it returned roughly
    [0.09, 0.97] for every prediction regardless of the model's actual
    certainty. A constant band is not uncertainty; it is noise dressed as
    precision, and it is better to omit the field than to ship it.
    """

    game_id: str
    home_team: str
    away_team: str
    home_win_prob: float  # 0..1
    model_version: str
    explanations: list[Contribution] = []
    """Top features driving this prediction, largest effect first."""


class FeatureMismatchError(ValueError):
    """Raised when request features do not match the trained feature columns."""


class ModelNotReadyError(RuntimeError):
    """Raised when no trained model artifact exists on disk yet."""


_artifact_cache: dict[tuple[str, int, int], ModelArtifact] = {}
_CACHE_LOCK = threading.Lock()


def _artifact_key() -> tuple[str, int, int]:
    """Identify the on-disk artifact by paths plus both files' mtimes."""
    model_path = Path(settings.model_artifact_path)
    meta_path = Path(settings.feature_columns_path)
    try:
        model_mtime = model_path.stat().st_mtime_ns
        meta_mtime = meta_path.stat().st_mtime_ns
    except OSError as exc:
        raise ModelNotReadyError(
            "No trained model artifact found; run training before predicting."
        ) from exc
    return str(model_path), model_mtime, meta_mtime


def get_artifact() -> ModelArtifact:
    """Load the trained artifact, reloading whenever either file changes.

    Keying the cache on mtime means a retrained model goes live on the next
    request without restarting the API worker.
    """
    key = _artifact_key()
    with _CACHE_LOCK:
        cached = _artifact_cache.get(key)
    if cached is not None:
        return cached
    try:
        artifact = ModelArtifact.load()
    except (FileNotFoundError, OSError, XGBoostError) as exc:
        raise ModelNotReadyError(
            "No trained model artifact found; run training before predicting."
        ) from exc
    with _CACHE_LOCK:
        _artifact_cache.clear()
        _artifact_cache[key] = artifact
    return artifact


def aligned_feature_frame(
    features: dict[str, float], feature_columns: list[str]
) -> pd.DataFrame:
    """Build a single-row frame whose columns are exactly ``feature_columns``.

    Extra keys in ``features`` are dropped; any required feature that is missing
    raises :class:`FeatureMismatchError`.
    """
    missing = [c for c in feature_columns if c not in features]
    if missing:
        raise FeatureMismatchError(f"missing required feature(s): {', '.join(missing)}")
    row = {c: features[c] for c in feature_columns}
    return pd.DataFrame([row], columns=feature_columns)


def predict(request: PredictRequest) -> PredictionResponse:
    """Produce a :class:`PredictionResponse` for a single game request."""
    artifact = get_artifact()
    frame = aligned_feature_frame(request.features, artifact.feature_columns)
    raw_prob = float(artifact.model.predict_proba(frame)[0, 1])
    prob = artifact.calibrate_probability(raw_prob)
    logger.info(
        "prediction game=%s %s vs %s prob=%.4f model=%s",
        request.game_id,
        request.home_team,
        request.away_team,
        prob,
        artifact.version,
    )
    return PredictionResponse(
        game_id=request.game_id,
        home_team=request.home_team,
        away_team=request.away_team,
        home_win_prob=round(prob, 4),
        model_version=artifact.version,
        explanations=explain(artifact, frame, prob),
    )
