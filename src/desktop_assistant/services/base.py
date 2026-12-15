"""Shared building blocks for the service layer.

Services hold the application rules and know nothing about HTTP: the same call serves
a route, a CLI command or a future background job. They validate input, enforce the
access boundary, write through the repositories and publish change notifications.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from desktop_assistant.errors import ValidationError
from desktop_assistant.services.hooks import EventBus
from desktop_assistant.services.recurrence import parse_instant
from desktop_assistant.storage import Storage


class Service:
    """Base class holding the storage handle and the change bus."""

    def __init__(self, storage: Storage, bus: EventBus) -> None:
        """Bind the service to storage and the event bus."""
        self.storage = storage
        self.bus = bus

    def _publish(self, name: str, data: dict[str, Any]) -> None:
        self.bus.publish(name, data)


def require_text(
    value: Any,
    field: str,
    *,
    max_length: int,
    allow_empty: bool = False,
    strip: bool = True,
) -> str:
    """Return a validated string; ``strip=False`` keeps whitespace that carries meaning."""
    if not isinstance(value, str):
        raise ValidationError("expected a string", field=field)
    text = value.strip() if strip else value
    if not text.strip() and not allow_empty:
        raise ValidationError("must not be empty", field=field)
    if len(text) > max_length:
        raise ValidationError(f"must be at most {max_length} characters", field=field)
    return text


def require_int(value: Any, field: str, *, minimum: int, maximum: int) -> int:
    """Return an integer in range, rejecting booleans and non-integers."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("expected an integer", field=field)
    if not minimum <= value <= maximum:
        raise ValidationError(f"must be between {minimum} and {maximum}", field=field)
    return value


def require_choice(value: Any, field: str, options: tuple[str, ...]) -> str:
    """Return one of ``options``."""
    text = str(value)
    if text not in options:
        raise ValidationError(f"must be one of {', '.join(options)}", field=field)
    return text


def require_instant(value: Any, field: str) -> datetime:
    """Parse an ISO-8601 instant, reporting a bad value as a validation error."""
    try:
        return parse_instant(value, field=field)
    except ValueError as exc:
        raise ValidationError(str(exc), field=field) from exc


def optional_text(value: Any, field: str, *, max_length: int) -> str | None:
    """Return ``None`` for null, otherwise a validated string."""
    return (
        None
        if value is None
        else require_text(value, field, max_length=max_length, allow_empty=True)
    )
