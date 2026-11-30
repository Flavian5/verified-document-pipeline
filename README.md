# Verified Document Pipeline

**A document review that checks its own quotes.**

This is a small, inspectable pipeline for a hard problem: a target document makes
claims, a later document may update or contradict them, and a model-generated
summary is not evidence. The pipeline separates the two jobs:

- the model (or a deterministic extractor) proposes a change;
- a mechanical verifier checks that the quoted passage actually exists in the
  document it names.

A claim without a verbatim source quote is stored as `no` and cannot be
published. Rejected rows stay in the report so the failure is visible.

This is a clean-room public demo derived from the ideas in an internal
“Pipeline C” spike. The corpus is synthetic; no client, employer, or patient
data is included.

## What the demo shows

- **Premise and fact extraction** — find the target’s material claims.
- **Two retrieval arms** — BM25 plus a deterministic dense embedder, fused with
  reciprocal rank fusion.
- **Fact-specific retrieval** — ask for the fact. Exact values use the lexical
  arm directly; paraphrases use the fused ranking.
- **Per-document context cap** — one long document cannot crowd out a short
  amendment.
- **Source-bound annotation** — every proposed change names a source document
  and carries a contiguous quote.
- **Deterministic quote verification** — the quote must be present in that
  source; otherwise it is rejected.
- **A review report** — publishable findings and rejected proposals in one
  Markdown file.

## Quickstart

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev
uv run pytest -q
uv run python -m verified_pipeline
```

The demo writes:

```text
reports/demo/report.md
reports/demo/result.json
```

Open `reports/demo/report.md` first. It is the artifact a reviewer should read.
A committed copy of the current output is in
[`examples/demo-report.md`](examples/demo-report.md).

## Architecture

```text
target document
      │
      ▼
┌──────────────┐
│ S1 premise   │  facts + retrieval queries
└──────┬───────┘
       ▼
┌──────────────────────────────┐
│ S2 hybrid retrieval          │
│ BM25 arm + dense arm → RRF   │
└──────┬───────────────────────┘
       ▼
┌──────────────┐
│ S3 context   │  cap per document, keep provenance
└──────┬───────┘
       ▼
┌──────────────────────────────┐
│ S4 annotation                │
│ proposed claim + named quote │
└──────┬───────────────────────┘
       ▼
┌──────────────────────────────┐
│ deterministic quote check    │
│ verbatim → publish           │
│ missing/altered → reject     │
└──────────────────────────────┘
```

The demo uses a deterministic premise extractor and annotator so it runs with no
API key. Both are protocols: an LLM implementation can replace them without
changing the verifier or the report.

## Example findings

The synthetic target is a 2025 vendor security memo. The 2026 policy changes:

| Target says | Source says | Kind |
|---|---|---|
| Audit logs retained for 180 days | 365 days | outdated |
| Encryption uses AES-128 | AES-256 | false |
| Annual penetration test | Twice per year | outdated |
| Incidents reported within 72 hours | Within 24 hours | outdated |

The demo also injects one deliberate false quote as a negative control:

> “Vendors must retain audit logs for 999 days.”

That quote does not exist in the source. A correct run produces **5 proposed
findings, 4 publishable, 1 rejected**. The rejected row stays in the report with
`quote_state = no`. If it is ever published, the verifier is broken.

The exact output is in `reports/demo/report.md` after a run.

## Design decisions

**The verifier is the trust boundary.** The annotator is allowed to be wrong.
The verifier is not allowed to guess. It normalizes whitespace and checks a
contiguous quote against the named source.

**Rejected evidence is kept.** A report that only shows accepted findings hides
the most important failure mode. The report includes `quote_state` and a
`publish`/`reject` status for every proposal.

**Offline by default.** The demo embedder is a deterministic hashing embedder,
not a claim about semantic quality. It makes the pipeline reproducible and
testable without network access. Swap it for an API-backed embedder when the
retrieval quality matters more than the demo’s zero-dependency run.

**Synthetic corpus.** The public corpus is fictional. The repository does not
contain client documents, patient data, employer code, or private prompts.

## Limitations

- The deterministic extractor and annotator are demo logic, not a benchmark.
- The hashing embedder is a retrieval stand-in, not a semantic model.
- The verifier checks exact (whitespace-normalized) quotes; it does not verify
  paraphrase, tables that were reflowed by a PDF extractor, or OCR noise.
- There is no production ingestion, authentication, persistence, or queue.
- The sample is intentionally small. A real review needs document versioning,
  access control, and a human sign-off.

## Extending it

Implement `PremiseExtractor` or `Annotator` in
`src/verified_pipeline/engine.py`. Return the same Pydantic models. Keep the
quote verifier unchanged; it is the part that makes the result auditable.

## License

MIT. See `LICENSE`.
