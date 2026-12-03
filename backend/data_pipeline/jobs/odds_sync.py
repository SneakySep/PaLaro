"""Match and persist sportsbook prop lines.

Raw quotes only carry names: the provider does not know our database ids. This
job maps the event to a stored game, the player name to an NBA id, and then
writes one immutable :class:`PropLine` snapshot per distinct quote. Re-running
the same import is idempotent, which matters for a watch loop.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Game, PlayerGameStat, PropLine, TeamMarketLine
from app.services.player_directory import nba_player_names
from data_pipeline.ingest.odds import (
    PropOddsProvider,
    RawPropQuote,
    RawTeamQuote,
    TeamOddsProvider,
)

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def normalize_name(value: str) -> str:
    """Case/accent/punctuation-insensitive key for player and team names."""
    decomposed = unicodedata.normalize("NFKD", value or "")
    ascii_only = "".join(char for char in decomposed if not unicodedata.combining(char))
    lowered = ascii_only.lower().replace("'", "").replace("\u2019", "")
    tokens = [token for token in re.split(r"[^a-z0-9]+", lowered) if token]
    while len(tokens) > 1 and tokens[-1] in _SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def _name_alias(value: str) -> str | None:
    """``Jayson Tatum`` -> ``j tatum`` (first initial + surname)."""
    tokens = normalize_name(value).split()
    if len(tokens) < 2:
        return None
    return f"{tokens[0][0]} {tokens[-1]}"


@dataclass
class _TeamGame:
    game: Game
    team_names: dict[int, set[str]]


@dataclass
class _Matcher:
    full: dict[str, set[int]]
    alias: dict[str, set[int]]
    names: dict[int, set[str]]
    recent_team: dict[int, int]
    last_seen: dict[int, date]

    def resolve(self, name: str, team_ids: set[int]) -> int | None:
        key = normalize_name(name)
        candidates = set(self.full.get(key, set()))
        if not candidates:
            alias = _name_alias(name)
            if alias is not None:
                candidates = set(self.alias.get(alias, set()))
        if not candidates:
            return None
        if len(candidates) == 1:
            candidate = next(iter(candidates))
            team = self.recent_team.get(candidate)
            # A unique name is still not enough when the archive says the
            # player belongs to a different team; that is usually a mislabeled
            # event or a stale CSV row, and storing it would settle as a DNP.
            if team_ids and team is not None and team not in team_ids:
                return None
            return candidate
        on_team = {
            player_id
            for player_id in candidates
            if self.recent_team.get(player_id) in team_ids
        }
        if not on_team:
            return None
        return max(
            on_team,
            key=lambda player_id: (
                self.last_seen.get(player_id, date.min),
                player_id,
            ),
        )

    def resolve_id(
        self, player_id: int, name: str, team_ids: set[int]
    ) -> int | None:
        """Validate a provider-supplied id against the archive's name/team.

        A typo in an id must not silently attach a quote to another player;
        when validation fails the caller retries by name.
        """
        player_id = int(player_id)
        known_names = self.names.get(player_id)
        if not known_names or normalize_name(name) not in known_names:
            return None
        team = self.recent_team.get(player_id)
        if team_ids and team is not None and team not in team_ids:
            return None
        return player_id


@dataclass
class OddsSyncReport:
    dates: list[str] = field(default_factory=list)
    quotes: int = 0
    stored: int = 0
    duplicates: int = 0
    unmatched_games: int = 0
    unmatched_players: int = 0
    unmatched_game_labels: list[str] = field(default_factory=list)
    unmatched_player_names: list[str] = field(default_factory=list)
    events_considered: int = 0
    events_requested: int = 0
    events_with_quotes: int = 0
    quota_remaining: int | None = None
    quota_used: int | None = None
    quota_last_cost: int | None = None

    def summary(self) -> str:
        return (
            "odds sync "
            f"{self.dates[0] if self.dates else '-'}.."
            f"{self.dates[-1] if self.dates else '-'}: "
            f"quotes={self.quotes}, stored={self.stored}, "
            f"duplicates={self.duplicates}, "
            f"unmatched games={self.unmatched_games}, "
            f"unmatched players={self.unmatched_players}, "
            f"events={self.events_with_quotes} with data, "
            f"{self.events_requested} requested, "
            f"{self.events_considered} considered"
        )


def _load_team_games(session: Session, dates: Sequence[date]) -> list[_TeamGame]:
    if not dates:
        return []
    games = (
        session.execute(
            select(Game)
            .options(
                joinedload(Game.home_team),
                joinedload(Game.away_team),
            )
            .where(Game.game_date.in_(list(dates)))
            .order_by(Game.game_date, Game.id)
        )
        .scalars()
        .all()
    )
    output: list[_TeamGame] = []
    for game in games:
        names: dict[int, set[str]] = {}
        for team in (game.home_team, game.away_team):
            aliases = {
                normalize_name(team.name),
                normalize_name(team.abbr),
                normalize_name(f"{team.city} {team.name}"),
            }
            names[team.id] = {alias for alias in aliases if alias}
        output.append(_TeamGame(game=game, team_names=names))
    return output


def _match_game(
    games: Sequence[_TeamGame], quote: RawPropQuote
) -> tuple[_TeamGame, set[int]] | None:
    home = normalize_name(quote.home_team)
    away = normalize_name(quote.away_team)
    for entry in games:
        if entry.game.game_date != quote.game_date:
            continue
        team_ids = set(entry.team_names)
        if len(team_ids) != 2:
            continue
        first, second = team_ids
        first_names = entry.team_names[first]
        second_names = entry.team_names[second]
        direct = home in first_names and away in second_names
        reversed_ = home in second_names and away in first_names
        if direct or reversed_:
            return entry, team_ids
    return None


def _build_matcher(session: Session, as_of: date) -> _Matcher:
    full: dict[str, set[int]] = defaultdict(set)
    alias: dict[str, set[int]] = defaultdict(set)
    names: dict[int, set[str]] = defaultdict(set)
    for player_id, name in nba_player_names().items():
        key = normalize_name(name)
        if not key:
            continue
        player_id = int(player_id)
        full[key].add(player_id)
        names[player_id].add(key)
        alias_key = _name_alias(name)
        if alias_key:
            alias[alias_key].add(player_id)

    # Recent box scores fill in rookies the bundled directory does not know and
    # give us the player's current team. The lookup is league-wide so an id that
    # belongs to another team can be rejected instead of being attached to the
    # event just because its name is unique.
    recent_team: dict[int, int] = {}
    last_seen: dict[int, date] = {}
    window_start = as_of - timedelta(days=400)
    rows = session.execute(
        select(
            PlayerGameStat.nba_player_id,
            PlayerGameStat.team_id,
            PlayerGameStat.player_name,
            func.max(Game.game_date).label("last_date"),
        )
        .join(Game, Game.id == PlayerGameStat.game_id)
        .where(
            Game.game_date >= window_start,
            Game.game_date <= as_of,
        )
        .group_by(
            PlayerGameStat.nba_player_id,
            PlayerGameStat.team_id,
            PlayerGameStat.player_name,
        )
    ).all()
    best_team: dict[int, tuple[date, int]] = {}
    for player_id, team_id, player_name, last_date in rows:
        player_id = int(player_id)
        team_id = int(team_id)
        last_date = last_date or date.min
        current = best_team.get(player_id)
        if current is None or last_date > current[0]:
            best_team[player_id] = (last_date, team_id)
        if last_date > last_seen.get(player_id, date.min):
            last_seen[player_id] = last_date
        for name in (player_name, nba_player_names().get(player_id, "")):
            key = normalize_name(name or "")
            if not key:
                continue
            full[key].add(player_id)
            names[player_id].add(key)
            alias_key = _name_alias(name or "")
            if alias_key:
                alias[alias_key].add(player_id)
    recent_team = {
        player_id: team_id for player_id, (_, team_id) in best_team.items()
    }

    return _Matcher(
        full={key: value for key, value in full.items()},
        alias={key: value for key, value in alias.items()},
        names={player_id: value for player_id, value in names.items()},
        recent_team=recent_team,
        last_seen=last_seen,
    )


_QuoteValues = tuple[float, float, float]
_QuoteKey = tuple[int, int, str, str]


def _timestamp(value: datetime) -> float:
    try:
        return value.timestamp()
    except (OSError, OverflowError, ValueError):
        return 0.0


def _latest_quote_batches(
    session: Session, game_ids: Iterable[int]
) -> dict[_QuoteKey, set[_QuoteValues]]:
    """Return the newest quote values for each player-market-book.

    Duplicate detection must compare against the newest batch, not every row
    ever stored. Otherwise a book that moves 20.5 -> 21.5 -> 20.5 would have its
    return to 20.5 silently dropped as a duplicate, leaving a corrupt timeline.
    Alternate lines posted in one market update share a timestamp, so all of
    them remain idempotent within the same batch.
    """
    ids = list({int(game_id) for game_id in game_ids})
    if not ids:
        return {}
    rows = session.execute(
        select(
            PropLine.game_id,
            PropLine.nba_player_id,
            PropLine.stat,
            PropLine.sportsbook,
            PropLine.line,
            PropLine.over_price,
            PropLine.under_price,
            PropLine.captured_at,
        )
        .where(PropLine.game_id.in_(ids))
        .order_by(
            PropLine.game_id,
            PropLine.nba_player_id,
            PropLine.stat,
            PropLine.sportsbook,
            PropLine.captured_at.desc(),
            PropLine.id.desc(),
        )
    ).all()

    latest: dict[_QuoteKey, tuple[float, set[_QuoteValues]]] = {}
    for (
        game_id,
        player_id,
        stat,
        sportsbook,
        line,
        over,
        under,
        captured_at,
    ) in rows:
        key = (
            int(game_id),
            int(player_id),
            str(stat),
            str(sportsbook),
        )
        value = (
            round(float(line), 2),
            round(float(over or 0.0), 3),
            round(float(under or 0.0), 3),
        )
        entry = latest.get(key)
        if entry is None:
            latest[key] = (_timestamp(captured_at), {value})
            continue
        newest_time, values = entry
        if abs(_timestamp(captured_at) - newest_time) <= 1.0:
            values.add(value)
    return {key: values for key, (_, values) in latest.items()}


def _copy_provider_metrics(report: OddsSyncReport, provider: object) -> None:
    report.events_considered = int(
        getattr(provider, "events_considered", 0) or 0
    )
    report.events_requested = int(
        getattr(provider, "events_requested", 0) or 0
    )
    report.events_with_quotes = int(
        getattr(provider, "events_with_quotes", 0) or 0
    )
    report.quota_remaining = getattr(provider, "quota_remaining", None)
    report.quota_used = getattr(provider, "quota_used", None)
    report.quota_last_cost = getattr(provider, "quota_last_cost", None)


def sync_prop_lines(
    session: Session,
    provider: PropOddsProvider,
    dates: Sequence[date],
) -> OddsSyncReport:
    """Fetch quotes, resolve ids, and store new snapshots.

    Quotes that cannot be matched to a stored game or player are counted and
    sampled in the report instead of being dropped silently.
    """
    ordered_dates = sorted(
        {
            date.fromisoformat(str(day)) if isinstance(day, str) else day
            for day in dates
        }
    )
    report = OddsSyncReport(dates=[day.isoformat() for day in ordered_dates])
    if not ordered_dates:
        return report

    games = _load_team_games(session, ordered_dates)
    quotes = provider.fetch_quotes(ordered_dates)
    report.quotes = len(quotes)
    _copy_provider_metrics(report, provider)
    if not quotes:
        return report

    matched: list[tuple[RawPropQuote, _TeamGame, set[int]]] = []
    for quote in quotes:
        result = _match_game(games, quote)
        if result is None:
            report.unmatched_games += 1
            if len(report.unmatched_game_labels) < 10:
                report.unmatched_game_labels.append(
                    f"{quote.game_date.isoformat()} "
                    f"{quote.away_team} @ {quote.home_team}"
                )
            continue
        entry, event_team_ids = result
        matched.append((quote, entry, event_team_ids))

    if not matched:
        return report

    existing = _latest_quote_batches(
        session, (entry.game.id for _, entry, _ in matched)
    )
    matchers: dict[date, _Matcher] = {}
    for quote, entry, event_team_ids in matched:
        matcher = matchers.get(quote.game_date)
        if matcher is None:
            # Team membership is resolved as of the quote's date, so a later
            # trade cannot rewrite an earlier historical import.
            matcher = _build_matcher(session, quote.game_date)
            matchers[quote.game_date] = matcher
        player_id = quote.nba_player_id
        if player_id is not None:
            player_id = matcher.resolve_id(
                player_id, quote.player_name, event_team_ids
            )
        if player_id is None:
            player_id = matcher.resolve(quote.player_name, event_team_ids)
        if player_id is None:
            report.unmatched_players += 1
            if len(report.unmatched_player_names) < 10:
                report.unmatched_player_names.append(quote.player_name)
            continue

        key = (
            int(entry.game.id),
            int(player_id),
            quote.stat,
            quote.sportsbook,
        )
        value = (
            round(float(quote.line), 2),
            round(float(quote.over_price), 3),
            round(float(quote.under_price), 3),
        )
        values = existing.setdefault(key, set())
        if value in values:
            report.duplicates += 1
            continue
        # Track quotes inserted during this run as part of the newest batch so
        # duplicate alternate lines in one provider response stay idempotent.
        values.add(value)
        session.add(
            PropLine(
                game_id=int(entry.game.id),
                nba_player_id=int(player_id),
                player_name=quote.player_name,
                stat=quote.stat,
                line=float(quote.line),
                over_price=float(quote.over_price),
                under_price=float(quote.under_price),
                sportsbook=quote.sportsbook,
                captured_at=quote.captured_at,
            )
        )
        report.stored += 1

    session.commit()
    return report


@dataclass
class TeamMarketSyncReport:
    dates: list[str] = field(default_factory=list)
    quotes: int = 0
    stored: int = 0
    duplicates: int = 0
    unmatched_games: int = 0
    unmatched_game_labels: list[str] = field(default_factory=list)
    events_considered: int = 0
    events_requested: int = 0
    events_with_quotes: int = 0
    quota_remaining: int | None = None
    quota_used: int | None = None
    quota_last_cost: int | None = None

    def summary(self) -> str:
        return (
            "team odds sync "
            f"{self.dates[0] if self.dates else '-'}.."
            f"{self.dates[-1] if self.dates else '-'}: "
            f"quotes={self.quotes}, stored={self.stored}, "
            f"duplicates={self.duplicates}, "
            f"unmatched games={self.unmatched_games}, "
            f"events={self.events_with_quotes} with data, "
            f"{self.events_requested} requested, "
            f"{self.events_considered} considered"
        )


_TeamQuoteKey = tuple[int, str, str, str]
_TeamQuoteValue = tuple[float | None, float]


def _latest_team_quote_batches(
    session: Session, game_ids: Iterable[int]
) -> dict[_TeamQuoteKey, set[_TeamQuoteValue]]:
    """Newest line/price values per game-book-market-side."""
    ids = list({int(game_id) for game_id in game_ids})
    if not ids:
        return {}
    rows = session.execute(
        select(
            TeamMarketLine.game_id,
            TeamMarketLine.sportsbook,
            TeamMarketLine.market,
            TeamMarketLine.side,
            TeamMarketLine.line,
            TeamMarketLine.price,
            TeamMarketLine.captured_at,
        )
        .where(TeamMarketLine.game_id.in_(ids))
        .order_by(
            TeamMarketLine.game_id,
            TeamMarketLine.sportsbook,
            TeamMarketLine.market,
            TeamMarketLine.side,
            TeamMarketLine.captured_at.desc(),
            TeamMarketLine.id.desc(),
        )
    ).all()

    latest: dict[_TeamQuoteKey, tuple[float, set[_TeamQuoteValue]]] = {}
    for game_id, sportsbook, market, side, line, price, captured_at in rows:
        key = (int(game_id), str(sportsbook), str(market), str(side))
        value = (
            round(float(line), 2) if line is not None else None,
            round(float(price), 3),
        )
        entry = latest.get(key)
        if entry is None:
            latest[key] = (_timestamp(captured_at), {value})
            continue
        newest_time, values = entry
        if abs(_timestamp(captured_at) - newest_time) <= 1.0:
            values.add(value)
    return {key: values for key, (_, values) in latest.items()}


def _event_orientation(
    entry: _TeamGame, quote: RawTeamQuote
) -> bool | None:
    """Return True when the API's home team is our game's home team.

    ``_match_game`` accepts a reversed fixture, so the caller must know
    whether to flip moneyline and spread sides before storing them.
    """
    home_key = normalize_name(quote.home_team)
    event_home_id = next(
        (team_id for team_id, names in entry.team_names.items() if home_key in names),
        None,
    )
    if event_home_id is None:
        return None
    return event_home_id == entry.game.home_team_id


def _flip_side(side: str) -> str:
    if side == "home":
        return "away"
    if side == "away":
        return "home"
    return side


def sync_team_market_lines(
    session: Session,
    provider: TeamOddsProvider,
    dates: Sequence[date],
    *,
    markets: str = "h2h,spreads,totals",
) -> TeamMarketSyncReport:
    """Fetch team markets, match them to stored games, and store snapshots."""
    ordered_dates = sorted(
        {
            date.fromisoformat(str(day)) if isinstance(day, str) else day
            for day in dates
        }
    )
    report = TeamMarketSyncReport(dates=[day.isoformat() for day in ordered_dates])
    if not ordered_dates:
        return report

    games = _load_team_games(session, ordered_dates)
    quotes = provider.fetch_team_quotes(ordered_dates, markets=markets)
    report.quotes = len(quotes)
    _copy_provider_metrics(report, provider)
    if not quotes:
        return report

    matched: list[tuple[RawTeamQuote, _TeamGame, bool]] = []
    for quote in quotes:
        result = _match_game(games, quote)
        if result is None:
            report.unmatched_games += 1
            if len(report.unmatched_game_labels) < 10:
                report.unmatched_game_labels.append(
                    f"{quote.game_date.isoformat()} "
                    f"{quote.away_team} @ {quote.home_team}"
                )
            continue
        entry, _ = result
        orientation = _event_orientation(entry, quote)
        if orientation is None:
            report.unmatched_games += 1
            continue
        matched.append((quote, entry, orientation))

    if not matched:
        return report

    existing = _latest_team_quote_batches(
        session, (entry.game.id for _, entry, _ in matched)
    )
    for quote, entry, normal_orientation in matched:
        side = (
            quote.side
            if normal_orientation or quote.market == "total"
            else _flip_side(quote.side)
        )
        key = (
            int(entry.game.id),
            quote.sportsbook,
            quote.market,
            side,
        )
        value = (
            round(float(quote.line), 2) if quote.line is not None else None,
            round(float(quote.price), 3),
        )
        values = existing.setdefault(key, set())
        if value in values:
            report.duplicates += 1
            continue
        values.add(value)
        session.add(
            TeamMarketLine(
                game_id=int(entry.game.id),
                sportsbook=quote.sportsbook,
                market=quote.market,
                side=side,
                line=quote.line,
                price=float(quote.price),
                captured_at=quote.captured_at,
            )
        )
        report.stored += 1

    session.commit()
    return report


__all__ = [
    "OddsSyncReport",
    "TeamMarketSyncReport",
    "normalize_name",
    "sync_prop_lines",
    "sync_team_market_lines",
]
