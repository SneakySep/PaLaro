"""Persist the team margin and total regression models.

The win model answers "who wins?"; these two regressors answer "by how much?"
and "how many points?". Keeping them in a separate artifact means the existing
win model can be retrained or rolled back without touching the market lines.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from statistics import NormalDist

import pandas as pd
import xgboost as xgb


@dataclass
class TeamMarketArtifact:
    margin_model: xgb.XGBRegressor
    total_model: xgb.XGBRegressor
    feature_columns: list[str]
    version: str
    metrics: dict = field(default_factory=dict)
    margin_residual_std: float = 12.0
    total_residual_std: float = 18.0
    trained_through: str | None = None
    #: Rolling-form window the feature pipeline used at training time.
    window: int = 5

    def save(self, directory: str | Path) -> Path:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.margin_model.save_model(str(directory / "margin.ubj"))
        self.total_model.save_model(str(directory / "total.ubj"))
        (directory / "artifact.json").write_text(
            json.dumps(
                {
                    "version": self.version,
                    "feature_columns": self.feature_columns,
                    "metrics": self.metrics,
                    "margin_residual_std": self.margin_residual_std,
                    "total_residual_std": self.total_residual_std,
                    "trained_through": self.trained_through,
                    "window": int(self.window),
                },
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        return directory

    @classmethod
    def load(cls, directory: str | Path) -> TeamMarketArtifact:
        directory = Path(directory)
        meta = json.loads((directory / "artifact.json").read_text(encoding="utf-8"))
        margin_model = xgb.XGBRegressor()
        margin_model.load_model(str(directory / "margin.ubj"))
        total_model = xgb.XGBRegressor()
        total_model.load_model(str(directory / "total.ubj"))
        return cls(
            margin_model=margin_model,
            total_model=total_model,
            feature_columns=list(meta["feature_columns"]),
            version=str(meta["version"]),
            metrics=meta.get("metrics", {}),
            margin_residual_std=float(meta.get("margin_residual_std", 12.0)),
            total_residual_std=float(meta.get("total_residual_std", 18.0)),
            trained_through=meta.get("trained_through"),
            window=int(meta.get("window", 5)),
        )

    def predict(self, frame: pd.DataFrame) -> tuple[float, float]:
        """Return ``(projected_margin, projected_total)`` for aligned features."""
        margin = float(self.margin_model.predict(frame)[0])
        total = float(self.total_model.predict(frame)[0])
        return margin, total

    def cover_probability(
        self,
        market: str,
        side: str,
        line: float,
        margin: float,
        total: float,
    ) -> float:
        """Probability that ``side`` covers ``line`` under the residual model."""
        if market == "spread":
            side_margin = margin if side == "home" else -margin
            sigma = max(1e-6, self.margin_residual_std)
            return float(NormalDist().cdf((side_margin + line) / sigma))
        if market == "total":
            sigma = max(1e-6, self.total_residual_std)
            over = float(NormalDist().cdf((total - line) / sigma))
            return over if side == "over" else 1.0 - over
        raise ValueError(f"unsupported market: {market}")


__all__ = ["TeamMarketArtifact"]
