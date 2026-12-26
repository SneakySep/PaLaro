"""Tests for US Eastern slate-date helpers."""

from __future__ import annotations

from datetime import UTC, date, datetime

from app.core.timeutil import eastern_today


def test_eastern_today_uses_us_eastern_calendar_date() -> None:
    # EST is UTC-5: 02:00 UTC is still 21:00 the previous evening in New York.
    assert eastern_today(datetime(2026, 12, 4, 2, 0, tzinfo=UTC)) == date(2026, 12, 3)
    assert eastern_today(datetime(2026, 12, 4, 5, 0, tzinfo=UTC)) == date(2026, 12, 4)


def test_eastern_today_respects_daylight_saving() -> None:
    # EDT is UTC-4 in July.
    assert eastern_today(datetime(2026, 7, 4, 3, 30, tzinfo=UTC)) == date(2026, 7, 3)
    assert eastern_today(datetime(2026, 7, 4, 4, 0, tzinfo=UTC)) == date(2026, 7, 4)


def test_eastern_today_naive_datetime_is_treated_as_utc() -> None:
    assert eastern_today(datetime(2026, 12, 4, 2, 0)) == date(2026, 12, 3)
