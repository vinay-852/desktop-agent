"""Split a document into overlapping passages on paragraph boundaries."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    """One passage and where it came from."""

    ordinal: int
    text: str
    start: int
    end: int


def split(text: str, size: int = 1200, overlap: int = 200) -> list[Chunk]:
    """Return passages of about ``size`` characters with ``overlap`` between them."""
    if size < 50:
        raise ValueError("chunk size must be at least 50")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap must be smaller than the chunk size")
    normalized = text.replace("\r\n", "\n").strip()
    if not normalized:
        return []
    chunks: list[Chunk] = []
    start = 0
    ordinal = 0
    length = len(normalized)
    while start < length:
        end = min(start + size, length)
        if end < length:
            boundary = normalized.rfind("\n\n", start, end)
            if boundary > start + size // 2:
                end = boundary
        piece = normalized[start:end].strip()
        if piece:
            chunks.append(Chunk(ordinal=ordinal, text=piece, start=start, end=end))
            ordinal += 1
        if end >= length:
            break
        start = max(end - overlap, start + 1)
    return chunks
