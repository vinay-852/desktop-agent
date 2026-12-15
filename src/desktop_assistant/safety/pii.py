"""Reversible, conversation-scoped redaction of personal information.

The same value gets the same token for the whole conversation, so the model can reason
about it consistently, and the token is mapped back before the answer reaches the user.
Nothing leaves the machine except the tokenised text.
"""

from __future__ import annotations

import re
import threading

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?\d[\d -]{8,14}\d)(?!\d)")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]*?){13,16}\b")),
    ("POSTCODE", re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b")),
)
TOKEN = re.compile(r"\[(EMAIL|PHONE|IBAN|CARD|POSTCODE)_(\d+)\]")


class PIIRedactor:
    """Replace personal information with stable tokens, and restore them."""

    def __init__(self, db: Database, enabled: bool = True) -> None:
        """Bind the redactor to storage."""
        self._db = db
        self.enabled = enabled
        self._lock = threading.Lock()

    def protect(self, text: str, conversation_id: str | None = None) -> str:
        """Replace every personal value with a token scoped to the conversation."""
        if not self.enabled or not text:
            return text
        scope = conversation_id or "global"
        protected = text
        with self._lock:
            for kind, pattern in PATTERNS:
                protected = pattern.sub(
                    lambda match, kind=kind: self._token(scope, kind, match.group(0)),
                    protected,
                )
        return protected

    def restore(self, text: str, conversation_id: str | None = None) -> str:
        """Put the original values back into a model answer."""
        if not self.enabled or not text:
            return text
        scope = conversation_id or "global"
        mapping = self._mapping(scope)
        return TOKEN.sub(lambda match: mapping.get(match.group(0), match.group(0)), text)

    def _token(self, scope: str, kind: str, value: str) -> str:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT token FROM pii_map WHERE conversation_id = ? AND value = ?",
                (scope, value),
            ).fetchone()
            if row is not None:
                return str(row["token"])
            count = conn.execute(
                "SELECT COUNT(*) FROM pii_map WHERE conversation_id = ? AND token LIKE ?",
                (scope, f"[{kind}_%"),
            ).fetchone()[0]
            token = f"[{kind}_{int(count) + 1}]"
            conn.execute(
                "INSERT OR REPLACE INTO pii_map (conversation_id, token, value, created_at) "
                "VALUES (?, ?, ?, ?)",
                (scope, token, value, utc_now_iso()),
            )
        return token

    def _mapping(self, scope: str) -> dict[str, str]:
        rows = (
            self._db.connection()
            .execute("SELECT token, value FROM pii_map WHERE conversation_id = ?", (scope,))
            .fetchall()
        )
        return {row["token"]: row["value"] for row in rows}
