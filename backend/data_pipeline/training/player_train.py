"""Train and persist the player availability, minutes, and prop models.

The chronological protocol is deliberately strict:

* **Train** — the 2023-24 and 2024-25 seasons.
* **Validate** — 2025-26. Out-of-sample residuals from this season define the
  over/under quantiles and the copula correlation matrix.
* **Test** — 2026-27, the current season. Nothing in this slice touches model
  fitting or calibration, so the reported numbers are an honest holdout.

Run from ``backend/``::

    python -m scripts.train_players
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    log_loss,
    r2_score,
    roc_auc_score,
)

from app.core.config import settings
from app.db.session import SessionLocal
from data_pipeline.features.player_build import (
    PlayerDataset,
    availability_rows,
    build_player_dataset,
    training_rows,
)
from data_pipeline.features.player_schemas import (
    PLAYER_FEATURE_COLUMNS,
    PROP_STATS,
    residual_bucket,
)
from data_pipeline.training.player_model import (
    COPULA_STATS,
    PropModelArtifact,
    _safe_correlation,
)

#: Quantile grid for the residual distributions. Dense through the body and
#: extended into both tails so extreme alternate lines still get a price.
QUANTILE_LEVELS: list[float] = sorted(
    {
        0.001,
        0.0025,
        0.005,
        *[round(float(value), 4) for value in np.arange(0.01, 0.991, 0.01)],
        0.995,
        0.9975,
        0.999,
    }
)

#: Minimum residuals before a minutes bucket gets its own distribution.
MIN_BUCKET_RESIDUALS = 100

#: Stat -> trailing-10 feature used as the naive baseline.
_BASELINE_FEATURES: dict[str, str] = {
    "minutes": "min_avg_10",
    "points": "pts_avg_10",
    "rebounds": "reb_avg_10",
    "assists": "ast_avg_10",
    "fg3_made": "fg3m_avg_10",
    "pra": "pra_avg_10",
}

AVAILABILITY_PARAMS: dict[str, Any] = {
    "objective": "binary:logistic",
    "eval_metric": "logloss",
    "tree_method": "hist",
    "n_estimators": 400,
    "max_depth": 4,
    "learning_rate": 0.05,
    "subsample": 0.9,
    "colsample_bytree": 0.9,
    "min_child_weight": 5,
    "reg_lambda": 1.0,
}

REGRESSOR_PARAMS: dict[str, Any] = {
    "objective": "reg:squarederror",
    "eval_metric": "rmse",
    "tree_method": "hist",
    "n_estimators": 400,
    "max_depth": 5,
    "learning_rate": 0.04,
    "subsample": 0.9,
    "colsample_bytree": 0.9,
    "min_child_weight": 10,
    "reg_lambda": 1.0,
}


@dataclass
class PlayerEvalReport:
    """Holdout evaluation for every stage of the projection stack."""

    version: str
    train_seasons: list[int]
    validation_season: int
    test_season: int
    n_train: int
    n_validation: int
    n_test: int
    availability: dict[str, dict[str, float]]
    minutes: dict[str, dict[str, float]]
    stats: dict[str, dict[str, dict[str, float]]]
    over_under: dict[str, dict[str, float]]
    artifact_dir: str = ""
    top_features: dict[str, list[tuple[str, float]]] = field(default_factory=dict)
    refit_seasons: list[int] = field(default_factory=list)
    trained_through: str = ""
    n_refit: int = 0

    def summary_lines(self) -> list[str]:
        lines = [
            f"availability: log_loss={self.availability['test']['log_loss']:.3f} "
            f"auc={self.availability['test']['roc_auc']:.3f} "
            f"brier={self.availability['test']['brier']:.3f}",
            f"minutes: MAE={self.minutes['test']['mae']:.2f} "
            f"(trailing-10 {self.minutes['test']['baseline_mae']:.2f}, "
            f"skill {self.minutes['test']['skill']:+.1%})",
        ]
        for stat in PROP_STATS:
            test = self.stats[stat]["test"]
            lines.append(
                f"{stat:<9} MAE={test['mae']:.2f} "
                f"(trailing-10 {test['baseline_mae']:.2f}, "
                f"skill {test['skill']:+.1%}) "
                f"R2={test['r2']:.3f}"
            )
        for stat in PROP_STATS:
            over = self.over_under[stat]
            lines.append(
                f"{stat:<9} over/under Brier={over['brier']:.3f} "
                f"(observed over {over['observed_over_rate']:.1%}, "
                f"mean price {over['mean_probability']:.1%})"
            )
        return lines


def _numeric_features(
    frame: pd.DataFrame, columns: list[str]
) -> tuple[pd.DataFrame, list[str]]:
    """Coerce features to numeric and drop columns with no signal at all."""
    out = frame.copy()
    kept: list[str] = []
    for column in columns:
        series = pd.to_numeric(out[column], errors="coerce").replace(
            [np.inf, -np.inf], np.nan
        )
        if series.notna().any():
            out[column] = series
            kept.append(column)
    return out, kept


def _season_plan(
    frame: pd.DataFrame,
    train_seasons: list[int] | None,
    validation_season: int | None,
    test_season: int | None,
) -> tuple[list[int], int, int]:
    """Resolve the season split, defaulting to the most recent two seasons."""
    seasons = sorted(int(value) for value in frame["season"].dropna().unique())
    if not seasons:
        raise ValueError("no player rows to train on — backfill box scores first")
    resolved_test = int(test_season if test_season is not None else seasons[-1])
    if validation_season is not None:
        resolved_validation = int(validation_season)
    elif len(seasons) >= 2:
        resolved_validation = seasons[-2]
    else:
        raise ValueError("need at least two seasons for a validation split")
    resolved_train = (
        sorted(int(value) for value in train_seasons)
        if train_seasons
        else [season for season in seasons if season < resolved_validation]
    )
    if not resolved_train:
        raise ValueError("training split is empty — pass --train-season")
    if resolved_validation not in seasons or resolved_test not in seasons:
        raise ValueError(
            f"validation/test seasons must exist in data; have {seasons}"
        )
    return resolved_train, resolved_validation, resolved_test


def _subset(frame: pd.DataFrame, seasons: list[int]) -> pd.DataFrame:
    return frame[frame["season"].isin(seasons)].copy()


def _regression_metrics(
    frame: pd.DataFrame, target: str, predictions: np.ndarray
) -> dict[str, float]:
    actual = frame[target].to_numpy(dtype=float)
    residual = actual - predictions
    baseline_column = _BASELINE_FEATURES[target]
    baseline = frame[baseline_column].to_numpy(dtype=float)
    valid = np.isfinite(baseline)
    baseline_mae = float(np.mean(np.abs(actual[valid] - baseline[valid])))
    mae = float(np.mean(np.abs(residual)))
    r2 = float(r2_score(actual, predictions)) if len(actual) > 1 else 0.0
    return {
        "n": float(len(actual)),
        "mae": mae,
        "rmse": float(np.sqrt(np.mean(residual**2))),
        "r2": r2,
        "bias": float(np.mean(residual)),
        "baseline_mae": baseline_mae,
        "skill": float(1.0 - mae / baseline_mae) if baseline_mae > 0 else 0.0,
    }


def _availability_metrics(
    actual: np.ndarray, probabilities: np.ndarray
) -> dict[str, float]:
    predictions = (probabilities > 0.5).astype(int)
    auc = (
        float(roc_auc_score(actual, probabilities))
        if len(np.unique(actual)) > 1
        else 0.5
    )
    return {
        "n": float(len(actual)),
        "base_rate": float(np.mean(actual)),
        "log_loss": float(log_loss(actual, probabilities)),
        "brier": float(brier_score_loss(actual, probabilities)),
        "roc_auc": auc,
        "accuracy": float(accuracy_score(actual, predictions)),
    }


def _residual_quantiles(
    validation: pd.DataFrame, predictions: dict[str, np.ndarray]
) -> dict[str, dict[str, list[float]]]:
    """Empirical residual quantiles per market and trailing-minutes bucket."""
    buckets = validation["min_avg_10"].map(residual_bucket).to_numpy()
    output: dict[str, dict[str, list[float]]] = {}
    for stat in PROP_STATS:
        residuals = validation[stat].to_numpy(dtype=float) - predictions[stat]
        by_bucket: dict[str, list[float]] = {
            "all": [float(value) for value in np.quantile(residuals, QUANTILE_LEVELS)]
        }
        for label in sorted(set(buckets)):
            mask = buckets == label
            if int(mask.sum()) >= MIN_BUCKET_RESIDUALS:
                by_bucket[str(label)] = [
                    float(value)
                    for value in np.quantile(residuals[mask], QUANTILE_LEVELS)
                ]
        output[stat] = by_bucket
    return output


def _residual_correlation(
    validation: pd.DataFrame, predictions: dict[str, np.ndarray]
) -> np.ndarray:
    residuals = np.column_stack(
        [
            validation[stat].to_numpy(dtype=float) - predictions[stat]
            for stat in COPULA_STATS
        ]
    )
    correlation = np.corrcoef(residuals, rowvar=False)
    correlation = np.nan_to_num(correlation, nan=0.0)
    np.fill_diagonal(correlation, 1.0)
    return _safe_correlation(correlation)


def _over_under_metrics(
    artifact: PropModelArtifact,
    frame: pd.DataFrame,
    predictions: dict[str, np.ndarray],
) -> dict[str, dict[str, float]]:
    """Price the nearest half line to each projection and score it."""
    trailing = frame["min_avg_10"].to_numpy(dtype=float)
    output: dict[str, dict[str, float]] = {}
    for stat in PROP_STATS:
        actual = frame[stat].to_numpy(dtype=float)
        line = np.floor(predictions[stat]) + 0.5
        probabilities = np.array(
            [
                artifact.over_probability(stat, prediction, bound, minutes)
                for prediction, bound, minutes in zip(
                    predictions[stat], line, trailing, strict=True
                )
            ]
        )
        outcomes = (actual > line).astype(float)
        output[stat] = {
            "brier": float(np.mean((probabilities - outcomes) ** 2)),
            "observed_over_rate": float(np.mean(outcomes)),
            "mean_probability": float(np.mean(probabilities)),
            "accuracy": float(
                np.mean((probabilities > 0.5).astype(int) == outcomes.astype(int))
            ),
        }
    return output


def _top_features(
    model: xgb.XGBModel, feature_columns: list[str], limit: int = 8
) -> list[tuple[str, float]]:
    importance = getattr(model, "feature_importances_", None)
    if importance is None:
        return []
    paired = sorted(
        zip(feature_columns, (float(value) for value in importance), strict=True),
        key=lambda item: -item[1],
    )
    return paired[:limit]


def train_player_models(
    session,
    seasons: list[int] | None = None,
    *,
    train_seasons: list[int] | None = None,
    validation_season: int | None = None,
    test_season: int | None = None,
    save: bool = True,
    artifact_dir: str | None = None,
    availability_params: dict | None = None,
    regressor_params: dict | None = None,
) -> PlayerEvalReport:
    """Build, split, fit, calibrate, evaluate, and persist the prop bundle."""
    dataset: PlayerDataset = build_player_dataset(session, seasons=seasons)
    if dataset.df.empty:
        raise ValueError("no player rows — ingest/backfill box scores first")

    availability = availability_rows(dataset)
    stat_rows = training_rows(dataset)
    if availability.empty or stat_rows.empty:
        raise ValueError("no player rows with prior appearances to train on")

    feature_frame, feature_columns = _numeric_features(
        availability, list(PLAYER_FEATURE_COLUMNS)
    )
    availability = feature_frame
    stat_rows = stat_rows.copy()
    for column in feature_columns:
        stat_rows[column] = pd.to_numeric(stat_rows[column], errors="coerce")

    train_seasons, validation_season, test_season = _season_plan(
        stat_rows, train_seasons, validation_season, test_season
    )
    availability_train = _subset(availability, train_seasons)
    availability_validation = _subset(availability, [validation_season])
    availability_test = _subset(availability, [test_season])
    stat_train = _subset(stat_rows, train_seasons)
    stat_validation = _subset(stat_rows, [validation_season])
    stat_test = _subset(stat_rows, [test_season])
    for name, frame in (
        ("train", stat_train),
        ("validation", stat_validation),
        ("test", stat_test),
    ):
        if frame.empty:
            raise ValueError(f"player {name} split is empty")
    if availability_test.empty:
        raise ValueError("availability test split is empty")

    availability_model = xgb.XGBClassifier(
        **{**AVAILABILITY_PARAMS, **(availability_params or {})}
    )
    availability_model.fit(
        availability_train[feature_columns],
        availability_train["played"].astype(int),
        verbose=False,
    )
    minutes_model = xgb.XGBRegressor(
        **{**REGRESSOR_PARAMS, **(regressor_params or {})}
    )
    minutes_model.fit(
        stat_train[feature_columns], stat_train["minutes"], verbose=False
    )
    stat_models: dict[str, xgb.XGBRegressor] = {}
    for stat in PROP_STATS:
        model = xgb.XGBRegressor(**{**REGRESSOR_PARAMS, **(regressor_params or {})})
        model.fit(stat_train[feature_columns], stat_train[stat], verbose=False)
        stat_models[stat] = model

    validation_predictions: dict[str, np.ndarray] = {
        stat: np.clip(model.predict(stat_validation[feature_columns]), 0.0, None)
        for stat, model in stat_models.items()
    }
    validation_predictions["minutes"] = np.clip(
        minutes_model.predict(stat_validation[feature_columns]), 0.0, None
    )

    version = f"{settings.model_version}-player-{datetime.now(UTC):%Y%m%d%H%M%S}"
    artifact = PropModelArtifact(
        availability=availability_model,
        minutes=minutes_model,
        stat_models=stat_models,
        feature_columns=list(feature_columns),
        version=version,
        quantile_levels=list(QUANTILE_LEVELS),
        residual_quantiles=_residual_quantiles(
            stat_validation, validation_predictions
        ),
        correlation_stats=list(COPULA_STATS),
        correlation_matrix=_residual_correlation(
            stat_validation, validation_predictions
        ).tolist(),
        trained_at=datetime.now(UTC).isoformat(),
    )

    test_predictions: dict[str, np.ndarray] = {
        stat: np.clip(model.predict(stat_test[feature_columns]), 0.0, None)
        for stat, model in stat_models.items()
    }
    test_predictions["minutes"] = np.clip(
        minutes_model.predict(stat_test[feature_columns]), 0.0, None
    )
    validation_availability = availability_model.predict_proba(
        availability_validation[feature_columns]
    )[:, 1]
    test_availability = availability_model.predict_proba(
        availability_test[feature_columns]
    )[:, 1]

    metrics: dict[str, Any] = {
        "train_seasons": train_seasons,
        "validation_season": validation_season,
        "test_season": test_season,
        "n_train": len(stat_train),
        "n_validation": len(stat_validation),
        "n_test": len(stat_test),
        "availability": {
            "validation": _availability_metrics(
                availability_validation["played"].to_numpy(), validation_availability
            ),
            "test": _availability_metrics(
                availability_test["played"].to_numpy(), test_availability
            ),
        },
        "minutes": {
            "validation": _regression_metrics(
                stat_validation, "minutes", validation_predictions["minutes"]
            ),
            "test": _regression_metrics(
                stat_test, "minutes", test_predictions["minutes"]
            ),
        },
        "stats": {
            stat: {
                "validation": _regression_metrics(
                    stat_validation, stat, validation_predictions[stat]
                ),
                "test": _regression_metrics(
                    stat_test, stat, test_predictions[stat]
                ),
            }
            for stat in PROP_STATS
        },
    }
    metrics["over_under"] = _over_under_metrics(artifact, stat_test, test_predictions)

    # The metrics above come from models fit on the training seasons only. The
    # artifact that ships to production is refit on every season, including the
    # validation and test slices, while residual quantiles and the copula stay
    # out of sample (they describe forecast errors, not model parameters).
    refit_seasons = sorted(
        int(value) for value in stat_rows["season"].dropna().unique()
    )
    trained_through = (
        pd.to_datetime(dataset.df["game_date"]).max().date().isoformat()
        if "game_date" in dataset.df.columns
        else ""
    )
    metrics["refit_seasons"] = refit_seasons
    metrics["trained_through"] = trained_through
    metrics["n_refit"] = len(stat_rows)
    artifact.metrics = metrics

    availability_model = xgb.XGBClassifier(
        **{**AVAILABILITY_PARAMS, **(availability_params or {})}
    )
    availability_model.fit(
        availability[feature_columns],
        availability["played"].astype(int),
        verbose=False,
    )
    minutes_model = xgb.XGBRegressor(
        **{**REGRESSOR_PARAMS, **(regressor_params or {})}
    )
    minutes_model.fit(stat_rows[feature_columns], stat_rows["minutes"], verbose=False)
    stat_models = {}
    for stat in PROP_STATS:
        model = xgb.XGBRegressor(**{**REGRESSOR_PARAMS, **(regressor_params or {})})
        model.fit(stat_rows[feature_columns], stat_rows[stat], verbose=False)
        stat_models[stat] = model

    artifact.availability = availability_model
    artifact.minutes = minutes_model
    artifact.stat_models = stat_models
    artifact.trained_through = trained_through
    artifact.refit_seasons = refit_seasons

    artifact_dir_path = ""
    if save:
        artifact_dir_path = str(artifact.save(artifact_dir))

    top_features = {
        "availability": _top_features(availability_model, feature_columns),
        "minutes": _top_features(minutes_model, feature_columns),
        **{
            stat: _top_features(model, feature_columns)
            for stat, model in stat_models.items()
        },
    }
    return PlayerEvalReport(
        version=version,
        train_seasons=train_seasons,
        validation_season=validation_season,
        test_season=test_season,
        n_train=metrics["n_train"],
        n_validation=metrics["n_validation"],
        n_test=metrics["n_test"],
        availability=metrics["availability"],
        minutes=metrics["minutes"],
        stats=metrics["stats"],
        over_under=metrics["over_under"],
        artifact_dir=artifact_dir_path,
        top_features=top_features,
        refit_seasons=refit_seasons,
        trained_through=trained_through,
        n_refit=len(stat_rows),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Train the PaLaro player availability, minutes, and prop models"
    )
    parser.add_argument(
        "--season",
        action="append",
        dest="seasons",
        type=int,
        help="Dataset season filter, e.g. 2026 (repeatable; default: all)",
    )
    parser.add_argument(
        "--train-season",
        action="append",
        dest="train_seasons",
        type=int,
        help="Season(s) used for fitting (repeatable; default: all before validation)",
    )
    parser.add_argument(
        "--validation-season",
        type=int,
        default=None,
        help="Season used for residual calibration (default: second-latest)",
    )
    parser.add_argument(
        "--test-season",
        type=int,
        default=None,
        help="Holdout season (default: latest)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Evaluate without writing artifacts",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    session = SessionLocal()
    try:
        report = train_player_models(
            session,
            seasons=args.seasons,
            train_seasons=args.train_seasons,
            validation_season=args.validation_season,
            test_season=args.test_season,
            save=not args.no_save,
        )
        print(
            f"player prop models v{report.version} "
            f"(train={report.train_seasons}, val={report.validation_season}, "
            f"test={report.test_season})"
        )
        print(
            f"rows: train={report.n_train} validation={report.n_validation} "
            f"test={report.n_test} refit={report.n_refit}"
        )
        print(
            f"production refit seasons={report.refit_seasons} "
            f"through={report.trained_through}"
        )
        for line in report.summary_lines():
            print(f"  {line}")
        print("top features (minutes):")
        for name, value in report.top_features["minutes"][:5]:
            print(f"  {name:<24} {value:.3f}")
        if report.artifact_dir:
            print(f"saved -> {report.artifact_dir}")
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
