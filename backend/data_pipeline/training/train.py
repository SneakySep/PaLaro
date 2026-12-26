"""Train and persist the XGBoost home-win probability model.

The orchestrator that ties the pipeline together:

1. Build the supervised :class:`Dataset` from the database.
2. Split it chronologically (latest games held out as test).
3. Cross-fit inside the training period to get out-of-fold probabilities and
   fit Platt scaling on them (same configuration as the served model, and the
   test split is never touched).
4. Fit the evaluation model on the training period and record accuracy /
   log-loss / ROC AUC / Brier / ECE on the untouched test split.
5. Refit the production model on all rows and persist the artifact.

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
from data_pipeline.training.split import Split, contiguous_time_folds, split_by_time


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


def calibration_fold_count(calibration_frac: float) -> int:
    """Cross-fitting fold count implied by the calibration fraction.

    A calibration fraction of 0.25 (one quarter held out) maps to 4 folds;
    0.15 maps to 5 (capped for training speed). Each fold model sees the rest
    of the training period, close to the data size the refit model sees.
    """
    return max(2, min(5, round(1.0 / calibration_frac)))


def _cross_fit_classifier(
    X: pd.DataFrame,
    y: pd.Series,
    params: dict | None,
    n_folds: int,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Raw out-of-fold probabilities from chronological K-fold models.

    Returns ``(probabilities, outcomes, mean_fold_train_size)``. Folds whose
    training slice lacks both classes are skipped; the caller falls back to a
    single chronological calibration slice if none remain.
    """
    n = len(X)
    oof = np.full(n, np.nan)
    fold_sizes: list[int] = []
    for train_idx, hold_idx in contiguous_time_folds(n, n_folds):
        X_fold = X.iloc[train_idx]
        y_fold = y.iloc[train_idx]
        if X_fold.empty or len(np.unique(y_fold)) < 2:
            continue
        model = _fit_with_inner_validation(X_fold, y_fold, params)
        oof[hold_idx] = model.predict_proba(X.iloc[hold_idx])[:, 1]
        fold_sizes.append(len(X_fold))
    mask = np.isfinite(oof)
    mean_fit = round(float(np.mean(fold_sizes))) if fold_sizes else 0
    return oof[mask], y.to_numpy()[mask], mean_fit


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
    2. Within the remaining training period, cross-fit chronological K-fold
       models with the same configuration and fit Platt scaling on their
       pooled out-of-fold probabilities.
    3. Fit the evaluation model on the whole training period (early stopping on
       an inner slice) and report accuracy, log loss, AUC, Brier, and ECE on the
       untouched test set after applying the out-of-fold calibration.
    4. Refit the production artifact on every available game, persisting the
       feature window and calibration parameters with it.
    5. If the dataset is too small for cross-fitting, fall back to carving a
       single calibration slice from the end of the training period.
    """
    if window < 1:
        raise ValueError("window must be >= 1")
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

    # Calibrate on out-of-fold predictions from the same model configuration.
    # Every training-period row is predicted by a model that did not see it,
    # and the chronologically held-out test set stays completely untouched. A
    # calibration fitted on a single smaller skeleton model systematically
    # over-shrinks the refit model that is actually served.
    n_folds = calibration_fold_count(calibration_frac)
    oof_raw, oof_y, mean_fold_fit = _cross_fit_classifier(
        split.X_train, split.y_train, params, n_folds
    )
    if len(oof_raw) > 0:
        slope, intercept = fit_platt(oof_raw, oof_y)
        n_calibration = len(oof_raw)
        n_fit = mean_fold_fit
        evaluation_model = _fit_with_inner_validation(
            split.X_train, split.y_train, params
        )
    else:
        # Tiny history: fall back to a single chronological calibration slice.
        n_slice = round(len(split.X_train) * calibration_frac)
        if n_slice >= len(split.X_train) - 2:
            n_slice = max(0, len(split.X_train) - 2)
        if n_slice > 0:
            X_fit = split.X_train.iloc[:-n_slice]
            y_fit = split.y_train.iloc[:-n_slice]
            X_calibration = split.X_train.iloc[-n_slice:]
            y_calibration = split.y_train.iloc[-n_slice:]
        else:
            X_fit, y_fit = split.X_train, split.y_train
            X_calibration = split.X_train.iloc[0:0]
            y_calibration = split.y_train.iloc[0:0]
        evaluation_model = _fit_with_inner_validation(X_fit, y_fit, params)
        if len(X_calibration) > 0:
            calibration_raw = evaluation_model.predict_proba(X_calibration)[:, 1]
            slope, intercept = fit_platt(
                calibration_raw, y_calibration.to_numpy()
            )
        else:
            slope, intercept = 1.0, 0.0
        n_calibration = len(X_calibration)
        n_fit = len(X_fit)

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
        n_fit=n_fit,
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
            "n_fit": n_fit,
            "n_calibration": n_calibration,
            "n_test": len(split.X_test),
            "n_refit": len(dataset.df),
        },
        calibration_slope=slope,
        calibration_intercept=intercept,
        trained_through=trained_through,
        window=window,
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
                        help="Target hold-out fraction per out-of-fold calibration fold")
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
