"""One error shape for the whole API, and the mapping from domain errors to it."""

from __future__ import annotations

from typing import Any

from desktop_assistant.errors import (
    AccessError,
    AssistantError,
    ConflictError,
    MergeConflictError,
    NotFoundError,
    StorageError,
    ValidationError,
)
from desktop_assistant.llm.gateway import (
    GatewayExhaustedError,
    LlmError,
    ModelUnavailableError,
    UnknownModelError,
)


class ApiError(Exception):
    """An error that already knows its HTTP status and machine-readable code."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Carry the status, code, safe message and optional details."""
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}
        self.headers = headers or {}
        super().__init__(message)


def from_exception(exc: Exception) -> ApiError:
    """Translate a domain error into the API error shape, never leaking internals."""
    if isinstance(exc, ApiError):
        return exc
    if isinstance(exc, GatewayExhaustedError):
        return ApiError(
            502,
            "llm_exhausted",
            str(exc),
            details={"attempts": [attempt.to_dict() for attempt in exc.attempts]},
        )
    if isinstance(exc, UnknownModelError):
        return ApiError(400, "unknown_model", str(exc))
    if isinstance(exc, ModelUnavailableError):
        return ApiError(409, "model_unavailable", str(exc))
    if isinstance(exc, LlmError):
        return ApiError(502, "llm_error", str(exc))
    if isinstance(exc, MergeConflictError):
        return ApiError(
            409,
            "merge_conflict",
            str(exc),
            details={"merged_text": exc.merged_text, "conflicts": exc.conflicts},
        )
    if isinstance(exc, ConflictError):
        return ApiError(
            409,
            "version_conflict",
            str(exc),
            details={"expected_version": exc.expected, "current_version": exc.actual},
        )
    if isinstance(exc, NotFoundError):
        return ApiError(404, "not_found", str(exc))
    if isinstance(exc, AccessError):
        return ApiError(403, "path_not_allowed", str(exc))
    if isinstance(exc, ValidationError):
        return ApiError(
            400, "invalid_request", str(exc), details={"field": exc.field} if exc.field else {}
        )
    if isinstance(exc, StorageError):
        return ApiError(400, "storage_rejected", str(exc))
    if isinstance(exc, AssistantError):
        return ApiError(500, "assistant_error", str(exc))
    return ApiError(500, "internal_error", "the assistant could not complete the request")


def error_body(error: ApiError, request_id: str) -> dict[str, Any]:
    """Build the JSON envelope used for every failure."""
    payload: dict[str, Any] = {
        "error": {
            "code": error.code,
            "message": error.message,
            "request_id": request_id,
        }
    }
    if error.details:
        payload["error"]["details"] = error.details
    return payload
