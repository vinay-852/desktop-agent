"""The model registry: which models exist, what they cost, and which are usable.

Models are rows, not code, so the user can add a provider or change a price without a
release. API keys are never part of a row: the registry only reports whether the
environment variable for a provider is set.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic import ValidationError as PydanticValidationError

from desktop_assistant.config import Settings
from desktop_assistant.errors import NotFoundError, ValidationError
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database

PROVIDERS: tuple[str, ...] = (
    "openai",
    "anthropic",
    "google",
    "groq",
    "openrouter",
    "ollama",
    "local",
)

DEFAULT_KEY = "default_model"


@dataclass(frozen=True, slots=True)
class ModelRecord:
    """One model the assistant may call."""

    name: str
    provider: str
    model_id: str
    base_url: str
    input_price: float
    output_price: float
    context_window: int
    strength: int
    enabled: bool
    created_at: str
    updated_at: str
    kind: str = "chat"

    def price(self, tokens_in: int, tokens_out: int) -> float:
        """Return the cost of one call in US dollars."""
        return round(
            tokens_in / 1_000_000 * self.input_price + tokens_out / 1_000_000 * self.output_price,
            8,
        )


class ModelInput(BaseModel):
    """Validated input for adding or changing a model."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1)
    provider: str
    model_id: str = Field(min_length=1)
    input_price: float = Field(ge=0)
    output_price: float = Field(ge=0)
    strength: int = Field(ge=1, le=5)
    kind: str = "chat"

    @field_validator("provider")
    @classmethod
    def _known_provider(cls, value: str) -> str:
        provider = value.strip().lower()
        if provider not in PROVIDERS:
            raise ValueError(f"must be one of {', '.join(PROVIDERS)}")
        return provider

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, value: str) -> str:
        if value not in ("chat", "embedding"):
            raise ValueError("must be chat or embedding")
        return value


def key_variable(provider: str) -> str:
    """Return the environment variable that holds a provider's API key."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", provider).upper()
    return f"DA_{cleaned}_API_KEY"


class ModelRegistry:
    """Create, update and read models; resolve the default and its fallbacks."""

    def __init__(self, db: Database, settings_provider: Any = None) -> None:
        """Bind the registry to storage."""
        self._db = db
        self._settings = settings_provider or (lambda: Settings(data_dir=db.path.parent))

    def add(
        self,
        name: str,
        provider: str,
        model_id: str,
        *,
        base_url: str = "",
        input_price: float = 0.0,
        output_price: float = 0.0,
        context_window: int = 0,
        strength: int = 3,
        enabled: bool = True,
        kind: str = "chat",
    ) -> ModelRecord:
        """Register a model, rejecting duplicates and impossible values."""
        checked = self._validate(
            name=name,
            provider=provider,
            model_id=model_id,
            input_price=input_price,
            output_price=output_price,
            strength=strength,
            kind=kind,
        )
        name, provider, model_id = checked.name, checked.provider, checked.model_id
        input_price, output_price = checked.input_price, checked.output_price
        strength, kind = checked.strength, checked.kind
        now = utc_now_iso()
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    "INSERT INTO models (name, provider, model_id, base_url, input_price, "
                    "output_price, context_window, strength, enabled, kind, created_at, "
                    "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        name.strip(),
                        provider.strip().lower(),
                        model_id.strip(),
                        base_url.strip(),
                        float(input_price),
                        float(output_price),
                        int(context_window),
                        int(strength),
                        1 if enabled else 0,
                        kind,
                        now,
                        now,
                    ),
                )
            except Exception as exc:  # sqlite3.IntegrityError for a duplicate name
                if "UNIQUE" in str(exc):
                    raise ValidationError(f"model {name!r} already exists", field="name") from exc
                raise
        return self.require(name)

    def update(self, name: str, **changes: Any) -> ModelRecord:
        """Change fields of an existing model."""
        current = self.require(name)
        allowed = {
            "provider",
            "model_id",
            "base_url",
            "input_price",
            "output_price",
            "context_window",
            "strength",
            "enabled",
            "kind",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValidationError(f"cannot change {', '.join(sorted(unknown))}", field="changes")
        if "enabled" in changes:
            value = changes["enabled"]
            changes["enabled"] = (
                value.strip().lower() in ("1", "true", "yes", "on")
                if isinstance(value, str)
                else bool(value)
            )
        for numeric in ("input_price", "output_price"):
            if numeric in changes:
                changes[numeric] = float(changes[numeric])
        for integer in ("context_window", "strength"):
            if integer in changes:
                changes[integer] = int(changes[integer])
        checked = self._validate(
            name=name,
            provider=str(changes.get("provider", current.provider)),
            model_id=str(changes.get("model_id", current.model_id)),
            input_price=float(changes.get("input_price", current.input_price)),
            output_price=float(changes.get("output_price", current.output_price)),
            strength=int(changes.get("strength", current.strength)),
            kind=str(changes.get("kind", current.kind)),
        )
        changes["provider"] = checked.provider
        changes["kind"] = checked.kind
        assignments = ", ".join(f"{field} = ?" for field in changes)
        params = [int(value) if field == "enabled" else value for field, value in changes.items()]
        with self._db.transaction() as conn:
            conn.execute(
                f"UPDATE models SET {assignments}, updated_at = ? WHERE name = ?",
                (*params, utc_now_iso(), name),
            )
        return self.require(name)

    def get(self, name: str) -> ModelRecord | None:
        """Return one model or ``None``."""
        row = (
            self._db.connection().execute("SELECT * FROM models WHERE name = ?", (name,)).fetchone()
        )
        return None if row is None else self._record(row)

    def require(self, name: str) -> ModelRecord:
        """Return one model or raise ``NotFoundError``."""
        model = self.get(name)
        if model is None:
            raise NotFoundError("model", name)
        return model

    def list(self, *, enabled: bool | None = None) -> list[ModelRecord]:
        """List models, enabled first then by name."""
        clause = "" if enabled is None else "WHERE enabled = ?"
        params: tuple[Any, ...] = () if enabled is None else (1 if enabled else 0,)
        rows = (
            self._db.connection()
            .execute(
                f"SELECT * FROM models {clause} ORDER BY enabled DESC, strength DESC, name ASC",
                params,
            )
            .fetchall()
        )
        return [self._record(row) for row in rows]

    def providers(self) -> list[dict[str, Any]]:
        """Group models by provider and report whether a key is configured."""
        grouped: dict[str, list[ModelRecord]] = {}
        for model in self.list():
            grouped.setdefault(model.provider, []).append(model)
        return [
            {
                "provider": provider,
                "key_variable": key_variable(provider),
                "key_configured": self.key_for_provider(provider) is not None,
                "models": [model.name for model in models],
            }
            for provider, models in sorted(grouped.items())
        ]

    def key_for(self, model: ModelRecord) -> str | None:
        """Return the API key for a model's provider, from the environment only."""
        return self.key_for_provider(model.provider)

    def key_for_provider(self, provider: str) -> str | None:
        """Return a provider key, falling back to the generic LLM key."""
        specific = os.environ.get(key_variable(provider), "").strip()
        if specific:
            return specific
        return os.environ.get("DA_LLM_API_KEY", "").strip() or None

    def default(self) -> str:
        """Return the current default model name, from runtime settings first."""
        row = (
            self._db.connection()
            .execute("SELECT value FROM runtime_settings WHERE key = ?", (DEFAULT_KEY,))
            .fetchone()
        )
        if row is not None and row["value"]:
            return str(row["value"])
        return self._settings().default_model

    def set_default(self, name: str) -> None:
        """Persist a new default model (the caller validates it first)."""
        self.require(name)
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runtime_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (DEFAULT_KEY, name, utc_now_iso()),
            )

    @staticmethod
    def _validate(**values: Any) -> ModelInput:
        try:
            return ModelInput(**values)
        except PydanticValidationError as exc:
            first = exc.errors()[0]
            field = str(first["loc"][0]) if first.get("loc") else "model"
            raise ValidationError(str(first["msg"]), field=field) from exc

    @staticmethod
    def _record(row: Any) -> ModelRecord:
        return ModelRecord(
            name=row["name"],
            provider=row["provider"],
            model_id=row["model_id"],
            base_url=row["base_url"],
            input_price=row["input_price"],
            output_price=row["output_price"],
            context_window=row["context_window"],
            strength=row["strength"],
            enabled=bool(row["enabled"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            kind=row["kind"],
        )
