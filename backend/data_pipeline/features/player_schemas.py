"""Canonical columns, targets, and residual buckets for player prop models.

Kept in one module so the feature builder, trainer, serving layer, and tests
all agree on names. Player identity is always ``nba_player_id`` — names are
display-only because the provider returns full names before 2025-26 and
abbreviated ones (``J. Tatum``) afterwards.
"""

from __future__ import annotations

#: Raw box-score stat -> short feature prefix used in rolling columns.
ROLL_STATS: dict[str, str] = {
    "minutes": "min",
    "points": "pts",
    "rebounds": "reb",
    "assists": "ast",
    "fg3_made": "fg3m",
    "pra": "pra",
}

#: Markets the models are trained on. ``pra`` is points + rebounds + assists.
PROP_STATS: list[str] = ["points", "rebounds", "assists", "fg3_made", "pra"]

#: Human labels used by the API/frontend.
PROP_STAT_LABELS: dict[str, str] = {
    "points": "Points",
    "rebounds": "Rebounds",
    "assists": "Assists",
    "fg3_made": "Threes",
    "pra": "PTS + REB + AST",
}

#: Numeric feature columns produced by :mod:`data_pipeline.features.player_build`.
PLAYER_FEATURE_COLUMNS: list[str] = [
    # Rolling form over the player's previous appearances (zero leakage).
    "min_avg_5",
    "min_avg_10",
    "min_avg_20",
    "pts_avg_5",
    "pts_avg_10",
    "pts_avg_20",
    "reb_avg_5",
    "reb_avg_10",
    "reb_avg_20",
    "ast_avg_5",
    "ast_avg_10",
    "ast_avg_20",
    "fg3m_avg_5",
    "fg3m_avg_10",
    "fg3m_avg_20",
    "pra_avg_5",
    "pra_avg_10",
    "pra_avg_20",
    # Workload, volatility, and role.
    "fga_avg_10",
    "fta_avg_10",
    "tov_avg_10",
    "min_std_10",
    "pts_std_10",
    "pts_trend",
    "min_trend",
    "start_rate_10",
    "minutes_share_10",
    "usage_proxy_10",
    "pts_per_min_10",
    "reb_per_min_10",
    "ast_per_min_10",
    "fg3m_per_min_10",
    # Participation / availability (known before tip-off).
    "games_played_last_5",
    "games_played_last_10",
    "played_last_game",
    "days_since_last_game",
    "season_games_played",
    "team_games_played",
    "team_changed",
    # Season-to-date and prior-season priors.
    "season_min_avg",
    "season_pts_avg",
    "season_reb_avg",
    "season_ast_avg",
    "season_fg3m_avg",
    "season_pra_avg",
    "prior_min_avg",
    "prior_pts_avg",
    "prior_reb_avg",
    "prior_ast_avg",
    "prior_fg3m_avg",
    "prior_pra_avg",
    # Game context.
    "is_home",
    "team_rest_days",
    "opp_rest_days",
    "rest_advantage",
    "is_b2b",
    "team_pts_avg_10",
    "team_opp_pts_avg_10",
    "team_margin_avg_10",
    "opp_def_pts_10",
    "opp_def_reb_10",
    "opp_def_ast_10",
    "opp_def_fg3m_10",
    "opp_off_pts_10",
    "opp_margin_avg_10",
]

#: Rows with fewer than this many prior appearances are not trained on.
MIN_PRIOR_APPEARANCES = 1

#: Minutes buckets used to condition the residual distribution. The split is
#: based on the player's trailing 10-game minutes, which is known pregame.
RESIDUAL_BUCKETS: list[tuple[float, float, str]] = [
    (0.0, 12.0, "under_12"),
    (12.0, 20.0, "12_20"),
    (20.0, 28.0, "20_28"),
    (28.0, 34.0, "28_34"),
    (34.0, float("inf"), "34_plus"),
]


def residual_bucket(minutes: float | None) -> str:
    """Bucket a trailing-minutes value; ``None`` falls back to the league mode."""
    if minutes is None or minutes != minutes:  # NaN check without importing math
        return "20_28"
    for low, high, label in RESIDUAL_BUCKETS:
        if low <= minutes < high:
            return label
    return "34_plus"
