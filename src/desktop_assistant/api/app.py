"""The request pipeline: guards, routing, idempotency and request-level traces.

The pipeline is deliberately explicit and ordered. Anything that fails becomes the
same JSON error envelope, so a caller never sees a traceback, a stack or a path that
lies outside its workspace.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from desktop_assistant.api.errors import ApiError, error_body, from_exception
from desktop_assistant.api.idempotency import IdempotencyStore, StoredResponse
from desktop_assistant.api.limits import RateLimiter
from desktop_assistant.config import Settings
from desktop_assistant.services import Services

logger = logging.getLogger(__name__)

PUBLIC_PATHS = frozenset({"/", "/api/openapi.json"})
IDEMPOTENT_METHODS = frozenset({"POST", "PUT", "PATCH"})
LOOPBACK_NAMES = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
API_VERSION = "v1"


@dataclass(frozen=True)
class Request:
    """A transport-independent request."""

    method: str
    path: str
    query: Mapping[str, list[str]]
    headers: Mapping[str, str]
    body: bytes = b""
    client: str = "local"

    def header(self, name: str) -> str:
        """Return a header value, case-insensitively."""
        return self.headers.get(name.lower(), "")

    def query_one(self, name: str, default: str | None = None) -> str | None:
        """Return the first value of a query parameter."""
        values = self.query.get(name)
        return values[0] if values else default


@dataclass(frozen=True)
class Response:
    """A transport-independent response."""

    status: int = 200
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def json(
        cls, data: Any, status: int = 200, headers: Mapping[str, str] | None = None
    ) -> Response:
        """Build a JSON response."""
        return cls(
            status,
            json.dumps(data, ensure_ascii=False).encode("utf-8"),
            {"Content-Type": "application/json; charset=utf-8", **(headers or {})},
        )

    @classmethod
    def payload(
        cls,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
        status: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> Response:
        """Build a raw-bytes response."""
        return cls(status, data, {"Content-Type": content_type, **(headers or {})})

    @classmethod
    def empty(cls, status: int = 204, headers: Mapping[str, str] | None = None) -> Response:
        """Build a response with no body."""
        return cls(status, b"", dict(headers or {}))


@dataclass(frozen=True)
class StreamResponse:
    """A response that is written to the client bit by bit.

    ``events`` yields already-encoded chunks (Server-Sent Events). Closing the
    connection closes the iterator, which is how a client stops a running stream.
    """

    status: int
    headers: Mapping[str, str]
    events: Iterator[bytes]


Handler = Callable[[Request, dict[str, str], "Application"], Response | StreamResponse]


class Router:
    """Match method and path to a handler, distinguishing 404 from 405."""

    def __init__(self) -> None:
        """Create an empty router."""
        self._routes: list[tuple[str, tuple[str, ...], Handler]] = []

    def add(self, method: str, pattern: str, handler: Handler) -> None:
        """Register one route; ``{name}`` segments become path parameters."""
        segments = tuple(part for part in pattern.split("/") if part)
        self._routes.append((method.upper(), segments, handler))

    def routes(self) -> list[tuple[str, str]]:
        """Return every registered route as ``(method, path)``."""
        return [(method, "/" + "/".join(pattern)) for method, pattern, _ in self._routes]

    def match(self, method: str, path: str) -> tuple[Handler, dict[str, str]]:
        """Return the handler and path parameters, or raise 404/405."""
        segments = tuple(part for part in path.split("/") if part)
        allowed: set[str] = set()
        for route_method, pattern, handler in self._routes:
            params = _match(pattern, segments)
            if params is None:
                continue
            if route_method == method.upper():
                return handler, params
            allowed.add(route_method)
        if allowed:
            raise ApiError(
                405,
                "method_not_allowed",
                f"{method.upper()} is not allowed on {path}",
                headers={"Allow": ", ".join(sorted(allowed))},
            )
        raise ApiError(404, "not_found", f"no endpoint at {path}")


def _match(pattern: tuple[str, ...], segments: tuple[str, ...]) -> dict[str, str] | None:
    if len(pattern) != len(segments):
        return None
    params: dict[str, str] = {}
    for expected, actual in zip(pattern, segments, strict=False):
        if expected.startswith("{") and expected.endswith("}"):
            params[expected[1:-1]] = actual
        elif expected != actual:
            return None
    return params


@dataclass(frozen=True)
class _IdempotentCall:
    key: str
    digest: str
    cached: StoredResponse | None


class Application:
    """Apply the guards, route the request and record it."""

    def __init__(
        self,
        services: Services,
        settings: Settings,
        router: Router,
        *,
        recorder: Any = None,
        clock: Callable[[], float] | None = None,
        rate_limiter: RateLimiter | None = None,
        runtime: Any = None,
        settings_provider: Callable[[], Settings] | None = None,
    ) -> None:
        """Wire the application to its services, settings and optional recorder."""
        self.services = services
        self._fixed_settings = settings
        self._settings_provider = settings_provider
        self.runtime = runtime
        self.router = router
        self._recorder = recorder
        self._clock = clock or time.monotonic
        self._limiter = rate_limiter
        self._idempotency = IdempotencyStore(services.storage)

    @property
    def settings(self) -> Settings:
        """Return the current settings, so live reload reaches the API."""
        return self._settings_provider() if self._settings_provider else self._fixed_settings

    def handle(self, request: Request) -> Response | StreamResponse:
        """Run one request through the pipeline and never raise."""
        request_id = uuid4().hex[:12]
        started = self._clock()
        try:
            response = self._dispatch(request, request_id)
        except Exception as exc:
            error = from_exception(exc)
            if error.status >= 500 and not isinstance(exc, ApiError):
                logger.exception("request %s failed", request_id)
            response = self._error(error, request_id)
        duration_ms = (self._clock() - started) * 1000.0
        headers = dict(response.headers)
        headers.setdefault("X-Request-Id", request_id)
        headers.setdefault("Cache-Control", "no-store")
        if request.path.startswith("/api/"):
            headers.setdefault("X-API-Version", API_VERSION)
        if self._recorder is not None:
            self._recorder.record(
                "http.request",
                status=str(response.status),
                duration_ms=duration_ms,
                method=request.method,
                route=request.path,
                request_id=request_id,
                client=request.client,
                streaming=isinstance(response, StreamResponse),
            )
        logger.info(
            "%s %s -> %s (%.1f ms) %s",
            request.method,
            request.path,
            response.status,
            duration_ms,
            request_id,
        )
        if isinstance(response, StreamResponse):
            return StreamResponse(response.status, headers, response.events)
        return Response(response.status, response.body, headers)

    def _dispatch(self, request: Request, request_id: str) -> Response | StreamResponse:
        self._check_host(request)
        self._check_origin(request)
        self._check_size(request)
        if request.path not in PUBLIC_PATHS:
            self._check_auth(request)
        self._check_rate(request)
        idempotent = self._idempotent_call(request)
        if idempotent is not None and idempotent.cached is not None:
            cached = idempotent.cached
            return Response(
                cached.status,
                cached.body,
                {**cached.headers, "Idempotent-Replay": "true"},
            )
        # HEAD is GET without a body: the transport drops the body on the way out.
        method = "GET" if request.method == "HEAD" else request.method
        handler, params = self.router.match(method, request.path)
        response = handler(request, params, self)
        if idempotent is not None and response.status < 500:
            self._idempotency.store(
                idempotent.key,
                idempotent.digest,
                response.status,
                response.body,
                dict(response.headers),
            )
        return response

    def _check_host(self, request: Request) -> None:
        host = request.header("host")
        if not host:
            raise ApiError(400, "missing_host", "the Host header is required")
        if _host_name(host) not in LOOPBACK_NAMES:
            raise ApiError(
                403,
                "host_not_allowed",
                "this API only answers to loopback names (127.0.0.1, localhost, ::1)",
            )

    def _check_origin(self, request: Request) -> None:
        origin = request.header("origin")
        if not origin:
            return
        if urlparse(origin).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ApiError(
                403,
                "origin_not_allowed",
                "cross-origin requests are not accepted by this local API",
            )

    def _check_size(self, request: Request) -> None:
        declared = request.header("content-length")
        if declared:
            try:
                size = int(declared)
            except ValueError as exc:
                raise ApiError(
                    400, "invalid_content_length", "Content-Length is not a number"
                ) from exc
            if size > self.settings.max_request_bytes:
                raise ApiError(
                    413,
                    "payload_too_large",
                    f"request body is larger than {self.settings.max_request_bytes} bytes",
                )
        if len(request.body) > self.settings.max_request_bytes:
            raise ApiError(
                413,
                "payload_too_large",
                f"request body is larger than {self.settings.max_request_bytes} bytes",
            )

    def _check_auth(self, request: Request) -> None:
        expected = self.settings.api_token
        if not expected:
            raise ApiError(
                503,
                "not_configured",
                "the API token is not set; export DA_API_TOKEN before starting the server",
            )
        header = request.header("authorization")
        if not header.lower().startswith("bearer "):
            raise ApiError(
                401,
                "unauthorized",
                "send the local API token as 'Authorization: Bearer <token>'",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not hmac.compare_digest(header[7:].strip(), expected):
            raise ApiError(
                401,
                "unauthorized",
                "the API token is not valid",
                headers={"WWW-Authenticate": "Bearer"},
            )

    def _check_rate(self, request: Request) -> None:
        limit = self.settings.rate_limit_per_minute
        if self._limiter is None or self._limiter.limit != limit:
            self._limiter = RateLimiter(limit, clock=self._clock)
        retry_after = self._limiter.check()
        if retry_after is not None:
            raise ApiError(
                429,
                "rate_limited",
                f"more than {limit} requests per minute; retry later",
                headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
            )

    def _idempotent_call(self, request: Request) -> _IdempotentCall | None:
        if request.method not in IDEMPOTENT_METHODS:
            return None
        key = request.header("idempotency-key")
        if not key:
            return None
        if not 1 <= len(key) <= 200:
            raise ApiError(
                400, "invalid_idempotency_key", "Idempotency-Key must be 1-200 characters"
            )
        canonical = json.dumps(
            {
                "method": request.method,
                "path": request.path,
                "query": {name: sorted(values) for name, values in request.query.items()},
            },
            sort_keys=True,
        ).encode("utf-8")
        digest = hashlib.sha256(canonical + b"\n" + request.body).hexdigest()
        return _IdempotentCall(key, digest, self._idempotency.lookup(key, digest))

    @staticmethod
    def _error(error: ApiError, request_id: str) -> Response:
        return Response.json(error_body(error, request_id), error.status, error.headers)


def _host_name(header: str) -> str:
    """Strip the port from a Host header, keeping an IPv6 literal bracketed."""
    if header.startswith("["):
        return header.split("]")[0] + "]"
    return header.rsplit(":", 1)[0] if ":" in header else header
