"""Recurrence rules and occurrence expansion.

Recurrence is computed in the event's own time zone, so a 09:00 weekly meeting stays at
09:00 across a clock change and its UTC instant moves instead. Exceptions are keyed by
the occurrence's original start, which is stable even when the exception moves it.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

FREQUENCIES: tuple[str, ...] = ("daily", "weekly", "monthly")
WEEKDAYS: tuple[str, ...] = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
MAX_OCCURRENCES = 10_000


def to_iso(moment: datetime) -> str:
    """Format an instant as ISO-8601 UTC with milliseconds, the storage format."""
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_instant(value: str, *, field: str = "timestamp") -> datetime:
    """Parse an ISO-8601 instant, treating a missing offset as UTC."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be an ISO-8601 timestamp")
    text = value.strip().replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp; got {value!r}") from exc
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown time zone {name!r}") from exc


def _to_utc(local: datetime, zone: ZoneInfo) -> datetime:
    """Convert a wall-clock time to UTC, stepping over a spring-forward gap."""
    naive = local.replace(tzinfo=None)
    candidate = naive.replace(tzinfo=zone, fold=0).astimezone(UTC)
    if candidate.astimezone(zone).replace(tzinfo=None) != naive:
        candidate = (naive.replace(tzinfo=zone, fold=0) + timedelta(hours=1)).astimezone(UTC)
    return candidate


def _add_months(local: datetime, months: int) -> datetime:
    index = local.month - 1 + months
    year, month = local.year + index // 12, index % 12 + 1
    return local.replace(
        year=year, month=month, day=min(local.day, calendar.monthrange(year, month)[1])
    )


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


def _candidates(local_start: datetime, rule: RecurrenceRule) -> Iterator[datetime]:
    """Yield local wall-clock start times, in order, before any window filtering."""
    if rule.freq == "weekly" and rule.byweekday:
        week_start = local_start.date() - timedelta(days=local_start.weekday())
        offsets = sorted(WEEKDAYS.index(day) for day in rule.byweekday)
        step = 0
        while step * rule.interval < MAX_OCCURRENCES:
            for offset in offsets:
                candidate_date = week_start + timedelta(weeks=step * rule.interval, days=offset)
                if candidate_date >= local_start.date():
                    yield datetime.combine(
                        candidate_date, local_start.timetz().replace(tzinfo=None)
                    )
            step += 1
        return

    for index in range(MAX_OCCURRENCES):
        if rule.freq == "daily":
            yield local_start + timedelta(days=index * rule.interval)
        elif rule.freq == "weekly":
            yield local_start + timedelta(weeks=index * rule.interval)
        else:
            yield _add_months(local_start, index * rule.interval)


def expand(
    rule: RecurrenceRule,
    starts_at: datetime,
    ends_at: datetime | None,
    window_start: datetime,
    window_end: datetime,
) -> list[Occurrence]:
    """Return the occurrences of a series that overlap ``[window_start, window_end)``."""
    zone = _zone(rule.timezone)
    local_start = starts_at.astimezone(zone)
    duration = (ends_at - starts_at) if ends_at else timedelta(0)
    occurrences: list[Occurrence] = []
    for index, local in enumerate(_candidates(local_start, rule)):
        start = _to_utc(local, zone)
        if rule.count is not None and index >= rule.count:
            break
        if rule.until is not None and start > rule.until:
            break
        if start >= window_end:
            break
        if start + duration > window_start:
            occurrences.append(Occurrence(start=start, end=start + duration, original_start=start))
    return occurrences


def next_occurrence(rule: RecurrenceRule, starts_at: datetime, after: datetime) -> datetime | None:
    """Return the first occurrence strictly after ``after``, or ``None``."""
    zone = _zone(rule.timezone)
    local_start = starts_at.astimezone(zone)
    for index, local in enumerate(_candidates(local_start, rule)):
        start = _to_utc(local, zone)
        if rule.count is not None and index >= rule.count:
            return None
        if rule.until is not None and start > rule.until:
            return None
        if start > after:
            return start
    return None
