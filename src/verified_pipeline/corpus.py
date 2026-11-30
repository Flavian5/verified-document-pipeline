"""Load and chunk the synthetic demo corpus.

The corpus is deliberately small and plain Markdown.  A public demo should be
inspectable without a database, a cloud bucket, or a vector service.
"""

from __future__ import annotations

import re
from pathlib import Path

from .models import Chunk, Document

_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


class CorpusError(ValueError):
    """The corpus is missing a field or a required target."""


def _parse_front_matter(raw: str, path: Path) -> tuple[dict[str, str], str]:
    match = _FRONT_MATTER.match(raw)
    if not match:
        raise CorpusError(f"{path.name}: missing YAML-style front matter")
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, separator, value = line.partition(":")
        if not separator:
            continue
        fields[key.strip()] = value.strip().strip("\"'")
    body = raw[match.end() :].lstrip("\n")
    return fields, body


def load_document(path: Path) -> Document:
    fields, body = _parse_front_matter(path.read_text(encoding="utf-8"), path)
    required = ("id", "title", "version", "kind")
    missing = [key for key in required if not fields.get(key)]
    if missing:
        raise CorpusError(f"{path.name}: missing front-matter fields: {', '.join(missing)}")
    kind = fields["kind"]
    if kind not in {"target", "reference"}:
        raise CorpusError(f"{path.name}: kind must be target or reference")
    return Document(
        doc_id=fields["id"],
        title=fields["title"],
        version=fields["version"],
        kind=kind,  # type: ignore[arg-type]
        text=body,
    )


def load_corpus(directory: Path) -> list[Document]:
    """Load every Markdown document and require exactly one target."""
    paths = sorted(directory.glob("*.md"))
    if not paths:
        raise CorpusError(f"no Markdown documents found in {directory}")
    documents = [load_document(path) for path in paths]
    targets = [document for document in documents if document.kind == "target"]
    if len(targets) != 1:
        raise CorpusError(f"expected exactly one target document, found {len(targets)}")
    return documents


def _paragraphs(body: str) -> list[tuple[str, str]]:
    """Yield ``(section, paragraph)`` pairs, preserving the nearest heading."""
    section = "Body"
    buffer: list[str] = []
    result: list[tuple[str, str]] = []

    def flush() -> None:
        if buffer:
            text = " ".join(line.strip() for line in buffer if line.strip()).strip()
            if text:
                result.append((section, text))
            buffer.clear()

    for line in body.splitlines():
        heading = _HEADING.match(line)
        if heading:
            flush()
            section = heading.group(2).strip()
            continue
        if not line.strip():
            flush()
            continue
        buffer.append(line)
    flush()
    return result


def _split_long(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    sentences = _SENTENCE.split(text)
    parts: list[str] = []
    current = ""
    for sentence in sentences:
        if not sentence:
            continue
        if current and len(current) + 1 + len(sentence) > max_chars:
            parts.append(current.strip())
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


def chunk_document(document: Document, *, max_chars: int = 900) -> list[Chunk]:
    """Chunk on paragraph boundaries, splitting only when a paragraph is long."""
    chunks: list[Chunk] = []
    for section, paragraph in _paragraphs(document.text):
        for part in _split_long(paragraph, max_chars):
            index = len(chunks)
            chunks.append(
                Chunk(
                    chunk_id=f"{document.doc_id}:{index:03d}",
                    doc_id=document.doc_id,
                    title=document.title,
                    section=section,
                    text=part,
                )
            )
    return chunks


def chunk_corpus(documents: list[Document], *, max_chars: int = 900) -> list[Chunk]:
    chunks: list[Chunk] = []
    for document in documents:
        chunks.extend(chunk_document(document, max_chars=max_chars))
    return chunks
