"""Turn a file into text a retriever can use, or explain why it cannot.

Text-like files, Markdown, JSON, CSV/TSV and HTML are supported. A PDF is recorded but
skipped with a reason: extracting text from one, let alone a scan, needs a parser or OCR
the project does not carry, and pretending otherwise would be worse than saying so.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

TEXT_SUFFIXES = {
    ".txt",
    ".md",
    ".markdown",
    ".rst",
    ".log",
    ".toml",
    ".yaml",
    ".yml",
    ".ini",
    ".cfg",
    ".py",
    ".js",
    ".ts",
    ".css",
    ".sh",
    ".sql",
}
TABLE_SUFFIXES = {".csv", ".tsv"}
JSON_SUFFIXES = {".json"}
HTML_SUFFIXES = {".html", ".htm"}
KNOWN_UNSUPPORTED = {
    ".pdf": "PDF text extraction is not enabled; the file is recorded and skipped",
    ".png": "image files are not indexed",
    ".jpg": "image files are not indexed",
    ".jpeg": "image files are not indexed",
    ".gif": "image files are not indexed",
    ".zip": "archives are not indexed",
    ".docx": "word processing files are not indexed",
    ".xlsx": "spreadsheets are indexed only as CSV",
}

SUPPORTED_SUFFIXES = TEXT_SUFFIXES | TABLE_SUFFIXES | JSON_SUFFIXES | HTML_SUFFIXES


@dataclass(frozen=True)
class Loaded:
    """A file's text and how it should be treated."""

    text: str
    kind: str
    title: str


class SkipFile(Exception):
    """The file is understood but cannot be indexed, with a reason."""


class _TextExtractor(HTMLParser):
    """Collect text from HTML, ignoring tags and scripts."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip = True
        elif tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = False

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def _decode(data: bytes) -> str:
    if b"\x00" in data[:4096]:
        raise SkipFile("binary file")
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise SkipFile("could not decode the file as text")


def _title_from(text: str, path: Path) -> str:
    for line in text.splitlines()[:20]:
        stripped = line.strip()
        if stripped.startswith("#"):
            return stripped.lstrip("#").strip()[:200] or path.stem
    return path.stem


def _csv_text(data: bytes, suffix: str) -> tuple[str, str]:
    decoded = _decode(data)
    delimiter = "\t" if suffix == ".tsv" else ","
    reader = csv.reader(io.StringIO(decoded), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        raise SkipFile("the table is empty")
    header = [cell.strip() or f"column_{index + 1}" for index, cell in enumerate(rows[0])]
    lines = [" | ".join(header), "-" * 20]
    for row in rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        padded = list(row) + [""] * (len(header) - len(row))
        lines.append(" | ".join(cell.strip() for cell in padded[: len(header)]))
    return "\n".join(lines), header[0] if header else "table"


def load(path: Path, data: bytes) -> Loaded:
    """Return the text of a file, or raise :class:`SkipFile` with a reason."""
    suffix = path.suffix.lower()
    if suffix in KNOWN_UNSUPPORTED:
        raise SkipFile(KNOWN_UNSUPPORTED[suffix])
    if suffix not in SUPPORTED_SUFFIXES:
        raise SkipFile(f"unsupported file type {suffix or '(none)'}")
    if suffix in TABLE_SUFFIXES:
        text, title = _csv_text(data, suffix)
        return Loaded(text=text, kind="table", title=title)
    if suffix in HTML_SUFFIXES:
        parser = _TextExtractor()
        parser.feed(_decode(data))
        text = "\n".join(
            part.strip() for part in "".join(parser.parts).splitlines() if part.strip()
        )
        if not text.strip():
            raise SkipFile("no text found in the HTML")
        return Loaded(text=text, kind="html", title=_title_from(text, path))
    text = _decode(data)
    if suffix in JSON_SUFFIXES:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SkipFile(f"invalid JSON: {exc}") from exc
        text = json.dumps(parsed, indent=2, ensure_ascii=False)
        return Loaded(text=text, kind="json", title=path.stem)
    if not text.strip():
        raise SkipFile("the file has no text")
    return Loaded(text=text, kind="text", title=_title_from(text, path))
