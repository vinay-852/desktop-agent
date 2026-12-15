"""Knowledge service: indexing, retrieval, cited answers, contradictions and evaluation."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from desktop_assistant.errors import ValidationError
from desktop_assistant.knowledge.indexer import Indexer
from desktop_assistant.knowledge.retrieval import Retrieved, Retriever
from desktop_assistant.knowledge.store import KnowledgeStore
from desktop_assistant.safety.injection import scan, wrap_untrusted


@dataclass(frozen=True)
class Answer:
    """An answer drawn from documents, with its evidence."""

    text: str
    found: bool
    sources: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    completion: Any = None


ANSWER_PROMPT = (
    "You answer only from the passages provided. Cite each claim with the passage "
    "number in square brackets, for example [1]. If the passages do not answer the "
    "question, say that the documents do not contain the answer. Never invent a source."
)

TABLE_PROMPT = (
    "You answer questions about one table. Use only the rows shown, quote the column "
    "names exactly, and say when the table does not contain the answer. Mention the "
    "file you used."
)

CONFLICT_PROMPT = (
    "Compare the two passages. Do they contradict each other on the question? Answer "
    'with JSON only: {"contradicts": true|false, "explanation": "<one sentence>"}. '
    "A difference in emphasis is not a contradiction."
)


def _parse_json(text: str) -> dict[str, Any] | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


class KnowledgeService:
    """The application rules for documents: index, search, answer, evaluate."""

    def __init__(
        self,
        store: KnowledgeStore,
        indexer: Indexer,
        retriever: Retriever,
        gateway: Any,
        settings_provider: Callable[[], Any],
    ) -> None:
        """Wire the knowledge service to its pieces."""
        self._store = store
        self._indexer = indexer
        self._retriever = retriever
        self._gateway = gateway
        self._settings = settings_provider

    def allowed(
        self, *, workspace: str | None = None, allowed: list[str] | None = None
    ) -> list[str]:
        """Return the workspaces a document question may read."""
        settings = self._settings()
        configured = set(settings.workspaces)
        permitted = set(settings.knowledge_allowed_workspaces) or configured
        candidates = [workspace] if workspace else (allowed or sorted(permitted))
        return [name for name in candidates if name in configured and name in permitted]

    def index(
        self,
        workspace: str,
        path: str = "",
        *,
        progress: Callable[[float], None] | None = None,
        check_cancel: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        """Index a workspace or a path inside it."""
        summary = self._indexer.index(workspace, path, progress=progress, check_cancel=check_cancel)
        return summary.to_dict()

    def status(self, workspace: str | None = None) -> dict[str, Any]:
        """Return counts and per-document state for the index."""
        counts = self._store.counts(workspace)
        documents = self._store.list_documents(workspace=workspace, limit=200)
        return {
            **counts,
            "documents_detail": [
                {
                    "id": document.id,
                    "workspace": document.workspace,
                    "path": document.path,
                    "kind": document.kind,
                    "status": document.status,
                    "chunks": document.chunk_count,
                    "error": document.error,
                    "indexed_at": document.indexed_at,
                }
                for document in documents
            ],
        }

    def rebuild(self, workspace: str) -> dict[str, Any]:
        """Drop a workspace's index and build it again."""
        removed = self._store.delete_workspace(workspace)
        summary = self.index(workspace)
        summary["documents_removed"] = removed
        return summary

    def repair(self) -> dict[str, Any]:
        """Rebuild the full-text index from the stored passages."""
        self._store.repair_fts()
        return self._store.counts()

    def search(
        self,
        question: str,
        *,
        workspace: str | None = None,
        allowed: list[str] | None = None,
        k: int | None = None,
    ) -> list[Retrieved]:
        """Return the best passages for a question."""
        return self._retriever.search(
            question, self.allowed(workspace=workspace, allowed=allowed), k=k
        )

    def ask(
        self,
        question: str,
        *,
        workspace: str | None = None,
        allowed: list[str] | None = None,
        k: int | None = None,
        model: str | None = None,
        check_conflicts: bool = False,
        assistant: str = "documents",
    ) -> Answer:
        """Answer from the documents, with sources, or say it is not there."""
        question = question.strip()
        if not question:
            raise ValidationError("question must not be empty", field="question")
        retrieved = self.search(question, workspace=workspace, allowed=allowed, k=k)
        threshold = getattr(self._settings(), "knowledge_min_score", 0.0)
        usable = [item for item in retrieved if item.score >= threshold]
        if not usable:
            return Answer(
                text="I could not find that in your documents.",
                found=False,
            )
        warnings: list[str] = []
        for item in usable:
            findings = scan(item.text)
            if findings:
                warnings.append(
                    f"{item.path} contains instruction-like text ({findings[0].kind}); "
                    "it was treated as data"
                )
        passages = "\n\n".join(
            f"[{index}] {item.path} ({item.title})\n" + wrap_untrusted(item.path, item.text[:2000])
            for index, item in enumerate(usable, start=1)
        )
        completion = self._gateway.chat(
            [
                SystemMessage(content=ANSWER_PROMPT),
                HumanMessage(content=f"Question: {question}\n\nPassages:\n{passages}"),
            ],
            model=model,
            assistant=assistant,
        )
        sources = [{"n": index, **item.to_dict()} for index, item in enumerate(usable, start=1)]
        conflicts = (
            self.detect_contradictions(question, usable, model=model) if check_conflicts else []
        )
        return Answer(
            text=completion.text,
            found=True,
            sources=sources,
            conflicts=conflicts,
            warnings=warnings,
            completion=completion,
        )

    def table_answer(
        self,
        question: str,
        *,
        workspace: str | None = None,
        path: str | None = None,
        allowed: list[str] | None = None,
        model: str | None = None,
    ) -> Answer:
        """Answer a question about one indexed CSV or TSV table."""
        workspaces = self.allowed(workspace=workspace, allowed=allowed)
        tables = [
            document
            for document in self._store.list_documents(limit=500)
            if document.workspace in workspaces
            and document.kind == "table"
            and document.status == "indexed"
        ]
        chosen = next((document for document in tables if path and document.path == path), None)
        if chosen is None and tables:
            chosen = tables[0]
        if chosen is None:
            return Answer(text="I could not find a table in your documents.", found=False)
        rows = self._store.document_text(chosen.id)
        completion = self._gateway.chat(
            [
                SystemMessage(content=TABLE_PROMPT),
                HumanMessage(
                    content=f"File: {chosen.path}\n\nTable:\n{rows[:6000]}\n\nQuestion: {question}"
                ),
            ],
            model=model,
            assistant="table",
        )
        return Answer(
            text=completion.text,
            found=True,
            sources=[
                {
                    "n": 1,
                    "document_id": chosen.id,
                    "workspace": chosen.workspace,
                    "path": chosen.path,
                    "title": chosen.title,
                    "chunk_id": None,
                    "score": None,
                    "why": {"table": True},
                }
            ],
            completion=completion,
        )

    def detect_contradictions(
        self, question: str, retrieved: list[Retrieved], *, model: str | None = None
    ) -> list[dict[str, Any]]:
        """Ask the model whether the two best passages from different files disagree."""
        first = next((item for item in retrieved if item.text.strip()), None)
        if first is None:
            return []
        second = next((item for item in retrieved if item.document_id != first.document_id), None)
        if second is None:
            return []
        completion = self._gateway.chat(
            [
                SystemMessage(content=CONFLICT_PROMPT),
                HumanMessage(
                    content=(
                        f"Question: {question}\n\nPassage A ({first.path}):\n"
                        f"{first.text[:1500]}\n\nPassage B ({second.path}):\n"
                        f"{second.text[:1500]}"
                    )
                ),
            ],
            model=model,
            assistant="research",
        )
        parsed = _parse_json(completion.text) or {}
        if not parsed.get("contradicts"):
            return []
        explanation = str(parsed.get("explanation", "the passages disagree"))
        self._store.add_contradiction(
            question=question,
            document_a=first.document_id,
            chunk_a=first.chunk_id,
            document_b=second.document_id,
            chunk_b=second.chunk_id,
            explanation=explanation,
        )
        return [
            {
                "question": question,
                "document_a": first.path,
                "document_b": second.path,
                "explanation": explanation,
            }
        ]

    def contradictions(self, status: str = "open") -> list[dict[str, Any]]:
        """List recorded contradictions."""
        return self._store.list_contradictions(status)

    def dismiss_contradiction(self, contradiction_id: int) -> bool:
        """Mark one contradiction as reviewed."""
        return self._store.dismiss_contradiction(contradiction_id)

    def add_eval_question(self, question: str, expected_paths: list[str]) -> int:
        """Add a question to the retrieval evaluation set."""
        if not question.strip():
            raise ValidationError("question must not be empty", field="question")
        if not expected_paths:
            raise ValidationError("expected_paths must not be empty", field="expected_paths")
        return self._store.add_eval_question(question.strip(), expected_paths)

    def eval_questions(self) -> list[dict[str, Any]]:
        """Return the evaluation set."""
        return self._store.list_eval_questions()

    def eval_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        """Return past evaluation runs."""
        return self._store.list_eval_runs(limit)

    def eval_run(self, *, k: int | None = None) -> dict[str, Any]:
        """Measure recall@k and MRR over the evaluation set and record the run."""
        questions = self._store.list_eval_questions()
        if not questions:
            raise ValidationError("no evaluation questions yet; add one first", field="questions")
        depth = k or getattr(self._settings(), "knowledge_top_k", 6)
        details: list[dict[str, Any]] = []
        recall_total = 0.0
        reciprocal_total = 0.0
        for entry in questions:
            results = self.search(entry["question"], k=depth)
            expected = set(entry["expected_paths"])
            ranks = [index + 1 for index, item in enumerate(results) if item.path in expected]
            recall = 1.0 if ranks else 0.0
            reciprocal = 1.0 / ranks[0] if ranks else 0.0
            recall_total += recall
            reciprocal_total += reciprocal
            details.append(
                {
                    "question": entry["question"],
                    "expected": sorted(expected),
                    "returned": [item.path for item in results],
                    "first_rank": ranks[0] if ranks else None,
                }
            )
        count = len(questions)
        result = {
            "k": depth,
            "questions": count,
            "recall": round(recall_total / count, 4),
            "mrr": round(reciprocal_total / count, 4),
            "details": details,
        }
        run_id = self._store.add_eval_run(
            k=depth,
            questions=count,
            recall=result["recall"],
            mrr=result["mrr"],
            details=details,
        )
        result["run_id"] = run_id
        return result
