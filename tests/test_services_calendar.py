"""Calendar rules: series, exceptions, time zones and clashes."""

from __future__ import annotations

import pytest

from desktop_assistant.errors import NotFoundError, ValidationError
from desktop_assistant.services import Services


def _weekly(services: Services, **overrides: object):
    payload = {
        "title": "Stand-up",
        "starts_at": "2026-03-22T09:00:00Z",
        "ends_at": "2026-03-22T09:15:00Z",
        "recurrence": {"freq": "weekly", "timezone": "Europe/London"},
    }
    payload.update(overrides)
    return services.calendar.create(**payload)


def test_series_expands_in_the_requested_zone(services: Services) -> None:
    _weekly(services)
    view = services.calendar.between(
        start="2026-03-20T00:00:00Z", end="2026-04-01T00:00:00Z", timezone="Europe/London"
    )
    assert [item.start for item in view.occurrences] == [
        "2026-03-22T09:00:00.000Z",
        "2026-03-29T08:00:00.000Z",
    ]
    assert view.occurrences[0].local_start == "2026-03-22T09:00+00:00"
    assert view.occurrences[1].local_start == "2026-03-29T09:00+01:00"
    assert view.occurrences[0].is_exception is False


def test_cancelled_occurrence_disappears(services: Services) -> None:
    series = _weekly(services)
    services.calendar.add_exception(
        series.id, original_start="2026-03-29T08:00:00Z", cancelled=True
    )
    view = services.calendar.between(
        start="2026-03-20T00:00:00Z", end="2026-04-06T00:00:00Z", timezone="Europe/London"
    )
    assert [item.start for item in view.occurrences] == [
        "2026-03-22T09:00:00.000Z",
        "2026-04-05T08:00:00.000Z",
    ]


def test_moved_occurrence_keeps_the_series_shape(services: Services) -> None:
    series = _weekly(services)
    services.calendar.add_exception(
        series.id,
        original_start="2026-03-29T08:00:00Z",
        starts_at="2026-03-30T14:00:00Z",
        ends_at="2026-03-30T14:30:00Z",
        title="Stand-up (moved)",
    )
    view = services.calendar.between(
        start="2026-03-20T00:00:00Z", end="2026-04-05T00:00:00Z", timezone="Europe/London"
    )
    moved = [item for item in view.occurrences if item.is_exception]
    assert len(moved) == 1
    assert moved[0].title == "Stand-up (moved)"
    assert moved[0].start == "2026-03-30T14:00:00.000Z"
    assert moved[0].local_start == "2026-03-30T15:00+01:00"


def test_exception_moved_into_the_window_is_listed(services: Services) -> None:
    series = _weekly(services)
    services.calendar.add_exception(
        series.id,
        original_start="2026-04-19T08:00:00Z",
        starts_at="2026-03-25T12:00:00Z",
        ends_at="2026-03-25T12:30:00Z",
    )
    view = services.calendar.between(
        start="2026-03-24T00:00:00Z", end="2026-03-26T00:00:00Z", timezone="UTC"
    )
    assert [item.event_id for item in view.occurrences] != []
    assert view.occurrences[0].is_exception is True


def test_clashing_events_are_reported(services: Services) -> None:
    services.calendar.create(
        title="A", starts_at="2026-12-15T10:00:00Z", ends_at="2026-12-15T11:00:00Z"
    )
    services.calendar.create(
        title="B", starts_at="2026-12-15T10:30:00Z", ends_at="2026-12-15T11:30:00Z"
    )
    view = services.calendar.between(start="2026-12-15T00:00:00Z", end="2026-12-16T00:00:00Z")
    assert len(view.conflicts) == 1
    assert view.conflicts[0].start == "2026-12-15T10:30:00.000Z"
    assert view.conflicts[0].end == "2026-12-15T11:00:00.000Z"


def test_non_overlapping_events_do_not_clash(services: Services) -> None:
    services.calendar.create(
        title="A", starts_at="2026-12-15T10:00:00Z", ends_at="2026-12-15T11:00:00Z"
    )
    services.calendar.create(
        title="B", starts_at="2026-12-15T11:00:00Z", ends_at="2026-12-15T12:00:00Z"
    )
    view = services.calendar.between(start="2026-12-15T00:00:00Z", end="2026-12-16T00:00:00Z")
    assert view.conflicts == []


def test_deleting_a_series_hides_its_exceptions_and_restore_brings_them_back(
    services: Services,
) -> None:
    series = _weekly(services)
    exception = services.calendar.add_exception(
        series.id, original_start="2026-03-29T08:00:00Z", cancelled=True
    )
    services.calendar.delete(series.id)
    with pytest.raises(NotFoundError):
        services.calendar.get(series.id)
    with pytest.raises(NotFoundError):
        services.calendar.get(exception.id)
    services.calendar.restore(series.id)
    assert services.calendar.get(exception.id).id == exception.id


def test_validation_rejects_impossible_events(services: Services) -> None:
    with pytest.raises(ValidationError):
        services.calendar.create(
            title="x", starts_at="2026-12-15T10:00:00Z", ends_at="2026-12-15T09:00:00Z"
        )
    with pytest.raises(ValidationError):
        services.calendar.create(
            title="x", starts_at="2026-12-15T10:00:00Z", recurrence={"freq": "hourly"}
        )
    with pytest.raises(ValidationError):
        services.calendar.between(start="2026-12-15T00:00:00Z", end="2026-12-14T00:00:00Z")


def test_exception_requires_a_series(services: Services) -> None:
    single = services.calendar.create(title="One", starts_at="2026-12-15T10:00:00Z")
    with pytest.raises(ValidationError):
        services.calendar.add_exception(single.id, original_start="2026-12-15T10:00:00Z")


def test_removing_the_rule_stops_the_series(services: Services) -> None:
    series = _weekly(services)
    services.calendar.update(series.id, expected_version=1, recurrence=None)
    view = services.calendar.between(
        start="2026-03-20T00:00:00Z", end="2026-04-30T00:00:00Z", timezone="Europe/London"
    )
    assert [item.start for item in view.occurrences] == ["2026-03-22T09:00:00.000Z"]
