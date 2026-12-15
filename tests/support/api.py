"""An in-process HTTP client for the API tests: no sockets, no network."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

from desktop_assistant.api.app import Application, Request, Response

DEFAULT_TOKEN = "test-token-not-real"


def api_call(
    app: Application,
    method: str,
    path: str,
    *,
    body: Any = None,
    token: str | None = DEFAULT_TOKEN,
    headers: dict[str, str] | None = None,
    host: str = "127.0.0.1:8765",
    raw: bytes | None = None,
) -> Response:
    """Call the application directly, as the transport would."""
    parsed = urlsplit(path)
    request_headers: dict[str, str] = {"host": host}
    if token is not None:
        request_headers["authorization"] = f"Bearer {token}"
    if raw is not None:
        payload = raw
    elif body is None:
        payload = b""
    else:
        payload = json.dumps(body).encode("utf-8")
        request_headers["content-type"] = "application/json"
    request_headers.update({name.lower(): value for name, value in (headers or {}).items()})
    return app.handle(
        Request(
            method=method,
            path=parsed.path,
            query=parse_qs(parsed.query, keep_blank_values=True),
            headers=request_headers,
            body=payload,
        )
    )


def as_json(response: Response) -> Any:
    """Decode a JSON response body."""
    return json.loads(response.body.decode("utf-8"))
