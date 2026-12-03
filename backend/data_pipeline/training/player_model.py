"""Persist and reload the player-prop model bundle.

A player projection is a two-stage prediction: the availability classifier
estimates the chance the player appears at all, then the minutes and stat
regressors project the box score conditional on playing. Over/under prices come
from the empirical distribution of *residuals* (actual minus prediction),
conditioned on the player's trailing minutes bucket. The parlay engine draws
from those residual distributions through a Gaussian copula, so legs on the
same player are correlated while different players/games stay independent.

Everything needed to serve a projection lives beside the models in
``artifact.json``: feature order, residual quantiles, and the residual
correlation matrix. That keeps training and serving on exactly the same
contract.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xgboost as xgb

from app.core.config import settings
from data_pipeline.features.player_schemas import PROP_STATS, residual_bucket

#: Base markets drawn jointly in the copula. ``pra`` is derived by summing the
#: first three, which keeps the deterministic PTS+REB+AST relationship exact.
COPULA_STATS: list[str] = ["points", "rebounds", "assists", "fg3_made"]

_MODEL_FILES: dict[str, str] = {
    "availability": "availability.ubj",
    "minutes": "minutes.ubj",
    **{f"stat_{stat}": f"{stat}.ubj" for stat in PROP_STATS},
}
_METADATA_FILE = "artifact.json"


def _jsonable(value: Any) -> Any:
    """Recursively convert numpy scalars/arrays to plain JSON values."""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.ndarray):
        return _jsonable(value.tolist())
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def _cdf_from_quantiles(
    threshold: float, quantile_values: list[float], levels: list[float]
) -> float:
    """Evaluate an empirical CDF stored as a quantile function."""
    q = np.asarray(quantile_values, dtype=float)
    p = np.asarray(levels, dtype=float)
    if q.size == 0 or not np.isfinite(threshold):
        return 0.0
    if threshold < q[0]:
        return 0.0
    if threshold >= q[-1]:
        return 1.0
    index = int(np.searchsorted(q, threshold, side="left"))
    if index <= 0:
        return float(p[0])
    q0, q1 = float(q[index - 1]), float(q[index])
    p0, p1 = float(p[index - 1]), float(p[index])
    if q1 <= q0:
        return p0
    return float(p0 + (p1 - p0) * (threshold - q0) / (q1 - q0))


def _normal_cdf(values: np.ndarray) -> np.ndarray:
    """Standard-normal CDF without a hard scipy runtime dependency."""
    flat = np.asarray(values, dtype=float).ravel()
    cdf = np.array([0.5 * (1.0 + math.erf(v / math.sqrt(2.0))) for v in flat])
    return cdf.reshape(np.shape(values))


def _safe_correlation(matrix: np.ndarray) -> np.ndarray:
    """Project an estimated correlation matrix back onto the PSD cone."""
    sym = (matrix + matrix.T) / 2.0
    values, vectors = np.linalg.eigh(sym)
    values = np.clip(values, 1e-6, None)
    projected = vectors @ np.diag(values) @ vectors.T
    scale = np.sqrt(np.clip(np.diag(projected), 1e-12, None))
    projected = projected / np.outer(scale, scale)
    np.fill_diagonal(projected, 1.0)
    return projected


@dataclass
class PropModelArtifact:
    """All models and distribution metadata needed to price player props."""

    availability: xgb.XGBClassifier
    minutes: xgb.XGBRegressor
    stat_models: dict[str, xgb.XGBRegressor]
    feature_columns: list[str]
    version: str
    metrics: dict[str, Any] = field(default_factory=dict)
    quantile_levels: list[float] = field(default_factory=list)
    residual_quantiles: dict[str, dict[str, list[float]]] = field(
        default_factory=dict
    )
    correlation_stats: list[str] = field(default_factory=lambda: list(COPULA_STATS))
    correlation_matrix: list[list[float]] = field(default_factory=list)
    trained_at: str = ""
    trained_through: str = ""
    refit_seasons: list[int] = field(default_factory=list)

    # -- persistence ---------------------------------------------------------

    def save(self, directory: str | Path | None = None) -> Path:
        """Write every model plus the JSON sidecar; return the directory."""
        target = Path(directory or settings.player_model_dir)
        target.mkdir(parents=True, exist_ok=True)
        self.availability.save_model(str(target / _MODEL_FILES["availability"]))
        self.minutes.save_model(str(target / _MODEL_FILES["minutes"]))
        for stat, model in self.stat_models.items():
            model.save_model(str(target / _MODEL_FILES[f"stat_{stat}"]))
        metadata = {
            "version": self.version,
            "trained_at": self.trained_at,
            "trained_through": self.trained_through,
            "refit_seasons": self.refit_seasons,
            "feature_columns": self.feature_columns,
            "metrics": _jsonable(self.metrics),
            "quantile_levels": self.quantile_levels,
            "residual_quantiles": self.residual_quantiles,
            "correlation_stats": self.correlation_stats,
            "correlation_matrix": self.correlation_matrix,
        }
        (target / _METADATA_FILE).write_text(
            json.dumps(metadata, indent=2), encoding="utf-8"
        )
        return target

    @classmethod
    def load(cls, directory: str | Path | None = None) -> PropModelArtifact:
        """Load the bundle, raising ``FileNotFoundError`` when it is absent."""
        target = Path(directory or settings.player_model_dir)
        metadata_path = target / _METADATA_FILE
        if not metadata_path.exists():
            raise FileNotFoundError(
                f"player prop artifacts not found at {target} — run "
                "`python -m scripts.train_players` first"
            )
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))

        def _load(model_type, filename: str):
            path = target / filename
            if not path.exists():
                raise FileNotFoundError(f"missing player model file: {path}")
            model = model_type()
            model.load_model(str(path))
            return model

        availability = _load(
            xgb.XGBClassifier, _MODEL_FILES["availability"]
        )
        minutes = _load(xgb.XGBRegressor, _MODEL_FILES["minutes"])
        stat_models = {
            stat: _load(xgb.XGBRegressor, _MODEL_FILES[f"stat_{stat}"])
            for stat in PROP_STATS
        }
        return cls(
            availability=availability,
            minutes=minutes,
            stat_models=stat_models,
            feature_columns=metadata["feature_columns"],
            version=metadata["version"],
            metrics=metadata.get("metrics", {}),
            quantile_levels=metadata.get("quantile_levels", []),
            residual_quantiles=metadata.get("residual_quantiles", {}),
            correlation_stats=metadata.get("correlation_stats", list(COPULA_STATS)),
            correlation_matrix=metadata.get("correlation_matrix", []),
            trained_at=metadata.get("trained_at", ""),
            trained_through=metadata.get("trained_through", ""),
            refit_seasons=metadata.get("refit_seasons", []),
        )

    # -- feature alignment ---------------------------------------------------

    def matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Align a frame to the trained feature order with numeric dtypes."""
        missing = [c for c in self.feature_columns if c not in frame.columns]
        if missing:
            raise ValueError(f"missing player features: {missing[:5]}")
        matrix = frame[self.feature_columns].apply(pd.to_numeric, errors="coerce")
        return matrix.replace([np.inf, -np.inf], np.nan)

    # -- predictions ---------------------------------------------------------

    def predict_availability(self, frame: pd.DataFrame) -> np.ndarray:
        return self.availability.predict_proba(self.matrix(frame))[:, 1]

    def predict_minutes(self, frame: pd.DataFrame) -> np.ndarray:
        return np.clip(self.minutes.predict(self.matrix(frame)), 0.0, None)

    def predict_stat(self, stat: str, frame: pd.DataFrame) -> np.ndarray:
        model = self.stat_models[stat]
        return np.clip(model.predict(self.matrix(frame)), 0.0, None)

    def predict_all(self, frame: pd.DataFrame) -> dict[str, np.ndarray]:
        """One pass over the feature frame for every market plus availability."""
        matrix = self.matrix(frame)
        output = {
            "availability": self.availability.predict_proba(matrix)[:, 1],
            "minutes": np.clip(self.minutes.predict(matrix), 0.0, None),
        }
        for stat, model in self.stat_models.items():
            output[stat] = np.clip(model.predict(matrix), 0.0, None)
        return output

    # -- over/under pricing --------------------------------------------------

    def _quantiles_for(self, stat: str, bucket: str) -> list[float] | None:
        by_bucket = self.residual_quantiles.get(stat, {})
        values = by_bucket.get(bucket) or by_bucket.get("all")
        return values if values else None

    def residual_cdf(
        self, stat: str, threshold: float, bucket: str | None = None
    ) -> float:
        """P(residual <= threshold) for a market and minutes bucket."""
        values = self._quantiles_for(stat, bucket or "all")
        if values is None:
            return 0.5
        return _cdf_from_quantiles(threshold, values, self.quantile_levels)

    def over_probability(
        self,
        stat: str,
        predicted: float,
        line: float,
        trailing_minutes: float | None,
        play_probability: float | None = None,
        include_availability: bool = False,
    ) -> float:
        """P(actual > line), optionally counting a DNP as an automatic loss."""
        bucket = residual_bucket(trailing_minutes)
        conditional = 1.0 - self.residual_cdf(stat, line - predicted, bucket)
        conditional = min(max(conditional, 0.0), 1.0)
        if not include_availability or play_probability is None:
            return conditional
        return float(np.clip(play_probability, 0.0, 1.0) * conditional)

    # -- joint simulation ----------------------------------------------------

    def simulate(
        self,
        means: dict[int, dict[str, float]],
        trailing_minutes: dict[int, float],
        play_probabilities: dict[int, float] | None = None,
        *,
        draws: int = 20_000,
        include_availability: bool = False,
        seed: int | None = 7,
    ) -> dict[int, dict[str, np.ndarray]]:
        """Simulate coherent box scores for a set of players.

        Returns ``{player_id: {points/rebounds/assists/fg3_made/pra: array}}``.
        Base markets share a Gaussian-copula dependence structure estimated
        from out-of-sample residuals; PRA is the exact sum of its components.
        Players are independent of one another (legs across games certainly
        are; teammate effects are not modelled).
        """
        rng = np.random.default_rng(seed)
        corr = np.asarray(self.correlation_matrix, dtype=float)
        stats = list(self.correlation_stats)
        if corr.shape != (len(stats), len(stats)):
            corr = np.eye(len(stats))
        corr = _safe_correlation(corr)
        cholesky = np.linalg.cholesky(corr)
        levels = np.asarray(self.quantile_levels, dtype=float)

        results: dict[int, dict[str, np.ndarray]] = {}
        for player_id, player_means in means.items():
            bucket = residual_bucket(trailing_minutes.get(player_id))
            latent = rng.standard_normal((draws, len(stats))) @ cholesky.T
            uniforms = np.clip(_normal_cdf(latent), levels[0], levels[-1])
            actual: dict[str, np.ndarray] = {}
            for index, stat in enumerate(stats):
                values = self._quantiles_for(stat, bucket)
                if values is None:
                    residual = np.zeros(draws)
                else:
                    residual = np.interp(
                        uniforms[:, index], levels, np.asarray(values, dtype=float)
                    )
                actual[stat] = np.clip(
                    player_means.get(stat, 0.0) + residual, 0.0, None
                )
            actual["pra"] = (
                actual["points"] + actual["rebounds"] + actual["assists"]
            )

            if include_availability:
                probability = 0.5
                if play_probabilities and player_id in play_probabilities:
                    probability = play_probabilities[player_id]
                appeared = rng.random(draws) < float(np.clip(probability, 0, 1))
                for stat in actual:
                    actual[stat] = actual[stat] * appeared
            results[player_id] = actual
        return results


def model_is_ready(directory: str | Path | None = None) -> bool:
    """True when every artifact file exists (used by health/status probes)."""
    target = Path(directory or settings.player_model_dir)
    return all((target / name).exists() for name in _MODEL_FILES.values()) and (
        target / _METADATA_FILE
    ).exists()
