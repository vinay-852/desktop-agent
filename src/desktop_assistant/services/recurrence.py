"""Recurrence rules and occurrence expansion.

The rule set is standard (daily, weekly, monthly), so expansion is delegated to
``dateutil.rrule`` instead of re-implementing weekday and month arithmetic. Recurrence is
computed in the event's own time zone, so a 09:00 weekly meeting stays at 09:00 across a
clock change and its UTC instant moves instead.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dateutil.parser import isoparse
from dateutil.rrule import (
    DAILY,
    FR,
    MO,
    MONTHLY,
    SA,
    SU,
    TH,
    TU,
    WE,
    WEEKLY,
    rrule,
)

FREQUENCIES: tuple[str, ...] = ("daily", "weekly", "monthly")
WEEKDAYS: tuple[str, ...] = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")

_FREQUENCY = {"daily": DAILY, "weekly": WEEKLY, "monthly": MONTHLY}
_WEEKDAY = {"MO": MO, "TU": TU, "WE": WE, "TH": TH, "FR": FR, "SA": SA, "SU": SU}


def to_iso(moment: datetime) -> str:
    """Format an instant as ISO-8601 UTC with milliseconds, the storage format."""
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_instant(value: str, *, field: str = "timestamp") -> datetime:
    """Parse an ISO-8601 instant, treating a missing offset as UTC."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be an ISO-8601 timestamp")
    try:
        moment = isoparse(value.strip())
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp; got {value!r}") from exc
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown time zone {name!r}") from exc


def _exists(local: datetime, zone: ZoneInfo) -> bool:
    """Return whether a wall-clock time exists in the zone (false inside a spring gap)."""
    naive = local.replace(tzinfo=None)
    candidate = naive.replace(tzinfo=zone, fold=0).astimezone(UTC)
    return candidate.astimezone(zone).replace(tzinfo=None) == naive


def _to_utc(local: datetime, zone: ZoneInfo) -> datetime:
    """Convert a wall-clock time to UTC, stepping over a spring-forward gap."""
    naive = local.replace(tzinfo=None)
    candidate = naive.replace(tzinfo=zone, fold=0).astimezone(UTC)
    if candidate.astimezone(zone).replace(tzinfo=None) != naive:
        candidate = (naive.replace(tzinfo=zone, fold=0) + timedelta(hours=1)).astimezone(UTC)
    return candidate


@dataclass(frozen=True)
class RecurrenceRule:
    """A validated repeat rule, stored with the series master."""

    freq: str
    interval: int = 1
    count: int | None = None
    until: datetime | None = None
    byweekday: tuple[str, ...] = ()
    timezone: str = "UTC"

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> RecurrenceRule:
        """Validate a rule supplied by a caller, raising ``ValueError`` with a reason."""
        if not isinstance(data, Mapping):
            raise ValueError("recurrence must be an object")
        freq = str(data.get("freq", "")).strip().lower()
        if freq not in FREQUENCIES:
            raise ValueError(f"recurrence.freq must be one of {', '.join(FREQUENCIES)}")
        raw_interval = data.get("interval")
        interval = int(1 if raw_interval is None else raw_interval)
        if interval < 1:
            raise ValueError("recurrence.interval must be at least 1")
        count = data.get("count")
        if count is not None:
            count = int(count)
            if count < 1:
                raise ValueError("recurrence.count must be at least 1")
        until_raw = data.get("until")
        until = parse_instant(str(until_raw), field="recurrence.until") if until_raw else None
        raw_days = data.get("byweekday") or ()
        if isinstance(raw_days, str):
            raw_days = [raw_days]
        days = tuple(str(day).upper() for day in raw_days)
        if any(day not in WEEKDAYS for day in days):
            raise ValueError(f"recurrence.byweekday must use {', '.join(WEEKDAYS)}")
        if days and freq != "weekly":
            raise ValueError("recurrence.byweekday only applies to a weekly rule")
        timezone = str(data.get("timezone", "UTC") or "UTC")
        _zone(timezone)
        return cls(
            freq=freq,
            interval=interval,
            count=count,
            until=until,
            byweekday=days,
            timezone=timezone,
        )

    def to_dict(self) -> dict[str, object]:
        """Return the storable JSON form."""
        payload: dict[str, object] = {
            "freq": self.freq,
            "interval": self.interval,
            "timezone": self.timezone,
        }
        if self.count is not None:
            payload["count"] = self.count
        if self.until is not None:
            payload["until"] = to_iso(self.until)
        if self.byweekday:
            payload["byweekday"] = list(self.byweekday)
        return payload


@dataclass(frozen=True)
class Occurrence:
    """One computed instance of a recurring event, in UTC."""

    start: datetime
    end: datetime
    original_start: datetime


def _local_rule(rule: RecurrenceRule, starts_at: datetime) -> tuple[Any, ZoneInfo]:
    """Return the dateutil rule over local wall-clock times and the zone."""
    zone = _zone(rule.timezone)
    local_start = starts_at.astimezone(zone).replace(tzinfo=None)
    until = rule.until.astimezone(zone).replace(tzinfo=None) if rule.until is not None else None
    recurrence = rrule(
        _FREQUENCY[rule.freq],
        dtstart=local_start,
        interval=rule.interval,
        count=rule.count,
        until=until,
        byweekday=[_WEEKDAY[day] for day in rule.byweekday] or None,
    )
    return recurrence, zone


def expand(
    rule: RecurrenceRule,
    starts_at: datetime,
    ends_at: datetime | None,
    window_start: datetime,
    window_end: datetime,
) -> list[Occurrence]:
    """Return the occurrences of a series that overlap ``[window_start, window_end)``."""
    recurrence, zone = _local_rule(rule, starts_at)
    duration = (ends_at - starts_at) if ends_at else timedelta(0)
    occurrences: list[Occurrence] = []
    for local in recurrence:
        if not _exists(local, zone):
            continue
        start = _to_utc(local, zone)
        if start >= window_end:
            break
        if start + duration > window_start:
            occurrences.append(Occurrence(start=start, end=start + duration, original_start=start))
    return occurrences


def next_occurrence(rule: RecurrenceRule, starts_at: datetime, after: datetime) -> datetime | None:
    """Return the first occurrence strictly after ``after``, or ``None``."""
    recurrence, zone = _local_rule(rule, starts_at)
    for local in recurrence:
        if not _exists(local, zone):
            continue
        start = _to_utc(local, zone)
        if start > after:
            return start
    return None
