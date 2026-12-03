"""Train and persist the XGBoost home-win probability model.

The orchestrator that ties the pipeline together:

1. Build the supervised :class:`Dataset` from the database.
2. Split it chronologically (latest games held out as test).
3. Fit an ``XGBClassifier`` with early stopping on that held-out split.
4. Record accuracy / log-loss / ROC AUC + feature importances.
5. Persist a versioned :class:`ModelArtifact`.

Run from ``backend/``::

    python -m data_pipeline.training.train --season 2023
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import accuracy_score, log_loss, roc_auc_score

from app.core.config import settings
from app.db.session import SessionLocal
from data_pipeline.features.build import Dataset, build_dataset
from data_pipeline.training.calibration import (
    apply_platt,
    brier_score,
    expected_calibration_error,
    fit_platt,
)
from data_pipeline.training.model import ModelArtifact
from data_pipeline.training.split import Split, split_by_time


@dataclass
class EvalReport:
    """Evaluation summary for a trained model."""

    version: str
    n_train: int
    n_test: int
    accuracy: float
    log_loss: float
    roc_auc: float | None
    feature_importance: dict[str, float]
    brier: float = float("nan")
    calibration_error: float = float("nan")
    calibration_slope: float = 1.0
    calibration_intercept: float = 0.0
    trained_through: str | None = None
    n_fit: int = 0
    n_calibration: int = 0
    n_refit: int = 0

    def summary_line(self) -> str:
        auc = f"{self.roc_auc:.3f}" if self.roc_auc is not None else "n/a"
        return (
            f"acc={self.accuracy:.3f} log_loss={self.log_loss:.3f} "
            f"auc={auc} brier={self.brier:.3f} ece={self.calibration_error:.3f} "
            f"(train={self.n_train}, test={self.n_test})"
        )


DEFAULT_MODEL_PARAMS: dict = {
    "objective": "binary:logistic",
    "eval_metric": "logloss",
    "tree_method": "hist",
    "n_estimators": 300,
    "max_depth": 4,
    "learning_rate": 0.05,
    "subsample": 0.9,
    "colsample_bytree": 0.9,
    "early_stopping_rounds": 20,
}


def _coerce_dataset(dataset):
    """Return a copy with all feature columns numeric and non-degenerate.

    Box-score metric columns can arrive as ``object`` (mixed with NaN) or be
    entirely null. We coerce every feature to numeric and drop columns that are
    all-NaN so the trainer never hands XGBoost an invalid dtype and the saved
    ``feature_columns`` only contains real signal.
    """
    df = dataset.df.copy()
    kept: list[str] = []
    for col in dataset.feature_columns:
        series = pd.to_numeric(df[col], errors="coerce")
        if series.notna().any():
            df[col] = series
            kept.append(col)
        else:
            df = df.drop(columns=[col])
    return df, kept


def _fit_xgb(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_eval: pd.DataFrame,
    y_eval: pd.Series,
    params: dict | None,
) -> xgb.XGBClassifier:
    merged = {**DEFAULT_MODEL_PARAMS, **(params or {})}
    model = xgb.XGBClassifier(**merged)
    model.fit(X_train, y_train, eval_set=[(X_eval, y_eval)], verbose=False)
    return model


def _fit_without_early_stopping(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    params: dict | None,
) -> xgb.XGBClassifier:
    """Fit on a training slice with no eval set or early stopping."""
    merged = {**DEFAULT_MODEL_PARAMS, **(params or {})}
    merged.pop("early_stopping_rounds", None)
    model = xgb.XGBClassifier(**merged)
    model.fit(X_train, y_train, verbose=False)
    return model


def _fit_with_inner_validation(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    params: dict | None,
    validation_frac: float = 0.15,
) -> xgb.XGBClassifier:
    """Fit with early stopping on a slice carved out of the *training* data.

    The test set is never passed to the model, so the reported metrics are
    genuinely out of sample. When the training history is too small to carve a
    usable inner validation slice, fall back to a fixed number of trees.
    """
    n = len(X_train)
    n_eval = round(n * validation_frac)
    if n_eval < 1 or n - n_eval < 2:
        return _fit_without_early_stopping(X_train, y_train, params)

    X_fit = X_train.iloc[:-n_eval]
    y_fit = y_train.iloc[:-n_eval]
    X_eval = X_train.iloc[-n_eval:]
    y_eval = y_train.iloc[-n_eval:]
    if len(np.unique(y_fit)) < 2 or len(np.unique(y_eval)) < 2:
        return _fit_without_early_stopping(X_train, y_train, params)
    return _fit_xgb(X_fit, y_fit, X_eval, y_eval, params)


def _best_iteration(model: xgb.XGBClassifier, params: dict | None) -> int:
    """Number of trees to use for the production refit."""
    best = getattr(model, "best_iteration", None)
    if best is not None:
        return max(1, int(best) + 1)
    merged = {**DEFAULT_MODEL_PARAMS, **(params or {})}
    return max(1, int(merged.get("n_estimators", 300)))


def _fit_full(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    params: dict | None,
    n_estimators: int,
) -> xgb.XGBClassifier:
    """Refit the production model on every available row."""
    merged = {**DEFAULT_MODEL_PARAMS, **(params or {})}
    merged.pop("early_stopping_rounds", None)
    merged["n_estimators"] = max(1, int(n_estimators))
    model = xgb.XGBClassifier(**merged)
    model.fit(X_train, y_train, verbose=False)
    return model


def _classification_metrics(
    y_true: pd.Series, proba: np.ndarray
) -> tuple[float, float, float | None, float, float]:
    accuracy = float(accuracy_score(y_true, (proba > 0.5).astype(int)))
    ll = float(log_loss(y_true, proba))
    auc: float | None = None
    if len(np.unique(y_true)) > 1:
        auc = float(roc_auc_score(y_true, proba))
    brier = brier_score(proba, y_true.to_numpy())
    ece = expected_calibration_error(proba, y_true.to_numpy())
    return accuracy, ll, auc, brier, ece


def _importance(
    model: xgb.XGBClassifier, feature_columns: list[str]
) -> dict[str, float]:
    return dict(
        zip(
            feature_columns,
            model.feature_importances_.astype(float),
            strict=True,
        )
    )


def train_model(
    session,
    seasons: list[int] | None = None,
    window: int = 5,
    test_frac: float = 0.2,
    params: dict | None = None,
    splitter=split_by_time,
    calibration_frac: float = 0.25,
) -> EvalReport:
    """Build, split, fit, calibrate, evaluate, refit, and persist a model.

    The evaluation protocol is chronological and leak-free:

    1. Hold out the latest ``test_frac`` of games as the untouched test set.
    2. Carve a calibration slice from the end of the remaining training data.
    3. Fit with early stopping on an inner slice of the fit segment.
    4. Fit Platt scaling on the calibration slice.
    5. Report accuracy, log loss, AUC, Brier, and ECE on the untouched test set.
    6. Refit the production artifact on every available game.
    """
    dataset = build_dataset(session, seasons=seasons, window=window)
    if dataset.df.empty:
        raise ValueError("no game rows to train on — ingest/backfill data first")

    # Coerce source features to numeric and drop all-null columns, so what we
    # train on equals what we record/serve. Rebuild the Dataset around the kept
    # subset so splitting and artifact metadata both use the same columns.
    df, kept = _coerce_dataset(dataset)
    dataset = Dataset(df=df, feature_columns=kept, target_column=dataset.target_column)

    if len(dataset.df) < 10:
        raise ValueError("too few games to split meaningfully; want >= 10")

    if not 0 < calibration_frac < 0.5:
        raise ValueError("calibration_frac must be strictly between 0 and 0.5")

    split: Split = splitter(dataset, test_frac=test_frac)
    if split.X_train.empty or split.X_test.empty:
        raise ValueError("chronological split produced an empty train/test side")

    # Carve the calibration slice from the end of the training period, keeping
    # the test set completely untouched. A tiny dataset may not afford one.
    n_calibration = round(len(split.X_train) * calibration_frac)
    if n_calibration >= len(split.X_train) - 2:
        n_calibration = max(0, len(split.X_train) - 2)
    if n_calibration > 0:
        X_fit = split.X_train.iloc[:-n_calibration]
        y_fit = split.y_train.iloc[:-n_calibration]
        X_calibration = split.X_train.iloc[-n_calibration:]
        y_calibration = split.y_train.iloc[-n_calibration:]
    else:
        X_fit, y_fit = split.X_train, split.y_train
        X_calibration = split.X_train.iloc[0:0]
        y_calibration = split.y_train.iloc[0:0]

    evaluation_model = _fit_with_inner_validation(X_fit, y_fit, params)
    if n_calibration > 0:
        calibration_raw = evaluation_model.predict_proba(X_calibration)[:, 1]
        slope, intercept = fit_platt(calibration_raw, y_calibration.to_numpy())
    else:
        slope, intercept = 1.0, 0.0

    test_raw = evaluation_model.predict_proba(split.X_test)[:, 1]
    test_proba = np.asarray(apply_platt(test_raw, slope, intercept))
    accuracy, ll, auc, brier, ece = _classification_metrics(
        split.y_test, test_proba
    )

    # Refit on all rows (including the evaluation slices) for production. The
    # metrics above still describe the evaluation model on the untouched test
    # set, not this refit.
    n_estimators = _best_iteration(evaluation_model, params)
    production_model = _fit_full(
        dataset.df[dataset.feature_columns],
        dataset.df[dataset.target_column],
        params,
        n_estimators,
    )
    importance = _importance(production_model, dataset.feature_columns)
    trained_through = (
        pd.to_datetime(dataset.df["game_date"]).max().date().isoformat()
        if "game_date" in dataset.df.columns
        else None
    )

    version = (
        f"{settings.model_version}-"
        f"{datetime.now(UTC):%Y%m%d%H%M%S}"
    )

    report = EvalReport(
        version=version,
        n_train=len(split.X_train),
        n_test=len(split.X_test),
        accuracy=accuracy,
        log_loss=ll,
        roc_auc=auc,
        feature_importance=importance,
        brier=brier,
        calibration_error=ece,
        calibration_slope=slope,
        calibration_intercept=intercept,
        trained_through=trained_through,
        n_fit=len(X_fit),
        n_calibration=n_calibration,
        n_refit=len(dataset.df),
    )

    artifact = ModelArtifact(
        model=production_model,
        feature_columns=list(dataset.feature_columns),
        version=report.version,
        metrics={
            "accuracy": accuracy,
            "log_loss": ll,
            "roc_auc": auc,
            "brier": brier,
            "calibration_error": ece,
            "calibration_slope": slope,
            "calibration_intercept": intercept,
            "trained_through": trained_through,
            "n_train": len(split.X_train),
            "n_fit": len(X_fit),
            "n_calibration": n_calibration,
            "n_test": len(split.X_test),
            "n_refit": len(dataset.df),
        },
        calibration_slope=slope,
        calibration_intercept=intercept,
        trained_through=trained_through,
    )
    artifact.save()
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Train the PaLaro home-win model")
    parser.add_argument("--season", action="append", dest="seasons", type=int,
                        help="Season year(s) to train on, e.g. 2023 (repeatable)")
    parser.add_argument("--window", type=int, default=5,
                        help="Rolling window size for form features")
    parser.add_argument("--test-frac", type=float, default=0.2,
                        help="Chronological held-out fraction for evaluation")
    parser.add_argument("--calibration-frac", type=float, default=0.25,
                        help="Fraction of the training period used for Platt scaling")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    session = SessionLocal()
    try:
        report = train_model(
            session,
            seasons=args.seasons,
            window=args.window,
            test_frac=args.test_frac,
            calibration_frac=args.calibration_frac,
        )
        print(f"trained model v{report.version}: {report.summary_line()}")
        top = sorted(report.feature_importance.items(), key=lambda kv: -kv[1])[:10]
        print("top features:")
        for name, val in top:
            print(f"  {name:<24} {val:.3f}")
        print(f"saved -> {settings.model_artifact_path}")
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
