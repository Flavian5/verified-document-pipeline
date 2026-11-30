# Architecture notes

## Why the pipeline is split into four stages

The stages exist to keep a model’s judgement away from the evidence record.

1. **Premise.** Read the target and list the facts that a later authoritative
   document could change. The output is structured: label, value, query.
2. **Retrieval.** Run a lexical arm and a dense arm, then fuse their rankings.
   The lexical arm protects exact numbers and names; the dense arm handles
   paraphrases. Fact-specific queries are important because a document-level
   theme query can miss the one passage that carries the number.
3. **Context.** Keep provenance and cap how much one document can dominate the
   context. A long document should not crowd out a short amendment.
4. **Annotation and verification.** A model proposes a change with a named
   source and a quote. The verifier normalizes whitespace and checks the quote
   against that source. A quote that is not there becomes `no`.

## Why RRF

Reciprocal rank fusion is simple, deterministic, and does not require the two
arms to produce comparable scores. BM25 scores and cosine scores live on
different scales; rank fusion avoids pretending otherwise.

## Failure modes this is designed to expose

- The model cites a source that does not contain the quote.
- The model quotes a real passage from the wrong document.
- The model turns a nearby sentence into a claim it does not support.
- The retrieval layer returns a topically similar document with no material
  change.

The report keeps a row for each failure instead of hiding it behind a summary.
