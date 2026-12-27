"""Model registry, default-model checks, costs and the assistant endpoints."""

from __future__ import annotations

import json
from dataclasses import replace

from desktop_assistant.api.app import Application
from desktop_assistant.api.routes import build_router
from desktop_assistant.assistants import build_assistants
from desktop_assistant.llm import Gateway
from desktop_assistant.llm.registry import key_variable
from desktop_assistant.runtime import Runtime
from support.api import api_call, as_json
from support.fakes import FakeChatModel


def fake_app(
    runtime: Runtime,
    responses: list[str],
    *,
    errors: list[str | None] | None = None,
    retries: int = 0,
    usage: tuple[int, int] = (10, 5),
) -> Application:
    settings = replace(
        runtime.settings_provider(),
        default_model="primary",
        llm_retries=retries,
        model_fallbacks=[],
    )
    if runtime.models.get("primary") is None:
        runtime.models.add("primary", "openai", "fake-primary", input_price=1.0, output_price=2.0)
    runtime.models.set_default("primary")
    fake = FakeChatModel(
        responses=responses,
        error_kinds=errors or [],
        usage_in=usage[0],
        usage_out=usage[1],
    )
    gateway = Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        model_factory=lambda record: fake,
        sleep=lambda _seconds: None,
        require_keys=False,
    )
    runtime.gateway = gateway
    runtime.assistants = build_assistants(gateway, runtime.services, lambda: settings)
    return Application(
        runtime.services,
        settings,
        build_router(runtime.services, settings),
        recorder=runtime.recorder,
        runtime=runtime,
        settings_provider=lambda: settings,
    )


def test_model_registry_endpoints(app: Application) -> None:
    listing = as_json(api_call(app, "GET", "/api/v1/models"))
    assert listing == {"items": [], "default": "", "fallbacks": []}

    created = api_call(
        app,
        "POST",
        "/api/v1/models",
        body={
            "name": "primary",
            "provider": "openai",
            "model_id": "gpt-test",
            "input_price": 1.5,
            "output_price": 3.0,
            "strength": 4,
        },
    )
    assert created.status == 201
    model = as_json(created)
    assert model["name"] == "primary"
    assert model["key_configured"] is False
    assert model["input_price"] == 1.5

    duplicate = api_call(
        app,
        "POST",
        "/api/v1/models",
        body={"name": "primary", "provider": "openai", "model_id": "x"},
    )
    assert duplicate.status == 400

    patched = api_call(
        app, "PATCH", "/api/v1/models/primary", body={"output_price": 4.0, "enabled": False}
    )
    assert patched.status == 200
    assert as_json(patched)["output_price"] == 4.0
    assert as_json(patched)["enabled"] is False


def test_providers_report_key_status(app: Application, monkeypatch) -> None:
    api_call(
        app,
        "POST",
        "/api/v1/models",
        body={"name": "primary", "provider": "openai", "model_id": "x"},
    )
    monkeypatch.delenv(key_variable("openai"), raising=False)
    monkeypatch.delenv("DA_LLM_API_KEY", raising=False)
    providers = as_json(api_call(app, "GET", "/api/v1/providers"))["items"]
    assert providers[0]["provider"] == "openai"
    assert providers[0]["key_configured"] is False

    monkeypatch.setenv(key_variable("openai"), "sk-test-provider-key")
    providers = as_json(api_call(app, "GET", "/api/v1/providers"))["items"]
    assert providers[0]["key_configured"] is True


def test_default_model_requires_a_usable_model(app: Application, monkeypatch) -> None:
    api_call(
        app,
        "POST",
        "/api/v1/models",
        body={"name": "primary", "provider": "openai", "model_id": "x"},
    )
    monkeypatch.delenv(key_variable("openai"), raising=False)
    monkeypatch.delenv("DA_LLM_API_KEY", raising=False)
    no_key = api_call(app, "POST", "/api/v1/default-model", body={"model": "primary"})
    assert no_key.status == 409
    assert as_json(no_key)["error"]["code"] == "model_unavailable"

    monkeypatch.setenv(key_variable("openai"), "sk-test-provider-key")
    api_call(app, "PATCH", "/api/v1/models/primary", body={"enabled": False})
    disabled = api_call(app, "POST", "/api/v1/default-model", body={"model": "primary"})
    assert disabled.status == 409
    assert as_json(disabled)["error"]["code"] == "model_disabled"

    assert api_call(app, "POST", "/api/v1/default-model", body={"model": "nope"}).status == 404


def test_default_model_warns_before_a_costlier_choice(app: Application, monkeypatch) -> None:
    monkeypatch.setenv(key_variable("openai"), "sk-test-provider-key")
    for name, strength, price in (("primary", 2, 1.0), ("strong", 5, 20.0)):
        api_call(
            app,
            "POST",
            "/api/v1/models",
            body={
                "name": name,
                "provider": "openai",
                "model_id": f"fake-{name}",
                "strength": strength,
                "output_price": price,
            },
        )
    assert api_call(app, "POST", "/api/v1/default-model", body={"model": "primary"}).status == 200

    warned = api_call(app, "POST", "/api/v1/default-model", body={"model": "strong"})
    assert warned.status == 409
    error = as_json(warned)["error"]
    assert error["code"] == "confirmation_required"
    assert len(error["details"]["warnings"]) == 2

    confirmed = api_call(
        app,
        "POST",
        "/api/v1/default-model",
        body={"model": "strong", "confirm": True},
    )
    assert confirmed.status == 200
    assert as_json(confirmed)["warnings"]
    listing = as_json(api_call(app, "GET", "/api/v1/models"))
    assert listing["default"] == "strong"


def test_assistant_chat_persists_and_costs(runtime: Runtime) -> None:
    app = fake_app(runtime, ['{"reply": "Hello Diego"}'])
    reply = api_call(app, "POST", "/api/v1/assistants/chat/messages", body={"message": "hi"})
    assert reply.status == 200
    payload = as_json(reply)
    assert payload["reply"] == "Hello Diego"
    assert payload["usage"]["tokens_in"] == 10
    assert payload["usage"]["cost_usd"] > 0

    conversation = as_json(
        api_call(app, "GET", f"/api/v1/conversations/{payload['conversation_id']}")
    )
    assert [message["role"] for message in conversation["messages"]] == [
        "user",
        "assistant",
    ]

    costs = as_json(api_call(app, "GET", "/api/v1/costs"))
    assert costs["calls"] == 1
    assert costs["cost_usd"] > 0
    calls = as_json(api_call(app, "GET", "/api/v1/llm/calls"))
    assert calls["items"][0]["model"] == "primary"


def test_assistant_tool_call_uses_the_calendar_service(runtime: Runtime) -> None:
    app = fake_app(
        runtime,
        [
            json.dumps(
                {
                    "action": "create_event",
                    "args": {
                        "title": "Dentist",
                        "starts_at": "2026-12-18T09:00:00Z",
                    },
                }
            ),
            json.dumps({"reply": "Booked."}),
        ],
    )
    reply = as_json(
        api_call(
            app,
            "POST",
            "/api/v1/assistants/calendar/messages",
            body={"message": "book the dentist"},
        )
    )
    assert reply["tools_used"] == ["create_event"]
    # A write asks first; approving it is what creates the event.
    pending = as_json(api_call(app, "GET", "/api/v1/approvals"))
    assert pending["count"] >= 1
    approval_id = pending["items"][0]["id"]
    api_call(app, "POST", f"/api/v1/approvals/{approval_id}/approve")
    events = as_json(
        api_call(app, "GET", "/api/v1/calendar?start=2026-12-18T00:00:00Z&end=2026-12-19T00:00:00Z")
    )
    assert [item["title"] for item in events["items"]] == ["Dentist"]


def test_exhausted_gateway_is_a_clear_api_error(runtime: Runtime) -> None:
    app = fake_app(
        runtime,
        [],
        errors=["timeout", "timeout", "timeout"],
        retries=2,
    )
    response = api_call(app, "POST", "/api/v1/assistants/chat/messages", body={"message": "hi"})
    assert response.status == 502
    error = as_json(response)["error"]
    assert error["code"] == "llm_exhausted"
    assert len(error["details"]["attempts"]) == 3


def test_assistant_validation(app: Application) -> None:
    assert (
        api_call(app, "POST", "/api/v1/assistants/nope/messages", body={"message": "hi"}).status
        == 404
    )
    assert api_call(app, "POST", "/api/v1/assistants/chat/messages", body={}).status == 400
    assert (
        api_call(
            app,
            "POST",
            "/api/v1/assistants/chat/messages",
            body={"message": "hi", "extra": 1},
        ).status
        == 400
    )


def test_keys_never_appear_in_responses_or_logs(runtime: Runtime, monkeypatch, data_dir) -> None:
    key = "sk-test-never-print-this-key-123456"
    monkeypatch.setenv(key_variable("openai"), key)
    app = fake_app(runtime, ['{"reply": "hi"}'])
    bodies = [
        api_call(app, "GET", "/api/v1/models").body,
        api_call(app, "GET", "/api/v1/providers").body,
        api_call(app, "GET", "/api/v1/costs").body,
        api_call(app, "GET", "/api/v1/llm/calls").body,
        api_call(app, "POST", "/api/v1/assistants/chat/messages", body={"message": "hi"}).body,
    ]
    assert all(key.encode() not in body for body in bodies)
    run_dir = runtime.recorder.run_dir
    if run_dir is not None:
        for path in run_dir.glob("*"):
            assert key not in path.read_text(encoding="utf-8", errors="ignore")
