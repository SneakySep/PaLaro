"""Build the zero-leakage player-game dataset used by the prop models.

One row per player per final game — including DNPs, so the availability model
can learn from them. Rolling stat features are computed only from a player's
*previous appearances* (``shift(1)``); season-to-date averages use shifted
cumulative sums; team and opponent form are trailing windows. The latest final
game therefore contributes nothing to its own feature row.

The same builder is used for training and serving. At inference the predictor
takes a player's last played row and overwrites schedule/participation fields
for the upcoming tip-off, so rolling form stays identical to training.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Game, PlayerGameStat
from data_pipeline.features.player_schemas import (
    PLAYER_FEATURE_COLUMNS,
    PROP_STATS,
    ROLL_STATS,
)

#: Stats averaged cumulatively within a season.
_SEASON_STATS: dict[str, str] = {
    "minutes": "min",
    "points": "pts",
    "rebounds": "reb",
    "assists": "ast",
    "fg3_made": "fg3m",
    "pra": "pra",
}

#: Rolling columns produced per player from their previous appearances.
_ROLL_WINDOWS = (5, 10, 20)
_ROLL_COLUMNS: list[str] = [
    f"{short}_avg_{window}"
    for window in _ROLL_WINDOWS
    for short in ROLL_STATS.values()
] + [
    "min_std_10",
    "pts_std_10",
    "start_rate_10",
    "fga_avg_10",
    "fta_avg_10",
    "tov_avg_10",
]

#: Suffix for the *post-appearance* rolling value. A DNP row inherits this
#: from the player's last appearance, so its features reflect every game that
#: has actually been played rather than stopping one game short.
_AFTER_SUFFIX = "__after"


@dataclass
class PlayerDataset:
    """A player-game feature frame plus the team context used to build it."""

    df: pd.DataFrame
    feature_columns: list[str]
    targets: list[str]
    team_games: pd.DataFrame


def _mean(values: pd.Series | np.ndarray) -> float:
    """Mean of a possibly-empty series, returning NaN instead of warning."""
    array = np.asarray(values, dtype=float)
    return float(array.mean()) if array.size else float("nan")


def load_final_games(
    session: Session,
    seasons: list[int] | None = None,
    before_date: date | None = None,
) -> pd.DataFrame:
    """Final games with both scores present, oldest first.

    The score check matters: a stale scoreboard sync used to leave completed
    games with NULL scores, and those rows cannot define a result.
    """
    stmt = select(Game).where(
        Game.status == "final",
        Game.home_points.is_not(None),
        Game.away_points.is_not(None),
    )
    if seasons:
        stmt = stmt.where(Game.season.in_(seasons))
    if before_date is not None:
        stmt = stmt.where(Game.game_date < before_date)
    games = session.execute(stmt.order_by(Game.game_date, Game.id)).scalars().all()
    frame = pd.DataFrame(
        [
            {
                "game_id": g.id,
                "nba_game_id": g.nba_game_id,
                "season": g.season,
                "game_date": g.game_date,
                "home_team_id": g.home_team_id,
                "away_team_id": g.away_team_id,
                "home_points": g.home_points,
                "away_points": g.away_points,
            }
            for g in games
        ]
    )
    if not frame.empty:
        frame["game_date"] = pd.to_datetime(frame["game_date"])
    return frame


def load_player_stats(
    session: Session,
    seasons: list[int] | None = None,
    before_date: date | None = None,
) -> pd.DataFrame:
    """Load player box-score rows joined to final games.

    ``minutes`` can be NULL (V3 DNPs) or NaN (older seasons); both become 0 and
    are marked ``played = 0``. Counting stats on DNP rows are normalised to 0 so
    they never pollute a rolling average.
    """
    stmt = (
        select(
            PlayerGameStat.id.label("stat_id"),
            PlayerGameStat.game_id.label("game_id"),
            Game.nba_game_id.label("nba_game_id"),
            Game.season.label("season"),
            Game.game_date.label("game_date"),
            Game.home_team_id.label("home_team_id"),
            Game.away_team_id.label("away_team_id"),
            PlayerGameStat.team_id.label("team_id"),
            PlayerGameStat.nba_player_id.label("player_id"),
            PlayerGameStat.player_name.label("player_name"),
            PlayerGameStat.minutes.label("minutes"),
            PlayerGameStat.points.label("points"),
            PlayerGameStat.rebounds.label("rebounds"),
            PlayerGameStat.assists.label("assists"),
            PlayerGameStat.fg3_made.label("fg3_made"),
            PlayerGameStat.fg3_att.label("fg3_att"),
            PlayerGameStat.fg_att.label("fga"),
            PlayerGameStat.ft_att.label("fta"),
            PlayerGameStat.turnovers.label("turnovers"),
        )
        .join(Game, Game.id == PlayerGameStat.game_id)
        .where(
            Game.status == "final",
            Game.home_points.is_not(None),
            Game.away_points.is_not(None),
        )
    )
    if seasons:
        stmt = stmt.where(Game.season.in_(seasons))
    if before_date is not None:
        stmt = stmt.where(Game.game_date < before_date)

    raw = pd.read_sql(stmt, session.bind)
    if raw.empty:
        return raw

    numeric = [
        "minutes",
        "points",
        "rebounds",
        "assists",
        "fg3_made",
        "fg3_att",
        "fga",
        "fta",
        "turnovers",
    ]
    for col in numeric:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")

    # PostgreSQL returns float NaN for the older "NaN" minutes sentinel;
    # to_numeric also turns the string form into NaN. A player with no minutes
    # did not play, regardless of whether points were stored as 0 or NULL.
    raw["minutes"] = raw["minutes"].fillna(0.0)
    raw["played"] = (raw["minutes"] > 0).astype(int)
    for col in numeric[1:]:
        raw[col] = raw[col].fillna(0.0)
        raw.loc[raw["played"].eq(0), col] = 0.0

    raw["pra"] = raw["points"] + raw["rebounds"] + raw["assists"]
    raw["game_date"] = pd.to_datetime(raw["game_date"])

    # One line per player-game. Duplicate rows are data errors; keep the one
    # with the most minutes rather than an arbitrary row.
    raw = (
        raw.sort_values(["game_id", "player_id", "minutes"])
        .drop_duplicates(["game_id", "player_id"], keep="last")
        .reset_index(drop=True)
    )

    # Display names: prefer the longest spelling seen for the player. Full
    # names exist in 2023/24; 2025/26 rows are abbreviated ("J. Tatum").
    names = (
        raw.dropna(subset=["player_name"])
        .groupby("player_id")["player_name"]
        .agg(lambda values: max(values, key=len))
    )
    raw["player_name"] = raw["player_id"].map(names)
    return raw


def _add_player_rolling(played: pd.DataFrame) -> pd.DataFrame:
    """Trailing rolling stats per player, lagged one appearance.

    Returns both the pre-game value (used on the player's own appearance row)
    and a ``__after`` value that includes that appearance. DNP rows use the
    ``__after`` value from the last appearance, so their form is never stale.
    """
    out = played.sort_values(["player_id", "game_date", "game_id"]).reset_index(
        drop=True
    )
    keys = out["player_id"]

    def _roll(series: pd.Series, window: int, kind: str = "mean", lag: int = 0):
        base = series.groupby(keys, sort=False).shift(lag) if lag else series
        grouped = base.groupby(keys, sort=False).rolling(
            window, min_periods=1
        )
        values = grouped.mean() if kind == "mean" else grouped.std(ddof=0)
        return values.reset_index(level=0, drop=True).sort_index()

    for window in _ROLL_WINDOWS:
        for stat, short in ROLL_STATS.items():
            out[f"{short}_avg_{window}"] = _roll(out[stat], window, lag=1)
            out[f"{short}_avg_{window}{_AFTER_SUFFIX}"] = _roll(out[stat], window)
    for stat, short in (("minutes", "min"), ("points", "pts")):
        out[f"{short}_std_10"] = _roll(out[stat], 10, kind="std", lag=1)
        out[f"{short}_std_10{_AFTER_SUFFIX}"] = _roll(
            out[stat], 10, kind="std"
        )
    started = (out["minutes"] >= 24).astype(float)
    out["start_rate_10"] = _roll(started, 10, lag=1)
    out[f"start_rate_10{_AFTER_SUFFIX}"] = _roll(started, 10)
    for stat, short in (("fga", "fga"), ("fta", "fta"), ("turnovers", "tov")):
        out[f"{short}_avg_10"] = _roll(out[stat], 10, lag=1)
        out[f"{short}_avg_10{_AFTER_SUFFIX}"] = _roll(out[stat], 10)
    return out


def build_team_context(games: pd.DataFrame, stats: pd.DataFrame) -> pd.DataFrame:
    """One row per (team, game) with trailing form and opponent context.

    All rolling values are lagged, so a team's current game never contributes
    to its own features. ``def_*_10`` columns are the stats that team has
    *allowed* over its previous ten games.
    """
    base = games[
        [
            "game_id",
            "season",
            "game_date",
            "home_team_id",
            "away_team_id",
            "home_points",
            "away_points",
        ]
    ].copy()
    home = base.rename(
        columns={
            "home_team_id": "team_id",
            "away_team_id": "opponent_team_id",
            "home_points": "pts_for",
            "away_points": "pts_against",
        }
    ).assign(is_home=1)
    away = base.rename(
        columns={
            "away_team_id": "team_id",
            "home_team_id": "opponent_team_id",
            "away_points": "pts_for",
            "home_points": "pts_against",
        }
    ).assign(is_home=0)
    tg = pd.concat([home, away], ignore_index=True)
    tg = tg.sort_values(["team_id", "game_date", "game_id"]).reset_index(drop=True)

    tg["prev_game_date"] = tg.groupby("team_id")["game_date"].shift(1)
    tg["team_rest_days"] = (tg["game_date"] - tg["prev_game_date"]).dt.days
    tg["is_b2b"] = (tg["team_rest_days"] == 1).astype(float)
    # Games played within the current season only — a career-long counter would
    # grow monotonically and sit outside the training range in later seasons.
    tg["team_games_played"] = tg.groupby(["team_id", "season"]).cumcount()
    tg["team_margin"] = tg["pts_for"] - tg["pts_against"]

    totals = (
        stats[stats["played"].eq(1)]
        .groupby(["game_id", "team_id"], as_index=False)
        .agg(
            team_minutes=("minutes", "sum"),
            team_reb=("rebounds", "sum"),
            team_ast=("assists", "sum"),
            team_fg3m=("fg3_made", "sum"),
        )
    )
    tg = tg.merge(totals, on=["game_id", "team_id"], how="left")
    opponent_totals = totals.rename(
        columns={
            "team_id": "opponent_team_id",
            "team_reb": "opp_reb",
            "team_ast": "opp_ast",
            "team_fg3m": "opp_fg3m",
        }
    )[["game_id", "opponent_team_id", "opp_reb", "opp_ast", "opp_fg3m"]]
    tg = tg.merge(opponent_totals, on=["game_id", "opponent_team_id"], how="left")
    tg = tg.sort_values(["team_id", "game_date", "game_id"]).reset_index(drop=True)

    rolling_specs = (
        ("pts_for", "team_pts_avg_10"),
        ("pts_against", "team_opp_pts_avg_10"),
        ("team_margin", "team_margin_avg_10"),
        ("opp_reb", "def_reb_10"),
        ("opp_ast", "def_ast_10"),
        ("opp_fg3m", "def_fg3m_10"),
        ("team_minutes", "team_min_avg_10"),
    )
    for source, target in rolling_specs:
        tg[target] = tg.groupby("team_id", sort=False)[source].transform(
            lambda s: s.shift(1).rolling(10, min_periods=1).mean()
        )
    tg["def_pts_10"] = tg["team_opp_pts_avg_10"]

    opponent = tg[
        [
            "game_id",
            "team_id",
            "team_rest_days",
            "team_pts_avg_10",
            "team_margin_avg_10",
            "def_pts_10",
            "def_reb_10",
            "def_ast_10",
            "def_fg3m_10",
        ]
    ].rename(
        columns={
            "team_id": "opponent_team_id",
            "team_rest_days": "opp_rest_days",
            "team_pts_avg_10": "opp_off_pts_10",
            "team_margin_avg_10": "opp_margin_avg_10",
            "def_pts_10": "opp_def_pts_10",
            "def_reb_10": "opp_def_reb_10",
            "def_ast_10": "opp_def_ast_10",
            "def_fg3m_10": "opp_def_fg3m_10",
        }
    )
    tg = tg.merge(opponent, on=["game_id", "opponent_team_id"], how="left")
    tg["rest_advantage"] = tg["team_rest_days"] - tg["opp_rest_days"]
    return tg


def build_player_features(
    games: pd.DataFrame, stats: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Add every model feature to ``stats`` and return (rows, team context)."""
    if stats.empty or games.empty:
        return stats.copy(), pd.DataFrame()

    stats = stats.copy()
    stats["game_date"] = pd.to_datetime(stats["game_date"])
    games = games.copy()
    games["game_date"] = pd.to_datetime(games["game_date"])

    played = stats[stats["played"].eq(1)].copy()
    rolled = _add_player_rolling(played)
    after_columns = [f"{col}{_AFTER_SUFFIX}" for col in _ROLL_COLUMNS]

    full = stats.sort_values(
        ["player_id", "game_date", "game_id"]
    ).reset_index(drop=True)
    full = full.merge(
        rolled[["game_id", "player_id", *_ROLL_COLUMNS, *after_columns]],
        on=["game_id", "player_id"],
        how="left",
    )
    full = full.sort_values(["player_id", "game_date", "game_id"]).reset_index(
        drop=True
    )
    # An appearance row uses the pre-game rolling value (its own box score is
    # excluded). A DNP row uses the last appearance's post-game value, so its
    # form reflects every game actually played. Stat models never train on DNP
    # rows; the availability model does.
    played_mask = full["played"].eq(1)
    last_after = full.groupby("player_id", sort=False)[after_columns].ffill()
    for col in _ROLL_COLUMNS:
        full[col] = full[col].where(
            played_mask, last_after[f"{col}{_AFTER_SUFFIX}"]
        )
    full = full.drop(columns=after_columns)

    # -- season-to-date averages via shifted cumulative sums ------------------
    full = full.sort_values(
        ["player_id", "season", "game_date", "game_id"]
    ).reset_index(drop=True)
    grouped = full.groupby(["player_id", "season"], sort=False)
    cumulative_played = grouped["played"].cumsum()
    for stat, short in _SEASON_STATS.items():
        cumulative_stat = grouped[stat].cumsum()
        prior_stat = cumulative_stat.groupby(
            [full["player_id"], full["season"]], sort=False
        ).shift(1)
        prior_games = cumulative_played.groupby(
            [full["player_id"], full["season"]], sort=False
        ).shift(1)
        full[f"season_{short}_avg"] = prior_stat / prior_games
    full["season_games_played"] = cumulative_played - full["played"]
    full["prior_appearances"] = (
        full.groupby("player_id", sort=False)["played"].cumsum() - full["played"]
    )

    # -- prior-season averages ------------------------------------------------
    season_agg = (
        played.groupby(["player_id", "season"], as_index=False)
        .agg(
            prior_min_avg=("minutes", "mean"),
            prior_pts_avg=("points", "mean"),
            prior_reb_avg=("rebounds", "mean"),
            prior_ast_avg=("assists", "mean"),
            prior_fg3m_avg=("fg3_made", "mean"),
            prior_pra_avg=("pra", "mean"),
        )
        .assign(season=lambda frame: frame["season"] + 1)
    )
    full = full.merge(season_agg, on=["player_id", "season"], how="left")

    # -- participation --------------------------------------------------------
    full = full.sort_values(["player_id", "game_date", "game_id"]).reset_index(
        drop=True
    )
    full["played_last_game"] = (
        full.groupby("player_id", sort=False)["played"].shift(1).fillna(0)
    )
    for window in (5, 10):
        full[f"games_played_last_{window}"] = (
            full.groupby("player_id", sort=False)["played"]
            .transform(lambda s, w=window: s.shift(1).rolling(w, min_periods=1).sum())
            .fillna(0)
        )
    last_played = full["game_date"].where(full["played"].eq(1))
    full["_last_played_date"] = last_played.groupby(
        full["player_id"], sort=False
    ).ffill()
    full["days_since_last_game"] = (
        full["game_date"]
        - full.groupby("player_id", sort=False)["_last_played_date"].shift(1)
    ).dt.days

    previous_team = full.groupby("player_id", sort=False)["team_id"].shift(1)
    full["team_changed"] = (
        full["team_id"].ne(previous_team) & previous_team.notna()
    ).astype(int)

    # -- team / opponent context ---------------------------------------------
    team_games = build_team_context(games, stats)
    team_columns = [
        "game_id",
        "team_id",
        "opponent_team_id",
        "is_home",
        "team_rest_days",
        "opp_rest_days",
        "rest_advantage",
        "is_b2b",
        "team_games_played",
        "team_pts_avg_10",
        "team_opp_pts_avg_10",
        "team_margin_avg_10",
        "team_min_avg_10",
        "opp_def_pts_10",
        "opp_def_reb_10",
        "opp_def_ast_10",
        "opp_def_fg3m_10",
        "opp_off_pts_10",
        "opp_margin_avg_10",
    ]
    full = full.merge(team_games[team_columns], on=["game_id", "team_id"], how="left")

    full["minutes_share_10"] = full["min_avg_10"] / full["team_min_avg_10"]
    full["usage_proxy_10"] = (
        full["fga_avg_10"] + 0.44 * full["fta_avg_10"] + full["tov_avg_10"]
    ) / full["min_avg_10"].where(full["min_avg_10"] > 0)
    full["pts_trend"] = full["pts_avg_5"] - full["pts_avg_10"]
    full["min_trend"] = full["min_avg_5"] - full["min_avg_10"]
    for stat, out in (
        ("pts", "pts_per_min_10"),
        ("reb", "reb_per_min_10"),
        ("ast", "ast_per_min_10"),
        ("fg3m", "fg3m_per_min_10"),
    ):
        base = full[f"{stat}_avg_10"]
        full[out] = base / full["min_avg_10"].where(full["min_avg_10"] > 0)

    full["is_home"] = full["is_home"].astype(float)
    full["season"] = full["season"].astype(int)
    full["game_date"] = pd.to_datetime(full["game_date"])
    return full.reset_index(drop=True), team_games


def build_player_dataset(
    session: Session,
    seasons: list[int] | None = None,
    before_date: date | None = None,
) -> PlayerDataset:
    """Load and featurise player-game rows from the database."""
    games = load_final_games(session, seasons=seasons, before_date=before_date)
    if games.empty:
        return PlayerDataset(
            df=pd.DataFrame(),
            feature_columns=list(PLAYER_FEATURE_COLUMNS),
            targets=list(PROP_STATS),
            team_games=pd.DataFrame(),
        )
    stats = load_player_stats(session, seasons=seasons, before_date=before_date)
    if stats.empty:
        return PlayerDataset(
            df=pd.DataFrame(),
            feature_columns=list(PLAYER_FEATURE_COLUMNS),
            targets=list(PROP_STATS),
            team_games=pd.DataFrame(),
        )
    df, team_games = build_player_features(games, stats)
    return PlayerDataset(
        df=df,
        feature_columns=list(PLAYER_FEATURE_COLUMNS),
        targets=list(PROP_STATS),
        team_games=team_games,
    )


def _std(values: pd.Series | np.ndarray) -> float:
    array = np.asarray(values, dtype=float)
    return float(array.std(ddof=0)) if array.size else float("nan")


def _ratio(numerator: float, denominator: float) -> float:
    if not np.isfinite(numerator) or not np.isfinite(denominator) or denominator <= 0:
        return float("nan")
    return float(numerator / denominator)


def _team_snapshot(
    team_games: pd.DataFrame, team_id: int, season: int, game_date: pd.Timestamp
) -> dict[str, float]:
    """A team's trailing-10 form and rest as of an upcoming tip-off."""
    history = team_games[
        (team_games["team_id"] == team_id)
        & (team_games["game_date"] < game_date)
    ].sort_values(["game_date", "game_id"])
    window = history.tail(10)
    last_game = history["game_date"].iloc[-1] if len(history) else None
    return {
        "rest": (
            float((game_date - last_game).days)
            if last_game is not None
            else float("nan")
        ),
        "pts_for": _mean(window["pts_for"]),
        "pts_against": _mean(window["pts_against"]),
        "margin": _mean(window["team_margin"]),
        "minutes": _mean(window["team_minutes"]),
        "opp_reb": _mean(window["opp_reb"]),
        "opp_ast": _mean(window["opp_ast"]),
        "opp_fg3m": _mean(window["opp_fg3m"]),
        "games_played": float(
            ((history["season"] == season) & (history["game_date"] < game_date)).sum()
        ),
    }


def upcoming_player_features(
    dataset: PlayerDataset, fixtures: pd.DataFrame
) -> pd.DataFrame:
    """Feature rows for upcoming games from an already-featurised dataset.

    Uses each player's last appearance and each team's trailing-10 games, which
    is exactly what the batch builder would produce after appending a DNP
    skeleton row for the upcoming tip-off. Kept as a separate fast path so a
    slate request does not rebuild five seasons of features; the equivalence is
    pinned by ``test_upcoming_features_match_batch_builder``.
    """
    if dataset.df.empty or fixtures.empty:
        return pd.DataFrame()

    frame = dataset.df.copy()
    frame["game_date"] = pd.to_datetime(frame["game_date"])
    team_games = dataset.team_games.copy()
    team_games["game_date"] = pd.to_datetime(team_games["game_date"])
    played = frame[frame["played"].eq(1)]
    played_by_game = played.groupby("game_id")["player_id"].apply(set).to_dict()

    histories = {
        int(player_id): group.sort_values(["game_date", "game_id"])
        for player_id, group in frame.groupby("player_id", sort=False)
    }

    # Resolve candidates per fixture. A player belongs to the team that
    # appeared in the trailing-ten-game window *and* was still their most
    # recent team as of this fixture date. Filtering on a global "latest team"
    # would leak a later trade into a historical replay.
    fixtures = fixtures.copy()
    fixtures["game_date"] = pd.to_datetime(fixtures["game_date"])
    team_window_cache: dict[tuple[int, pd.Timestamp], list[int]] = {}
    history_cache: dict[tuple[int, pd.Timestamp], pd.DataFrame] = {}
    team_season_cache: dict[tuple[int, int, pd.Timestamp], bool] = {}
    fixture_candidates: list[list[int]] = []
    for row in fixtures.itertuples(index=False):
        team_id = int(row.team_id)
        season = int(row.season)
        game_date = row.game_date
        key = (team_id, game_date)
        game_ids = team_window_cache.get(key)
        if game_ids is None:
            window = team_games[
                (team_games["team_id"] == team_id)
                & (team_games["game_date"] < game_date)
            ].sort_values(["game_date", "game_id"]).tail(10)
            game_ids = [int(game_id) for game_id in window["game_id"]]
            team_window_cache[key] = game_ids

        season_key = (team_id, season, game_date)
        season_started = team_season_cache.get(season_key)
        if season_started is None:
            season_started = bool(
                (
                    (team_games["team_id"] == team_id)
                    & (team_games["season"] == season)
                    & (team_games["game_date"] < game_date)
                ).any()
            )
            team_season_cache[season_key] = season_started

        candidate_ids: set[int] = set()
        for game_id in game_ids:
            candidate_ids.update(
                int(player_id)
                for player_id in played_by_game.get(game_id, set())
            )

        candidates: list[int] = []
        for player_id in sorted(candidate_ids):
            history_key = (player_id, game_date)
            before = history_cache.get(history_key)
            if before is None:
                history = histories.get(player_id)
                if history is None:
                    continue
                before = history[history["game_date"] < game_date]
                history_cache[history_key] = before
            appearances = before[before["played"].eq(1)]
            if appearances.empty:
                continue
            if int(appearances["team_id"].iloc[-1]) != team_id:
                continue
            # Once a team has played this season, only players whose last
            # appearance was also this season are on the current roster. The
            # trailing-ten window otherwise carries last season's departed
            # players into the first weeks of a new season.
            if season_started and int(appearances["season"].iloc[-1]) != season:
                continue
            candidates.append(player_id)
        fixture_candidates.append(candidates)

    output: list[dict[str, float | int | str]] = []
    for fixture_index, fixture in enumerate(fixtures.itertuples(index=False)):
        team_id = int(fixture.team_id)
        opponent_id = int(fixture.opponent_team_id)
        game_date = fixture.game_date
        season = int(fixture.season)
        team = _team_snapshot(team_games, team_id, season, game_date)
        opponent = _team_snapshot(team_games, opponent_id, season, game_date)

        for player_id in fixture_candidates[fixture_index]:
            history = history_cache[(player_id, game_date)]
            appearances = history[history["played"].eq(1)]
            if appearances.empty:
                continue

            record: dict[str, float | int | str] = {
                "game_id": fixture.game_id,
                "player_id": player_id,
                "player_name": appearances["player_name"].iloc[-1],
                "team_id": team_id,
                "opponent_team_id": opponent_id,
                "is_home": float(fixture.is_home),
                "season": season,
                "game_date": game_date,
            }
            if hasattr(fixture, "nba_game_id"):
                record["nba_game_id"] = fixture.nba_game_id

            for window in _ROLL_WINDOWS:
                for stat, short in ROLL_STATS.items():
                    record[f"{short}_avg_{window}"] = _mean(
                        appearances[stat].tail(window)
                    )
            record["min_std_10"] = _std(appearances["minutes"].tail(10))
            record["pts_std_10"] = _std(appearances["points"].tail(10))
            record["start_rate_10"] = _mean(
                (appearances["minutes"] >= 24).astype(float).tail(10)
            )
            for stat, short in (
                ("fga", "fga"),
                ("fta", "fta"),
                ("turnovers", "tov"),
            ):
                record[f"{short}_avg_10"] = _mean(appearances[stat].tail(10))

            current_season = appearances[appearances["season"] == season]
            for stat, short in _SEASON_STATS.items():
                record[f"season_{short}_avg"] = _mean(current_season[stat])
            record["season_games_played"] = len(current_season)
            record["prior_appearances"] = len(appearances)

            prior_season = appearances[appearances["season"] == season - 1]
            for stat, short in _SEASON_STATS.items():
                record[f"prior_{short}_avg"] = _mean(prior_season[stat])

            record["games_played_last_5"] = float(
                history["played"].tail(5).sum()
            )
            record["games_played_last_10"] = float(
                history["played"].tail(10).sum()
            )
            record["played_last_game"] = float(history["played"].iloc[-1])
            record["days_since_last_game"] = float(
                (game_date - appearances["game_date"].iloc[-1]).days
            )
            record["team_changed"] = int(
                team_id != int(history["team_id"].iloc[-1])
            )

            record["team_rest_days"] = team["rest"]
            record["opp_rest_days"] = opponent["rest"]
            record["rest_advantage"] = team["rest"] - opponent["rest"]
            record["is_b2b"] = float(team["rest"] == 1)
            record["team_games_played"] = team["games_played"]
            record["team_pts_avg_10"] = team["pts_for"]
            record["team_opp_pts_avg_10"] = team["pts_against"]
            record["team_margin_avg_10"] = team["margin"]
            record["team_min_avg_10"] = team["minutes"]
            record["opp_def_pts_10"] = opponent["pts_against"]
            record["opp_def_reb_10"] = opponent["opp_reb"]
            record["opp_def_ast_10"] = opponent["opp_ast"]
            record["opp_def_fg3m_10"] = opponent["opp_fg3m"]
            record["opp_off_pts_10"] = opponent["pts_for"]
            record["opp_margin_avg_10"] = opponent["margin"]

            record["minutes_share_10"] = _ratio(
                record["min_avg_10"], record["team_min_avg_10"]
            )
            record["usage_proxy_10"] = _ratio(
                record["fga_avg_10"]
                + 0.44 * record["fta_avg_10"]
                + record["tov_avg_10"],
                record["min_avg_10"],
            )
            record["pts_trend"] = (
                record["pts_avg_5"] - record["pts_avg_10"]
            )
            record["min_trend"] = record["min_avg_5"] - record["min_avg_10"]
            for stat, out in (
                ("pts", "pts_per_min_10"),
                ("reb", "reb_per_min_10"),
                ("ast", "ast_per_min_10"),
                ("fg3m", "fg3m_per_min_10"),
            ):
                record[out] = _ratio(
                    record[f"{stat}_avg_10"], record["min_avg_10"]
                )
            output.append(record)

    return pd.DataFrame(output)


def training_rows(dataset: PlayerDataset) -> pd.DataFrame:
    """Played rows with at least one prior appearance: the stat-model matrix."""
    df = dataset.df
    if df.empty:
        return df
    return df[
        df["played"].eq(1)
        & (df["prior_appearances"] >= 1)
        & df["minutes"].gt(0)
    ].copy()


def availability_rows(dataset: PlayerDataset) -> pd.DataFrame:
    """Every roster row with prior history: the play-probability matrix."""
    df = dataset.df
    if df.empty:
        return df
    return df[df["prior_appearances"] >= 1].copy()


def safe_float(value: object) -> float:
    """Convert a numpy/pandas scalar to a JSON-friendly float (NaN stays NaN)."""
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float("nan")


def finite_or_none(value: object) -> float | None:
    number = safe_float(value)
    return None if np.isnan(number) or np.isinf(number) else number
