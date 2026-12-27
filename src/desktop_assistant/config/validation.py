"""Declarative validation and coercion for assistant settings."""

from __future__ import annotations

import difflib
import math
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from desktop_assistant.errors import ConfigError

LOG_LEVELS: tuple[str, ...] = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
LOG_FORMATS: tuple[str, ...] = ("text", "json")
TRUE_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
FALSE_VALUES: frozenset[str] = frozenset({"0", "false", "no", "off"})
LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "::1", "localhost"})

Validator = Callable[[Any], Any]


def _choice(options: tuple[str, ...], *, uppercase: bool) -> Validator:
    def validate(value: Any) -> str:
        text = str(value).strip()
        candidate = text.upper() if uppercase else text.lower()
        if candidate not in options:
            raise ValueError(f"expected one of {', '.join(options)}; got {text!r}")
        return candidate

    return validate


def _integer_at_least(minimum: int) -> Validator:
    def validate(value: Any) -> int:
        if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
            raise ValueError(f"expected an integer; got {value!r}")
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"expected an integer; got {value!r}") from None
        if number < minimum:
            raise ValueError(f"expected an integer of at least {minimum}; got {number}")
        return number

    return validate


def _number_at_least(minimum: float) -> Validator:
    def validate(value: Any) -> float:
        if isinstance(value, bool):
            raise ValueError(f"expected a number; got {value!r}")
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"expected a number; got {value!r}") from None
        if not math.isfinite(number) or number < minimum:
            raise ValueError(f"expected a number of at least {minimum}; got {value!r}")
        return number

    return validate


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in TRUE_VALUES:
        return True
    if text in FALSE_VALUES:
        return False
    raise ValueError(f"expected true or false; got {value!r}")


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError(f"expected a string; got {value!r}")
    return value.strip()


def _secret(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("expected a string")
    return value.strip() or None


def _path(value: Any) -> str | Path:
    if isinstance(value, (str, Path)):
        return value
    raise ValueError(f"expected a filesystem path; got {type(value).__name__}")


def _loopback_host(value: Any) -> str:
    host = str(value).strip()
    if host not in LOOPBACK_HOSTS:
        raise ValueError(
            "must be a loopback address (127.0.0.1, ::1 or localhost); "
            f"got {host!r} - a local tool must not listen on the network"
        )
    return host


def _port(value: Any) -> int:
    port = _integer_at_least(1)(value)
    if port > 65535:
        raise ValueError(f"expected a port between 1 and 65535; got {port}")
    return port


def _workspaces(value: Any) -> dict[str, str]:
    if isinstance(value, str):
        value = {
            item.partition("=")[0].strip(): item.partition("=")[2].strip()
            for item in value.split(",")
            if "=" in item
        }
    if not isinstance(value, Mapping):
        raise ValueError("expected a table of workspace names to folder paths")
    workspaces: dict[str, str] = {}
    for name, path in value.items():
        clean_name, clean_path = str(name).strip(), str(path).strip()
        if not clean_name or not clean_path:
            raise ValueError("every workspace needs a name and a folder path")
        workspaces[clean_name] = clean_path
    if not workspaces:
        raise ValueError("expected at least one workspace, for example work = '/home/me/work'")
    return workspaces


def _text_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [item.strip() for item in value.split(",") if item.strip()]
    if not isinstance(value, (list, tuple)):
        raise ValueError("expected a list of names")
    names = [str(item).strip() for item in value if str(item).strip()]
    return names


FALLBACK_TRIGGERS: tuple[str, ...] = (
    "timeout",
    "rate_limit",
    "server_error",
    "auth",
    "connection",
    "invalid_request",
    # A model that calls a native tool instead of answering with the JSON
    # contract. Retryable, so the next attempt can state the contract harder.
    "tool_use_failed",
)


def _fallback_triggers(value: Any) -> list[str]:
    names = _text_list(value)
    unknown = [name for name in names if name not in FALLBACK_TRIGGERS]
    if unknown:
        raise ValueError(
            f"unknown trigger(s) {', '.join(unknown)}; use {', '.join(FALLBACK_TRIGGERS)}"
        )
    return names


def _assistant_limits(value: Any) -> dict[str, dict[str, object]]:
    if not isinstance(value, Mapping):
        raise ValueError("expected a table of assistant names to limits")
    limits: dict[str, dict[str, object]] = {}
    for name, raw in value.items():
        if not isinstance(raw, Mapping):
            raise ValueError(f"limits for {name!r} must be a table")
        allowed = {"tools", "workspaces", "daily_spend_usd"}
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown limit(s) for {name!r}: {', '.join(sorted(unknown))}")
        entry: dict[str, object] = {}
        if "tools" in raw:
            entry["tools"] = _text_list(raw["tools"])
        if "workspaces" in raw:
            entry["workspaces"] = _text_list(raw["workspaces"])
        if "daily_spend_usd" in raw:
            entry["daily_spend_usd"] = float(raw["daily_spend_usd"])
        limits[str(name)] = entry
    return limits


def _hook_urls(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [item.strip() for item in value.split(",") if item.strip()]
    if isinstance(value, tuple):
        value = list(value)
    if not isinstance(value, list):
        raise ValueError("expected a list of local hook URLs")
    urls: list[str] = []
    for raw in value:
        url = str(raw).strip()
        parsed = urlparse(url)
        if parsed.scheme != "http" or parsed.hostname not in LOOPBACK_HOSTS:
            raise ValueError(f"hook URL must be http on the loopback interface; got {url!r}")
        urls.append(url)
    return urls


VALIDATORS: dict[str, Validator] = {
    "data_dir": _path,
    "log_level": _choice(LOG_LEVELS, uppercase=True),
    "log_format": _choice(LOG_FORMATS, uppercase=False),
    "log_rotate_bytes": _integer_at_least(1024),
    "log_backup_count": _integer_at_least(0),
    "observability_enabled": _flag,
    "observability_retention_days": _integer_at_least(1),
    "trash_retention_days": _integer_at_least(1),
    "history_retention_days": _integer_at_least(1),
    "config_watch_interval_s": _number_at_least(0.1),
    "llm_api_key": _secret,
    "llm_model": _text,
    "llm_base_url": _text,
    "api_host": _loopback_host,
    "api_port": _port,
    "api_token": _secret,
    "workspaces": _workspaces,
    "rate_limit_per_minute": _integer_at_least(1),
    "max_request_bytes": _integer_at_least(1024),
    "hook_urls": _hook_urls,
    "workers": _integer_at_least(1),
    "job_max_attempts": _integer_at_least(1),
    "job_backoff_base_s": _number_at_least(0.1),
    "job_backoff_max_s": _number_at_least(0.1),
    "job_lease_s": _integer_at_least(5),
    "max_upload_bytes": _integer_at_least(1024),
    "scheduler_interval_s": _number_at_least(1.0),
    "cache_ttl_s": _integer_at_least(0),
    "stream_keepalive_s": _number_at_least(1.0),
    "default_model": _text,
    "model_fallbacks": _text_list,
    "llm_retries": _integer_at_least(0),
    "llm_retry_base_s": _number_at_least(0.0),
    "llm_timeout_s": _number_at_least(1.0),
    "llm_fallback_on": _fallback_triggers,
    "llm_max_steps": _integer_at_least(1),
    "embedding_model": _text,
    "knowledge_chunk_size": _integer_at_least(200),
    "knowledge_chunk_overlap": _integer_at_least(0),
    "knowledge_top_k": _integer_at_least(1),
    "knowledge_min_score": _number_at_least(0.0),
    "knowledge_max_file_bytes": _integer_at_least(1024),
    "knowledge_allowed_workspaces": _text_list,
    "memory_stale_days": _integer_at_least(1),
    "memory_min_confidence": _number_at_least(0.0),
    "brand_name": _text,
    "presentation_template": _choice(("minimal", "bold", "classic"), uppercase=False),
    "safety_enabled": _flag,
    "require_approval": _text_list,
    "assistant_limits": _assistant_limits,
    "spend_alert_usd": _number_at_least(0.0),
    "file_access_alert_threshold": _integer_at_least(1),
    "pii_redaction_enabled": _flag,
}


def validate_all(
    values: Mapping[str, Any], origins: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Validate and coerce every supplied setting, reporting all problems at once."""
    validated: dict[str, Any] = {}
    problems: list[str] = []
    labels = origins or {}
    for name, raw in values.items():
        validator = VALIDATORS.get(name)
        if validator is None:
            problems.append(f"unknown setting {name!r}")
            continue
        try:
            validated[name] = validator(raw)
        except ValueError as exc:
            problems.append(_describe(name, str(exc), labels.get(name)))
    if problems:
        raise ConfigError(problems)
    return validated


def unknown_key_problem(name: str, source: str, valid_names: Collection[str]) -> str:
    """Describe an unknown setting, suggesting the closest valid name when there is one."""
    matches = difflib.get_close_matches(name, sorted(valid_names), n=1)
    suggestion = f" (did you mean {matches[0]!r}?)" if matches else ""
    return f"unknown setting {name!r} in {source}{suggestion}"


def _describe(name: str, reason: str, origin: str | None) -> str:
    return f"{name} from {origin}: {reason}" if origin else f"{name}: {reason}"
