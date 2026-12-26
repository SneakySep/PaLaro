"""Tests for the unified win-probability / effective-margin blend."""

from __future__ import annotations

import math
from statistics import NormalDist

import pytest

from app.services.win_probability import blend_win_probability


def test_blend_without_classifier_uses_margin_distribution() -> None:
    probability, margin = blend_win_probability(None, 5.0, 10.0)
    assert margin == pytest.approx(5.0)
    assert probability == pytest.approx(NormalDist().cdf(0.5))


def test_blend_is_identity_when_classifier_and_margin_agree() -> None:
    sigma = 12.0
    margin = 6.0
    classifier = NormalDist().cdf(margin / sigma)
    probability, effective_margin = blend_win_probability(classifier, margin, sigma)
    assert effective_margin == pytest.approx(margin)
    assert probability == pytest.approx(classifier)


def test_blend_combines_classifier_and_margin_consistently() -> None:
    sigma = 12.0
    classifier = 0.8
    margin = 2.0
    probability, effective_margin = blend_win_probability(
        classifier, margin, sigma, weight=0.5
    )
    implied = sigma * NormalDist().inv_cdf(classifier)
    assert effective_margin == pytest.approx(0.5 * implied + 0.5 * margin)
    assert probability == pytest.approx(NormalDist().cdf(effective_margin / sigma))
    # The blend moves off the raw margin-only probability toward the classifier.
    assert probability > NormalDist().cdf(margin / sigma)
    assert probability < classifier

    # Endpoint weights reduce to each source exactly.
    only_classifier, _ = blend_win_probability(classifier, margin, sigma, weight=1.0)
    only_margin, effective = blend_win_probability(classifier, margin, sigma, weight=0.0)
    assert only_classifier == pytest.approx(classifier)
    assert only_margin == pytest.approx(NormalDist().cdf(margin / sigma))
    assert effective == pytest.approx(margin)


def test_blend_clamps_extreme_classifier_probabilities() -> None:
    probability, margin = blend_win_probability(1.0, 0.0, 12.0)
    assert 0.0 < probability < 1.0
    assert math.isfinite(margin)
    probability, _ = blend_win_probability(0.0, 0.0, 12.0)
    assert 0.0 < probability < 1.0
