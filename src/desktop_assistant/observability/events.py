"""The immutable event model written to ``events.jsonl``."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from desktop_assistant import secrets


def utc_now_iso() -> str:
    """Return the current UTC time as ISO-8601 with milliseconds and a ``Z`` suffix."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Event:
    """One recorded step of a run."""

    seq: int
    ts: str
    run_id: str
    name: str
    status: str = "ok"
    duration_ms: float | None = None
    cost_usd: float | None = None
    level: str = "info"
    attrs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON-ready payload, with secrets redacted."""
        payload: dict[str, Any] = {
            "seq": self.seq,
            "ts": self.ts,
            "run_id": self.run_id,
            "name": secrets.scrub_text(self.name),
            "status": secrets.scrub_text(self.status),
            "level": self.level,
        }
        if self.duration_ms is not None:
            payload["duration_ms"] = round(float(self.duration_ms), 3)
        if self.cost_usd is not None:
            payload["cost_usd"] = float(self.cost_usd)
        payload["attrs"] = secrets.redact(dict(self.attrs))
        return payload
