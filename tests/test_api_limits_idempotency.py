"""Idempotent retries and the request limits."""

from __future__ import annotations

from dataclasses import replace

from desktop_assistant.api.app import Application
from desktop_assistant.api.routes import build_router
from desktop_assistant.services import Services
from support.api import api_call, as_json


def test_same_key_and_body_replays_the_response(app: Application, services: Services) -> None:
    body = {"title": "Imported event"}
    first = api_call(
        app, "POST", "/api/v1/tasks", body=body, headers={"idempotency-key": "import-1"}
    )
    second = api_call(
        app, "POST", "/api/v1/tasks", body=body, headers={"idempotency-key": "import-1"}
    )
    assert first.status == 201 and second.status == 201
    assert as_json(first) == as_json(second)
    assert second.headers["Idempotent-Replay"] == "true"
    assert services.tasks.list(limit=200) != []
    assert len(services.tasks.list(limit=200)) == 1


def test_same_key_with_a_different_body_is_refused(app: Application) -> None:
    api_call(app, "POST", "/api/v1/tasks", body={"title": "one"}, headers={"idempotency-key": "k"})
    clash = api_call(
        app, "POST", "/api/v1/tasks", body={"title": "two"}, headers={"idempotency-key": "k"}
    )
    assert clash.status == 409
    assert as_json(clash)["error"]["code"] == "idempotency_key_reused"


def test_idempotency_key_must_be_reasonable(app: Application) -> None:
    response = api_call(
        app, "POST", "/api/v1/tasks", body={"title": "x"}, headers={"idempotency-key": "x" * 201}
    )
    assert response.status == 400
    assert as_json(response)["error"]["code"] == "invalid_idempotency_key"


def test_oversized_body_is_refused(services: Services, api_settings) -> None:
    settings = replace(api_settings, max_request_bytes=2048)
    app = Application(services, settings, build_router(services, settings))
    response = api_call(app, "POST", "/api/v1/tasks", body={"title": "x" * 4000})
    assert response.status == 413
    assert as_json(response)["error"]["code"] == "payload_too_large"


def test_declared_content_length_is_enforced(services: Services, api_settings) -> None:
    settings = replace(api_settings, max_request_bytes=1024)
    app = Application(services, settings, build_router(services, settings))
    response = api_call(
        app,
        "POST",
        "/api/v1/tasks",
        body={"title": "small"},
        headers={"content-length": "999999"},
    )
    assert response.status == 413


def test_rate_limit_returns_retry_after(services: Services, api_settings) -> None:
    settings = replace(api_settings, rate_limit_per_minute=2)
    app = Application(services, settings, build_router(services, settings))
    assert api_call(app, "GET", "/api/v1/health").status == 200
    assert api_call(app, "GET", "/api/v1/health").status == 200
    limited = api_call(app, "GET", "/api/v1/health")
    assert limited.status == 429
    assert int(limited.headers["Retry-After"]) >= 1
    assert as_json(limited)["error"]["code"] == "rate_limited"


def test_rate_limit_counts_each_request(services: Services, api_settings) -> None:
    settings = replace(api_settings, rate_limit_per_minute=50)
    app = Application(services, settings, build_router(services, settings))
    statuses = [api_call(app, "GET", "/api/v1/health").status for _ in range(50)]
    assert statuses == [200] * 50
    assert api_call(app, "GET", "/api/v1/health").status == 429
