"""Local observability: runs, events, spans and the recorder singleton."""

from __future__ import annotations

from desktop_assistant.observability.events import Event, utc_now_iso
from desktop_assistant.observability.recorder import (
    NullRecorder,
    Recorder,
    Span,
    configure_recorder,
    get_recorder,
    record,
    reset_recorder,
)
from desktop_assistant.observability.run import (
    RunContext,
    create_run,
    latest_run_id,
    new_run_id,
)

__all__ = [
    "Event",
    "NullRecorder",
    "Recorder",
    "RunContext",
    "Span",
    "configure_recorder",
    "create_run",
    "get_recorder",
    "latest_run_id",
    "new_run_id",
    "record",
    "reset_recorder",
    "utc_now_iso",
]
