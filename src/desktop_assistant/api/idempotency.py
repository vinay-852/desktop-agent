"""Idempotent writes: a retried request is replayed, never carried out twice.

A client that sends ``Idempotency-Key`` gets the first response back on a retry. The
same key with a different request body is refused, because that is a client bug, not a
retry.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from desktop_assistant.api.errors import ApiError
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage import Storage

TTL_S = 24 * 60 * 60


@dataclass(frozen=True)
class StoredResponse:
    """A response kept for replay."""

    status: int
    body: bytes
    headers: dict[str, str]


class IdempotencyStore:
    """Remember completed writes by key, for a limited time."""

    def __init__(self, storage: Storage, ttl_s: int = TTL_S) -> None:
        """Bind the store to the database."""
        self._storage = storage
        self._ttl_s = ttl_s

    def lookup(self, key: str, request_hash: str) -> StoredResponse | None:
        """Return the stored response, or ``None`` when this is the first attempt."""
        row = (
            self._storage.db.connection()
            .execute("SELECT * FROM idempotency_keys WHERE key = ?", (key,))
            .fetchone()
        )
        if row is None:
            return None
        if self._expired(row["expires_at"]):
            self._storage.db.connection().execute(
                "DELETE FROM idempotency_keys WHERE key = ?", (key,)
            )
            return None
        if row["request_hash"] != request_hash:
            raise ApiError(
                409,
                "idempotency_key_reused",
                "this Idempotency-Key was already used for a different request",
            )
        return StoredResponse(
            status=int(row["status"]),
            body=base64.b64decode(row["body"]),
            headers=json.loads(row["headers"]),
        )

    def store(
        self, key: str, request_hash: str, status: int, body: bytes, headers: dict[str, str]
    ) -> None:
        """Remember one completed response."""
        expires_at = (
            (datetime.now(UTC) + timedelta(seconds=self._ttl_s))
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )
        with self._storage.db.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO idempotency_keys "
                "(key, request_hash, status, body, headers, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    request_hash,
                    status,
                    base64.b64encode(body).decode("ascii"),
                    json.dumps(headers, sort_keys=True),
                    utc_now_iso(),
                    expires_at,
                ),
            )

    def _expired(self, expires_at: str) -> bool:
        return expires_at <= utc_now_iso()
