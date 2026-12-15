"""Calendar rules: single events, recurring series, exceptions and clashes."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from desktop_assistant.errors import ValidationError
from desktop_assistant.services.base import (
    Service,
    optional_text,
    require_instant,
    require_text,
)
from desktop_assistant.services.recurrence import (
    RecurrenceRule,
    expand,
    parse_instant,
    to_iso,
)
from desktop_assistant.storage.models import ChangeRecord, Event

EDITABLE: frozenset[str] = frozenset(
    {"title", "starts_at", "ends_at", "location", "details", "project_id", "recurrence"}
)


@dataclass(frozen=True)
class CalendarOccurrence:
    """One event or series instance as a caller should see it."""

    event_id: str
    series_id: str | None
    title: str
    start: str
    end: str | None
    local_start: str
    local_end: str | None
    timezone: str
    location: str
    is_exception: bool

    def to_dict(self) -> dict[str, Any]:
        """Return the occurrence as JSON-ready data."""
        return asdict(self)


@dataclass(frozen=True)
class CalendarConflict:
    """Two occurrences that overlap in the requested window."""

    first: str
    second: str
    start: str
    end: str

    def to_dict(self) -> dict[str, Any]:
        """Return the clash as JSON-ready data."""
        return asdict(self)


@dataclass(frozen=True)
class CalendarView:
    """The expanded calendar for a window, with any clashes."""

    occurrences: list[CalendarOccurrence]
    conflicts: list[CalendarConflict]


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValidationError(f"unknown time zone {name!r}", field="tz") from exc


def _overlaps(
    start: datetime, end: datetime | None, window_start: datetime, window_end: datetime
) -> bool:
    finish = end or start
    return start < window_end and finish > window_start


class CalendarService(Service):
    """Application rules for the calendar."""

    def create(
        self,
        *,
        title: Any,
        starts_at: Any,
        ends_at: Any = None,
        location: Any = "",
        details: Any = "",
        project_id: Any = None,
        recurrence: Any = None,
        actor: str | None = None,
    ) -> Event:
        """Create a single event, or a series when ``recurrence`` is given."""
        start = require_instant(starts_at, "starts_at")
        end = require_instant(ends_at, "ends_at") if ends_at else None
        if end is not None and end <= start:
            raise ValidationError("ends_at must be after starts_at", field="ends_at")
        rule = self._rule(recurrence)
        event_id = self.storage.events.new_id()
        event = self.storage.events.create(
            entity_id=event_id,
            actor=actor,
            title=require_text(title, "title", max_length=500),
            starts_at=to_iso(start),
            ends_at=to_iso(end) if end else None,
            location=require_text(location, "location", max_length=500, allow_empty=True),
            details=require_text(details, "details", max_length=100_000, allow_empty=True),
            project_id=optional_text(project_id, "project_id", max_length=64),
            series_id=event_id if rule else None,
            recurrence_rule=rule.to_dict() if rule else None,
        )
        self._publish("event.created", {"event": asdict(event)})
        return event

    def update(
        self,
        event_id: str,
        *,
        expected_version: int | None = None,
        actor: str | None = None,
        **changes: Any,
    ) -> Event:
        """Apply validated changes to one event or exception."""
        unknown = set(changes) - EDITABLE
        if unknown:
            raise ValidationError(f"cannot change {', '.join(sorted(unknown))}", field="changes")
        if "title" in changes:
            changes["title"] = require_text(changes["title"], "title", max_length=500)
        if "location" in changes:
            changes["location"] = require_text(
                changes["location"], "location", max_length=500, allow_empty=True
            )
        if "details" in changes:
            changes["details"] = require_text(
                changes["details"],
                "details",
                max_length=100_000,
                allow_empty=True,
                strip=False,
            )
        start = (
            require_instant(changes["starts_at"], "starts_at") if "starts_at" in changes else None
        )
        end = require_instant(changes["ends_at"], "ends_at") if changes.get("ends_at") else None
        if start is not None:
            changes["starts_at"] = to_iso(start)
        if "ends_at" in changes:
            changes["ends_at"] = to_iso(end) if end else None
        if start is not None and end is not None and end <= start:
            raise ValidationError("ends_at must be after starts_at", field="ends_at")
        if "recurrence" in changes:
            if self.storage.events.require(event_id).original_start:
                raise ValidationError("an exception cannot become a series", field="recurrence")
            rule = self._rule(changes.pop("recurrence"))
            changes["recurrence_rule"] = rule.to_dict() if rule else None
            changes["series_id"] = event_id if rule else None
        event = self.storage.events.update(
            event_id, expected_version=expected_version, actor=actor, **changes
        )
        self._publish("event.updated", {"event": asdict(event)})
        return event

    def get(self, event_id: str) -> Event:
        """Return one event or raise ``NotFoundError``."""
        return self.storage.events.require(event_id)

    def list(self, *, limit: int = 100, offset: int = 0) -> list[Event]:
        """List stored events, series masters and exceptions."""
        return self.storage.events.list(limit=limit, offset=offset)

    def delete(self, event_id: str, *, actor: str | None = None) -> Event:
        """Soft-delete an event, taking the exceptions of a series with it."""
        event = self.storage.events.delete(event_id, actor=actor)
        for exception in self.storage.events.list(series_id=event_id):
            if exception.original_start and exception.id != event_id:
                self.storage.events.delete(exception.id, actor=actor)
        self._publish("event.deleted", {"event": asdict(event)})
        return event

    def restore(self, event_id: str, *, actor: str | None = None) -> Event:
        """Bring a deleted event back, with the exceptions deleted alongside it."""
        event = self.storage.events.restore(event_id, actor=actor)
        for exception in self.storage.events.list(series_id=event_id, include_deleted=True):
            if exception.original_start and exception.deleted_at is not None:
                self.storage.events.restore(exception.id, actor=actor)
        self._publish("event.restored", {"event": asdict(event)})
        return event

    def history(self, event_id: str) -> list[ChangeRecord]:
        """Return the change history of an event."""
        return self.storage.events.history(event_id)

    def between(self, *, start: Any, end: Any, timezone: str = "UTC") -> CalendarView:
        """Expand everything that happens in ``[start, end)`` and find clashes."""
        window_start = require_instant(start, "start")
        window_end = require_instant(end, "end")
        if window_end <= window_start:
            raise ValidationError("end must be after start", field="end")
        zone = _zone(timezone)
        events = self.storage.events.list(limit=None, order_by="starts_at", descending=False)
        exceptions = {
            (event.series_id, event.original_start): event
            for event in events
            if event.original_start
        }
        consumed: set[tuple[str | None, str | None]] = set()
        occurrences: list[CalendarOccurrence] = []

        for event in events:
            if event.original_start:
                continue
            event_start = parse_instant(event.starts_at)
            event_end = parse_instant(event.ends_at) if event.ends_at else None
            if not event.recurrence_rule:
                if _overlaps(event_start, event_end, window_start, window_end):
                    occurrences.append(self._occurrence(event, event_start, event_end, zone, False))
                continue
            rule = RecurrenceRule.from_dict(event.recurrence_rule)
            for instance in expand(rule, event_start, event_end, window_start, window_end):
                key = (event.series_id, to_iso(instance.original_start))
                exception = exceptions.get(key)
                if exception is not None:
                    consumed.add(key)
                    if exception.cancelled:
                        continue
                    occurrences.append(
                        self._occurrence(
                            exception,
                            parse_instant(exception.starts_at),
                            parse_instant(exception.ends_at) if exception.ends_at else None,
                            _zone(rule.timezone),
                            True,
                        )
                    )
                    continue
                occurrences.append(
                    self._occurrence(
                        event,
                        instance.start,
                        instance.end if event.ends_at else None,
                        _zone(rule.timezone),
                        False,
                    )
                )

        # An exception can move an occurrence into this window from outside it.
        for key, exception in exceptions.items():
            if key in consumed or exception.cancelled:
                continue
            moved_start = parse_instant(exception.starts_at)
            moved_end = parse_instant(exception.ends_at) if exception.ends_at else None
            if _overlaps(moved_start, moved_end, window_start, window_end):
                series = self.storage.events.get(exception.series_id or "")
                rule_zone = (
                    _zone(RecurrenceRule.from_dict(series.recurrence_rule).timezone)
                    if series is not None and series.recurrence_rule
                    else zone
                )
                occurrences.append(
                    self._occurrence(exception, moved_start, moved_end, rule_zone, True)
                )

        occurrences.sort(key=lambda item: item.start)
        return CalendarView(occurrences, self._conflicts(occurrences))

    def add_exception(
        self,
        series_id: str,
        *,
        original_start: Any,
        cancelled: bool = False,
        starts_at: Any = None,
        ends_at: Any = None,
        title: Any = None,
        location: Any = None,
        actor: str | None = None,
    ) -> Event:
        """Cancel or move one occurrence of a series, keeping the series intact."""
        master = self.storage.events.require(series_id)
        if not master.recurrence_rule:
            raise ValidationError("this event is not a recurring series", field="series_id")
        original = to_iso(require_instant(original_start, "original_start"))
        start = require_instant(starts_at, "starts_at") if starts_at else parse_instant(original)
        if ends_at:
            end = require_instant(ends_at, "ends_at")
        elif master.ends_at:
            end = start + (parse_instant(master.ends_at) - parse_instant(master.starts_at))
        else:
            end = None
        fields: dict[str, Any] = {
            "series_id": series_id,
            "original_start": original,
            "cancelled": bool(cancelled),
            "title": require_text(
                title if title is not None else master.title, "title", max_length=500
            ),
            "starts_at": original if cancelled else to_iso(start),
            "ends_at": None if cancelled else (to_iso(end) if end else None),
            "location": require_text(
                location if location is not None else master.location,
                "location",
                max_length=500,
                allow_empty=True,
            ),
            "details": master.details,
            "project_id": master.project_id,
        }
        existing = self.storage.events.list(series_id=series_id, original_start=original)
        if existing:
            event = self.storage.events.update(existing[0].id, actor=actor, **fields)
        else:
            event = self.storage.events.create(actor=actor, **fields)
        self._publish("event.exception", {"event": asdict(event), "series_id": series_id})
        return event

    @staticmethod
    def _rule(recurrence: Any) -> RecurrenceRule | None:
        if recurrence is None:
            return None
        if not isinstance(recurrence, Mapping):
            raise ValidationError("recurrence must be an object", field="recurrence")
        try:
            return RecurrenceRule.from_dict(recurrence)
        except ValueError as exc:
            raise ValidationError(str(exc), field="recurrence") from exc

    @staticmethod
    def _occurrence(
        event: Event,
        start: datetime,
        end: datetime | None,
        zone: ZoneInfo,
        is_exception: bool,
    ) -> CalendarOccurrence:
        local_start = start.astimezone(zone)
        local_end = end.astimezone(zone) if end else None
        return CalendarOccurrence(
            event_id=event.id,
            series_id=event.series_id,
            title=event.title,
            start=to_iso(start),
            end=to_iso(end) if end else None,
            local_start=local_start.isoformat(timespec="minutes"),
            local_end=local_end.isoformat(timespec="minutes") if local_end else None,
            timezone=str(zone),
            location=event.location,
            is_exception=is_exception,
        )

    @staticmethod
    def _conflicts(occurrences: list[CalendarOccurrence]) -> list[CalendarConflict]:
        conflicts: list[CalendarConflict] = []
        for index, first in enumerate(occurrences):
            if first.end is None:
                continue
            first_end = parse_instant(first.end)
            for second in occurrences[index + 1 :]:
                second_start = parse_instant(second.start)
                if second_start >= first_end:
                    break
                if second.end is None:
                    continue
                conflicts.append(
                    CalendarConflict(
                        first=first.event_id,
                        second=second.event_id,
                        start=max(first.start, second.start),
                        end=min(first.end, second.end),
                    )
                )
        return conflicts
