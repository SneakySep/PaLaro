"""One coherent home-win probability for the win card and team markets.

The win classifier and the margin regressor are trained separately, so on a
live game the classifier's win probability and the margin model's implied
distribution can disagree. Serving blends the two in point space and exposes the
resulting effective margin; the moneyline, spread, and win card all derive from
that same distribution.
"""

from __future__ import annotations

import math
from statistics import NormalDist

_EPS = 1e-6

#: Equal blend: the classifier is the stronger winner signal, while the margin
#: regressor supplies the point-scale shape spreads need.
WIN_CLASSIFIER_WEIGHT = 0.5


def blend_win_probability(
    classifier_probability: float | None,
    margin: float,
    residual_std: float,
    *,
    weight: float = WIN_CLASSIFIER_WEIGHT,
) -> tuple[float, float]:
    """Return ``(home_win_probability, effective_margin)``.

    ``classifier_probability`` may be ``None`` (win artifact unavailable), in
    which case the margin distribution alone is used. Otherwise the classifier
    probability is mapped to an implied margin on the same residual scale as the
    margin model, the two margins are blended, and the blended margin is mapped
    back to a win probability.

    ``effective_margin`` is what spread lines and cover probabilities should be
    centred on, so a 0-point spread agrees with the moneyline.
    """
    sigma = max(float(residual_std), 1e-6)
    weight = min(max(float(weight), 0.0), 1.0)
    margin_value = float(margin) if math.isfinite(margin) else 0.0
    if classifier_probability is None or not math.isfinite(classifier_probability):
        return float(NormalDist().cdf(margin_value / sigma)), margin_value

    probability = min(max(float(classifier_probability), _EPS), 1.0 - _EPS)
    implied_margin = sigma * NormalDist().inv_cdf(probability)
    effective_margin = weight * implied_margin + (1.0 - weight) * margin_value
    return (
        float(NormalDist().cdf(effective_margin / sigma)),
        float(effective_margin),
    )


__all__ = ["WIN_CLASSIFIER_WEIGHT", "blend_win_probability"]
