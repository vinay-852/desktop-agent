"""The local knowledge store: documents, passages, vectors and evaluation data.

Chunks are mirrored into an FTS5 index by triggers, so keyword search never drifts from
the stored text. Vectors are JSON in the row and compared in Python; a personal folder
holds far fewer passages than the point where that stops being reasonable.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database

STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "of",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "in",
        "on",
        "at",
        "to",
        "for",
        "and",
        "or",
        "what",
        "when",
        "where",
        "who",
        "why",
        "how",
        "does",
        "do",
        "did",
        "with",
        "by",
        "from",
        "it",
        "this",
        "that",
        "there",
    }
)


@dataclass(frozen=True, slots=True)
class StoredDocument:
    """One indexed file."""

    id: str
    workspace: str
    path: str
    title: str
    kind: str
    content_hash: str
    size: int
    mtime: str
    status: str
    error: str | None
    chunk_count: int
    indexed_at: str | None


@dataclass(frozen=True, slots=True)
class StoredChunk:
    """One passage and its document context."""

    id: int
    document_id: str
    workspace: str
    path: str
    title: str
    kind: str
    ordinal: int
    text: str
    start_offset: int
    end_offset: int
    embedding_model: str


class KnowledgeStore:
    """Read and write documents and chunks."""

    def __init__(self, db: Database) -> None:
        """Bind the store to storage."""
        self._db = db

    def upsert_document(
        self,
        workspace: str,
        path: str,
        *,
        title: str,
        kind: str,
        content_hash: str,
        size: int,
        mtime: str,
        status: str = "indexed",
        error: str | None = None,
    ) -> str:
        """Insert or update a document row and return its id."""
        now = utc_now_iso()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT id FROM documents WHERE workspace = ? AND path = ?",
                (workspace, path),
            ).fetchone()
            if row is not None:
                conn.execute(
                    "UPDATE documents SET title = ?, kind = ?, content_hash = ?, size = ?, "
                    "mtime = ?, status = ?, error = ?, updated_at = ? WHERE id = ?",
                    (title, kind, content_hash, size, mtime, status, error, now, row["id"]),
                )
                return str(row["id"])
            document_id = f"doc_{uuid4().hex[:16]}"
            conn.execute(
                "INSERT INTO documents (id, workspace, path, title, kind, content_hash, size, "
                "mtime, status, error, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    document_id,
                    workspace,
                    path,
                    title,
                    kind,
                    content_hash,
                    size,
                    mtime,
                    status,
                    error,
                    now,
                    now,
                ),
            )
        return document_id

    def replace_chunks(
        self,
        document_id: str,
        chunks: list[Any],
        embeddings: list[list[float]],
        model: str,
    ) -> int:
        """Replace every chunk of a document in one transaction."""
        now = utc_now_iso()
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
            for chunk, vector in zip(chunks, embeddings, strict=False):
                conn.execute(
                    "INSERT INTO chunks (document_id, ordinal, text, start_offset, end_offset, "
                    "embedding, embedding_model, tokens, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        document_id,
                        chunk.ordinal,
                        chunk.text,
                        chunk.start,
                        chunk.end,
                        json.dumps(vector),
                        model,
                        max(1, len(chunk.text) // 4),
                        now,
                    ),
                )
            conn.execute(
                "UPDATE documents SET chunk_count = ?, indexed_at = ?, status = 'indexed', "
                "error = NULL, updated_at = ? WHERE id = ?",
                (len(chunks), now, now, document_id),
            )
        return len(chunks)

    def save_indexed_document(
        self,
        workspace: str,
        path: str,
        *,
        title: str,
        kind: str,
        content_hash: str,
        size: int,
        mtime: str,
        chunks: list[Any],
        embeddings: list[list[float]],
        model: str,
    ) -> tuple[str, int]:
        """Write a document and its passages in one transaction, or not at all."""
        now = utc_now_iso()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT id FROM documents WHERE workspace = ? AND path = ?",
                (workspace, path),
            ).fetchone()
            document_id = str(row["id"]) if row else f"doc_{uuid4().hex[:16]}"
            if row:
                conn.execute(
                    "UPDATE documents SET title = ?, kind = ?, content_hash = ?, size = ?, "
                    "mtime = ?, status = 'indexed', error = NULL, chunk_count = ?, "
                    "indexed_at = ?, updated_at = ? WHERE id = ?",
                    (title, kind, content_hash, size, mtime, len(chunks), now, now, document_id),
                )
            else:
                conn.execute(
                    "INSERT INTO documents (id, workspace, path, title, kind, content_hash, "
                    "size, mtime, status, chunk_count, indexed_at, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'indexed', ?, ?, ?, ?)",
                    (
                        document_id,
                        workspace,
                        path,
                        title,
                        kind,
                        content_hash,
                        size,
                        mtime,
                        len(chunks),
                        now,
                        now,
                        now,
                    ),
                )
            conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
            for chunk, vector in zip(chunks, embeddings, strict=False):
                conn.execute(
                    "INSERT INTO chunks (document_id, ordinal, text, start_offset, end_offset, "
                    "embedding, embedding_model, tokens, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        document_id,
                        chunk.ordinal,
                        chunk.text,
                        chunk.start,
                        chunk.end,
                        json.dumps(vector),
                        model,
                        max(1, len(chunk.text) // 4),
                        now,
                    ),
                )
        return document_id, len(chunks)

    def save_skipped_document(
        self,
        workspace: str,
        path: str,
        *,
        title: str,
        kind: str,
        content_hash: str,
        size: int,
        mtime: str,
        reason: str,
    ) -> str:
        """Record a file that cannot be indexed, with the reason, and drop its chunks."""
        now = utc_now_iso()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT id FROM documents WHERE workspace = ? AND path = ?",
                (workspace, path),
            ).fetchone()
            if row is not None:
                document_id = str(row["id"])
                conn.execute(
                    "UPDATE documents SET title = ?, kind = ?, content_hash = ?, size = ?, "
                    "mtime = ?, status = 'skipped', error = ?, chunk_count = 0, "
                    "indexed_at = NULL, updated_at = ? WHERE id = ?",
                    (title, kind, content_hash, size, mtime, reason, now, document_id),
                )
            else:
                document_id = f"doc_{uuid4().hex[:16]}"
                conn.execute(
                    "INSERT INTO documents (id, workspace, path, title, kind, content_hash, "
                    "size, mtime, status, error, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'skipped', ?, ?, ?)",
                    (
                        document_id,
                        workspace,
                        path,
                        title,
                        kind,
                        content_hash,
                        size,
                        mtime,
                        reason,
                        now,
                        now,
                    ),
                )
            conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
        return document_id

    def clear_chunks(self, document_id: str) -> None:
        """Remove a document's passages, for example when it becomes unreadable."""
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
            conn.execute(
                "UPDATE documents SET chunk_count = 0, updated_at = ? WHERE id = ?",
                (utc_now_iso(), document_id),
            )

    def remove_missing(self, workspace: str, keep_paths: set[str]) -> int:
        """Delete documents whose files no longer exist."""
        rows = (
            self._db.connection()
            .execute("SELECT id, path FROM documents WHERE workspace = ?", (workspace,))
            .fetchall()
        )
        removed = 0
        with self._db.transaction() as conn:
            for row in rows:
                if row["path"] not in keep_paths:
                    conn.execute("DELETE FROM documents WHERE id = ?", (row["id"],))
                    removed += 1
        return removed

    def delete_workspace(self, workspace: str) -> int:
        """Delete every document in a workspace (used by rebuild)."""
        with self._db.transaction() as conn:
            cursor = conn.execute("DELETE FROM documents WHERE workspace = ?", (workspace,))
        return max(cursor.rowcount, 0)

    def get_document(self, document_id: str) -> StoredDocument | None:
        """Return one document or ``None``."""
        row = (
            self._db.connection()
            .execute("SELECT * FROM documents WHERE id = ?", (document_id,))
            .fetchone()
        )
        return None if row is None else self._document(row)

    def find_document(self, workspace: str, path: str) -> StoredDocument | None:
        """Return the document for a workspace-relative path."""
        row = (
            self._db.connection()
            .execute("SELECT * FROM documents WHERE workspace = ? AND path = ?", (workspace, path))
            .fetchone()
        )
        return None if row is None else self._document(row)

    def list_documents(
        self, *, workspace: str | None = None, status: str | None = None, limit: int = 200
    ) -> list[StoredDocument]:
        """List documents, newest first."""
        clauses: list[str] = []
        params: list[Any] = []
        if workspace:
            clauses.append("workspace = ?")
            params.append(workspace)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = (
            self._db.connection()
            .execute(
                f"SELECT * FROM documents {where} ORDER BY updated_at DESC LIMIT ?",
                (*params, limit),
            )
            .fetchall()
        )
        return [self._document(row) for row in rows]

    def counts(self, workspace: str | None = None) -> dict[str, Any]:
        """Return document, chunk and index counts."""
        clause = "WHERE workspace = ?" if workspace else ""
        params: tuple[Any, ...] = (workspace,) if workspace else ()
        docs = (
            self._db.connection()
            .execute(
                f"SELECT status, COUNT(*) AS count FROM documents {clause} GROUP BY status",
                params,
            )
            .fetchall()
        )
        by_status = {row["status"]: int(row["count"]) for row in docs}
        chunk_sql = "SELECT COUNT(*) AS count FROM chunks c "
        if workspace:
            chunk_sql += "JOIN documents d ON d.id = c.document_id WHERE d.workspace = ?"
        chunk_row = self._db.connection().execute(chunk_sql, params).fetchone()
        fts_row = (
            self._db.connection().execute("SELECT COUNT(*) AS count FROM chunks_fts").fetchone()
        )
        return {
            "documents": sum(by_status.values()),
            "by_status": by_status,
            "chunks": int(chunk_row["count"] or 0),
            "fts_rows": int(fts_row["count"] or 0),
            "consistent": self.fts_consistent(),
        }

    def keyword_search(
        self, question: str, allowed: list[str], limit: int = 40
    ) -> list[tuple[int, float]]:
        """Return chunk ids and BM25 ranks for the keyword side of retrieval."""
        terms = [
            word
            for word in re.findall(r"\w+", question.lower())
            if len(word) > 2 and word not in STOPWORDS
        ]
        match = " AND ".join(f'"{term}"*' for term in terms)
        if not match or not allowed:
            return []
        placeholders = ", ".join("?" for _ in allowed)
        rows = (
            self._db.connection()
            .execute(
                "SELECT c.id AS id, bm25(chunks_fts) AS rank "
                "FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
                "JOIN documents d ON d.id = c.document_id "
                f"WHERE chunks_fts MATCH ? AND d.workspace IN ({placeholders}) "
                "ORDER BY rank LIMIT ?",
                (match, *allowed, limit),
            )
            .fetchall()
        )
        return [(int(row["id"]), float(row["rank"])) for row in rows]

    def chunk_embeddings(self, allowed: list[str]) -> list[tuple[int, list[float]]]:
        """Return every chunk id and vector within the allowed workspaces."""
        if not allowed:
            return []
        placeholders = ", ".join("?" for _ in allowed)
        rows = (
            self._db.connection()
            .execute(
                "SELECT c.id AS id, c.embedding AS embedding FROM chunks c "
                "JOIN documents d ON d.id = c.document_id "
                f"WHERE d.workspace IN ({placeholders}) AND c.embedding IS NOT NULL",
                allowed,
            )
            .fetchall()
        )
        return [(int(row["id"]), json.loads(row["embedding"])) for row in rows]

    def chunks_by_ids(self, ids: list[int]) -> dict[int, StoredChunk]:
        """Return chunks with their document context."""
        if not ids:
            return {}
        placeholders = ", ".join("?" for _ in ids)
        rows = (
            self._db.connection()
            .execute(
                "SELECT c.*, d.workspace, d.path, d.title, d.kind FROM chunks c "
                "JOIN documents d ON d.id = c.document_id "
                f"WHERE c.id IN ({placeholders})",
                ids,
            )
            .fetchall()
        )
        return {int(row["id"]): self._chunk(row) for row in rows}

    def document_text(self, document_id: str) -> str:
        """Return a document's passages in order, joined with blank lines."""
        rows = (
            self._db.connection()
            .execute(
                "SELECT text FROM chunks WHERE document_id = ? ORDER BY ordinal",
                (document_id,),
            )
            .fetchall()
        )
        return "\n\n".join(row["text"] for row in rows)

    def fts_consistent(self) -> bool:
        """Ask FTS5 to compare its index with the content table (rank 1 check)."""
        try:
            self._db.connection().execute(
                "INSERT INTO chunks_fts(chunks_fts, rank) VALUES ('integrity-check', 1)"
            )
        except sqlite3.DatabaseError:
            return False
        return True

    def repair_fts(self) -> None:
        """Rebuild the full-text index from the stored chunks."""
        self._db.connection().execute("INSERT INTO chunks_fts(chunks_fts) VALUES ('rebuild')")

    # -- contradictions and evaluation ------------------------------------

    def add_contradiction(
        self,
        *,
        question: str,
        document_a: str,
        chunk_a: int,
        document_b: str,
        chunk_b: int,
        explanation: str,
    ) -> int:
        """Record a detected contradiction."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO contradictions (question, document_a, chunk_a, document_b, "
                "chunk_b, explanation, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (question, document_a, chunk_a, document_b, chunk_b, explanation, utc_now_iso()),
            )
        return int(cursor.lastrowid or 0)

    def list_contradictions(self, status: str = "open", limit: int = 100) -> list[dict[str, Any]]:
        """List contradictions, newest first."""
        rows = (
            self._db.connection()
            .execute(
                "SELECT * FROM contradictions WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            )
            .fetchall()
        )
        return [dict(row) for row in rows]

    def dismiss_contradiction(self, contradiction_id: int) -> bool:
        """Mark a contradiction as reviewed."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE contradictions SET status = 'dismissed' WHERE id = ?",
                (contradiction_id,),
            )
        return cursor.rowcount > 0

    def add_eval_question(self, question: str, expected_paths: list[str]) -> int:
        """Add a question to the evaluation set."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO eval_questions (question, expected_paths, created_at) "
                "VALUES (?, ?, ?)",
                (question, json.dumps(expected_paths), utc_now_iso()),
            )
        return int(cursor.lastrowid or 0)

    def list_eval_questions(self) -> list[dict[str, Any]]:
        """Return the evaluation set."""
        rows = self._db.connection().execute("SELECT * FROM eval_questions ORDER BY id").fetchall()
        return [
            {
                "id": row["id"],
                "question": row["question"],
                "expected_paths": json.loads(row["expected_paths"]),
            }
            for row in rows
        ]

    def add_eval_run(
        self, *, k: int, questions: int, recall: float, mrr: float, details: list[dict[str, Any]]
    ) -> int:
        """Record one evaluation run."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO eval_runs (ran_at, k, questions, recall, mrr, details) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (utc_now_iso(), k, questions, recall, mrr, json.dumps(details)),
            )
        return int(cursor.lastrowid or 0)

    def list_eval_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        """List evaluation runs, newest first."""
        rows = (
            self._db.connection()
            .execute("SELECT * FROM eval_runs ORDER BY id DESC LIMIT ?", (limit,))
            .fetchall()
        )
        return [
            {
                "id": row["id"],
                "ran_at": row["ran_at"],
                "k": row["k"],
                "questions": row["questions"],
                "recall": row["recall"],
                "mrr": row["mrr"],
                "details": json.loads(row["details"]),
            }
            for row in rows
        ]

    @staticmethod
    def _document(row: Any) -> StoredDocument:
        return StoredDocument(
            id=row["id"],
            workspace=row["workspace"],
            path=row["path"],
            title=row["title"],
            kind=row["kind"],
            content_hash=row["content_hash"],
            size=row["size"],
            mtime=row["mtime"],
            status=row["status"],
            error=row["error"],
            chunk_count=row["chunk_count"],
            indexed_at=row["indexed_at"],
        )

    @staticmethod
    def _chunk(row: Any) -> StoredChunk:
        return StoredChunk(
            id=int(row["id"]),
            document_id=row["document_id"],
            workspace=row["workspace"],
            path=row["path"],
            title=row["title"],
            kind=row["kind"],
            ordinal=row["ordinal"],
            text=row["text"],
            start_offset=row["start_offset"],
            end_offset=row["end_offset"],
            embedding_model=row["embedding_model"],
        )
