"""Immutable settings schema and the classification of its fields."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

SECRET_PLACEHOLDER = "***"


@dataclass(frozen=True)
class Settings:
    """Fully resolved assistant settings. Instances are immutable."""

    data_dir: Path
    log_level: str = "INFO"
    log_format: str = "text"
    log_rotate_bytes: int = 5_000_000
    log_backup_count: int = 3
    observability_enabled: bool = True
    observability_retention_days: int = 30
    trash_retention_days: int = 30
    history_retention_days: int = 365
    config_watch_interval_s: float = 2.0
    llm_api_key: str | None = None
    llm_model: str = ""
    llm_base_url: str = ""
    api_host: str = "127.0.0.1"
    api_port: int = 8765
    api_token: str | None = None
    workspaces: dict[str, str] = field(default_factory=dict)
    rate_limit_per_minute: int = 600
    max_request_bytes: int = 1_048_576
    hook_urls: list[str] = field(default_factory=list)
    workers: int = 2
    job_max_attempts: int = 5
    job_backoff_base_s: float = 5.0
    job_backoff_max_s: float = 3600.0
    job_lease_s: int = 60
    max_upload_bytes: int = 104_857_600
    scheduler_interval_s: float = 30.0
    cache_ttl_s: int = 300
    stream_keepalive_s: float = 15.0
    default_model: str = ""
    model_fallbacks: list[str] = field(default_factory=list)
    llm_retries: int = 2
    llm_retry_base_s: float = 1.0
    llm_timeout_s: float = 60.0
    llm_fallback_on: list[str] = field(
        default_factory=lambda: [
            "timeout",
            "rate_limit",
            "server_error",
            "auth",
            "connection",
            # A model that answers with a native tool call rather than the JSON
            # contract is retryable: the next attempt states the contract more
            # firmly. Without this, one provider quirk failed the whole request.
            "tool_use_failed",
        ]
    )
    llm_max_steps: int = 4
    embedding_model: str = ""
    knowledge_chunk_size: int = 1200
    knowledge_chunk_overlap: int = 200
    knowledge_top_k: int = 6
    knowledge_min_score: float = 0.01
    knowledge_max_file_bytes: int = 5_000_000
    knowledge_allowed_workspaces: list[str] = field(default_factory=list)
    memory_stale_days: int = 180
    memory_min_confidence: float = 0.4
    brand_name: str = ""
    presentation_template: str = "minimal"
    safety_enabled: bool = True
    # Actions that need the user's approval. The default covers the writes that
    # change the user's own data, so an assistant never edits silently.
    require_approval: list[str] = field(
        default_factory=lambda: [
            "create_event",
            "move_event",
            "cancel_event",
            "create_task",
            "complete_task",
            "create_note",
            "append_note",
        ]
    )
    assistant_limits: dict[str, dict[str, object]] = field(default_factory=dict)
    spend_alert_usd: float = 5.0
    file_access_alert_threshold: int = 200
    pii_redaction_enabled: bool = True

    @classmethod
    def field_names(cls) -> frozenset[str]:
        """Return the name of every setting."""
        return frozenset(field_info.name for field_info in fields(cls))

    def as_dict(self, redact: bool = True) -> dict[str, Any]:
        """Return the settings as a plain mapping, redacting secrets by default."""
        values: dict[str, Any] = {}
        for field_info in fields(self):
            value = getattr(self, field_info.name)
            if redact and field_info.name in SECRET_SETTINGS:
                value = SECRET_PLACEHOLDER
            elif isinstance(value, Path):
                value = str(value)
            values[field_info.name] = value
        return values


CONFIG_FILE_SETTINGS: frozenset[str] = Settings.field_names() - {
    "data_dir",
    "llm_api_key",
    "api_token",
}

SECRET_SETTINGS: frozenset[str] = frozenset({"llm_api_key", "api_token"})

#: Settings bound at start-up; changing them needs a new process.
RESTART_REQUIRED: frozenset[str] = frozenset(
    {
        "data_dir",
        "llm_api_key",
        "api_token",
        "api_host",
        "api_port",
        "workspaces",
        "hook_urls",
        "workers",
        "embedding_model",
    }
)

#: Everything else reloads live. Derived so a new setting cannot fall through the gap
#: between "changed" and "applied".
RELOAD_SAFE: frozenset[str] = Settings.field_names() - RESTART_REQUIRED
