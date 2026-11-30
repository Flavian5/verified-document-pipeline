"""Premise extraction, source-bound annotation, and the quote verifier.

The important design rule: the model may propose a change, but it may not
publish one.  Every claim must name a source document and carry a contiguous
quote.  The verifier checks that quote against the source text.  A missing or
altered quote is stored as ``no`` and cannot be published.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Protocol

from .corpus import chunk_corpus
from .models import Annotation, Chunk, Document, Fact, PipelineResult, Premise
from .retrieval import HybridRetriever, cap_per_document, tokenize

_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_NUMBER = re.compile(r"\b\d[\d,]*(?:\.\d+)?\s*(?:days?|hours?|months?|years?|%)\b", re.IGNORECASE)
_AES = re.compile(r"\bAES-\d+\b", re.IGNORECASE)
_FREQUENCY = re.compile(r"\b(?:annual|annually|quarterly|monthly|weekly|twice per year|once per year)\b", re.IGNORECASE)
_HEADING = re.compile(r"^#{1,3}\s+")

_LABELS = (
    ("audit log", "audit log retention"),
    ("log retention", "audit log retention"),
    ("encrypt", "encryption at rest"),
    ("penetration", "penetration test frequency"),
    ("incident", "security incident notification"),
    ("report", "security incident notification"),
)


class PremiseExtractor(Protocol):
    def extract(self, document: Document) -> Premise: ...


class Annotator(Protocol):
    def annotate(
        self,
        document: Document,
        premise: Premise,
        retriever: HybridRetriever,
        documents: dict[str, Document],
    ) -> list[Annotation]: ...


def sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE.split(" ".join(text.split())) if part.strip()]


def _label_for(text: str) -> str | None:
    lowered = text.lower()
    for needle, label in _LABELS:
        if needle in lowered:
            return label
    return None


def _value_for(text: str) -> str:
    for pattern in (_AES, _NUMBER, _FREQUENCY):
        match = pattern.search(text)
        if match:
            return match.group(0).strip()
    return ""


def _clean_body(text: str) -> str:
    return " ".join(line for line in text.splitlines() if line.strip() and not _HEADING.match(line))


class RuleBasedPremiseExtractor:
    """A deterministic extractor for the synthetic demo.

    It is intentionally simple: find sentences with a material value, attach a
    short label, and turn the label into a retrieval query.  In a real run, an
    LLM implements the same protocol and returns the same ``Premise`` shape.
    """

    def __init__(self, *, max_facts: int = 8) -> None:
        self._max_facts = max(1, max_facts)

    def extract(self, document: Document) -> Premise:
        body = _clean_body(document.text)
        first = sentences(body)[0] if sentences(body) else document.title
        facts: list[Fact] = []
        seen: set[str] = set()
        for sentence in sentences(body):
            if not any(character.isdigit() for character in sentence) and not _FREQUENCY.search(sentence):
                continue
            label = _label_for(sentence)
            if label is None or label in seen:
                continue
            value = _value_for(sentence)
            if not value:
                continue
            seen.add(label)
            facts.append(
                Fact(
                    fact_id=f"fact-{len(facts) + 1}",
                    label=label,
                    value=value,
                    query=f"{label} {value} policy",
                )
            )
            if len(facts) >= self._max_facts:
                break
        return Premise(
            text=first,
            entity=document.title.split("—", 1)[0].strip(),
            facts=facts,
            lexical_query=" ".join(fact.label for fact in facts),
            semantic_query=f"What later policy changes {', '.join(fact.label for fact in facts)}?",
        )


def _overlap(text: str, terms: Iterable[str]) -> int:
    words = set(tokenize(text))
    return sum(1 for term in terms if term in words)


def _kind_for(source_text: str, fact: Fact) -> str:
    lowered = source_text.lower()
    if any(word in lowered for word in ("correct", "no longer", "replaces the value", "false")):
        return "false"
    if "supersed" in lowered:
        return "outdated"
    if "encrypt" in fact.label.lower():
        return "false"
    if any(word in lowered for word in ("also", "additional", "guidance", "clock")):
        return "context"
    return "outdated"


class RuleBasedAnnotator:
    """Compare each target fact with fact-specific retrieved passages."""

    def __init__(self, *, per_fact_limit: int = 6) -> None:
        self._per_fact_limit = max(1, per_fact_limit)

    def annotate(
        self,
        document: Document,
        premise: Premise,
        retriever: HybridRetriever,
        documents: dict[str, Document],
    ) -> list[Annotation]:
        allowed = set(documents) - {document.doc_id}
        annotations: list[Annotation] = []
        for fact in premise.facts:
            lexical = retriever.search_lexical(fact.query or fact.label, limit=self._per_fact_limit, doc_ids=allowed)
            fused = retriever.search(fact.query or fact.label, limit=self._per_fact_limit, doc_ids=allowed)
            candidates = list({chunk.chunk_id: chunk for chunk in [*lexical, *fused]}.values())
            chosen = self._choose(candidates, fact)
            if chosen is None:
                continue
            chunk, quote, source_value = chosen
            kind = _kind_for(chunk.text, fact)
            annotations.append(
                Annotation(
                    annotation_id=f"{document.doc_id}:{kind}:{len(annotations) + 1:02d}",
                    kind=kind,  # type: ignore[arg-type]
                    claim=f"{fact.label}: target says {fact.value}; source says {source_value}",
                    doc_id=document.doc_id,
                    ref_doc_id=chunk.doc_id,
                    quote=quote,
                    quote_state="unchecked",
                    chunk_id=chunk.chunk_id,
                    detail=(
                        "Later policy supersedes the target."
                        if kind == "outdated"
                        else "Source contradicts the target."
                        if kind == "false"
                        else "Additional context changes how the target reads."
                    ),
                )
            )
        return annotations

    def _choose(self, candidates: list[Chunk], fact: Fact) -> tuple[Chunk, str, str] | None:
        terms = set(tokenize(f"{fact.label} {fact.query}"))
        for chunk in candidates:
            for sentence in sentences(chunk.text):
                value = _value_for(sentence)
                if not value:
                    continue
                if _overlap(sentence, terms) < 2:
                    continue
                if value.lower() == fact.value.lower():
                    continue
                return chunk, sentence, value
        return None


def normalise_whitespace(text: str) -> str:
    return " ".join(text.split())


class QuoteVerifier:
    """Mechanical evidence check: quote must exist in the named source."""

    def verify(
        self,
        annotation: Annotation,
        documents: dict[str, Document],
        retriever: HybridRetriever,
    ) -> Annotation:
        if not annotation.quote:
            return annotation.model_copy(update={"quote_state": "unchecked"})
        if not annotation.ref_doc_id or annotation.ref_doc_id not in documents:
            return annotation.model_copy(update={"quote_state": "unchecked"})
        source = documents[annotation.ref_doc_id].text
        quote = normalise_whitespace(annotation.quote)
        if quote not in normalise_whitespace(source):
            return annotation.model_copy(update={"quote_state": "no", "chunk_id": None})
        chunk_id = next(
            (
                chunk.chunk_id
                for chunk in retriever.chunks
                if chunk.doc_id == annotation.ref_doc_id and quote in normalise_whitespace(chunk.text)
            ),
            None,
        )
        return annotation.model_copy(update={"quote_state": "verbatim", "chunk_id": chunk_id})


class Pipeline:
    """Run premise, retrieval, annotation, and verification for one target."""

    def __init__(
        self,
        documents: list[Document],
        *,
        retriever: HybridRetriever | None = None,
        premise_extractor: PremiseExtractor | None = None,
        annotator: Annotator | None = None,
    ) -> None:
        if not documents:
            raise ValueError("at least one document is required")
        self._documents = {document.doc_id: document for document in documents}
        targets = [document for document in documents if document.kind == "target"]
        if len(targets) != 1:
            raise ValueError(f"expected exactly one target, found {len(targets)}")
        self._target = targets[0]
        self._retriever = retriever or HybridRetriever(chunk_corpus(documents))
        self._premise_extractor = premise_extractor or RuleBasedPremiseExtractor()
        self._annotator = annotator or RuleBasedAnnotator()
        self._verifier = QuoteVerifier()

    def run(self, *, extra_annotations: list[Annotation] | None = None) -> PipelineResult:
        premise = self._premise_extractor.extract(self._target)
        allowed = set(self._documents) - {self._target.doc_id}
        contexts = cap_per_document(
            self._retriever.search_with_queries(
                lexical_query=premise.lexical_query or premise.text,
                semantic_query=premise.semantic_query or premise.text,
                limit=12,
                doc_ids=allowed,
            ),
            per_document=2,
            limit=8,
        )
        proposed = self._annotator.annotate(self._target, premise, self._retriever, self._documents)
        if extra_annotations:
            proposed.extend(extra_annotations)
        annotations = [self._verifier.verify(annotation, self._documents, self._retriever) for annotation in proposed]
        return PipelineResult(
            target_id=self._target.doc_id,
            premise=premise,
            contexts=contexts,
            annotations=annotations,
        )
