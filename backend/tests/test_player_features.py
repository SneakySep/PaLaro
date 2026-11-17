"""Tests for the zero-leakage player-game feature builder.

The builders are shared by training and serving, so these tests pin the two
properties that matter most: a game's own box score never leaks into its
features, and DNP rows never pollute rolling form while still being available
to the play-probability model.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.models import Game, PlayerGameStat, Team
from data_pipeline.features.player_build import (
    availability_rows,
    build_player_dataset,
    build_player_features,
    load_final_games,
    load_player_stats,
    training_rows,
    upcoming_player_features,
)
from data_pipeline.features.player_schemas import (
    PLAYER_FEATURE_COLUMNS,
    residual_bucket,
)


def _add_team(session, nba_id: int, abbr: str) -> int:
    team = Team(
        nba_id=nba_id,
        name=f"Team {abbr}",
        abbr=abbr,
        city="City",
        conference=None,
    )
    session.add(team)
    session.flush()
    return team.id


def _add_game(
    session,
    nba_id: str,
    season: int,
    game_date: date,
    home_id: int,
    away_id: int,
    home_points: int,
    away_points: int,
) -> int:
    game = Game(
        nba_game_id=nba_id,
        season=season,
        game_date=game_date,
        status="final",
        home_team_id=home_id,
        away_team_id=away_id,
        home_points=home_points,
        away_points=away_points,
    )
    session.add(game)
    session.flush()
    return game.id


def _add_line(
    session,
    game_id: int,
    team_id: int,
    player_id: int,
    name: str,
    minutes: float,
    points: float,
    rebounds: float = 4,
    assists: float = 3,
    fg3_made: float = 1,
    fga: float = 12,
    fta: float = 3,
    turnovers: float = 2,
) -> None:
    session.add(
        PlayerGameStat(
            game_id=game_id,
            team_id=team_id,
            player_name=name,
            nba_player_id=player_id,
            minutes=minutes,
            points=points,
            rebounds=rebounds,
            assists=assists,
            steals=0,
            blocks=0,
            turnovers=turnovers,
            personal_fouls=1,
            fg_made=5,
            fg_att=fga,
            fg3_made=fg3_made,
            fg3_att=3,
            ft_made=2,
            ft_att=fta,
        )
    )


def _player_rows(dataset, player_id: int) -> pd.DataFrame:
    return dataset.df[dataset.df["player_id"] == player_id].sort_values(
        ["game_date", "game_id"]
    )


def _seed_three_games(db_session):
    a = _add_team(db_session, 1, "AAA")
    b = _add_team(db_session, 2, "BBB")
    base = date(2023, 10, 1)
    ids = []
    for index, (a_pts, b_pts) in enumerate([(100, 90), (110, 95), (120, 100)]):
        ids.append(
            _add_game(
                db_session,
                f"G{index + 1}",
                2023,
                base + timedelta(days=index * 2),
                a,
                b,
                a_pts,
                b_pts,
            )
        )
    return ids, {"a": a, "b": b}


def test_player_rolling_uses_prior_appearances_only(db_session) -> None:
    ids, teams = _seed_three_games(db_session)
    for game_id, points in zip(ids, [10, 20, 30], strict=True):
        _add_line(db_session, game_id, teams["a"], 1, "P One", 30.0, points)
        _add_line(db_session, game_id, teams["b"], 2, "P Two", 28.0, 8)
    db_session.commit()

    dataset = build_player_dataset(db_session)
    rows = _player_rows(dataset, 1)
    assert len(rows) == 3

    # A game's own box score never enters its own rolling features.
    assert pd.isna(rows.iloc[0]["pts_avg_5"])
    assert rows.iloc[1]["pts_avg_5"] == pytest.approx(10)
    assert rows.iloc[2]["pts_avg_5"] == pytest.approx(15)
    assert rows.iloc[2]["pts_avg_10"] == pytest.approx(15)

    # Season-to-date averages are shifted the same way.
    assert pd.isna(rows.iloc[0]["season_pts_avg"])
    assert rows.iloc[1]["season_pts_avg"] == pytest.approx(10)
    assert rows.iloc[2]["season_pts_avg"] == pytest.approx(15)

    train = training_rows(dataset)
    assert set(train[train["player_id"] == 1]["game_id"]) == set(ids[1:])


def test_dnp_rows_do_not_pollute_form(db_session) -> None:
    a = _add_team(db_session, 1, "AAA")
    b = _add_team(db_session, 2, "BBB")
    base = date(2023, 10, 1)
    ids = []
    for index in range(4):
        ids.append(
            _add_game(
                db_session,
                f"G{index + 1}",
                2023,
                base + timedelta(days=index * 2),
                a,
                b,
                100,
                95,
            )
        )

    # Player 3 plays G1/G3 and is a DNP in G2/G4. The bogus 99 points on DNP
    # rows must be normalised away before any average is computed.
    for game_id, minutes, points in zip(
        ids, [25.0, 0.0, 25.0, 0.0], [8, 99, 12, 99], strict=True
    ):
        _add_line(db_session, game_id, a, 3, "P Three", minutes, points)
    db_session.commit()

    dataset = build_player_dataset(db_session)
    rows = _player_rows(dataset, 3)
    assert len(rows) == 4
    assert rows["played"].tolist() == [1, 0, 1, 0]
    assert rows["points"].tolist() == [8, 0, 12, 0]

    # G2's DNP inherits G1's prior form and contributes nothing itself.
    assert rows.iloc[1]["pts_avg_5"] == pytest.approx(8)
    assert rows.iloc[1]["season_pts_avg"] == pytest.approx(8)
    # G3 only sees G1 (G2 was not an appearance); G4 sees both appearances.
    assert rows.iloc[2]["pts_avg_5"] == pytest.approx(8)
    assert rows.iloc[2]["season_pts_avg"] == pytest.approx(8)
    assert rows.iloc[3]["pts_avg_5"] == pytest.approx(10)
    assert rows.iloc[3]["season_pts_avg"] == pytest.approx(10)

    # Participation counters are known before the next tip-off.
    assert rows["games_played_last_5"].tolist() == [0, 1, 1, 2]
    assert rows["played_last_game"].tolist() == [0, 1, 0, 1]
    assert rows["prior_appearances"].tolist() == [0, 1, 1, 2]

    # The availability model sees every roster row; the stat models only see
    # real appearances.
    avail = availability_rows(dataset)
    assert set(avail[avail["player_id"] == 3]["game_id"]) == set(ids[1:])
    train = training_rows(dataset)
    # G1 is the player's first career appearance (no prior form to learn from).
    assert set(train[train["player_id"] == 3]["game_id"]) == {ids[2]}


def test_team_and_opponent_context_are_trailing(db_session) -> None:
    ids, teams = _seed_three_games(db_session)
    for game_id in ids:
        _add_line(db_session, game_id, teams["a"], 1, "P One", 30.0, 20)
        _add_line(db_session, game_id, teams["b"], 2, "P Two", 30.0, 20)
    db_session.commit()

    dataset = build_player_dataset(db_session)
    a_rows = _player_rows(dataset, 1)
    b_rows = _player_rows(dataset, 2)

    assert pd.isna(a_rows.iloc[0]["team_pts_avg_10"])
    assert a_rows.iloc[1]["team_pts_avg_10"] == pytest.approx(100)
    assert a_rows.iloc[2]["team_pts_avg_10"] == pytest.approx(105)
    assert a_rows.iloc[2]["team_opp_pts_avg_10"] == pytest.approx(92.5)
    # Opponent's points allowed over its previous two games (100, 110).
    assert a_rows.iloc[2]["opp_def_pts_10"] == pytest.approx(105)
    assert a_rows.iloc[2]["opp_off_pts_10"] == pytest.approx(92.5)
    assert a_rows.iloc[2]["team_rest_days"] == pytest.approx(2)
    assert a_rows.iloc[2]["is_home"] == 1.0

    assert b_rows.iloc[2]["is_home"] == 0.0
    assert b_rows.iloc[2]["opp_def_pts_10"] == pytest.approx(92.5)


def test_prior_season_averages_carry_forward(db_session) -> None:
    ids, teams = _seed_three_games(db_session)
    _add_line(db_session, ids[0], teams["a"], 1, "P One", 30.0, 20)
    _add_line(db_session, ids[0], teams["b"], 2, "P Two", 30.0, 10)

    next_season = _add_game(
        db_session,
        "G4",
        2024,
        date(2024, 10, 22),
        teams["a"],
        teams["b"],
        101,
        99,
    )
    _add_line(db_session, next_season, teams["a"], 1, "P One", 32.0, 25)
    _add_line(db_session, next_season, teams["b"], 2, "P Two", 28.0, 12)
    db_session.commit()

    dataset = build_player_dataset(db_session)
    rows = _player_rows(dataset, 1)
    first_2024 = rows[rows["season"] == 2024].iloc[0]

    assert pd.isna(rows.iloc[0]["prior_pts_avg"])
    assert first_2024["prior_pts_avg"] == pytest.approx(20)
    assert first_2024["prior_min_avg"] == pytest.approx(30)
    # No current-season history yet at the opener.
    assert pd.isna(first_2024["season_pts_avg"])
    # Rolling form deliberately carries across the summer: last season's final
    # appearances are still prior information, not leakage.
    assert first_2024["pts_avg_5"] == pytest.approx(20)
    assert first_2024["days_since_last_game"] > 100
    # Team games reset at the season boundary instead of growing forever.
    assert rows.iloc[0]["team_games_played"] == 0
    assert first_2024["team_games_played"] == 0


def test_residual_bucket_boundaries() -> None:
    assert residual_bucket(0) == "under_12"
    assert residual_bucket(11.9) == "under_12"
    assert residual_bucket(12) == "12_20"
    assert residual_bucket(19.9) == "12_20"
    assert residual_bucket(20) == "20_28"
    assert residual_bucket(28) == "28_34"
    assert residual_bucket(34) == "34_plus"
    assert residual_bucket(float("nan")) == "20_28"
    assert residual_bucket(None) == "20_28"


def test_upcoming_features_match_batch_builder(db_session) -> None:
    """The fast inference path must equal appending a DNP skeleton row."""
    ids, teams = _seed_three_games(db_session)
    for game_id in ids:
        _add_line(db_session, game_id, teams["a"], 1, "P One", 30.0, 20)
        _add_line(db_session, game_id, teams["a"], 3, "P Three", 22.0, 9)
        _add_line(db_session, game_id, teams["b"], 2, "P Two", 28.0, 12)
    db_session.commit()

    dataset = build_player_dataset(db_session)
    scheduled_date = date(2023, 10, 8)
    scheduled = Game(
        nba_game_id="G4",
        season=2023,
        game_date=scheduled_date,
        status="scheduled",
        home_team_id=teams["a"],
        away_team_id=teams["b"],
        home_points=None,
        away_points=None,
    )
    db_session.add(scheduled)
    db_session.commit()

    # Batch path: final games + the scheduled game + one DNP skeleton per
    # candidate. This is the exact feature computation used at training time.
    final_games = load_final_games(db_session)
    scheduled_row = pd.DataFrame(
        [
            {
                "game_id": scheduled.id,
                "nba_game_id": scheduled.nba_game_id,
                "season": scheduled.season,
                "game_date": scheduled_date,
                "home_team_id": scheduled.home_team_id,
                "away_team_id": scheduled.away_team_id,
                "home_points": None,
                "away_points": None,
            }
        ]
    )
    games_all = pd.concat([final_games, scheduled_row], ignore_index=True)
    stats = load_player_stats(db_session)
    skeletons = pd.DataFrame(
        [
            {
                "game_id": scheduled.id,
                "nba_game_id": scheduled.nba_game_id,
                "season": 2023,
                "game_date": scheduled_date,
                "home_team_id": teams["a"],
                "away_team_id": teams["b"],
                "team_id": team_id,
                "player_id": player_id,
                "player_name": name,
                "minutes": 0.0,
                "points": 0.0,
                "rebounds": 0.0,
                "assists": 0.0,
                "fg3_made": 0.0,
                "fg3_att": 0.0,
                "fga": 0.0,
                "fta": 0.0,
                "turnovers": 0.0,
                "played": 0,
                "pra": 0.0,
            }
            for team_id, player_id, name in (
                (teams["a"], 1, "P One"),
                (teams["a"], 3, "P Three"),
                (teams["b"], 2, "P Two"),
            )
        ]
    )
    batch_all, _ = build_player_features(
        games_all, pd.concat([stats, skeletons], ignore_index=True)
    )
    fixtures = pd.DataFrame(
        [
            {
                "game_id": scheduled.id,
                "nba_game_id": scheduled.nba_game_id,
                "season": 2023,
                "game_date": pd.Timestamp(scheduled_date),
                "team_id": teams["a"],
                "opponent_team_id": teams["b"],
                "is_home": 1.0,
            },
            {
                "game_id": scheduled.id,
                "nba_game_id": scheduled.nba_game_id,
                "season": 2023,
                "game_date": pd.Timestamp(scheduled_date),
                "team_id": teams["b"],
                "opponent_team_id": teams["a"],
                "is_home": 0.0,
            },
        ]
    )
    fast = upcoming_player_features(dataset, fixtures)
    assert set(fast["player_id"]) == {1, 2, 3}

    for player_id in (1, 2, 3):
        expected = batch_all[
            (batch_all["game_id"] == scheduled.id)
            & (batch_all["player_id"] == player_id)
        ].iloc[0]
        actual = fast[fast["player_id"] == player_id].iloc[0]
        for column in PLAYER_FEATURE_COLUMNS:
            np.testing.assert_allclose(
                float(actual[column]),
                float(expected[column]),
                rtol=1e-9,
                atol=1e-9,
                equal_nan=True,
                err_msg=f"player {player_id} feature {column}",
            )


def test_upcoming_features_use_the_team_as_of_the_fixture_date(db_session) -> None:
    """A later trade must not rewrite who a player played for earlier."""
    a = _add_team(db_session, 1, "AAA")
    b = _add_team(db_session, 2, "BBB")
    c = _add_team(db_session, 3, "CCC")

    # Player 1 moves A -> B -> A. The final A game is after the fixture date,
    # so a global "latest team" would incorrectly put him on A in the replay.
    first = _add_game(
        db_session, "G1", 2023, date(2023, 10, 1), a, c, 100, 90
    )
    _add_line(db_session, first, a, 1, "P One", 30.0, 20)
    _add_line(db_session, first, c, 4, "P Four", 30.0, 12)
    second = _add_game(
        db_session, "G2", 2023, date(2023, 10, 3), b, c, 101, 92
    )
    _add_line(db_session, second, b, 1, "P One", 28.0, 18)
    _add_line(db_session, second, b, 3, "P Three", 26.0, 10)
    _add_line(db_session, second, c, 4, "P Four", 30.0, 13)
    third = _add_game(
        db_session, "G3", 2023, date(2023, 10, 5), a, c, 104, 95
    )
    _add_line(db_session, third, a, 1, "P One", 31.0, 22)
    _add_line(db_session, third, a, 2, "P Two", 24.0, 8)
    _add_line(db_session, third, c, 4, "P Four", 29.0, 11)
    db_session.commit()

    dataset = build_player_dataset(db_session)
    fixtures = pd.DataFrame(
        [
            {
                "game_id": 900 + offset,
                "nba_game_id": f"F{offset}",
                "season": 2023,
                "game_date": pd.Timestamp(date(2023, 10, 4)),
                "team_id": team_id,
                "opponent_team_id": c,
                "is_home": 1.0,
            }
            for offset, team_id in enumerate((a, b))
        ]
    )
    fast = upcoming_player_features(dataset, fixtures)

    a_players = set(fast[fast["game_id"] == 900]["player_id"])
    b_players = set(fast[fast["game_id"] == 901]["player_id"])
    # On Oct 4 player 1 was on B, not A, and had not yet returned to A.
    assert 1 not in a_players
    assert 1 in b_players
    assert fast[(fast["game_id"] == 901) & (fast["player_id"] == 1)].iloc[0][
        "team_id"
    ] == b


def test_candidates_drop_prior_season_players_once_a_new_season_starts(
    db_session,
) -> None:
    a = _add_team(db_session, 1, "AAA")
    c = _add_team(db_session, 3, "CCC")
    old = _add_game(db_session, "OLD", 2023, date(2023, 10, 1), a, c, 100, 90)
    _add_line(db_session, old, a, 1, "P One", 30.0, 20)
    _add_line(db_session, old, c, 4, "P Four", 30.0, 12)
    new = _add_game(db_session, "NEW", 2024, date(2024, 10, 1), a, c, 105, 95)
    _add_line(db_session, new, a, 2, "P Two", 28.0, 15)
    _add_line(db_session, new, c, 4, "P Four", 29.0, 13)
    db_session.commit()

    dataset = build_player_dataset(db_session)
    fixtures = pd.DataFrame(
        [
            {
                "game_id": 950,
                "nba_game_id": "F9",
                "season": 2024,
                "game_date": pd.Timestamp(date(2024, 10, 3)),
                "team_id": a,
                "opponent_team_id": c,
                "is_home": 1.0,
            }
        ]
    )
    fast = upcoming_player_features(dataset, fixtures)
    players = set(fast[fast["game_id"] == 950]["player_id"])

    # Player 1's last appearance is from last season; he is no longer treated
    # as a current roster candidate. Player 2 has played this season.
    assert 1 not in players
    assert 2 in players
