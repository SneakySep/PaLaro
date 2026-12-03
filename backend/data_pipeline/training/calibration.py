"""Probability calibration helpers shared by training and serving.

XGBoost optimises log loss, but its raw probabilities can still be over- or
under-confident. Platt scaling fits a one-dimensional logistic regression on
out-of-sample predictions, then applies the same slope/intercept to live
predictions. Keeping the two parameters in the artifact means training and
serving cannot drift apart.
"""

from __future__ import annotations

import numpy as np

_EPS = 1e-6


def _clip(probabilities: np.ndarray) -> np.ndarray:
    return np.clip(probabilities, _EPS, 1.0 - _EPS)


def logit(probabilities: np.ndarray | float) -> np.ndarray:
    """Log-odds of probabilities, clipped away from 0 and 1."""
    values = _clip(np.asarray(probabilities, dtype=float))
    return np.log(values / (1.0 - values))


def sigmoid(values: np.ndarray | float) -> np.ndarray:
    """Numerically stable logistic function."""
    array = np.asarray(values, dtype=float)
    out = np.empty_like(array)
    positive = array >= 0
    out[positive] = 1.0 / (1.0 + np.exp(-array[positive]))
    exp_negative = np.exp(array[~positive])
    out[~positive] = exp_negative / (1.0 + exp_negative)
    return out


def fit_platt(
    probabilities: np.ndarray | list[float],
    outcomes: np.ndarray | list[int],
) -> tuple[float, float]:
    """Fit Platt scaling and return ``(slope, intercept)``.

    A degenerate calibration slice (one class only, or a non-positive slope)
    falls back to the identity transform. A negative slope would invert the
    model's ranking, which is never a legitimate calibration result.
    """
    from sklearn.linear_model import LogisticRegression

    p = np.asarray(probabilities, dtype=float)
    y = np.asarray(outcomes, dtype=int)
    if p.size == 0 or len(np.unique(y)) < 2:
        return 1.0, 0.0

    model = LogisticRegression(C=1.0, solver="lbfgs", max_iter=1000)
    model.fit(logit(p).reshape(-1, 1), y)
    slope = float(model.coef_[0, 0])
    intercept = float(model.intercept_[0])
    if not np.isfinite(slope) or not np.isfinite(intercept) or slope <= 0:
        return 1.0, 0.0
    return slope, intercept


def apply_platt(
    probabilities: np.ndarray | float,
    slope: float,
    intercept: float,
) -> np.ndarray | float:
    """Apply Platt scaling, preserving scalar vs array input."""
    values = np.asarray(probabilities, dtype=float)
    calibrated = sigmoid(slope * logit(values) + intercept)
    return float(calibrated) if calibrated.ndim == 0 else calibrated


def brier_score(
    probabilities: np.ndarray | list[float],
    outcomes: np.ndarray | list[int],
) -> float:
    """Mean squared error of probabilistic forecasts."""
    p = np.asarray(probabilities, dtype=float)
    y = np.asarray(outcomes, dtype=float)
    if p.size == 0:
        return float("nan")
    return float(np.mean((p - y) ** 2))


def expected_calibration_error(
    probabilities: np.ndarray | list[float],
    outcomes: np.ndarray | list[int],
    n_bins: int = 10,
) -> float:
    """Equal-width expected calibration error."""
    p = np.asarray(probabilities, dtype=float)
    y = np.asarray(outcomes, dtype=float)
    if p.size == 0:
        return float("nan")
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins = np.clip(np.digitize(p, edges[1:-1]), 0, n_bins - 1)
    error = 0.0
    for index in range(n_bins):
        mask = bins == index
        if not mask.any():
            continue
        error += float(mask.mean()) * abs(float(y[mask].mean()) - float(p[mask].mean()))
    return float(error)
