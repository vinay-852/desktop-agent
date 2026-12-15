"""Test doubles: a deterministic clock and a recording loopback HTTP server.

The mock server exists so ``test_no_network`` can prove that the CLI never opens a
connection: it is a plain ``http.server.ThreadingHTTPServer`` bound to the loopback
interface, it records every request it receives, and the test asserts that the
recorded list stays empty.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

#: Body returned by the mock server; shaped like an OpenAI-compatible response.
CANNED_RESPONSE: dict[str, Any] = {"id": "mock-completion", "choices": []}


class FakeClock:
    """A deterministic clock that only moves when the test advances it.

    The instance is callable, so it can be passed wherever a ``clock`` callable is
    accepted (``Recorder``, ``Span``) instead of sleeping.
    """

    def __init__(self, start: float = 1_000.0) -> None:
        self._now = float(start)
        self._lock = threading.Lock()

    def __call__(self) -> float:
        """Return the current reading."""
        with self._lock:
            return self._now

    def advance(self, seconds: float) -> float:
        """Move the clock forward by ``seconds`` and return the new reading."""
        with self._lock:
            self._now += float(seconds)
            return self._now


class MockServer:
    """Loopback HTTP server that records every request and answers with canned JSON."""

    def __init__(self, response: dict[str, Any] | None = None, status: int = 200) -> None:
        self.response = response if response is not None else CANNED_RESPONSE
        self.status = status
        self.requests: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _handler_for(self))
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="mock-server", daemon=True
        )

    @property
    def url(self) -> str:
        """Return the base URL of the running server."""
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> MockServer:
        """Serve in a background thread and return the server."""
        self._thread.start()
        return self

    def stop(self) -> None:
        """Stop serving and release the listening socket."""
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=5.0)

    def record(self, method: str, path: str, headers: dict[str, str]) -> None:
        """Append one received request to the hit list."""
        with self._lock:
            self.requests.append({"method": method, "path": path, "headers": headers})


def _handler_for(server: MockServer) -> type[BaseHTTPRequestHandler]:
    """Return a request handler class bound to ``server``."""

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._respond()

        def do_POST(self) -> None:
            self._respond()

        def _respond(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            server.record(self.command, self.path, dict(self.headers.items()))
            body = json.dumps(server.response).encode("utf-8")
            self.send_response(server.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: Any) -> None:
            """Keep the default stderr access log out of the test output."""

    return _Handler


@pytest.fixture
def mock_server() -> Iterator[MockServer]:
    """Start a recording mock server and shut it down after the test."""
    server = MockServer().start()
    try:
        yield server
    finally:
        server.stop()
