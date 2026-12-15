"""The model gateway: registry, provider adapter, call log and pricing."""

from __future__ import annotations

from desktop_assistant.llm.calls import CallLog, CallRecord
from desktop_assistant.llm.gateway import (
    Attempt,
    Completion,
    EmbeddingResult,
    Gateway,
    GatewayExhaustedError,
    LlmError,
    ModelUnavailableError,
    UnknownModelError,
)
from desktop_assistant.llm.providers import HttpChatModel, HttpEmbeddingModel, ProviderError
from desktop_assistant.llm.registry import ModelRecord, ModelRegistry, key_variable

__all__ = [
    "Attempt",
    "CallLog",
    "CallRecord",
    "Completion",
    "EmbeddingResult",
    "Gateway",
    "GatewayExhaustedError",
    "HttpChatModel",
    "HttpEmbeddingModel",
    "LlmError",
    "ModelRecord",
    "ModelRegistry",
    "ModelUnavailableError",
    "ProviderError",
    "UnknownModelError",
    "key_variable",
]
