"""The Odds API (the-odds-api.com) provider for NBA player props.

The bulk ``/odds`` endpoint does not cover player props, so the provider lists
events (free) and then requests the five main prop markets for each event. Each
event request costs ``markets x regions`` credits, so the sync CLI is a manual
worker rather than a tight polling loop.

Docs: https://the-odds-api.com/liveapi/guides/v4/
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import requests

from data_pipeline.ingest.odds import (
    MARKET_STATS,
    NBA_MARKETS,
    RawPropQuote,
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
        self.quota_remaining: int | None = None
        self.quota_used: int | None = None

    # -- HTTP ---------------------------------------------------------------

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        request_params = {"apiKey": self.api_key, **params}
        try:
            response = self.session.get(
                f"{self.base_url}{path}", params=request_params, timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise OddsApiError(f"request failed: {exc}") from exc

        self._read_quota(response.headers)
        if response.status_code != 200:
            # Never include the URL: it carries the API key.
            detail = response.text[:300] if response.text else "no response body"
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
        quotes: list[RawPropQuote] = []
        requests_made = 0
        for event in self.events():
            game_date = _game_date(event.get("commence_time"))
            if game_date is None:
                continue
            if wanted and game_date not in wanted:
                continue
            if (
                self.max_events is not None
                and requests_made >= self.max_events
            ):
                logger.warning(
                    "odds sync stopped at max_events=%s", self.max_events
                )
                break
            quotes.extend(self.event_quotes(event))
            requests_made += 1
            if self.quota_remaining is not None and self.quota_remaining <= 0:
                logger.warning("odds API quota exhausted; stopping early")
                break
        return quotes


__all__ = ["OddsApiError", "OddsApiProvider", "parse_event_odds"]
