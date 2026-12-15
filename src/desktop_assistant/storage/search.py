"""Full-text search across notes, tasks and messages.

SQLite's FTS5 index is kept in sync by triggers (see the second migration), so search
results always reflect committed rows and a soft-deleted row never appears. User text
is reduced to word tokens before it reaches the MATCH expression, which keeps FTS5
operators out of the query.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from desktop_assistant.errors import StorageError
from desktop_assistant.storage.database import Database
from desktop_assistant.storage.models import SearchHit

_TOKEN = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class SearchSource:
    """One indexed table and how to read a hit from it."""

    kind: str
    fts_table: str
    table: str
    alias: str
    title: str
    snippet_column: int


SOURCES: tuple[SearchSource, ...] = (
    SearchSource("note", "notes_fts", "notes", "n", "n.title", 1),
    SearchSource("task", "tasks_fts", "tasks", "t", "t.title", 1),
    SearchSource("message", "messages_fts", "messages", "m", "substr(m.content, 1, 80)", 0),
)


def build_match(query: str) -> str:
    """Turn free text into a safe FTS5 expression, or an empty string when useless."""
    terms = _TOKEN.findall(query)
    return " AND ".join(f'"{term}"*' for term in terms)


def _select(source: SearchSource) -> str:
    return (
        f"SELECT '{source.kind}' AS kind, {source.alias}.id AS id, "
        f"{source.title} AS title, "
        f"snippet({source.fts_table}, {source.snippet_column}, '[', ']', '...', 12) AS snippet, "
        f"bm25({source.fts_table}) AS rank "
        f"FROM {source.fts_table} "
        f"JOIN {source.table} {source.alias} ON {source.alias}.rowid = {source.fts_table}.rowid "
        f"WHERE {source.fts_table} MATCH ? AND {source.alias}.deleted_at IS NULL"
    )


def search(
    db: Database,
    query: str,
    *,
    kinds: Sequence[str] | None = None,
    limit: int = 20,
) -> list[SearchHit]:
    """Return the best matches for ``query`` across the indexed record kinds."""
    match = build_match(query)
    if not match or limit <= 0:
        return []
    selected = [source for source in SOURCES if kinds is None or source.kind in kinds]
    if not selected:
        return []
    sql = (
        "SELECT kind, id, title, snippet, rank FROM ("
        + " UNION ALL ".join(_select(source) for source in selected)
        + ") ORDER BY rank LIMIT ?"
    )
    params = [match] * len(selected) + [limit]
    try:
        rows = db.connection().execute(sql, params).fetchall()
    except sqlite3.OperationalError as exc:
        raise StorageError(f"search failed for {query!r}: {exc}") from exc
    return [
        SearchHit(
            kind=row["kind"],
            id=row["id"],
            title=row["title"] or "",
            snippet=row["snippet"] or "",
            rank=float(row["rank"]),
        )
        for row in rows
    ]
