"""Recurrence expansion: counts, windows, exceptions' keys and clock changes."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from desktop_assistant.services.recurrence import (
    RecurrenceRule,
    expand,
    parse_instant,
    to_iso,
)


def rule(**overrides: object) -> RecurrenceRule:
    """Build a rule from a dict, the way the API supplies one."""
    return RecurrenceRule.from_dict({"freq": "weekly", "timezone": "UTC", **overrides})


def test_weekly_occurrences_are_seven_days_apart() -> None:
    start = parse_instant("2026-01-05T09:00:00Z")
    occurrences = expand(
        rule(),
        start,
        start.replace(hour=10),
        parse_instant("2026-01-01T00:00:00Z"),
        parse_instant("2026-02-01T00:00:00Z"),
    )
    assert [to_iso(item.start) for item in occurrences] == [
        "2026-01-05T09:00:00.000Z",
        "2026-01-12T09:00:00.000Z",
        "2026-01-19T09:00:00.000Z",
        "2026-01-26T09:00:00.000Z",
    ]


def test_count_limits_the_series() -> None:
    start = parse_instant("2026-01-05T09:00:00Z")
    occurrences = expand(
        rule(count=2),
        start,
        None,
        parse_instant("2026-01-01T00:00:00Z"),
        parse_instant("2026-03-01T00:00:00Z"),
    )
    assert len(occurrences) == 2


def test_until_stops_the_series() -> None:
    start = parse_instant("2026-01-05T09:00:00Z")
    occurrences = expand(
        rule(until="2026-01-20T00:00:00Z"),
        start,
        None,
        parse_instant("2026-01-01T00:00:00Z"),
        parse_instant("2026-03-01T00:00:00Z"),
    )
    assert [to_iso(item.start) for item in occurrences] == [
        "2026-01-05T09:00:00.000Z",
        "2026-01-12T09:00:00.000Z",
        "2026-01-19T09:00:00.000Z",
    ]


def test_window_excludes_occurrences_outside_it() -> None:
    start = parse_instant("2026-01-05T09:00:00Z")
    occurrences = expand(
        rule(),
        start,
        None,
        parse_instant("2026-01-12T00:00:00Z"),
        parse_instant("2026-01-19T00:00:00Z"),
    )
    assert [to_iso(item.start) for item in occurrences] == ["2026-01-12T09:00:00.000Z"]


def test_daily_series_keeps_wall_clock_across_spring_forward() -> None:
    # 2026-03-29 01:00 UTC is when London moves to BST.
    start = parse_instant("2026-03-28T08:00:00Z")
    occurrences = expand(
        RecurrenceRule.from_dict({"freq": "daily", "timezone": "Europe/London"}),
        start,
        None,
        parse_instant("2026-03-27T00:00:00Z"),
        parse_instant("2026-03-31T00:00:00Z"),
    )
    starts = [to_iso(item.start) for item in occurrences]
    # 08:00 local on 28 March is 08:00Z; on 29 March it is 07:00Z; on 30 March 07:00Z.
    assert starts == [
        "2026-03-28T08:00:00.000Z",
        "2026-03-29T07:00:00.000Z",
        "2026-03-30T07:00:00.000Z",
    ]


def test_weekly_series_keeps_wall_clock_across_spring_forward() -> None:
    start = parse_instant("2026-03-22T09:00:00Z")
    occurrences = expand(
        rule(timezone="Europe/London"),
        start,
        None,
        parse_instant("2026-03-20T00:00:00Z"),
        parse_instant("2026-04-01T00:00:00Z"),
    )
    assert [to_iso(item.start) for item in occurrences] == [
        "2026-03-22T09:00:00.000Z",
        "2026-03-29T08:00:00.000Z",
    ]


def test_weekly_byweekday_lists_days_in_order() -> None:
    start = parse_instant("2026-01-05T09:00:00Z")  # a Monday
    occurrences = expand(
        rule(byweekday=["MO", "WE", "FR"]),
        start,
        None,
        parse_instant("2026-01-01T00:00:00Z"),
        parse_instant("2026-01-10T00:00:00Z"),
    )
    assert [to_iso(item.start)[:10] for item in occurrences] == [
        "2026-01-05",
        "2026-01-07",
        "2026-01-09",
    ]


def test_monthly_series_follows_rfc_month_end_semantics() -> None:
    start = parse_instant("2026-01-31T12:00:00Z")
    occurrences = expand(
        RecurrenceRule.from_dict({"freq": "monthly", "timezone": "UTC"}),
        start,
        None,
        parse_instant("2026-01-01T00:00:00Z"),
        parse_instant("2026-04-01T00:00:00Z"),
    )
    # dateutil follows RFC 5545: a monthly rule on the 31st skips short months.
    assert [to_iso(item.start)[:10] for item in occurrences] == [
        "2026-01-31",
        "2026-03-31",
    ]


def test_interval_skips_weeks() -> None:
    start = parse_instant("2026-01-05T09:00:00Z")
    occurrences = expand(
        rule(interval=2),
        start,
        None,
        parse_instant("2026-01-01T00:00:00Z"),
        parse_instant("2026-02-01T00:00:00Z"),
    )
    assert [to_iso(item.start)[:10] for item in occurrences] == [
        "2026-01-05",
        "2026-01-19",
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"freq": "hourly"},
        {"freq": "weekly", "interval": 0},
        {"freq": "weekly", "count": 0},
        {"freq": "weekly", "byweekday": ["XX"]},
        {"freq": "daily", "byweekday": ["MO"]},
        {"freq": "weekly", "timezone": "Mars/Olympus"},
        {"freq": "weekly", "until": "not a date"},
    ],
)
def test_invalid_rules_are_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        RecurrenceRule.from_dict(payload)


def test_rule_round_trips_through_json_form() -> None:
    original = rule(count=3, byweekday=["MO"], timezone="Europe/London")
    restored = RecurrenceRule.from_dict(original.to_dict())
    assert restored == original


def test_parse_instant_treats_naive_values_as_utc() -> None:
    assert parse_instant("2026-01-01T10:00:00") == datetime(2026, 1, 1, 10, tzinfo=UTC)
    with pytest.raises(ValueError):
        parse_instant("yesterday")
