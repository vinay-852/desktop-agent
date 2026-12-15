"""The HTTP provider adapter, exercised against a local mock server (no internet)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from desktop_assistant.llm import Gateway, GatewayExhaustedError
from desktop_assistant.llm.registry import key_variable
from desktop_assistant.runtime import Runtime
from support.fakes import FakeChatModel
from support.mocks import MockServer


def test_openai_compatible_call_through_the_gateway(
    runtime: Runtime, mock_server: MockServer, monkeypatch
) -> None:
    mock_server.response = {
        "choices": [{"message": {"content": "hello from the mock provider"}}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3},
    }
    monkeypatch.setenv(key_variable("openai"), "sk-test-mock-key")
    runtime.models.add(
        "mock",
        "openai",
        "mock-model",
        base_url=mock_server.url,
        input_price=1.0,
        output_price=2.0,
    )
    runtime.models.set_default("mock")
    settings = replace(runtime.settings_provider(), llm_retries=0, model_fallbacks=[])
    gateway = Gateway(runtime.models, runtime.call_log, lambda: settings)
    from langchain_core.messages import HumanMessage

    result = gateway.chat([HumanMessage(content="hi")])
    assert result.text == "hello from the mock provider"
    assert result.tokens_in == 7 and result.tokens_out == 3
    assert result.cost_usd == pytest.approx(7 / 1_000_000 + 6 / 1_000_000)
    assert result.usage_estimated is False
    assert mock_server.requests and mock_server.requests[0]["path"].endswith("/chat/completions")
    assert mock_server.requests[0]["headers"].get("Authorization") == "Bearer sk-test-mock-key"


def test_provider_error_is_classified_and_exhausted(
    runtime: Runtime, mock_server: MockServer, monkeypatch
) -> None:
    mock_server.status = 429
    mock_server.response = {"error": {"message": "slow down"}}
    monkeypatch.setenv(key_variable("openai"), "sk-test-mock-key")
    runtime.models.add("mock", "openai", "mock-model", base_url=mock_server.url)
    runtime.models.set_default("mock")
    settings = replace(runtime.settings_provider(), llm_retries=1, model_fallbacks=[])
    gateway = Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        sleep=lambda _seconds: None,
    )
    from langchain_core.messages import HumanMessage

    with pytest.raises(GatewayExhaustedError) as caught:
        gateway.chat([HumanMessage(content="hi")])
    assert {attempt.error_kind for attempt in caught.value.attempts} == {"rate_limit"}
    assert len(caught.value.attempts) == 2


def test_gateway_uses_a_fake_factory_without_http(runtime: Runtime) -> None:
    runtime.models.add("fake", "openai", "fake-model")
    runtime.models.set_default("fake")
    settings = replace(runtime.settings_provider(), llm_retries=0, model_fallbacks=[])
    gateway = Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        model_factory=lambda record: FakeChatModel(responses=["scripted"]),
        require_keys=False,
    )
    from langchain_core.messages import HumanMessage

    assert gateway.chat([HumanMessage(content="hi")]).text == "scripted"
