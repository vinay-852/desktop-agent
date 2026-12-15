"""Secret detection and redaction helpers.

Every value that leaves the process - a log line, an observability event, a config
dump - passes through this module first. Redaction works on two levels: key names
that look sensitive have their whole value replaced, and free-form strings are
scrubbed of registered secret values and of anything shaped like a credential.

The module holds no state beyond the registry of runtime secret values, so it is
safe to import at any point in start-up.
"""

from __future__ import annotations

import re
import threading
from typing import Any, Final

REDACTED: Final[str] = "***"

#: Key names whose values must never be emitted verbatim.
SENSITIVE_KEY_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"api[-_]?key|token|secret|passwd|password|authorization|credential|private[-_]?key",
    re.IGNORECASE,
)

#: Value shapes that are treated as credentials wherever they appear in text.
#: The 32+ character hex/base64 branch is a heuristic: a long opaque identifier that
#: is not a credential is redacted too. That is the safe direction to fail in.
SECRET_VALUE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"sk-[A-Za-z0-9_-]{8,}"  # OpenAI-style keys
    r"|Bearer\s+\S+"  # Authorization header values
    r"|ghp_[A-Za-z0-9]{20,}"  # GitHub personal access tokens
    r"|AKIA[0-9A-Z]{16}"  # AWS access key ids
    r"|\b[A-Fa-f0-9]{32,}\b"  # long hex runs (hashes, secrets)
    # Long base64 runs, but not paths: no "/" in the class, and all three character
    # kinds must appear, so "api/v1/assistants/chat/messages" stays readable in logs.
    r"|(?=[A-Za-z0-9+]*[A-Z])(?=[A-Za-z0-9+]*[a-z])(?=[A-Za-z0-9+]*\d)"
    r"[A-Za-z0-9+]{40,}={0,2}"
)

_MIN_SECRET_LENGTH: Final[int] = 8

_secrets: set[str] = set()
_lock = threading.Lock()


def register_secret(value: str | None) -> None:
    """Remember ``value`` so that later redaction can scrub it verbatim.

    Empty, non-string and very short values are ignored: they are not usable
    credentials and matching them would redact unrelated text.
    """
    if not isinstance(value, str):
        return
    candidate = value.strip()
    if len(candidate) < _MIN_SECRET_LENGTH:
        return
    with _lock:
        _secrets.add(candidate)


def clear_secrets() -> None:
    """Forget every registered secret value (test helper)."""
    with _lock:
        _secrets.clear()


def is_sensitive_key(key: str) -> bool:
    """Return whether ``key`` names a credential-bearing field."""
    return bool(SENSITIVE_KEY_PATTERN.search(key)) if key else False


def scrub_text(text: str) -> str:
    """Replace registered secrets and credential-shaped substrings with ``***``."""
    if not text:
        return text
    scrubbed = text
    # Longest first so a secret that contains another one is removed whole.
    with _lock:
        registered = sorted(_secrets, key=len, reverse=True)
    for secret in registered:
        scrubbed = scrubbed.replace(secret, REDACTED)
    return SECRET_VALUE_PATTERN.sub(REDACTED, scrubbed)


def redact(value: Any) -> Any:
    """Return a redacted deep copy of ``value``; the input is never mutated."""
    if isinstance(value, dict):
        return {
            key: REDACTED if is_sensitive_key(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return scrub_text(value)
    return value
