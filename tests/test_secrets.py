"""Tests for key-based redaction, text scrubbing and the secret registry."""

from __future__ import annotations

from typing import Any

import pytest

from desktop_assistant import secrets


@pytest.mark.parametrize("key", ["api_key", "authorization", "password", "token"])
def test_redact_replaces_a_sensitive_key_at_any_depth(key: str, dummy_key: str) -> None:
    payload: dict[str, Any] = {"outer": {"inner": [{"nested": {key: dummy_key}}]}}

    redacted = secrets.redact(payload)

    assert redacted["outer"]["inner"][0]["nested"][key] == "***"


def test_redact_keeps_ordinary_keys() -> None:
    payload = {"model": "gpt-4o-mini", "note": "nothing to hide"}

    assert secrets.redact(payload) == payload


def test_redact_does_not_mutate_the_input(dummy_key: str) -> None:
    payload: dict[str, Any] = {"api_key": dummy_key, "nested": {"token": dummy_key}}

    secrets.redact(payload)

    assert payload == {"api_key": dummy_key, "nested": {"token": dummy_key}}


def test_redact_scrubs_credential_shapes_inside_plain_strings(dummy_key: str) -> None:
    assert secrets.redact({"note": f"key is {dummy_key}"}) == {"note": "key is ***"}


def test_scrub_text_removes_a_registered_secret(dummy_key: str) -> None:
    secrets.register_secret(dummy_key)

    assert secrets.scrub_text(f"before {dummy_key} after") == "before *** after"


@pytest.mark.parametrize(
    "value",
    [
        "sk-abcdefghijklmnop",
        "Bearer abcdefghijklmnop",
        "ghp_abcdefghij0123456789",
        "AKIAIOSFODNN7EXAMPLE",
    ],
)
def test_scrub_text_removes_credential_shapes(value: str) -> None:
    assert secrets.scrub_text(f"auth {value} end") == "auth *** end"


def test_api_paths_are_not_redacted() -> None:
    line = "POST /api/v1/assistants/chat/messages -> 200 (12.3 ms)"
    assert secrets.scrub_text(line) == line


def test_long_base64_credentials_are_still_redacted() -> None:
    value = "AbCdEf0123456789AbCdEf0123456789AbCdEf0123456789"
    assert secrets.scrub_text(f"token {value} end") == "token *** end"


def test_scrub_text_leaves_ordinary_text_alone() -> None:
    text = "the quick brown fox jumped over 42 lazy dogs"

    assert secrets.scrub_text(text) == text


@pytest.mark.parametrize("value", [None, "", "   ", "short", "abc123"])
def test_register_secret_ignores_values_that_are_not_usable_credentials(value: str | None) -> None:
    secrets.register_secret(value)

    assert secrets.scrub_text("short abc123") == "short abc123"


@pytest.mark.parametrize("key", ["api_key", "API-KEY", "authorization", "password", "token"])
def test_is_sensitive_key_is_true_for_credential_names(key: str) -> None:
    assert secrets.is_sensitive_key(key) is True


@pytest.mark.parametrize("key", ["model", "base_url", "log_level", ""])
def test_is_sensitive_key_is_false_for_ordinary_names(key: str) -> None:
    assert secrets.is_sensitive_key(key) is False
