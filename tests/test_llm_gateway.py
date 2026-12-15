"""Gateway behaviour: retries, fallback order, exhaustion and cost accounting."""

from __future__ import annotations

from dataclasses import replace

import pytest
from langchain_core.messages import HumanMessage

from desktop_assistant.llm import (
    Gateway,
    GatewayExhaustedError,
    LlmError,
    ModelUnavailableError,
    UnknownModelError,
)
from desktop_assistant.llm.registry import key_variable
from desktop_assistant.runtime import Runtime
from support.fakes import FakeChatModel


def add_models(runtime: Runtime, names: list[str], price: float = 1.0) -> None:
    for name in names:
        runtime.models.add(
            name,
            "openai",
            f"fake-{name}",
            input_price=price,
            output_price=price * 2,
            strength=3,
        )


def gateway(
    runtime: Runtime,
    *,
    responses: dict[str, list[str]] | None = None,
    errors: dict[str, list[str | None]] | None = None,
    usage: tuple[int, int] = (0, 0),
    retries: int = 2,
    fallbacks: list[str] | None = None,
    default: str | None = None,
    require_keys: bool = False,
) -> Gateway:
    settings = replace(
        runtime.settings_provider(),
        llm_retries=retries,
        llm_retry_base_s=0.0,
        model_fallbacks=fallbacks or [],
        default_model=default or "",
    )
    if default and runtime.models.get(default) is not None:
        runtime.models.set_default(default)

    def factory(record):
        return FakeChatModel(
            responses=(responses or {}).get(record.name, ["ok"]),
            error_kinds=(errors or {}).get(record.name, []),
            usage_in=usage[0],
            usage_out=usage[1],
        )

    return Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        model_factory=factory,
        sleep=lambda _seconds: None,
        require_keys=require_keys,
    )


def ask(gateway_instance: Gateway, text: str = "hello"):
    return gateway_instance.chat([HumanMessage(content=text)])


def test_successful_call_records_tokens_and_cost(runtime: Runtime) -> None:
    add_models(runtime, ["primary"], price=1.0)
    result = ask(gateway(runtime, usage=(1000, 500), default="primary"))
    assert result.text == "ok"
    assert result.model == "primary"
    assert result.tokens_in == 1000 and result.tokens_out == 500
    # 1000 input at $1/M + 500 output at $2/M
    assert result.cost_usd == pytest.approx(0.002)
    totals = runtime.call_log.totals()
    assert totals["calls"] == 1
    assert totals["cost_usd"] == pytest.approx(0.002)
    assert totals["by_model"][0]["model"] == "primary"


def test_usage_is_estimated_when_the_provider_omits_it(runtime: Runtime) -> None:
    add_models(runtime, ["primary"], price=0.0)
    result = ask(gateway(runtime, default="primary"))
    assert result.usage_estimated is True
    assert result.tokens_in >= 1 and result.tokens_out >= 1


def test_retry_then_success(runtime: Runtime) -> None:
    add_models(runtime, ["primary"])
    result = ask(
        gateway(
            runtime,
            default="primary",
            errors={"primary": ["timeout", "rate_limit", None]},
            responses={"primary": ["third time"]},
        )
    )
    assert result.text == "third time"
    assert [attempt.status for attempt in result.attempts] == ["failed", "failed", "ok"]
    calls = runtime.call_log.list()
    assert [call.status for call in calls] == ["ok", "failed", "failed"]


def test_fallback_to_the_next_model(runtime: Runtime) -> None:
    add_models(runtime, ["primary", "backup"])
    result = ask(
        gateway(
            runtime,
            default="primary",
            fallbacks=["backup"],
            errors={"primary": ["timeout", "timeout", "timeout"]},
            responses={"backup": ["from backup"]},
        )
    )
    assert result.model == "backup"
    assert result.text == "from backup"
    assert result.attempts[-1].model == "backup"


def test_fallback_order_is_the_configured_order(runtime: Runtime) -> None:
    add_models(runtime, ["primary", "second", "third"])
    result = ask(
        gateway(
            runtime,
            default="primary",
            fallbacks=["third", "second"],
            errors={"primary": ["timeout"] * 3, "third": ["timeout"] * 3},
            responses={"second": ["second wins"]},
        )
    )
    assert result.model == "second"


def test_exhausted_error_lists_every_attempt(runtime: Runtime) -> None:
    add_models(runtime, ["primary", "backup"])
    with pytest.raises(GatewayExhaustedError) as caught:
        ask(
            gateway(
                runtime,
                default="primary",
                fallbacks=["backup"],
                errors={"primary": ["timeout"] * 3, "backup": ["server_error"] * 3},
            )
        )
    assert "primary" in str(caught.value) and "backup" in str(caught.value)
    assert len(caught.value.attempts) == 6
    assert {attempt.error_kind for attempt in caught.value.attempts} == {
        "timeout",
        "server_error",
    }


def test_non_fallback_error_stops_immediately(runtime: Runtime) -> None:
    add_models(runtime, ["primary", "backup"])
    with pytest.raises(LlmError, match="invalid_request"):
        ask(
            gateway(
                runtime,
                default="primary",
                fallbacks=["backup"],
                errors={"primary": ["invalid_request"]},
            )
        )
    assert runtime.call_log.totals()["calls"] == 1


def test_disabled_model_is_skipped(runtime: Runtime) -> None:
    add_models(runtime, ["primary", "backup"])
    runtime.models.update("primary", enabled=False)
    result = ask(gateway(runtime, default="primary", fallbacks=["backup"]))
    assert result.model == "backup"


def test_all_models_unusable_reports_why(runtime: Runtime) -> None:
    add_models(runtime, ["primary"])
    runtime.models.update("primary", enabled=False)
    with pytest.raises(GatewayExhaustedError, match="disabled"):
        ask(gateway(runtime, default="primary"))


def test_unknown_model_is_a_distinct_error(runtime: Runtime) -> None:
    with pytest.raises(UnknownModelError):
        ask(gateway(runtime, default="not-registered"))


def test_no_default_model_is_a_distinct_error(runtime: Runtime) -> None:
    with pytest.raises(UnknownModelError, match="no default model"):
        ask(gateway(runtime))


def test_missing_key_is_reported_without_leaking_it(runtime: Runtime, monkeypatch) -> None:
    add_models(runtime, ["primary"])
    monkeypatch.delenv(key_variable("openai"), raising=False)
    monkeypatch.delenv("DA_LLM_API_KEY", raising=False)
    instance = gateway(runtime, default="primary", require_keys=True)
    with pytest.raises(GatewayExhaustedError, match="no key"):
        ask(instance)


def test_provider_errors_are_scrubbed_of_the_key(runtime: Runtime, monkeypatch) -> None:
    key = "sk-test-secret-key-not-real-123456"
    monkeypatch.setenv(key_variable("openai"), key)
    add_models(runtime, ["primary"])
    runtime.models.set_default("primary")
    settings = replace(
        runtime.settings_provider(),
        llm_retries=0,
        llm_retry_base_s=0.0,
        model_fallbacks=[],
        default_model="primary",
    )

    class LeakyModel(FakeChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            from desktop_assistant.llm.providers import ProviderError

            raise ProviderError("timeout", f"failed with {key}")

    instance = Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        model_factory=lambda record: LeakyModel(),
        sleep=lambda _seconds: None,
        require_keys=True,
    )
    with pytest.raises(GatewayExhaustedError) as caught:
        ask(instance)
    assert key not in str(caught.value)
    assert all(key not in (call.error or "") for call in runtime.call_log.list())


def test_model_unavailable_when_http_model_has_no_base_url(runtime: Runtime, monkeypatch) -> None:
    monkeypatch.setenv(key_variable("anthropic"), "sk-test-anthropic")
    runtime.models.add("claude", "anthropic", "claude-x")
    runtime.models.set_default("claude")
    with pytest.raises(ModelUnavailableError, match="base_url"):
        runtime.gateway.chat([HumanMessage(content="hi")])
