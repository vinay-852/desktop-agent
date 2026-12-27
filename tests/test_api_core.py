"""API guards, documentation, versioning and request traces."""

from __future__ import annotations

import json
from dataclasses import replace
from http.client import HTTPConnection

import pytest

from desktop_assistant.api.app import Application
from desktop_assistant.api.routes import build_router
from desktop_assistant.api.server import ApiServer
from desktop_assistant.observability import get_recorder
from desktop_assistant.services import Services
from support.api import DEFAULT_TOKEN, api_call, as_json


def test_health_requires_a_token(app: Application) -> None:
    response = api_call(app, "GET", "/api/v1/health", token=None)
    assert response.status == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    body = as_json(response)
    assert body["error"]["code"] == "unauthorized"
    assert body["error"]["request_id"]


def test_wrong_token_is_refused(app: Application) -> None:
    response = api_call(app, "GET", "/api/v1/health", token="wrong")
    assert response.status == 401
    assert as_json(response)["error"]["code"] == "unauthorized"


def test_missing_configuration_is_reported(services: Services, api_settings) -> None:
    unconfigured = replace(api_settings, api_token=None)
    app = Application(services, unconfigured, build_router(services, unconfigured))
    response = api_call(app, "GET", "/api/v1/health", token=None)
    assert response.status == 503
    assert as_json(response)["error"]["code"] == "not_configured"


def test_non_loopback_host_is_refused(app: Application) -> None:
    response = api_call(app, "GET", "/api/v1/health", host="assistant.example.com")
    assert response.status == 403
    assert as_json(response)["error"]["code"] == "host_not_allowed"


def test_cross_origin_request_is_refused(app: Application) -> None:
    response = api_call(app, "GET", "/api/v1/health", headers={"origin": "https://evil.example"})
    assert response.status == 403
    assert as_json(response)["error"]["code"] == "origin_not_allowed"


def test_same_origin_request_is_allowed(app: Application) -> None:
    response = api_call(app, "GET", "/api/v1/health", headers={"origin": "http://127.0.0.1:8765"})
    assert response.status == 200


def test_docs_are_public_but_carry_no_data(app: Application) -> None:
    page = api_call(app, "GET", "/", token=None)
    assert page.status == 200
    assert page.headers["Content-Type"].startswith("text/html")
    assert b"Local Desktop Assistant API" in page.body

    spec = api_call(app, "GET", "/api/openapi.json", token=None)
    assert spec.status == 200
    document = as_json(spec)
    assert document["openapi"].startswith("3.1")
    assert "/api/v1/tasks" in document["paths"]


def test_unknown_path_and_wrong_method(app: Application) -> None:
    missing = api_call(app, "GET", "/api/v1/nope")
    assert missing.status == 404
    assert as_json(missing)["error"]["code"] == "not_found"

    wrong = api_call(app, "PUT", "/api/v1/tasks/tsk_x")
    assert wrong.status == 405
    assert "PATCH" in wrong.headers["Allow"]


def test_unknown_version_is_not_found(app: Application) -> None:
    response = api_call(app, "GET", "/api/v2/tasks")
    assert response.status == 404


def test_every_response_carries_request_and_version_headers(app: Application) -> None:
    response = api_call(app, "GET", "/api/v1/health")
    assert response.status == 200
    assert response.headers["X-Request-Id"]
    assert response.headers["X-API-Version"] == "v1"
    assert response.headers["Cache-Control"] == "no-store"


def test_health_reports_versions(app: Application) -> None:
    body = as_json(api_call(app, "GET", "/api/v1/health"))
    assert body["status"] == "ok"
    assert body["api_version"] == "v1"
    assert body["schema_version"] == 11
    assert body["versions"] == [{"name": "v1", "status": "current"}]


def test_requests_are_recorded_with_duration(app: Application) -> None:
    api_call(app, "GET", "/api/v1/health")
    recorder = get_recorder()
    assert recorder.run_dir is not None
    events = [
        json.loads(line)
        for line in (recorder.run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    recorded = [event for event in events if event["name"] == "http.request"]
    assert recorded, events
    assert recorded[-1]["attrs"]["method"] == "GET"
    assert recorded[-1]["status"] == "200"
    assert recorded[-1]["duration_ms"] is not None


def test_the_transport_serves_over_loopback(app: Application) -> None:
    server = ApiServer(app, "127.0.0.1", 0).start()
    try:
        host, port = server.url.removeprefix("http://").split(":")
        connection = HTTPConnection(host, int(port), timeout=5)
        connection.request(
            "GET",
            "/api/v1/health",
            headers={"Authorization": f"Bearer {DEFAULT_TOKEN}", "Host": f"127.0.0.1:{port}"},
        )
        response = connection.getresponse()
        payload = json.loads(response.read())
        connection.close()
        assert response.status == 200
        assert payload["status"] == "ok"
        assert response.getheader("X-Request-Id")
    finally:
        server.stop()


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_head_is_served_like_get_without_a_body(app: Application, method: str) -> None:
    response = api_call(app, method, "/api/v1/health")
    assert response.status == 200
