"""Incremental folder indexing that survives a crash.

Each file is hashed and written in its own transaction, so a run that dies half way
leaves a consistent store and the next run skips what is already current. Files that
cannot be read are recorded with a reason instead of failing the whole folder.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from desktop_assistant.errors import NotFoundError
from desktop_assistant.knowledge.chunking import split
from desktop_assistant.knowledge.loaders import (
    KNOWN_UNSUPPORTED,
    SUPPORTED_SUFFIXES,
    SkipFile,
    load,
)
from desktop_assistant.knowledge.store import KnowledgeStore
from desktop_assistant.services.files import FileService

IGNORED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
    }
)
EMBED_BATCH = 32


@dataclass
class IndexSummary:
    """What one indexing run did."""

    workspace: str
    indexed: int = 0
    unchanged: int = 0
    skipped: int = 0
    removed: int = 0
    ignored: int = 0
    chunks: int = 0
    errors: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return the summary as JSON-ready data."""
        return {
            "workspace": self.workspace,
            "indexed": self.indexed,
            "unchanged": self.unchanged,
            "skipped": self.skipped,
            "removed": self.removed,
            "ignored": self.ignored,
            "chunks": self.chunks,
            "errors": self.errors,
        }


def _stamp(path: Path) -> str:
    return (
        datetime.fromtimestamp(path.stat().st_mtime, UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


class Indexer:
    """Walk a workspace, index what changed and forget what disappeared."""

    def __init__(
        self,
        store: KnowledgeStore,
        files: FileService,
        embedder: Any,
        settings_provider: Callable[[], Any] | None = None,
    ) -> None:
        """Bind the indexer to the store, the workspace boundary and an embedder."""
        self._store = store
        self._files = files
        self._embedder = embedder
        self._settings = settings_provider or (lambda: None)

    def index(
        self,
        workspace: str,
        path: str = "",
        *,
        progress: Callable[[float], None] | None = None,
        check_cancel: Callable[[], None] | None = None,
    ) -> IndexSummary:
        """Index a workspace or one path inside it, resuming safely after a crash."""
        settings = self._settings()
        max_bytes = getattr(settings, "knowledge_max_file_bytes", 5_000_000)
        chunk_size = getattr(settings, "knowledge_chunk_size", 1200)
        overlap = getattr(settings, "knowledge_chunk_overlap", 200)
        root = self._files.resolve(workspace, "")
        target = self._files.resolve(workspace, path)
        if not target.exists():
            raise NotFoundError("path", path or ".")
        candidates = self._candidates(root, target)
        summary = IndexSummary(workspace=workspace)
        keep: set[str] = set()
        total = max(len(candidates), 1)
        for position, candidate in enumerate(candidates, start=1):
            if check_cancel is not None:
                check_cancel()
            try:
                relative = candidate.relative_to(root)
            except ValueError:
                summary.errors.append({"path": str(candidate), "error": "outside the workspace"})
                continue
            relative_path = relative.as_posix()
            suffix = candidate.suffix.lower()
            if suffix not in SUPPORTED_SUFFIXES and suffix not in KNOWN_UNSUPPORTED:
                summary.ignored += 1
                continue
            keep.add(relative_path)
            try:
                self._index_one(
                    workspace,
                    relative_path,
                    candidate,
                    summary,
                    max_bytes=max_bytes,
                    chunk_size=chunk_size,
                    overlap=overlap,
                )
            except Exception as exc:  # one bad file must not stop the folder
                summary.errors.append({"path": relative_path, "error": str(exc)})
            if progress is not None:
                progress(position / total)
        if not path:
            # A partial scan only knows about its own subtree; removing "missing"
            # documents from the whole workspace would delete the rest of the index.
            summary.removed = self._store.remove_missing(workspace, keep)
        return summary

    def _index_one(
        self,
        workspace: str,
        relative_path: str,
        candidate: Path,
        summary: IndexSummary,
        *,
        max_bytes: int,
        chunk_size: int,
        overlap: int,
    ) -> None:
        size = candidate.stat().st_size
        existing = self._store.find_document(workspace, relative_path)
        if size > max_bytes:
            reason = f"file is larger than {max_bytes} bytes"
            self._store.save_skipped_document(
                workspace,
                relative_path,
                title=candidate.stem,
                kind="text",
                content_hash="",
                size=size,
                mtime=_stamp(candidate),
                reason=reason,
            )
            summary.skipped += 1
            return
        data = self._files.read(workspace, relative_path, max_bytes=max_bytes)
        digest = hashlib.sha256(data).hexdigest()
        if existing is not None and existing.content_hash == digest:
            summary.unchanged += 1
            return
        try:
            loaded = load(candidate, data)
        except SkipFile as exc:
            self._store.save_skipped_document(
                workspace,
                relative_path,
                title=candidate.stem,
                kind=candidate.suffix.lstrip(".") or "unknown",
                content_hash=digest,
                size=size,
                mtime=_stamp(candidate),
                reason=str(exc),
            )
            summary.skipped += 1
            return
        chunks = split(loaded.text, size=chunk_size, overlap=overlap)
        if not chunks:
            self._store.save_skipped_document(
                workspace,
                relative_path,
                title=loaded.title,
                kind=loaded.kind,
                content_hash=digest,
                size=size,
                mtime=_stamp(candidate),
                reason="no text to index",
            )
            summary.skipped += 1
            return
        try:
            vectors = self._embed([chunk.text for chunk in chunks])
        except Exception as exc:
            self._store.save_skipped_document(
                workspace,
                relative_path,
                title=loaded.title,
                kind=loaded.kind,
                content_hash=digest,
                size=size,
                mtime=_stamp(candidate),
                reason=f"embedding failed: {exc}",
            )
            summary.errors.append({"path": relative_path, "error": f"embedding failed: {exc}"})
            return
        _document_id, count = self._store.save_indexed_document(
            workspace,
            relative_path,
            title=loaded.title,
            kind=loaded.kind,
            content_hash=digest,
            size=size,
            mtime=_stamp(candidate),
            chunks=chunks,
            embeddings=vectors,
            model=self._embedder.name,
        )
        summary.indexed += 1
        summary.chunks += count

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH):
            vectors.extend(self._embedder.embed(texts[start : start + EMBED_BATCH]))
        return vectors

    @staticmethod
    def _candidates(root: Path, target: Path) -> list[Path]:
        if target.is_file():
            return [target]
        found: list[Path] = []
        for directory, dirs, files in os.walk(target, followlinks=False):
            dirs[:] = [
                name for name in dirs if name not in IGNORED_DIRS and not name.startswith(".")
            ]
            for name in files:
                found.append(Path(directory) / name)
        return sorted(found)
