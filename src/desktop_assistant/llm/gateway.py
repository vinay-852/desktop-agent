"""The single entry point for every model call.

The gateway decides which model to try, retries transient failures, falls back in the
order the user configured, records every attempt with tokens and cost, and raises one
distinct error when everything has been tried. Keys are read from the environment at
call time, registered for redaction and never returned.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage

from desktop_assistant import secrets
from desktop_assistant.config import Settings
from desktop_assistant.errors import AssistantError, NotFoundError
from desktop_assistant.llm.calls import CallLog
from desktop_assistant.llm.providers import HttpChatModel, HttpEmbeddingModel, ProviderError
from desktop_assistant.llm.registry import ModelRecord, ModelRegistry, key_variable

DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://127.0.0.1:11434/v1",
    "local": "http://127.0.0.1:8080/v1",
    "google": "https://generativelanguage.googleapis.com/v1beta/openai",
}


class LlmError(AssistantError):
    """A model call could not be completed."""


class UnknownModelError(LlmError):
    """The requested model is not in the registry, and no default is set."""


class ModelUnavailableError(LlmError):
    """A model is disabled, or its provider key is not configured."""


class GatewayExhaustedError(LlmError):
    """Every retry and every fallback model has been tried."""

    def __init__(self, message: str, attempts: Sequence[Attempt]) -> None:
        """Keep the attempts so an API can show exactly what was tried."""
        self.attempts = tuple(attempts)
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class Attempt:
    """One attempt against one model."""

    model: str
    provider: str
    attempt: int
    status: str
    error_kind: str | None = None
    error: str | None = None
    duration_ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    usage_estimated: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Return the attempt as JSON-ready data."""
        return {
            "model": self.model,
            "provider": self.provider,
            "attempt": self.attempt,
            "status": self.status,
            "error_kind": self.error_kind,
            "error": self.error,
            "duration_ms": round(self.duration_ms, 3),
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "cost_usd": self.cost_usd,
            "usage_estimated": self.usage_estimated,
        }


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    """Vectors for a batch of texts, with the cost of producing them."""

    vectors: list[list[float]]
    model: str
    tokens: int
    cost_usd: float


@dataclass(frozen=True, slots=True)
class Completion:
    """A successful answer plus what it took to get it."""

    text: str
    model: str
    provider: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    usage_estimated: bool
    attempts: tuple[Attempt, ...] = field(default_factory=tuple)


def _message_text(message: BaseMessage) -> str:
    content = message.content
    return content if isinstance(content, str) else str(content)


class Gateway:
    """Resolve a model chain, call it, and record what happened."""

    def __init__(
        self,
        registry: ModelRegistry,
        calls: CallLog,
        settings_provider: Callable[[], Settings],
        *,
        recorder: Any = None,
        model_factory: Callable[[ModelRecord], BaseChatModel] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        require_keys: bool = True,
        pii: Any = None,
        on_call: Callable[[str, float], None] | None = None,
    ) -> None:
        """Wire the gateway; the factory, clock, PII and callback are injectable."""
        self._registry = registry
        self._calls = calls
        self._settings = settings_provider
        self._recorder = recorder
        self._factory = model_factory or self._http_model
        self._sleep = sleep
        self._clock = clock
        self._require_keys = require_keys
        self._pii = pii
        self._on_call = on_call
        self._models: dict[str, BaseChatModel] = {}

    def chat(
        self,
        messages: Sequence[BaseMessage],
        *,
        model: str | None = None,
        conversation_id: str | None = None,
        assistant: str = "chat",
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> Completion:
        """Call the best available model and return its answer with usage and cost."""
        settings = self._settings()
        requested = (model or self._registry.default()).strip()
        if not requested:
            raise UnknownModelError(
                "no default model is configured; add a model and set it as the default"
            )
        chain, skipped = self._chain(requested)
        request_text = _message_text(messages[-1]) if messages else ""
        if not chain:
            raise GatewayExhaustedError("no model could be used: " + "; ".join(skipped), ())

        protected = self._protect(messages, conversation_id)
        attempts: list[Attempt] = []
        for record in chain:
            key = self._registry.key_for(record)
            if key:
                secrets.register_secret(key)
            for attempt_no in range(1, settings.llm_retries + 2):
                started = self._clock()
                try:
                    text, tokens_in, tokens_out, estimated = self._invoke(
                        record, protected, temperature, max_tokens
                    )
                except ModelUnavailableError:
                    raise
                except ProviderError as exc:
                    duration = (self._clock() - started) * 1000.0
                    attempts.append(
                        self._failed(
                            record,
                            attempt_no,
                            exc.kind,
                            str(exc),
                            duration,
                            conversation_id,
                            assistant,
                            request_text,
                        )
                    )
                    if exc.kind not in settings.llm_fallback_on:
                        raise LlmError(
                            f"{record.name} failed ({exc.kind}): {secrets.scrub_text(str(exc))}"
                        ) from exc
                    if attempt_no <= settings.llm_retries:
                        self._sleep(settings.llm_retry_base_s * 2 ** (attempt_no - 1))
                        continue
                    break
                except Exception as exc:  # an adapter bug must not escape as a 500 detail
                    duration = (self._clock() - started) * 1000.0
                    attempts.append(
                        self._failed(
                            record,
                            attempt_no,
                            "server_error",
                            str(exc),
                            duration,
                            conversation_id,
                            assistant,
                            request_text,
                        )
                    )
                    if attempt_no <= settings.llm_retries:
                        self._sleep(settings.llm_retry_base_s * 2 ** (attempt_no - 1))
                        continue
                    break
                else:
                    if self._pii is not None:
                        text = self._pii.restore(text, conversation_id)
                    cost = record.price(tokens_in, tokens_out)
                    duration = (self._clock() - started) * 1000.0
                    attempt = Attempt(
                        model=record.name,
                        provider=record.provider,
                        attempt=attempt_no,
                        status="ok",
                        duration_ms=duration,
                        tokens_in=tokens_in,
                        tokens_out=tokens_out,
                        cost_usd=cost,
                        usage_estimated=estimated,
                    )
                    attempts.append(attempt)
                    self._record(record, attempt, conversation_id, assistant, request_text, text)
                    if self._on_call is not None:
                        # A monitor must never break a model call.
                        with contextlib.suppress(Exception):
                            self._on_call(assistant, cost)
                    return Completion(
                        text=text,
                        model=record.name,
                        provider=record.provider,
                        tokens_in=tokens_in,
                        tokens_out=tokens_out,
                        cost_usd=cost,
                        usage_estimated=estimated,
                        attempts=tuple(attempts),
                    )
        raise GatewayExhaustedError(self._exhausted_message(attempts, skipped), attempts)

    def embed(self, texts: Sequence[str], *, model: str | None = None) -> EmbeddingResult:
        """Embed texts with the configured embedding model, with retries and cost."""
        settings = self._settings()
        name = (model or settings.embedding_model).strip()
        if not name:
            raise UnknownModelError(
                "no embedding model is configured; set embedding_model or use the local embedder"
            )
        record = self._registry.require(name)
        if record.kind != "embedding":
            raise ModelUnavailableError(f"model {name!r} is not an embedding model")
        if not record.enabled:
            raise ModelUnavailableError(f"model {name!r} is disabled")
        key = self._registry.key_for(record)
        if key is None:
            raise ModelUnavailableError(
                f"model {name!r} has no key; set {key_variable(record.provider)}"
            )
        secrets.register_secret(key)
        base_url = record.base_url or DEFAULT_BASE_URLS.get(record.provider, "")
        if not base_url:
            raise ModelUnavailableError(f"model {name!r} needs a base_url")
        client = HttpEmbeddingModel(record.model_id, base_url, key, self._settings().llm_timeout_s)
        attempts: list[Attempt] = []
        for attempt_no in range(1, settings.llm_retries + 2):
            started = self._clock()
            try:
                protected_texts = (
                    [self._pii.protect(text) for text in texts]
                    if self._pii is not None
                    else list(texts)
                )
                vectors, tokens = client.embed(protected_texts)
            except ProviderError as exc:
                duration = (self._clock() - started) * 1000.0
                attempts.append(
                    self._failed(
                        record, attempt_no, exc.kind, str(exc), duration, None, "embeddings", ""
                    )
                )
                if attempt_no <= settings.llm_retries:
                    self._sleep(settings.llm_retry_base_s * 2 ** (attempt_no - 1))
                    continue
                raise GatewayExhaustedError(
                    f"embedding failed: {record.name} ({exc.kind}): {exc}", attempts
                ) from exc
            duration = (self._clock() - started) * 1000.0
            cost = record.price(tokens, 0)
            attempt = Attempt(
                model=record.name,
                provider=record.provider,
                attempt=attempt_no,
                status="ok",
                duration_ms=duration,
                tokens_in=tokens,
                cost_usd=cost,
            )
            attempts.append(attempt)
            self._calls.record(
                model=record.name,
                provider=record.provider,
                status="ok",
                attempt=attempt_no,
                tokens_in=tokens,
                cost_usd=cost,
                duration_ms=duration,
                assistant="embeddings",
                request_text=f"{len(texts)} text(s)",
            )
            return EmbeddingResult(vectors=vectors, model=record.name, tokens=tokens, cost_usd=cost)
        raise GatewayExhaustedError("embedding failed", attempts)

    def _protect(
        self, messages: Sequence[BaseMessage], conversation_id: str | None
    ) -> list[BaseMessage]:
        if self._pii is None:
            return list(messages)
        protected: list[BaseMessage] = []
        for message in messages:
            safe = self._pii.protect(_message_text(message), conversation_id)
            try:
                protected.append(message.model_copy(update={"content": safe}))
            except Exception:  # older message types
                protected.append(type(message)(content=safe))
        return protected

    def _chain(self, requested: str) -> tuple[list[ModelRecord], list[str]]:
        """Return usable models in order, and why any were skipped."""
        skipped: list[str] = []
        try:
            first = self._registry.require(requested)
        except NotFoundError as exc:
            raise UnknownModelError(f"unknown model {requested!r}") from exc
        chain: list[ModelRecord] = []
        for record in [first, *self._fallbacks(requested)]:
            if not record.enabled:
                skipped.append(f"{record.name} is disabled")
                continue
            if self._require_keys and not self._registry.key_for(record):
                skipped.append(f"{record.name} has no key (set {key_variable(record.provider)})")
                continue
            chain.append(record)
        return chain, skipped

    def _fallbacks(self, requested: str) -> list[ModelRecord]:
        records: list[ModelRecord] = []
        seen = {requested}
        for name in self._settings().model_fallbacks:
            if name in seen:
                continue
            seen.add(name)
            record = self._registry.get(name)
            if record is not None:
                records.append(record)
        return records

    def _invoke(
        self,
        record: ModelRecord,
        messages: Sequence[BaseMessage],
        temperature: float,
        max_tokens: int | None,
    ) -> tuple[str, int, int, bool]:
        model = self._model_for(record)
        kwargs: dict[str, Any] = {"temperature": temperature}
        if max_tokens:
            kwargs["max_tokens"] = max_tokens
        response = model.invoke(list(messages), **kwargs)
        text = _message_text(response)
        usage = getattr(response, "usage_metadata", None) or {}
        tokens_in = int(usage.get("input_tokens") or 0)
        tokens_out = int(usage.get("output_tokens") or 0)
        estimated = not (tokens_in or tokens_out)
        if estimated:
            tokens_in = max(1, sum(len(_message_text(m)) for m in messages) // 4)
            tokens_out = max(1, len(text) // 4)
        return text, tokens_in, tokens_out, estimated

    def _model_for(self, record: ModelRecord) -> BaseChatModel:
        if record.name not in self._models:
            self._models[record.name] = self._factory(record)
        return self._models[record.name]

    def _http_model(self, record: ModelRecord) -> BaseChatModel:
        key = self._registry.key_for(record)
        if not key:
            raise ModelUnavailableError(
                f"model {record.name} has no API key; set {key_variable(record.provider)}"
            )
        base_url = record.base_url or DEFAULT_BASE_URLS.get(record.provider, "")
        if not base_url:
            raise ModelUnavailableError(
                f"model {record.name} needs a base_url for provider {record.provider}"
            )
        return HttpChatModel(
            model_id=record.model_id,
            base_url=base_url,
            api_key=key,
            timeout_s=self._settings().llm_timeout_s,
        )

    def _failed(
        self,
        record: ModelRecord,
        attempt_no: int,
        kind: str,
        error: str,
        duration_ms: float,
        conversation_id: str | None,
        assistant: str,
        request_text: str,
    ) -> Attempt:
        safe_error = secrets.scrub_text(error)[:500]
        attempt = Attempt(
            model=record.name,
            provider=record.provider,
            attempt=attempt_no,
            status="failed",
            error_kind=kind,
            error=safe_error,
            duration_ms=duration_ms,
        )
        self._record(record, attempt, conversation_id, assistant, request_text, None)
        return attempt

    def _record(
        self,
        record: ModelRecord,
        attempt: Attempt,
        conversation_id: str | None,
        assistant: str,
        request_text: str,
        response_text: str | None,
    ) -> None:
        self._calls.record(
            model=record.name,
            provider=record.provider,
            status=attempt.status,
            attempt=attempt.attempt,
            error_kind=attempt.error_kind,
            error=attempt.error,
            tokens_in=attempt.tokens_in,
            tokens_out=attempt.tokens_out,
            cost_usd=attempt.cost_usd,
            duration_ms=attempt.duration_ms,
            usage_estimated=attempt.usage_estimated,
            conversation_id=conversation_id,
            assistant=assistant,
            request_text=request_text,
            response_text=response_text,
        )
        if self._recorder is not None:
            self._recorder.record(
                "llm.call",
                status="ok" if attempt.status == "ok" else "error",
                model=record.name,
                provider=record.provider,
                attempt=attempt.attempt,
                tokens_in=attempt.tokens_in,
                tokens_out=attempt.tokens_out,
                cost_usd=attempt.cost_usd,
                duration_ms=attempt.duration_ms,
                error_kind=attempt.error_kind,
                conversation_id=conversation_id,
                assistant=assistant,
            )

    @staticmethod
    def _exhausted_message(attempts: Sequence[Attempt], skipped: Sequence[str]) -> str:
        parts = [
            f"{attempt.model} ({attempt.error_kind or attempt.status}): {attempt.error}"
            for attempt in attempts[-10:]
        ]
        if skipped:
            parts.extend(skipped)
        return "every model attempt failed: " + "; ".join(parts or ["no attempts were made"])
