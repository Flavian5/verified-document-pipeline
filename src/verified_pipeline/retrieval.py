"""Two retrieval arms: BM25 and a deterministic dense demo embedder.

The dense arm is intentionally lightweight.  A public demo should run offline,
and the point of the pipeline is the evidence check, not a benchmark of an
embedding vendor.  Swap ``HashingEmbedder`` for an API-backed embedder without
changing the retriever.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from typing import Protocol

from .models import Chunk

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "this",
        "to",
        "was",
        "were",
        "which",
        "with",
    }
)
_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "retention": ("retain", "retained", "logs"),
    "encryption": ("encrypt", "encrypted", "aes"),
    "penetration": ("pentest", "testing", "test"),
    "notification": ("notify", "reported", "incident"),
    "frequency": ("annual", "year", "twice"),
}


def tokenize(text: str) -> list[str]:
    return [token for token in _WORD.findall(text.lower()) if len(token) > 1 and token not in _STOP]


def query_terms(query: str) -> list[str]:
    terms: list[str] = []
    for token in tokenize(query):
        if token not in terms:
            terms.append(token)
        for synonym in _EXPANSIONS.get(token, ()):
            if synonym not in terms:
                terms.append(synonym)
    return terms


class Embedder(Protocol):
    @property
    def model(self) -> str: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    """Deterministic hashed bag-of-words; no network, no API key."""

    def __init__(self, dimensions: int = 256) -> None:
        self._dimensions = max(32, dimensions)

    @property
    def model(self) -> str:
        return f"hashing-{self._dimensions}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vector = [0.0] * self._dimensions
            for token in tokenize(text):
                digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
                index = int.from_bytes(digest, "big") % self._dimensions
                vector[index] += 1.0
            norm = math.sqrt(sum(value * value for value in vector))
            vectors.append([value / norm for value in vector] if norm else vector)
        return vectors


class BM25Index:
    """A small, deterministic BM25 index over chunks."""

    def __init__(self, chunks: list[Chunk], *, k1: float = 1.5, b: float = 0.75) -> None:
        self._chunks = chunks
        self._tokens = [tokenize(chunk.text) for chunk in chunks]
        self._counts = [Counter(tokens) for tokens in self._tokens]
        self._lengths = [len(tokens) for tokens in self._tokens]
        self._average_length = (sum(self._lengths) / len(self._lengths)) if self._lengths else 1.0
        self._document_frequency: Counter[str] = Counter()
        for tokens in self._tokens:
            self._document_frequency.update(set(tokens))
        self._k1 = k1
        self._b = b

    @property
    def chunks(self) -> list[Chunk]:
        return self._chunks

    def search(
        self,
        query: str,
        *,
        limit: int,
        doc_ids: set[str] | None = None,
    ) -> list[Chunk]:
        terms = query_terms(query)
        if not terms or not self._chunks:
            return []
        total = len(self._chunks)
        scored: list[tuple[float, int]] = []
        for index, counts in enumerate(self._counts):
            chunk = self._chunks[index]
            if doc_ids is not None and chunk.doc_id not in doc_ids:
                continue
            length = self._lengths[index] or 1
            score = 0.0
            for term in terms:
                frequency = counts.get(term, 0)
                if not frequency:
                    continue
                document_frequency = self._document_frequency.get(term, 0)
                idf = math.log(1 + (total - document_frequency + 0.5) / (document_frequency + 0.5))
                denominator = frequency + self._k1 * (1 - self._b + self._b * length / self._average_length)
                score += idf * (frequency * (self._k1 + 1)) / denominator
            if score > 0:
                scored.append((score, index))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [self._chunks[index].model_copy(update={"score": score}) for score, index in scored[: max(1, limit)]]


class DenseIndex:
    """Cosine search over precomputed vectors."""

    def __init__(self, chunks: list[Chunk], embedder: Embedder) -> None:
        self._chunks = chunks
        self._embedder = embedder
        self._vectors = embedder.embed([chunk.text for chunk in chunks])

    @property
    def chunks(self) -> list[Chunk]:
        return self._chunks

    def search(self, query: str, *, limit: int, doc_ids: set[str] | None = None) -> list[Chunk]:
        if not self._chunks:
            return []
        query_vector = self._embedder.embed([query])[0]
        scored: list[tuple[float, int]] = []
        for index, vector in enumerate(self._vectors):
            chunk = self._chunks[index]
            if doc_ids is not None and chunk.doc_id not in doc_ids:
                continue
            score = sum(left * right for left, right in zip(query_vector, vector, strict=False))
            if score > 0:
                scored.append((score, index))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [self._chunks[index].model_copy(update={"score": score}) for score, index in scored[: max(1, limit)]]


class HybridRetriever:
    """BM25 plus dense retrieval, fused with reciprocal rank fusion."""

    def __init__(self, chunks: list[Chunk], *, embedder: Embedder | None = None, rrf_k: int = 60) -> None:
        self._chunks = chunks
        self._by_id = {chunk.chunk_id: chunk for chunk in chunks}
        self._lexical = BM25Index(chunks)
        self._dense = DenseIndex(chunks, embedder or HashingEmbedder())
        self._rrf_k = max(1, rrf_k)

    @property
    def chunks(self) -> list[Chunk]:
        return self._chunks

    def search(
        self,
        query: str,
        *,
        limit: int = 8,
        doc_ids: set[str] | None = None,
    ) -> list[Chunk]:
        return self.search_with_queries(
            lexical_query=query,
            semantic_query=query,
            limit=limit,
            doc_ids=doc_ids,
        )

    def search_lexical(
        self,
        query: str,
        *,
        limit: int = 8,
        doc_ids: set[str] | None = None,
    ) -> list[Chunk]:
        """Exact-value checks should not be diluted by the dense arm."""
        return self._lexical.search(query, limit=limit, doc_ids=doc_ids)

    def search_with_queries(
        self,
        *,
        lexical_query: str,
        semantic_query: str,
        limit: int = 8,
        doc_ids: set[str] | None = None,
    ) -> list[Chunk]:
        pool = max(limit * 5, 20)
        lexical = self._lexical.search(lexical_query, limit=pool, doc_ids=doc_ids)
        dense = self._dense.search(semantic_query, limit=pool, doc_ids=doc_ids)
        scores: dict[str, float] = {}
        chunks: dict[str, Chunk] = {}
        for ranking in (lexical, dense):
            for rank, chunk in enumerate(ranking, start=1):
                scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0.0) + 1.0 / (self._rrf_k + rank)
                chunks.setdefault(chunk.chunk_id, chunk)
        ordered = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))
        return [
            chunks[chunk_id].model_copy(update={"score": scores[chunk_id]}) for chunk_id in ordered[: max(1, limit)]
        ]


def cap_per_document(chunks: list[Chunk], *, per_document: int = 2, limit: int = 8) -> list[Chunk]:
    """Keep one long document from crowding out a short amendment."""
    counts: dict[str, int] = {}
    kept: list[Chunk] = []
    for chunk in chunks:
        if counts.get(chunk.doc_id, 0) >= per_document:
            continue
        counts[chunk.doc_id] = counts.get(chunk.doc_id, 0) + 1
        kept.append(chunk)
        if len(kept) >= limit:
            break
    return kept
