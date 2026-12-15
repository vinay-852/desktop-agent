"""Hybrid retrieval: keyword and meaning, fused and re-ranked with an explanation.

Reciprocal rank fusion is used because the two sides produce scores on different
scales. The re-ranking step is deterministic and every result says why it placed where
it did, which is what makes a bad answer debuggable.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from desktop_assistant.knowledge.embeddings import cosine
from desktop_assistant.knowledge.store import KnowledgeStore

RRF_K = 60
PHRASE_BONUS = 0.02
TITLE_BONUS = 0.01
KEYWORD_DEPTH = 40
SEMANTIC_DEPTH = 40
SEMANTIC_FLOOR = 0.25


@dataclass(frozen=True)
class Retrieved:
    """One passage with its score and the reasons behind it."""

    chunk_id: int
    document_id: str
    workspace: str
    path: str
    title: str
    ordinal: int
    text: str
    score: float
    why: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return the passage as JSON-ready data."""
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "workspace": self.workspace,
            "path": self.path,
            "title": self.title,
            "ordinal": self.ordinal,
            "text": self.text,
            "score": round(self.score, 6),
            "why": self.why,
        }


class Retriever:
    """Combine FTS5 and vector similarity, then re-rank."""

    def __init__(
        self,
        store: KnowledgeStore,
        embedder: Any,
        settings_provider: Callable[[], Any] | None = None,
    ) -> None:
        """Bind the retriever to the store and an embedder (which may be ``None``)."""
        self._store = store
        self._embedder = embedder
        self._settings = settings_provider or (lambda: None)

    def search(self, question: str, allowed: list[str], k: int | None = None) -> list[Retrieved]:
        """Return the best passages for a question within the allowed workspaces."""
        settings = self._settings()
        limit = k or getattr(settings, "knowledge_top_k", 6)
        keyword = self._store.keyword_search(question, allowed, KEYWORD_DEPTH)
        keyword_rank = {chunk_id: position + 1 for position, (chunk_id, _) in enumerate(keyword)}
        semantic_rank: dict[int, int] = {}
        semantic_score: dict[int, float] = {}
        semantic_error: str | None = None
        if self._embedder is not None and question.strip():
            try:
                vector = self._embedder.embed([question])[0]
                scored = [
                    (chunk_id, cosine(vector, stored))
                    for chunk_id, stored in self._store.chunk_embeddings(allowed)
                ]
                scored.sort(key=lambda item: item[1], reverse=True)
                for position, (chunk_id, similarity) in enumerate(
                    [item for item in scored if item[1] > SEMANTIC_FLOOR][:SEMANTIC_DEPTH]
                ):
                    semantic_rank[chunk_id] = position + 1
                    semantic_score[chunk_id] = similarity
            except Exception as exc:  # an embedding outage degrades to keyword search
                semantic_error = str(exc)
        candidates = set(keyword_rank) | set(semantic_rank)
        chunks = self._store.chunks_by_ids(sorted(candidates))
        query_words = {word for word in question.lower().split() if len(word) > 2}
        results: list[Retrieved] = []
        for chunk_id in candidates:
            chunk = chunks.get(chunk_id)
            if chunk is None:
                continue
            rrf = 0.0
            if chunk_id in keyword_rank:
                rrf += 1.0 / (RRF_K + keyword_rank[chunk_id])
            if chunk_id in semantic_rank:
                rrf += 1.0 / (RRF_K + semantic_rank[chunk_id])
            phrase = PHRASE_BONUS if question.strip().lower() in chunk.text.lower() else 0.0
            title_words = {word for word in chunk.title.lower().split() if len(word) > 2}
            title = TITLE_BONUS if query_words & title_words else 0.0
            why: dict[str, Any] = {
                "keyword_rank": keyword_rank.get(chunk_id),
                "semantic_rank": semantic_rank.get(chunk_id),
                "semantic_similarity": round(semantic_score.get(chunk_id, 0.0), 4),
                "rrf": round(rrf, 6),
                "phrase_bonus": phrase,
                "title_bonus": title,
            }
            if semantic_error:
                why["semantic_unavailable"] = semantic_error
            results.append(
                Retrieved(
                    chunk_id=chunk.id,
                    document_id=chunk.document_id,
                    workspace=chunk.workspace,
                    path=chunk.path,
                    title=chunk.title,
                    ordinal=chunk.ordinal,
                    text=chunk.text,
                    score=rrf + phrase + title,
                    why=why,
                )
            )
        results.sort(key=lambda item: item.score, reverse=True)
        return results[:limit]
