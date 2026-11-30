"""Data models for the verified document pipeline."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Document(BaseModel):
    """One source document in the demo corpus."""

    doc_id: str
    title: str
    version: str
    kind: Literal["target", "reference"]
    text: str


class Chunk(BaseModel):
    """A searchable passage with enough provenance for a citation."""

    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    score: float = 0.0


class Fact(BaseModel):
    """One material fact stated in the target document."""

    fact_id: str
    label: str
    value: str
    query: str = ""


class Premise(BaseModel):
    """The target's core assertion and the facts worth checking."""

    text: str
    entity: str
    facts: list[Fact] = Field(default_factory=list)
    lexical_query: str = ""
    semantic_query: str = ""


class Annotation(BaseModel):
    """A model-proposed change, plus the result of the mechanical quote check."""

    annotation_id: str
    kind: Literal["outdated", "false", "context"]
    claim: str
    doc_id: str
    ref_doc_id: str | None = None
    quote: str | None = None
    quote_state: Literal["verbatim", "no", "unchecked"]
    chunk_id: str | None = None
    detail: str = ""

    @property
    def publishable(self) -> bool:
        """Only a quote found verbatim in the named source may be published."""
        return self.quote_state == "verbatim" and self.ref_doc_id is not None


class PipelineResult(BaseModel):
    """Everything one target produced, ready to render or inspect as JSON."""

    target_id: str
    premise: Premise
    contexts: list[Chunk]
    annotations: list[Annotation]

    @property
    def published(self) -> list[Annotation]:
        return [item for item in self.annotations if item.publishable]

    @property
    def rejected(self) -> list[Annotation]:
        return [item for item in self.annotations if not item.publishable]
