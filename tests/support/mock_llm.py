"""A loopback, prompt-aware mock of an OpenAI-compatible model provider.

It records every request (path, headers, body) and answers by looking at the system
prompt, so the real HTTP adapter, gateway, assistants and workflows can be exercised
end to end without a live model or the internet.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def answer_for(system: str, human: str) -> str:
    """Return the scripted answer for a prompt."""
    if "action items" in system:
        return json.dumps(
            {
                "actions": [
                    {"owner": "Ada", "action": "Send the draft", "due": ""},
                ]
            }
        )
    if "decisions" in system:
        return json.dumps({"decisions": [{"decision": "Ship Friday", "owner": "Omar"}]})
    if "Critique this presentation" in system:
        return json.dumps({"score": 9, "issues": []})
    if "slides" in system:
        return json.dumps(
            {
                "title": "Quarterly review",
                "slides": [
                    {
                        "title": "Overview",
                        "bullets": ["A good quarter"],
                        "chart": {"labels": ["Q1", "Q2"], "values": [10, 14]},
                    }
                ],
            }
        )
    if "Analyse this email" in system:
        return json.dumps({"intent": "meeting request", "urgency": "normal"})
    if "Draft a reply" in system:
        return "Thanks, Tuesday works for me."
    if "Critique this reply" in system:
        return json.dumps({"score": 9, "issues": []})
    if "answer only from the passages" in system.lower():
        return "Contact [EMAIL_1] about the van [1]."
    if "local desktop assistant" in system.lower():
        return json.dumps({"reply": "Hello from the mock provider."})
    if "personal assistant" in system.lower():
        return json.dumps({"reply": "Noted."})
    return "ok"


class MockLLM:
    """A threaded loopback server that records requests and scripts answers."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _handler_for(self))
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="mock-llm", daemon=True
        )

    @property
    def url(self) -> str:
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> MockLLM:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=5)

    def record(self, path: str, headers: dict[str, str], body: str) -> None:
        with self._lock:
            self.requests.append({"path": path, "headers": headers, "body": body})

    @property
    def bodies(self) -> str:
        """All request bodies joined, for leak checks."""
        return "\n".join(request["body"] for request in self.requests)


def _handler_for(server: MockLLM) -> type[BaseHTTPRequestHandler]:
    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8", "replace")
            server.record(self.path, dict(self.headers.items()), raw)
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = {}
            system = ""
            messages = payload.get("messages") or []
            if messages:
                system = str(messages[0].get("content", ""))
            human = str(messages[-1].get("content", "")) if messages else ""
            text = answer_for(system, human)
            body = json.dumps(
                {
                    "choices": [{"message": {"content": text}}],
                    "usage": {"prompt_tokens": 40, "completion_tokens": 10},
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:
            """Keep the access log out of test output."""

    return _Handler
