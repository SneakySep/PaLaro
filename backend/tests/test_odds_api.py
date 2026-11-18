"""Contract tests for The Odds API provider."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest
import requests

from data_pipeline.ingest.providers.odds_api import (
    OddsApiError,
    OddsApiProvider,
)

_NOW = datetime(2026, 1, 9, 18, 0, tzinfo=UTC)


class _FakeResponse:
    def __init__(
        self,
        payload,
        *,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        text: str = "",
        bad_json: bool = False,
    ) -> None:
        self.payload = payload
        self.status_code = status_code
        self.headers = headers or {}
        self.text = text or json.dumps(payload, default=str)
        self.bad_json = bad_json

    def json(self):
        if self.bad_json:
            raise ValueError("not json")
        return self.payload


class _FakeSession:
    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, object]] = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(
            {
                "url": url,
                "params": params or {},
                "headers": headers or {},
                "timeout": timeout,
            }
        )
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _event(
    event_id: str,
    commence_time: str,
    *,
    home: str = "Home",
    away: str = "Away",
) -> dict[str, str]:
    return {
        "id": event_id,
        "commence_time": commence_time,
        "home_team": home,
        "away_team": away,
    }


def _event_odds(
    event_id: str,
    commence_time: str,
    *,
    last_update: str = "2026-01-09T17:00:00Z",
) -> dict:
    return {
        "id": event_id,
        "commence_time": commence_time,
        "home_team": "Home",
        "away_team": "Away",
        "bookmakers": [
            {
                "key": "draftkings",
                "title": "DraftKings",
                "markets": [
                    {
                        "key": "player_points",
                        "last_update": last_update,
                        "outcomes": [
                            {
                                "name": "Over",
                                "description": "Player One",
                                "price": 1.9,
                                "point": 20.5,
                            },
                            {
                                "name": "Under",
                                "description": "Player One",
                                "price": 1.95,
                                "point": 20.5,
                            },
                        ],
                    }
                ],
            }
        ],
    }


def test_fetch_quotes_uses_header_auth_and_filters_live_and_other_dates() -> None:
    future = _event("evt-future", "2026-01-10T00:30:00Z")
    live = _event("evt-live", "2026-01-09T16:00:00Z")
    other_date = _event("evt-other", "2026-01-11T00:30:00Z")
    session = _FakeSession(
        [
            _FakeResponse(
                [other_date, live, future],
                headers={
                    "x-requests-remaining": "40",
                    "x-requests-used": "0",
                    "x-requests-last": "0",
                },
            ),
            _FakeResponse(
                _event_odds("evt-future", "2026-01-10T00:30:00Z"),
                headers={
                    "x-requests-remaining": "35",
                    "x-requests-used": "5",
                    "x-requests-last": "5",
                },
            ),
        ]
    )
    provider = OddsApiProvider(
        "secret-key",
        session=session,
        max_events=1,
        min_credits=5,
        reference_time=_NOW,
    )

    quotes = provider.fetch_quotes([date(2026, 1, 9)])

    assert len(quotes) == 1
    assert quotes[0].player_name == "Player One"
    assert quotes[0].game_date == date(2026, 1, 9)
    assert len(session.calls) == 2

    events_call, odds_call = session.calls
    assert str(events_call["url"]).endswith("/v4/sports/basketball_nba/events")
    assert str(odds_call["url"]).endswith(
        "/v4/sports/basketball_nba/events/evt-future/odds"
    )
    assert "apiKey" not in events_call["params"]
    assert "apiKey" not in odds_call["params"]
    assert events_call["headers"]["x-api-key"] == "secret-key"
    assert odds_call["headers"]["x-api-key"] == "secret-key"
    assert odds_call["params"]["markets"]
    assert odds_call["params"]["regions"] == "us"
    assert odds_call["params"]["oddsFormat"] == "decimal"
    assert odds_call["params"]["dateFormat"] == "iso"
    assert "bookmakers" not in odds_call["params"]

    assert provider.events_considered == 1
    assert provider.events_requested == 1
    assert provider.events_with_quotes == 1
    assert provider.cost_per_event == 5
    assert provider.quota_remaining == 35
    assert provider.quota_used == 5
    assert provider.quota_last_cost == 5


def test_fetch_quotes_skips_a_live_event() -> None:
    live = _event("evt-live", "2026-01-09T16:00:00Z")
    session = _FakeSession(
        [
            _FakeResponse(
                [live],
                headers={"x-requests-remaining": "40"},
            )
        ]
    )
    provider = OddsApiProvider(
        "secret-key",
        session=session,
        reference_time=_NOW,
    )

    quotes = provider.fetch_quotes([date(2026, 1, 9)])

    assert quotes == []
    assert len(session.calls) == 1
    assert provider.events_considered == 0
    assert provider.events_requested == 0
    assert provider.events_with_quotes == 0


def test_fetch_quotes_caps_events_to_the_credit_reserve() -> None:
    events = [
        _event("evt-1", "2026-01-10T00:30:00Z"),
        _event("evt-2", "2026-01-10T01:00:00Z"),
        _event("evt-3", "2026-01-10T01:30:00Z"),
    ]
    session = _FakeSession(
        [
            _FakeResponse(
                events,
                headers={"x-requests-remaining": "12", "x-requests-last": "0"},
            ),
            _FakeResponse(
                _event_odds("evt-1", "2026-01-10T00:30:00Z"),
                headers={"x-requests-remaining": "7", "x-requests-last": "5"},
            ),
        ]
    )
    provider = OddsApiProvider(
        "secret-key",
        session=session,
        max_events=5,
        min_credits=5,
        reference_time=_NOW,
    )

    quotes = provider.fetch_quotes([date(2026, 1, 9)])

    assert len(quotes) == 1
    assert len(session.calls) == 2
    assert provider.events_considered == 3
    assert provider.events_requested == 1
    assert provider.events_with_quotes == 1
    assert provider.quota_remaining == 7


def test_fetch_quotes_stops_when_quota_is_exhausted() -> None:
    events = [
        _event("evt-1", "2026-01-10T00:30:00Z"),
        _event("evt-2", "2026-01-10T01:00:00Z"),
    ]
    session = _FakeSession(
        [
            _FakeResponse(
                events,
                headers={"x-requests-remaining": "10", "x-requests-last": "0"},
            ),
            _FakeResponse(
                _event_odds("evt-1", "2026-01-10T00:30:00Z"),
                headers={"x-requests-remaining": "0", "x-requests-last": "5"},
            ),
        ]
    )
    provider = OddsApiProvider(
        "secret-key",
        session=session,
        max_events=2,
        min_credits=0,
        reference_time=_NOW,
    )

    provider.fetch_quotes([date(2026, 1, 9)])

    assert len(session.calls) == 2
    assert provider.events_requested == 1
    assert provider.events_with_quotes == 1


def test_fetch_quotes_skips_prop_less_events() -> None:
    events = [
        _event("evt-empty", "2026-01-11T00:30:00Z"),
        _event("evt-data", "2026-01-11T01:00:00Z"),
    ]
    session = _FakeSession(
        [
            _FakeResponse(events, headers={"x-requests-remaining": "50"}),
            _FakeResponse(
                {"id": "evt-empty", "bookmakers": []},
                headers={"x-requests-remaining": "50", "x-requests-last": "0"},
            ),
            _FakeResponse(
                _event_odds("evt-data", "2026-01-11T01:00:00Z"),
                headers={"x-requests-remaining": "45", "x-requests-last": "5"},
            ),
        ]
    )
    provider = OddsApiProvider(
        "secret-key",
        session=session,
        max_events=1,
        min_credits=5,
        reference_time=datetime(2026, 1, 10, 18, 0, tzinfo=UTC),
    )

    quotes = provider.fetch_quotes([date(2026, 1, 10)])

    assert len(quotes) == 1
    assert len(session.calls) == 3
    assert str(session.calls[1]["url"]).endswith("/events/evt-empty/odds")
    assert str(session.calls[2]["url"]).endswith("/events/evt-data/odds")
    assert provider.events_considered == 2
    assert provider.events_requested == 2
    assert provider.events_with_quotes == 1
    assert provider.quota_remaining == 45


def test_fetch_quotes_stops_at_budget_for_charged_empty_responses() -> None:
    events = [
        _event("evt-a", "2026-01-11T00:30:00Z"),
        _event("evt-b", "2026-01-11T01:00:00Z"),
    ]
    session = _FakeSession(
        [
            _FakeResponse(events, headers={"x-requests-remaining": "50"}),
            _FakeResponse(
                {"id": "evt-a", "bookmakers": []},
                headers={"x-requests-remaining": "45", "x-requests-last": "5"},
            ),
        ]
    )
    provider = OddsApiProvider(
        "secret-key",
        session=session,
        max_events=1,
        min_credits=0,
        reference_time=datetime(2026, 1, 10, 18, 0, tzinfo=UTC),
    )

    quotes = provider.fetch_quotes([date(2026, 1, 10)])

    assert quotes == []
    assert len(session.calls) == 2
    assert provider.events_requested == 1
    assert provider.events_with_quotes == 0
    assert provider.quota_remaining == 45


def test_bookmaker_and_region_units_are_priced_correctly() -> None:
    one_book = OddsApiProvider(
        "secret-key",
        bookmakers="draftkings,fanduel",
        session=_FakeSession([]),
    )
    eleven_books = OddsApiProvider(
        "secret-key",
        bookmakers=",".join(f"book{i}" for i in range(11)),
        session=_FakeSession([]),
    )
    two_regions = OddsApiProvider(
        "secret-key",
        regions="us,eu",
        session=_FakeSession([]),
    )

    assert one_book.region_units == 1
    assert eleven_books.region_units == 2
    assert two_regions.region_units == 2


def test_http_errors_do_not_leak_the_api_key() -> None:
    session = _FakeSession(
        [
            _FakeResponse(
                {},
                status_code=401,
                headers={"x-requests-remaining": "40"},
                text="unauthorized secret-key",
            )
        ]
    )
    provider = OddsApiProvider("secret-key", session=session)

    with pytest.raises(OddsApiError, match="HTTP 401") as exc_info:
        provider.events()

    assert "secret-key" not in str(exc_info.value)
    assert "[redacted]" in str(exc_info.value)
    assert "secret-key" not in str(session.calls[0]["url"])
    assert "apiKey" not in session.calls[0]["params"]
    assert session.calls[0]["headers"]["x-api-key"] == "secret-key"


def test_invalid_json_is_reported_as_an_api_error() -> None:
    session = _FakeSession([_FakeResponse({}, bad_json=True)])
    provider = OddsApiProvider("secret-key", session=session)

    with pytest.raises(OddsApiError, match="invalid JSON"):
        provider.events()


def test_network_errors_are_wrapped() -> None:
    session = _FakeSession([requests.ConnectionError("boom")])
    provider = OddsApiProvider("secret-key", session=session)

    with pytest.raises(OddsApiError, match="request failed"):
        provider.events()


def test_unexpected_events_payload_is_rejected() -> None:
    session = _FakeSession([_FakeResponse({})])
    provider = OddsApiProvider("secret-key", session=session)

    with pytest.raises(OddsApiError, match="unexpected events payload"):
        provider.events()
