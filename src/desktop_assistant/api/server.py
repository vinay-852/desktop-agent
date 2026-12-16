"""The HTTP transport: a threaded loopback server around :class:`Application`."""

from __future__ import annotations

import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from desktop_assistant.api.app import Application, Request, StreamResponse

logger = logging.getLogger(__name__)


class _Handler(BaseHTTPRequestHandler):
    """Translate one HTTP request into an API request and write the response."""

    protocol_version = "HTTP/1.1"
    server_version = "DesktopAssistant"

    def _serve(self) -> None:
        application: Application = self.server.application  # type: ignore[attr-defined]
        parsed = urlparse(self.path)
        if self.headers.get("Transfer-Encoding"):
            self._reject(400, "Transfer-Encoding is not supported")
            return
        lengths = {value.strip() for value in (self.headers.get_all("Content-Length") or [])}
        if len(lengths) > 1:
            self._reject(400, "conflicting Content-Length headers")
            return
        declared_raw = next(iter(lengths), "")
        if declared_raw and not declared_raw.isdigit():
            self._reject(400, "Content-Length must be a non-negative integer")
            return
        declared = int(declared_raw) if declared_raw else 0
        too_large = declared > application.settings.max_request_bytes
        body = b"" if too_large else self.rfile.read(declared)
        request = Request(
            method="GET" if self.command == "HEAD" else self.command,
            path=parsed.path,
            query=parse_qs(parsed.query, keep_blank_values=True),
            headers={name.lower(): value for name, value in self.headers.items()},
            body=body,
            client=self.client_address[0],
        )
        response = application.handle(request)
        if isinstance(response, StreamResponse):
            self._stream(response)
            return
        payload = b"" if self.command == "HEAD" else response.body
        self.send_response(response.status)
        for name, value in response.headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        if too_large:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    def _reject(self, status: int, message: str) -> None:
        """Answer a malformed request and close the connection."""
        body = message.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _stream(self, response: StreamResponse) -> None:
        """Write a streaming response until the client or the stream stops."""
        self.send_response(response.status)
        for name, value in response.headers.items():
            self.send_header(name, value)
        # No Content-Length: the body ends when the connection closes.
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            for chunk in response.events:
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            close = getattr(response.events, "close", None)
            if close is not None:
                close()

    do_GET = _serve
    do_POST = _serve
    do_PATCH = _serve
    do_PUT = _serve
    do_DELETE = _serve
    do_HEAD = _serve

    def log_message(self, format: str, *args: Any) -> None:
        """Route access logs through the application logger, not stderr."""
        logger.debug("%s - %s", self.client_address[0], format % args)


class ApiServer:
    """A loopback HTTP server that can run in a background thread or in the foreground."""

    def __init__(self, application: Application, host: str, port: int) -> None:
        """Bind the socket; call :meth:`start` or :meth:`serve_forever` to accept."""
        self._httpd = ThreadingHTTPServer((host, port), _Handler)
        self._httpd.daemon_threads = True
        self._httpd.application = application  # type: ignore[attr-defined]
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        """Return the base URL the server is listening on."""
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> ApiServer:
        """Serve in a daemon thread and return the server."""
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="api-server", daemon=True
        )
        self._thread.start()
        return self

    def serve_forever(self) -> None:
        """Serve in the calling thread until :meth:`stop`."""
        self._httpd.serve_forever()

    def stop(self) -> None:
        """Stop accepting, close the socket and join the serving thread."""
        self._httpd.shutdown()
        self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def __enter__(self) -> ApiServer:
        return self.start()

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.stop()
