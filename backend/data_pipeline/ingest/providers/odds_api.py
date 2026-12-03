"""The Odds API (the-odds-api.com) provider for NBA player props.

The bulk ``/odds`` endpoint does not cover player props, so the provider lists
events (free) and then requests the five main prop markets for each event. Each
event request costs ``markets x regions`` credits, so the sync CLI is a manual
worker rather than a tight polling loop.

Docs: https://the-odds-api.com/liveapi/guides/v4/
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import requests

from data_pipeline.ingest.odds import (
    MARKET_STATS,
    NBA_MARKETS,
    RawPropQuote,
    RawTeamQuote,
    is_half_point,
    is_priceable_line,
)

logger = logging.getLogger(__name__)

EASTERN = ZoneInfo("America/New_York")
SPORT = "basketball_nba"


class OddsApiError(RuntimeError):
    """The sportsbook API could not be read."""


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _game_date(commence_time: Any) -> date | None:
    parsed = _parse_datetime(commence_time)
    if parsed is None:
        return None
    return parsed.astimezone(EASTERN).date()


def parse_event_odds(
    payload: dict[str, Any], *, captured_at: datetime | None = None
) -> list[RawPropQuote]:
    """Flatten one event-odds payload into matched over/under quotes.

    Grouping is by ``(player, point)`` so a book that posts several alternate
    lines for the same player only produces a quote when both sides share the
    same point. Whole and quarter lines are skipped: the simulation compares
    strictly and does not model pushes.
    """
    event_id = str(payload.get("id") or "").strip()
    game_date = _game_date(payload.get("commence_time"))
    home_team = str(payload.get("home_team") or "").strip()
    away_team = str(payload.get("away_team") or "").strip()
    if not event_id or game_date is None or not home_team or not away_team:
        return []

    fallback_time = captured_at or datetime.now(UTC)
    quotes: list[RawPropQuote] = []
    for bookmaker in payload.get("bookmakers") or []:
        sportsbook = str(
            bookmaker.get("title") or bookmaker.get("key") or ""
        ).strip()
        if not sportsbook:
            continue
        for market in bookmaker.get("markets") or []:
            stat = MARKET_STATS.get(str(market.get("key") or ""))
            if stat is None:
                continue
            market_time = _parse_datetime(market.get("last_update")) or fallback_time
            grouped: dict[tuple[str, float], dict[str, float]] = {}
            for outcome in market.get("outcomes") or []:
                side = str(outcome.get("name") or "").strip().lower()
                if side not in {"over", "under"}:
                    continue
                player = str(outcome.get("description") or "").strip()
                if not player:
                    continue
                point = outcome.get("point")
                price = outcome.get("price")
                if point is None or price is None:
                    continue
                try:
                    line = float(point)
                    decimal_price = float(price)
                except (TypeError, ValueError):
                    continue
                grouped.setdefault((player, line), {})[side] = decimal_price

            for (player, line), sides in grouped.items():
                over = sides.get("over")
                under = sides.get("under")
                if over is None or under is None:
                    continue
                if not is_priceable_line(line) or over <= 1.0 or under <= 1.0:
                    continue
                quotes.append(
                    RawPropQuote(
                        event_id=event_id,
                        game_date=game_date,
                        home_team=home_team,
                        away_team=away_team,
                        player_name=player,
                        stat=stat,
                        line=line,
                        over_price=over,
                        under_price=under,
                        sportsbook=sportsbook,
                        captured_at=market_time,
                    )
                )
    return quotes


TEAM_MARKET_MAP: dict[str, str] = {
    "h2h": "moneyline",
    "spreads": "spread",
    "totals": "total",
}


def _same_team(left: str, right: str) -> bool:
    return left.strip().casefold() == right.strip().casefold()


def parse_team_market_odds(
    payload: list[dict[str, Any]], *, captured_at: datetime | None = None
) -> list[RawTeamQuote]:
    """Flatten the bulk NBA odds payload into one quote per team-market-side.

    Spreads and totals are restricted to half-point lines. A whole line can
    push, and the cover-probability model intentionally prices only strict
    over/under or cover outcomes.
    """
    fallback_time = captured_at or datetime.now(UTC)
    quotes: list[RawTeamQuote] = []
    for event in payload:
        if not isinstance(event, dict):
            continue
        event_id = str(event.get("id") or "").strip()
        game_date = _game_date(event.get("commence_time"))
        home_team = str(event.get("home_team") or "").strip()
        away_team = str(event.get("away_team") or "").strip()
        if not event_id or game_date is None or not home_team or not away_team:
            continue

        for bookmaker in event.get("bookmakers") or []:
            sportsbook = str(
                bookmaker.get("title") or bookmaker.get("key") or ""
            ).strip()
            if not sportsbook:
                continue
            for market in bookmaker.get("markets") or []:
                market_key = str(market.get("key") or "")
                market_name = TEAM_MARKET_MAP.get(market_key)
                if market_name is None:
                    continue
                market_time = (
                    _parse_datetime(market.get("last_update")) or fallback_time
                )
                for outcome in market.get("outcomes") or []:
                    name = str(outcome.get("name") or "").strip()
                    try:
                        price = float(outcome.get("price"))
                    except (TypeError, ValueError):
                        continue
                    if not math.isfinite(price) or price <= 1.0:
                        continue

                    if market_name == "moneyline":
                        if _same_team(name, home_team):
                            side = "home"
                        elif _same_team(name, away_team):
                            side = "away"
                        else:
                            continue
                        line = None
                    elif market_name == "spread":
                        if _same_team(name, home_team):
                            side = "home"
                        elif _same_team(name, away_team):
                            side = "away"
                        else:
                            continue
                        point = outcome.get("point")
                        try:
                            line = float(point)
                        except (TypeError, ValueError):
                            continue
                        if not is_half_point(line):
                            continue
                    else:
                        lowered = name.casefold()
                        if lowered == "over":
                            side = "over"
                        elif lowered == "under":
                            side = "under"
                        else:
                            continue
                        point = outcome.get("point")
                        try:
                            line = float(point)
                        except (TypeError, ValueError):
                            continue
                        if not is_half_point(line):
                            continue

                    quotes.append(
                        RawTeamQuote(
                            event_id=event_id,
                            game_date=game_date,
                            home_team=home_team,
                            away_team=away_team,
                            market=market_name,
                            side=side,
                            line=line,
                            price=price,
                            sportsbook=sportsbook,
                            captured_at=market_time,
                        )
                    )
    return quotes


class OddsApiProvider:
    """Read NBA player-prop lines from The Odds API."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.the-odds-api.com",
        regions: str = "us",
        bookmakers: str = "",
        timeout: float = 20.0,
        session: requests.Session | None = None,
        max_events: int | None = None,
        min_credits: int = 0,
        reference_time: datetime | None = None,
    ) -> None:
        if not api_key.strip():
            raise OddsApiError(
                "ODDS_API_KEY is not set; use --csv or add a key to backend/.env"
            )
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.regions = regions.strip()
        self.bookmakers = bookmakers.strip()
        self.timeout = timeout
        self.session = session or requests.Session()
        self.max_events = max_events
        self.min_credits = max(0, int(min_credits))
        self.reference_time = reference_time
        self.quota_remaining: int | None = None
        self.quota_used: int | None = None
        self.quota_last_cost: int | None = None
        self.events_considered = 0
        self.events_requested = 0
        self.events_with_quotes = 0
        self.region_units = self._region_units()
        self.cost_per_event = len(NBA_MARKETS) * self.region_units

    def _region_units(self) -> int:
        """Return the billable regions for one event request.

        The odds API prices one event as ``markets x regions``. Up to ten
        bookmakers count as one region, so requesting a short bookmaker list
        does not make an event cheaper than the five prop markets it carries.
        """
        if self.bookmakers:
            count = len(
                [item for item in self.bookmakers.split(",") if item.strip()]
            )
            return max(1, math.ceil(count / 10))
        count = len([item for item in self.regions.split(",") if item.strip()])
        return max(1, count)

    # -- HTTP ---------------------------------------------------------------

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        # Keep the key out of the URL so it cannot leak through proxy or access
        # logs. The odds API accepts header authentication.
        headers = {"x-api-key": self.api_key, "Accept": "application/json"}
        try:
            response = self.session.get(
                f"{self.base_url}{path}",
                params=params,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise OddsApiError(f"request failed: {exc}") from exc

        # Reset first so a missing header cannot report a stale cost for this
        # response. Empty responses are free, so the distinction matters.
        self.quota_last_cost = None
        self._read_quota(response.headers)
        if response.status_code != 200:
            # The key lives in a header, never in the reported URL or body.
            detail = response.text[:300] if response.text else "no response body"
            detail = detail.replace(self.api_key, "[redacted]")
            raise OddsApiError(
                f"HTTP {response.status_code} from the odds API: {detail}"
            )
        try:
            return response.json()
        except ValueError as exc:
            raise OddsApiError("the odds API returned invalid JSON") from exc

    def _read_quota(self, headers: dict[str, str]) -> None:
        for header, attribute in (
            ("x-requests-remaining", "quota_remaining"),
            ("x-requests-used", "quota_used"),
            ("x-requests-last", "quota_last_cost"),
        ):
            value = headers.get(header)
            if value is None:
                continue
            try:
                setattr(self, attribute, int(value))
            except ValueError:
                continue

    # -- API ----------------------------------------------------------------

    def events(self) -> list[dict[str, Any]]:
        payload = self._get(f"/v4/sports/{SPORT}/events", {})
        if not isinstance(payload, list):
            raise OddsApiError("unexpected events payload")
        return [event for event in payload if isinstance(event, dict)]

    def event_quotes(
        self, event: dict[str, Any], *, captured_at: datetime | None = None
    ) -> list[RawPropQuote]:
        event_id = str(event.get("id") or "").strip()
        if not event_id:
            return []
        params: dict[str, Any] = {
            "markets": ",".join(NBA_MARKETS),
            "oddsFormat": "decimal",
            "dateFormat": "iso",
        }
        if self.bookmakers:
            params["bookmakers"] = self.bookmakers
        elif self.regions:
            params["regions"] = self.regions
        payload = self._get(
            f"/v4/sports/{SPORT}/events/{event_id}/odds", params
        )
        if not isinstance(payload, dict):
            raise OddsApiError("unexpected event-odds payload")
        return parse_event_odds(payload, captured_at=captured_at)

    def fetch_quotes(self, dates: Sequence[date]) -> list[RawPropQuote]:
        wanted = set(dates)
        self.events_considered = 0
        self.events_requested = 0
        self.events_with_quotes = 0
        now = self.reference_time or datetime.now(UTC)
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)

        candidates: list[dict[str, Any]] = []
        for event in self.events():
            game_date = _game_date(event.get("commence_time"))
            if game_date is None:
                continue
            if wanted and game_date not in wanted:
                continue
            start = _parse_datetime(event.get("commence_time"))
            if start is None or start <= now:
                # The events endpoint includes in-play games. Prop snapshots
                # are meant to be pregame, and a live event would waste credits.
                continue
            candidates.append(event)

        candidates.sort(
            key=lambda event: (
                str(event.get("commence_time") or ""),
                str(event.get("id") or ""),
            )
        )
        self.events_considered = len(candidates)

        # ``max_events`` counts events that actually yield prop quotes, not
        # HTTP requests. Bookmakers post props at different times, and The Odds
        # API does not charge for empty responses, so skipping a prop-less event
        # and trying the next one does not spend extra credits.
        target = len(candidates)
        if self.max_events is not None:
            target = min(target, max(0, self.max_events))
        if self.quota_remaining is not None:
            # The event list itself is free, so this reserve is based on the
            # quota reported before any costly event request is made.
            affordable = (
                self.quota_remaining - self.min_credits
            ) // max(1, self.cost_per_event)
            target = min(target, max(0, affordable))
        if target <= 0:
            if candidates:
                logger.warning(
                    "odds sync skipped: events=%s, remaining=%s, "
                    "min_credits=%s, cost_per_event=%s",
                    len(candidates),
                    self.quota_remaining,
                    self.min_credits,
                    self.cost_per_event,
                )
            else:
                logger.info("odds sync found no pregame events")
            return []

        if target < len(candidates):
            # Rotate the window so daily runs do not always sample the same
            # earliest games. The date makes the choice deterministic.
            offset = now.astimezone(EASTERN).date().toordinal() % len(candidates)
            candidates = candidates[offset:] + candidates[:offset]

        # Bound worst-case spend even if a charged response cannot be parsed.
        budget = target * self.cost_per_event
        spent = 0
        quotes: list[RawPropQuote] = []
        for event in candidates:
            if self.events_with_quotes >= target:
                break
            if spent >= budget:
                logger.warning(
                    "odds sync reached its %s-credit budget; stopping early",
                    budget,
                )
                break
            event_quotes = self.event_quotes(event)
            self.events_requested += 1
            spent += (
                self.quota_last_cost
                if self.quota_last_cost is not None
                else self.cost_per_event
            )
            if event_quotes:
                quotes.extend(event_quotes)
                self.events_with_quotes += 1
            if (
                self.quota_remaining is not None
                and self.quota_remaining <= self.min_credits
            ):
                logger.warning(
                    "odds API credit reserve reached; stopping early"
                )
                break
        return quotes

    def fetch_team_quotes(
        self,
        dates: Sequence[date],
        *,
        markets: str = "h2h,spreads,totals",
    ) -> list[RawTeamQuote]:
        """Fetch team moneyline, spread, and total quotes in one bulk call."""
        wanted = set(dates)
        params: dict[str, Any] = {
            "markets": markets,
            "oddsFormat": "decimal",
            "dateFormat": "iso",
        }
        if self.bookmakers:
            params["bookmakers"] = self.bookmakers
        elif self.regions:
            params["regions"] = self.regions

        payload = self._get(f"/v4/sports/{SPORT}/odds", params)
        if not isinstance(payload, list):
            raise OddsApiError("unexpected team-odds payload")

        now = self.reference_time or datetime.now(UTC)
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        events: list[dict[str, Any]] = []
        for event in payload:
            if not isinstance(event, dict):
                continue
            game_date = _game_date(event.get("commence_time"))
            if game_date is None or (wanted and game_date not in wanted):
                continue
            start = _parse_datetime(event.get("commence_time"))
            if start is None or start <= now:
                continue
            events.append(event)

        self.events_considered = len(events)
        self.events_requested = 1 if payload else 0
        quotes = parse_team_market_odds(events)
        self.events_with_quotes = len({quote.event_id for quote in quotes})
        return quotes


__all__ = [
    "OddsApiError",
    "OddsApiProvider",
    "parse_event_odds",
    "parse_team_market_odds",
]
