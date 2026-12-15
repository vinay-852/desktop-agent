"""Run directories: identity, metadata and the ``latest`` pointer.

A run is one invocation of the assistant. It owns a directory under
``<data_dir>/observability/runs/<run_id>/`` holding ``run.json``,
``events.jsonl`` and ``summary.json``.
"""

from __future__ import annotations

import json
import os
import platform
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from secrets import token_hex
from typing import Any

from desktop_assistant import secrets
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.paths import ensure_data_dir, observability_root, runs_dir

RUN_META_FILE = "run.json"
EVENTS_FILE = "events.jsonl"
SUMMARY_FILE = "summary.json"
LATEST_POINTER = "latest"


@dataclass(frozen=True)
class RunContext:
    """Identity and location of one recorded run."""

    run_id: str
    run_dir: Path
    started_at: str
    meta: dict[str, Any]


def new_run_id() -> str:
    """Return a sortable, unique run id: ``YYYYMMDDTHHMMSS-<6 hex>``."""
    return f"{datetime.now(UTC):%Y%m%dT%H%M%S}-{token_hex(3)}"


def create_run(data_dir: Path, meta: Mapping[str, Any] | None = None) -> RunContext:
    """Create a run directory with its metadata and update the ``latest`` pointer."""
    ensure_data_dir(data_dir)
    run_id = new_run_id()
    started_at = utc_now_iso()
    run_dir = runs_dir(data_dir) / run_id
    # mkdir's parents would inherit the umask, so create each level and tighten it.
    for directory in (observability_root(data_dir), run_dir.parent, run_dir):
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(0o700)

    redacted_meta = secrets.redact(dict(meta or {}))
    payload = {
        "run_id": run_id,
        "started_at": started_at,
        "pid": os.getpid(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "meta": redacted_meta,
    }
    _write_private(run_dir / RUN_META_FILE, json.dumps(payload, indent=2, sort_keys=True) + "\n")
    _write_atomic(observability_root(data_dir) / LATEST_POINTER, f"{run_id}\n")
    return RunContext(run_id=run_id, run_dir=run_dir, started_at=started_at, meta=redacted_meta)


def latest_run_id(data_dir: Path) -> str | None:
    """Return the run id named by the ``latest`` pointer, or ``None``."""
    try:
        value = (observability_root(data_dir) / LATEST_POINTER).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value or None


def _write_private(path: Path, text: str) -> None:
    """Write ``text`` to ``path``, creating the file readable by its owner only."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)


def _write_atomic(path: Path, text: str) -> None:
    """Replace ``path`` with ``text`` via a sibling temporary file."""
    temporary = path.with_name(f"{path.name}.tmp")
    _write_private(temporary, text)
    os.replace(temporary, path)
