"""Train team margin and total regression models with chronological validation.

The protocol mirrors the win model: fit on the early history, calibrate the
residual distribution on a later slice, evaluate on an untouched test slice,
then refit production on every available game.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import ceil

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from app.core.config import settings
from app.db.session import SessionLocal
from data_pipeline.features.build import Dataset, build_dataset
from data_pipeline.training.market_model import TeamMarketArtifact
from data_pipeline.training.train import _coerce_dataset

DEFAULT_REGRESSOR_PARAMS: dict = {
    "objective": "reg:squarederror",
    "eval_metric": "mae",
    "tree_method": "hist",
    "n_estimators": 400,
    "max_depth": 4,
    "learning_rate": 0.05,
    "subsample": 0.9,
    "colsample_bytree": 0.9,
    "early_stopping_rounds": 20,
}


@dataclass
class RegressionMetrics:
    mae: float
    rmse: float
    r2: float
    baseline_mae: float
    skill: float


@dataclass
class MarketEvalReport:
    version: str
    n_train: int
    n_test: int
    n_fit: int
    n_calibration: int
    n_refit: int
    margin: RegressionMetrics
    total: RegressionMetrics
    margin_residual_std: float
    total_residual_std: float
    trained_through: str | None = None
    artifact_dir: str = ""
    feature_importance: dict[str, dict[str, float]] = field(default_factory=dict)

    def summary_lines(self) -> list[str]:
        return [
            f"v{self.version} (fit={self.n_fit}, calibration={self.n_calibration}, "
            f"test={self.n_test}, refit={self.n_refit})",
            (
                f"margin MAE={self.margin.mae:.2f} "
                f"(baseline {self.margin.baseline_mae:.2f}, "
                f"skill {self.margin.skill:+.1%}) R2={self.margin.r2:.3f}"
            ),
            (
                f"total  MAE={self.total.mae:.2f} "
                f"(baseline {self.total.baseline_mae:.2f}, "
                f"skill {self.total.skill:+.1%}) R2={self.total.r2:.3f}"
            ),
            f"trained through {self.trained_through or 'unknown'}",
        ]


def _regression_metrics(
    y_true: pd.Series,
    prediction: np.ndarray,
    baseline: np.ndarray | float,
) -> RegressionMetrics:
    truth = y_true.to_numpy(dtype=float)
    pred = np.asarray(prediction, dtype=float)
    base = (
        np.full_like(truth, float(baseline))
        if np.isscalar(baseline)
        else np.asarray(baseline, dtype=float)
    )
    mae = float(mean_absolute_error(truth, pred))
    baseline_mae = float(mean_absolute_error(truth, base))
    skill = 0.0 if baseline_mae <= 0 else 1.0 - mae / baseline_mae
    return RegressionMetrics(
        mae=mae,
        rmse=float(mean_squared_error(truth, pred) ** 0.5),
        r2=float(r2_score(truth, pred)),
        baseline_mae=baseline_mae,
        skill=float(skill),
    )


def _fit_regressor(
    X_fit: pd.DataFrame,
    y_fit: pd.Series,
    params: dict | None,
) -> xgb.XGBRegressor:
    merged = {**DEFAULT_REGRESSOR_PARAMS, **(params or {})}
    n = len(X_fit)
    n_eval = round(n * 0.15)
    if n_eval >= 1 and n - n_eval >= 2:
        X_train, y_train = X_fit.iloc[:-n_eval], y_fit.iloc[:-n_eval]
        X_eval, y_eval = X_fit.iloc[-n_eval:], y_fit.iloc[-n_eval:]
        model = xgb.XGBRegressor(**merged)
        model.fit(X_train, y_train, eval_set=[(X_eval, y_eval)], verbose=False)
        return model
    merged.pop("early_stopping_rounds", None)
    model = xgb.XGBRegressor(**merged)
    model.fit(X_fit, y_fit, verbose=False)
    return model


def _fit_full_regressor(
    X: pd.DataFrame,
    y: pd.Series,
    params: dict | None,
    n_estimators: int,
) -> xgb.XGBRegressor:
    merged = {**DEFAULT_REGRESSOR_PARAMS, **(params or {})}
    merged.pop("early_stopping_rounds", None)
    merged["n_estimators"] = max(1, int(n_estimators))
    model = xgb.XGBRegressor(**merged)
    model.fit(X, y, verbose=False)
    return model


def _best_iteration(model: xgb.XGBRegressor, params: dict | None) -> int:
    best = getattr(model, "best_iteration", None)
    if best is not None:
        return max(1, int(best) + 1)
    merged = {**DEFAULT_REGRESSOR_PARAMS, **(params or {})}
    return max(1, int(merged.get("n_estimators", 400)))


def _importance(
    model: xgb.XGBRegressor, feature_columns: list[str]
) -> dict[str, float]:
    return dict(
        zip(
            feature_columns,
            model.feature_importances_.astype(float),
            strict=True,
        )
    )


def train_market_models(
    session,
    seasons: list[int] | None = None,
    window: int = 5,
    test_frac: float = 0.2,
    calibration_frac: float = 0.15,
    margin_params: dict | None = None,
    total_params: dict | None = None,
    save: bool = True,
    artifact_dir: str | None = None,
) -> MarketEvalReport:
    if not 0 < test_frac < 1:
        raise ValueError("test_frac must be strictly between 0 and 1")
    if not 0 < calibration_frac < 0.5:
        raise ValueError("calibration_frac must be strictly between 0 and 0.5")

    dataset = build_dataset(session, seasons=seasons, window=window)
    if dataset.df.empty:
        raise ValueError("no game rows to train on — ingest/backfill data first")
    df, kept = _coerce_dataset(dataset)
    dataset = Dataset(
        df=df,
        feature_columns=kept,
        target_column=dataset.target_column,
    )
    df = dataset.df.dropna(subset=["home_margin", "total_points"]).copy()
    df = df.sort_values("game_date").reset_index(drop=True)
    if len(df) < 30:
        raise ValueError("too few games to train market models; want >= 30")
    dataset = Dataset(
        df=df,
        feature_columns=dataset.feature_columns,
        target_column=dataset.target_column,
    )

    cutoff = ceil(len(df) * (1 - test_frac))
    train = df.iloc[:cutoff]
    test = df.iloc[cutoff:]
    if train.empty or test.empty:
        raise ValueError("chronological split produced an empty train/test side")

    n_calibration = round(len(train) * calibration_frac)
    if n_calibration >= len(train) - 5:
        n_calibration = max(1, len(train) - 5)
    if n_calibration > 0:
        fit = train.iloc[:-n_calibration]
        calibration = train.iloc[-n_calibration:]
    else:
        fit = train
        calibration = train.iloc[0:0]

    X_fit = fit[dataset.feature_columns]
    X_cal = calibration[dataset.feature_columns]
    X_test = test[dataset.feature_columns]
    X_all = df[dataset.feature_columns]

    margin_eval = _fit_regressor(X_fit, fit["home_margin"], margin_params)
    total_eval = _fit_regressor(X_fit, fit["total_points"], total_params)

    margin_cal_pred = (
        margin_eval.predict(X_cal)
        if not calibration.empty
        else np.array([], dtype=float)
    )
    total_cal_pred = (
        total_eval.predict(X_cal)
        if not calibration.empty
        else np.array([], dtype=float)
    )
    if calibration.empty:
        margin_std, total_std = 12.0, 18.0
    else:
        margin_std = max(
            1.0,
            float(np.std(calibration["home_margin"].to_numpy() - margin_cal_pred, ddof=1)),
        )
        total_std = max(
            1.0,
            float(np.std(calibration["total_points"].to_numpy() - total_cal_pred, ddof=1)),
        )

    margin_metrics = _regression_metrics(
        test["home_margin"], margin_eval.predict(X_test), 0.0
    )
    total_baseline = float(fit["total_points"].mean()) if not fit.empty else float(
        train["total_points"].mean()
    )
    total_metrics = _regression_metrics(
        test["total_points"],
        total_eval.predict(X_test),
        total_baseline,
    )

    margin_prod = _fit_full_regressor(
        X_all,
        df["home_margin"],
        margin_params,
        _best_iteration(margin_eval, margin_params),
    )
    total_prod = _fit_full_regressor(
        X_all,
        df["total_points"],
        total_params,
        _best_iteration(total_eval, total_params),
    )

    version = (
        f"{settings.model_version}-markets-"
        f"{datetime.now(UTC):%Y%m%d%H%M%S}"
    )
    trained_through = pd.to_datetime(df["game_date"]).max().date().isoformat()
    metrics = {
        "margin": {
            "mae": margin_metrics.mae,
            "rmse": margin_metrics.rmse,
            "r2": margin_metrics.r2,
            "baseline_mae": margin_metrics.baseline_mae,
            "skill": margin_metrics.skill,
        },
        "total": {
            "mae": total_metrics.mae,
            "rmse": total_metrics.rmse,
            "r2": total_metrics.r2,
            "baseline_mae": total_metrics.baseline_mae,
            "skill": total_metrics.skill,
        },
        "n_train": len(train),
        "n_fit": len(fit),
        "n_calibration": len(calibration),
        "n_test": len(test),
        "n_refit": len(df),
        "trained_through": trained_through,
    }
    artifact = TeamMarketArtifact(
        margin_model=margin_prod,
        total_model=total_prod,
        feature_columns=list(dataset.feature_columns),
        version=version,
        metrics=metrics,
        margin_residual_std=margin_std,
        total_residual_std=total_std,
        trained_through=trained_through,
    )
    artifact_dir_path = ""
    if save:
        artifact_dir_path = str(
            artifact.save(artifact_dir or settings.team_market_model_dir)
        )

    return MarketEvalReport(
        version=version,
        n_train=len(train),
        n_test=len(test),
        n_fit=len(fit),
        n_calibration=len(calibration),
        n_refit=len(df),
        margin=margin_metrics,
        total=total_metrics,
        margin_residual_std=margin_std,
        total_residual_std=total_std,
        trained_through=trained_through,
        artifact_dir=artifact_dir_path,
        feature_importance={
            "margin": _importance(margin_prod, dataset.feature_columns),
            "total": _importance(total_prod, dataset.feature_columns),
        },
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Train team margin and total market models"
    )
    parser.add_argument(
        "--season",
        action="append",
        dest="seasons",
        type=int,
        help="Season year(s) to train on, e.g. 2023 (repeatable)",
    )
    parser.add_argument("--window", type=int, default=5)
    parser.add_argument("--test-frac", type=float, default=0.2)
    parser.add_argument("--calibration-frac", type=float, default=0.15)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    session = SessionLocal()
    try:
        report = train_market_models(
            session,
            seasons=args.seasons,
            window=args.window,
            test_frac=args.test_frac,
            calibration_frac=args.calibration_frac,
        )
    finally:
        session.close()
    for line in report.summary_lines():
        print(line)
    print(f"saved -> {report.artifact_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
