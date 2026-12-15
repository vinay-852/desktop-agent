"""Small result cache with a time limit and explicit invalidation.

Cached values are only reused while they are fresh, and anything derived from tasks,
events or notes is dropped the moment one of those changes, so the user never sees a
stale answer presented as current.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from desktop_assistant.config import Settings
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database


class CacheStore:
    """JSON values keyed by name, bounded by a TTL and a namespace."""

    def __init__(
        self,
        db: Database,
        settings_provider: Callable[[], Settings] | None = None,
    ) -> None:
        """Bind the cache to storage."""
        self._db = db
        self._settings = settings_provider or (lambda: Settings(data_dir=db.path.parent))

    def get(self, key: str) -> Any | None:
        """Return a fresh value, or ``None`` when absent or expired."""
        row = (
            self._db.connection()
            .execute("SELECT value, expires_at FROM cache_entries WHERE key = ?", (key,))
            .fetchone()
        )
        if row is None:
            return None
        if row["expires_at"] <= utc_now_iso():
            self._db.connection().execute("DELETE FROM cache_entries WHERE key = ?", (key,))
            return None
        return json.loads(row["value"])

    def set(
        self,
        key: str,
        value: Any,
        *,
        namespace: str = "",
        ttl_s: int | None = None,
    ) -> None:
        """Store a value; a TTL of zero means "do not cache"."""
        ttl = self._settings().cache_ttl_s if ttl_s is None else ttl_s
        if ttl <= 0:
            return
        expires_at = (
            (datetime.now(UTC) + timedelta(seconds=ttl))
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cache_entries "
                "(key, namespace, value, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                (key, namespace, json.dumps(value, sort_keys=True), utc_now_iso(), expires_at),
            )

    def get_or_set(
        self,
        key: str,
        factory: Callable[[], Any],
        *,
        namespace: str = "",
        ttl_s: int | None = None,
    ) -> Any:
        """Return the cached value, computing and storing it on a miss."""
        cached = self.get(key)
        if cached is not None:
            return cached
        value = factory()
        self.set(key, value, namespace=namespace, ttl_s=ttl_s)
        return value

    def invalidate(self, *, namespace: str | None = None, key: str | None = None) -> int:
        """Drop entries by key or namespace; return how many were removed."""
        clauses: list[str] = []
        params: list[Any] = []
        if key is not None:
            clauses.append("key = ?")
            params.append(key)
        if namespace is not None:
            clauses.append("namespace = ?")
            params.append(namespace)
        if not clauses:
            raise ValueError("invalidate needs a key or a namespace")
        with self._db.transaction() as conn:
            cursor = conn.execute(
                f"DELETE FROM cache_entries WHERE {' AND '.join(clauses)}", params
            )
        return max(cursor.rowcount, 0)

    def stats(self) -> dict[str, Any]:
        """Return how many entries exist and how many have expired."""
        now = utc_now_iso()
        row = (
            self._db.connection()
            .execute(
                "SELECT COUNT(*) AS total, "
                "SUM(CASE WHEN expires_at <= ? THEN 1 ELSE 0 END) AS expired FROM cache_entries",
                (now,),
            )
            .fetchone()
        )
        return {"entries": int(row["total"] or 0), "expired": int(row["expired"] or 0)}
