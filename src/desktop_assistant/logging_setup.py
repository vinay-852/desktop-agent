"""Logging set-up: console text or JSON, a rotating JSON file log and redaction.

Both sinks are scrubbed by :class:`RedactionFilter` before a record is formatted,
so a registered secret can never reach a handler even when it is interpolated into
the message through ``%``-arguments.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from typing import TYPE_CHECKING, Any, Final

from desktop_assistant import secrets
from desktop_assistant.paths import ensure_data_dir, logs_dir

if TYPE_CHECKING:  # imported for typing only: config may import this module in turn
    from desktop_assistant.config import Settings

LOG_FILE_NAME: Final[str] = "app.log"
#: Attributes that ``logging`` itself puts on every record; everything else is an ``extra``.
_RESERVED_ATTRS: Final[frozenset[str]] = frozenset(
    vars(logging.LogRecord("", logging.INFO, "", 0, "", (), None))
) | {"message", "asctime", "run_id"}


def _timestamp(created: float) -> str:
    """Format a ``LogRecord.created`` value as ISO-8601 UTC with milliseconds."""
    return (
        datetime.fromtimestamp(created, tz=UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _extras(record: logging.LogRecord) -> dict[str, Any]:
    """Return the caller-supplied ``extra`` fields of ``record``."""
    return {key: value for key, value in vars(record).items() if key not in _RESERVED_ATTRS}


class JsonFormatter(logging.Formatter):
    """Format a record as one JSON object per line."""

    def __init__(self, run_id: str | None = None) -> None:
        super().__init__()
        self._run_id = run_id

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": _timestamp(record.created),
            "level": record.levelname,
            "logger": record.name,
            "message": secrets.scrub_text(record.getMessage()),
        }
        run_id = getattr(record, "run_id", None) or self._run_id
        if run_id:
            payload["run_id"] = run_id
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        for key, value in _extras(record).items():
            payload[key] = secrets.redact(value)
        return json.dumps(secrets.redact(payload), ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    """Format a record as ``<ts> LEVEL logger [run <id>] - message key=value``."""

    def __init__(self, run_id: str | None = None) -> None:
        super().__init__()
        self._run_id = run_id

    def format(self, record: logging.LogRecord) -> str:
        run_id = getattr(record, "run_id", None) or self._run_id
        prefix = [_timestamp(record.created), record.levelname, record.name]
        if run_id:
            prefix.append(f"[run {run_id[:8]}]")
        line = f"{' '.join(prefix)} - {secrets.scrub_text(record.getMessage())}"
        extras = _extras(record)
        if extras:
            # Extras can hold credentials too, so they go through the same redaction.
            rendered = " ".join(f"{key}={secrets.redact(value)}" for key, value in extras.items())
            line = f"{line} {rendered}"
        if record.exc_info:
            line = f"{line}\n{self.formatException(record.exc_info)}"
        return line


class RedactionFilter(logging.Filter):
    """Scrub registered secrets out of ``record.msg`` and string ``record.args``."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = secrets.scrub_text(record.msg)
        if isinstance(record.args, dict):
            record.args = {
                key: secrets.scrub_text(value) if isinstance(value, str) else value
                for key, value in record.args.items()
            }
        elif record.args:
            record.args = tuple(
                secrets.scrub_text(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        return True


def configure_logging(settings: Settings, run_id: str | None = None) -> None:
    """Install the console and rotating file handlers on the package logger.

    Idempotent: existing handlers are removed and closed first, so calling it again
    (for example after a live config reload) never duplicates output.
    """
    secrets.register_secret(settings.llm_api_key)
    levels = logging.getLevelNamesMapping()
    console_level = levels.get(str(settings.log_level).upper(), logging.INFO)

    logger = get_logger()
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(console_level)
    logger.propagate = False

    redaction = RedactionFilter()

    console = logging.StreamHandler(stream=sys.stderr)
    console.setLevel(console_level)
    console.setFormatter(
        JsonFormatter(run_id) if settings.log_format == "json" else TextFormatter(run_id)
    )
    console.addFilter(redaction)
    logger.addHandler(console)

    # ensure_data_dir (not mkdir) keeps the 0700 data-directory policy when logging
    # is configured before anything else has created the directory.
    log_dir = logs_dir(ensure_data_dir(settings.data_dir))
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_dir / LOG_FILE_NAME,
        maxBytes=settings.log_rotate_bytes,
        backupCount=settings.log_backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(console_level)
    # The file log is always JSON so tooling can parse it without a text grammar.
    file_handler.setFormatter(JsonFormatter(run_id))
    file_handler.addFilter(redaction)
    logger.addHandler(file_handler)


def get_logger(name: str = "desktop_assistant") -> logging.Logger:
    """Return the named logger, defaulting to the package logger."""
    return logging.getLogger(name)
