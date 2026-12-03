"""Team power rankings and advanced stats for a season.

The ranking is descriptive, not a trained model: it blends observed net rating,
recent form, strength of schedule, and win rate. Advanced stats come from the
box score when available; games without a box score fall back to the league's
average pace so a team is never dropped from the table.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from statistics import mean, pstdev

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Game, PlayerGameStat, Team

_LOCK = threading.Lock()
_CACHE: dict[tuple, list[dict]] = {}
_CACHE_SIZE = 8

#: League-average share of total rebounds that are offensive. Box scores store
#: only total rebounds, so possession estimates need a stable approximation.
_ORB_SHARE = 0.25


def _signature(
    session: Session, season: int
) -> tuple[int, int, int, int, str]:
    count, max_id, latest = session.execute(
        select(
            func.count(Game.id),
            func.max(Game.id),
            func.max(Game.game_date),
        ).where(
            Game.season == season,
            Game.status == "final",
            Game.home_points.is_not(None),
            Game.away_points.is_not(None),
        )
    ).one()
    stat_count, max_stat_id = session.execute(
        select(
            func.count(PlayerGameStat.id),
            func.max(PlayerGameStat.id),
        )
        .join(Game, Game.id == PlayerGameStat.game_id)
        .where(Game.season == season)
    ).one()
    return (
        int(count or 0),
        int(max_id or 0),
        int(stat_count or 0),
        int(max_stat_id or 0),
        str(latest or ""),
    )


def reset_rankings_cache() -> None:
    with _LOCK:
        _CACHE.clear()


def _latest_season(session: Session) -> int | None:
    return session.scalar(
        select(func.max(Game.season)).where(
            Game.status == "final",
            Game.home_points.is_not(None),
            Game.away_points.is_not(None),
        )
    )


def _team_totals(
    session: Session, game_ids: list[int]
) -> dict[tuple[int, int], dict[str, float]]:
    """Aggregate player box scores into per-team game totals."""
    if not game_ids:
        return {}
    rows = session.execute(
        select(PlayerGameStat).where(PlayerGameStat.game_id.in_(game_ids))
    ).scalars().all()
    totals: dict[tuple[int, int], dict[str, float]] = {}
    fields = (
        "points",
        "rebounds",
        "assists",
        "turnovers",
        "fg_made",
        "fg_att",
        "fg3_made",
        "ft_made",
        "ft_att",
    )
    for stat in rows:
        bucket = totals.setdefault(
            (int(stat.game_id), int(stat.team_id)),
            {field: 0.0 for field in fields},
        )
        for field in fields:
            bucket[field] += float(getattr(stat, field) or 0.0)
    return totals


def _possessions(total: dict[str, float] | None) -> float | None:
    if not total:
        return None
    fga = total.get("fg_att", 0.0)
    fta = total.get("ft_att", 0.0)
    rebounds = total.get("rebounds", 0.0)
    turnovers = total.get("turnovers", 0.0)
    if fga <= 0:
        return None
    # Standard estimate, with the offensive-rebound share approximated because
    # the archive stores total rebounds only.
    return max(
        1.0,
        fga + 0.44 * fta - _ORB_SHARE * rebounds + turnovers,
    )


def _safe_ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def _z(value: float, values: list[float]) -> float:
    spread = pstdev(values) if len(values) > 1 else 0.0
    if spread <= 0:
        return 0.0
    return (value - mean(values)) / spread


def _streak(rows: list[dict]) -> str | None:
    if not rows:
        return None
    first = rows[0]["won"]
    count = 0
    for row in rows:
        if row["won"] != first:
            break
        count += 1
    return f"{'W' if first else 'L'}{count}"


def _record(rows: list[dict]) -> tuple[int, int]:
    wins = sum(1 for row in rows if row["won"])
    return wins, len(rows) - wins


def build_rankings(
    session: Session,
    season: int | None = None,
    *,
    force: bool = False,
) -> list[dict]:
    """Return all teams ranked for ``season`` (defaults to the latest finals)."""
    resolved = season or _latest_season(session)
    if resolved is None:
        return []
    signature = _signature(session, int(resolved))
    key = (int(resolved), *signature)
    if not force:
        with _LOCK:
            cached = _CACHE.get(key)
        if cached is not None:
            return cached

    teams = session.execute(select(Team).order_by(Team.abbr)).scalars().all()
    team_by_id = {team.id: team for team in teams}
    games = (
        session.execute(
            select(Game)
            .options(joinedload(Game.home_team), joinedload(Game.away_team))
            .where(
                Game.season == int(resolved),
                Game.status == "final",
                Game.home_points.is_not(None),
                Game.away_points.is_not(None),
            )
            .order_by(Game.game_date, Game.id)
        )
        .scalars()
        .all()
    )
    if not games:
        return []

    totals = _team_totals(session, [game.id for game in games])
    raw_rows: list[dict] = []
    for game in games:
        for team_id, opponent_id, pts_for, pts_against in (
            (
                game.home_team_id,
                game.away_team_id,
                int(game.home_points or 0),
                int(game.away_points or 0),
            ),
            (
                game.away_team_id,
                game.home_team_id,
                int(game.away_points or 0),
                int(game.home_points or 0),
            ),
        ):
            if team_id not in team_by_id:
                continue
            own = totals.get((game.id, team_id))
            opp = totals.get((game.id, opponent_id))
            raw_rows.append(
                {
                    "team_id": team_id,
                    "opponent_id": opponent_id,
                    "date": game.game_date,
                    "won": pts_for > pts_against,
                    "margin": pts_for - pts_against,
                    "pts_for": pts_for,
                    "pts_against": pts_against,
                    "own": own,
                    "opp": opp,
                    "poss": _possessions(own),
                }
            )

    available_poss = [row["poss"] for row in raw_rows if row["poss"] is not None]
    league_poss = mean(available_poss) if available_poss else 100.0
    for row in raw_rows:
        if row["poss"] is None:
            row["poss"] = league_poss

    for row in raw_rows:
        own = row["own"] or {}
        opp = row["opp"] or {}
        poss = row["poss"]
        row["off_rating"] = 100.0 * row["pts_for"] / poss
        row["def_rating"] = 100.0 * row["pts_against"] / poss
        row["net_rating"] = row["off_rating"] - row["def_rating"]
        row["pace"] = poss
        fga = own.get("fg_att", 0.0)
        fta = own.get("ft_att", 0.0)
        fgm = own.get("fg_made", 0.0)
        fg3m = own.get("fg3_made", 0.0)
        tov = own.get("turnovers", 0.0)
        reb = own.get("rebounds", 0.0)
        opp_reb = opp.get("rebounds", 0.0)
        row["efg_pct"] = _safe_ratio(fgm + 0.5 * fg3m, fga)
        row["tov_pct"] = _safe_ratio(tov, poss)
        row["ft_rate"] = _safe_ratio(fta, fga)
        row["rebound_rate"] = _safe_ratio(reb, reb + opp_reb)

    by_team: dict[int, list[dict]] = defaultdict(list)
    for row in raw_rows:
        by_team[int(row["team_id"])].append(row)
    for rows in by_team.values():
        rows.sort(key=lambda item: (item["date"], item["margin"]), reverse=True)

    base: dict[int, dict] = {}
    for team_id, rows in by_team.items():
        wins, losses = _record(rows)
        last10 = rows[:10]
        last10_wins, last10_losses = _record(last10)
        base[team_id] = {
            "team_id": team_id,
            "games": len(rows),
            "wins": wins,
            "losses": losses,
            "win_pct": _safe_ratio(wins, len(rows)),
            "points_for": mean(row["pts_for"] for row in rows),
            "points_against": mean(row["pts_against"] for row in rows),
            "point_diff": mean(row["margin"] for row in rows),
            "off_rating": mean(row["off_rating"] for row in rows),
            "def_rating": mean(row["def_rating"] for row in rows),
            "net_rating": mean(row["net_rating"] for row in rows),
            "pace": mean(row["pace"] for row in rows),
            "efg_pct": mean(row["efg_pct"] for row in rows),
            "tov_pct": mean(row["tov_pct"] for row in rows),
            "ft_rate": mean(row["ft_rate"] for row in rows),
            "rebound_rate": mean(row["rebound_rate"] for row in rows),
            "last10_wins": last10_wins,
            "last10_losses": last10_losses,
            "last10_net": mean(row["net_rating"] for row in last10),
            "last10_margin": mean(row["margin"] for row in last10),
            "streak": _streak(rows),
            "rows": rows,
        }

    # Strength of schedule is the average opponent season net rating.
    for item in base.values():
        opponents = [
            base[row["opponent_id"]]["net_rating"]
            for row in item["rows"]
            if row["opponent_id"] in base
        ]
        item["sos"] = mean(opponents) if opponents else 0.0

    net_values = [item["net_rating"] for item in base.values()]
    form_values = [item["last10_net"] for item in base.values()]
    sos_values = [item["sos"] for item in base.values()]
    win_values = [item["win_pct"] for item in base.values()]
    for item in base.values():
        raw_score = (
            0.40 * _z(item["net_rating"], net_values)
            + 0.25 * _z(item["last10_net"], form_values)
            + 0.20 * _z(item["sos"], sos_values)
            + 0.15 * _z(item["win_pct"], win_values)
        )
        item["raw_score"] = raw_score

    raw_scores = [item["raw_score"] for item in base.values()]
    low, high = min(raw_scores), max(raw_scores)
    for item in base.values():
        item["power_score"] = (
            50.0
            if high <= low
            else 100.0 * (item["raw_score"] - low) / (high - low)
        )

    ordered = sorted(
        base.values(),
        key=lambda item: (-item["power_score"], item["team_id"]),
    )
    for index, item in enumerate(ordered, start=1):
        item["rank"] = index

    form_order = sorted(
        base.values(), key=lambda item: (-item["last10_net"], item["team_id"])
    )
    form_rank = {
        item["team_id"]: index for index, item in enumerate(form_order, start=1)
    }
    for item in ordered:
        item["trend"] = item["rank"] - form_rank[item["team_id"]]

    # Conference and division standings.
    for group_key in ("conference", "division"):
        groups: dict[str, list[dict]] = defaultdict(list)
        for item in ordered:
            team = team_by_id[item["team_id"]]
            label = getattr(team, group_key) or "—"
            groups[label].append(item)
        for members in groups.values():
            members.sort(key=lambda item: (-item["win_pct"], -item["point_diff"]))
            leader = members[0]
            for index, item in enumerate(members, start=1):
                item[f"{group_key}_rank"] = index
                item["games_back"] = round(
                    ((leader["wins"] - item["wins"]) + (item["losses"] - leader["losses"]))
                    / 2.0,
                    1,
                )

    output: list[dict] = []
    for item in ordered:
        team = team_by_id[item["team_id"]]
        output.append(
            {
                "rank": item["rank"],
                "team_id": team.id,
                "abbr": team.abbr,
                "name": team.name,
                "city": team.city,
                "conference": team.conference,
                "division": team.division,
                "season": int(resolved),
                "games": item["games"],
                "wins": item["wins"],
                "losses": item["losses"],
                "win_pct": round(item["win_pct"], 4),
                "games_back": item.get("games_back", 0.0),
                "conference_rank": item.get("conference_rank"),
                "division_rank": item.get("division_rank"),
                "points_for": round(item["points_for"], 1),
                "points_against": round(item["points_against"], 1),
                "point_diff": round(item["point_diff"], 1),
                "off_rating": round(item["off_rating"], 1),
                "def_rating": round(item["def_rating"], 1),
                "net_rating": round(item["net_rating"], 1),
                "pace": round(item["pace"], 1),
                "efg_pct": round(item["efg_pct"], 4),
                "tov_pct": round(item["tov_pct"], 4),
                "ft_rate": round(item["ft_rate"], 4),
                "rebound_rate": round(item["rebound_rate"], 4),
                "last10_wins": item["last10_wins"],
                "last10_losses": item["last10_losses"],
                "last10_net": round(item["last10_net"], 1),
                "last10_margin": round(item["last10_margin"], 1),
                "streak": item["streak"],
                "sos": round(item["sos"], 1),
                "power_score": round(item["power_score"], 1),
                "trend": item["trend"],
            }
        )

    with _LOCK:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.clear()
        _CACHE[key] = output
    return output


__all__ = ["build_rankings", "reset_rankings_cache"]
