"""Tests for the shared probability-calibration helpers."""

from __future__ import annotations

import math

import numpy as np
import pytest

from data_pipeline.training.calibration import (
    apply_platt,
    brier_score,
    expected_calibration_error,
    fit_platt,
)


def test_apply_platt_preserves_scalar_and_array_shapes() -> None:
    scalar = apply_platt(0.4, 2.0, -0.5)
    assert isinstance(scalar, float)

    array = apply_platt(np.array([0.2, 0.8]), 2.0, -0.5)
    assert isinstance(array, np.ndarray)
    assert array.shape == (2,)
    assert np.all((array > 0.0) & (array < 1.0))


def test_apply_platt_matches_manual_logit_transform() -> None:
    probability = 0.4
    slope, intercept = 1.7, -0.3
    expected = 1.0 / (
        1.0
        + math.exp(
            -(slope * math.log(probability / (1.0 - probability)) + intercept)
        )
    )
    assert apply_platt(probability, slope, intercept) == pytest.approx(expected)


def test_fit_platt_falls_back_to_identity_on_one_class() -> None:
    slope, intercept = fit_platt([0.2, 0.4, 0.6], [1, 1, 1])
    assert slope == 1.0
    assert intercept == 0.0


def test_brier_and_ece_are_zero_for_perfect_forecasts() -> None:
    outcomes = [0, 1, 1, 0]
    probabilities = [0.0, 1.0, 1.0, 0.0]
    assert brier_score(probabilities, outcomes) == pytest.approx(0.0)
    assert expected_calibration_error(probabilities, outcomes) == pytest.approx(0.0)


def test_ece_rewards_better_calibration() -> None:
    outcomes = [0, 0, 0, 1] * 25
    calibrated = [0.25] * 100
    biased = [0.05] * 100
    assert expected_calibration_error(calibrated, outcomes) == pytest.approx(0.0)
    assert expected_calibration_error(biased, outcomes) > 0.0
