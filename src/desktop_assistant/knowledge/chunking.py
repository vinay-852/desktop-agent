"""Split a document into overlapping passages.

The split itself is LangChain's ``RecursiveCharacterTextSplitter``, which is well tested
for paragraph, sentence and word boundaries. This module only adds the offsets the
index needs, found by locating each returned piece in the original text.
"""

from __future__ import annotations

from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

SEPARATORS = ["\n\n", "\n", ". ", " ", ""]


@dataclass(frozen=True)
class Chunk:
    """One passage and where it came from."""

    ordinal: int
    text: str
    start: int
    end: int


def split(text: str, size: int = 1200, overlap: int = 200) -> list[Chunk]:
    """Return passages of at most ``size`` characters with ``overlap`` between them."""
    if size < 50:
        raise ValueError("chunk size must be at least 50")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap must be smaller than the chunk size")
    normalized = text.replace("\r\n", "\n").strip()
    if not normalized:
        return []
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size,
        chunk_overlap=overlap,
        separators=SEPARATORS,
    )
    chunks: list[Chunk] = []
    cursor = 0
    for ordinal, piece in enumerate(splitter.split_text(normalized)):
        start = normalized.find(piece, cursor)
        if start == -1:  # the splitter trimmed whitespace; keep offsets monotonic
            start = cursor
        end = start + len(piece)
        chunks.append(Chunk(ordinal=ordinal, text=piece, start=start, end=end))
        cursor = start + 1
    return chunks
