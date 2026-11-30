"""Command-line entry point for the demo."""

from __future__ import annotations

import argparse
from pathlib import Path

from .corpus import chunk_corpus, load_corpus
from .engine import Pipeline
from .models import Annotation, PipelineResult
from .report import write_report
from .retrieval import HybridRetriever


def _negative_control(target_id: str, ref_doc_id: str) -> Annotation:
    """A deliberate false quote, used to show the rejection path."""
    return Annotation(
        annotation_id=f"{target_id}:false:negative-control",
        kind="false",
        claim="[negative control] audit log retention: target says 180 days; source says 999 days",
        doc_id=target_id,
        ref_doc_id=ref_doc_id,
        quote="Vendors must retain audit logs for 999 days.",
        quote_state="unchecked",
        detail="This quote is not in the source and must be rejected.",
    )


def build_result(corpus_dir: Path, *, negative_control: bool = True) -> PipelineResult:
    """Run the deterministic demo and return the inspectable result.

    The CLI and the local UI both use this function so they exercise exactly
    the same premise, retrieval, annotation, and quote-verification path.
    """
    documents = load_corpus(corpus_dir)
    chunks = chunk_corpus(documents)
    target = next(document for document in documents if document.kind == "target")
    reference = next(
        document for document in documents if document.kind == "reference" and "audit logs" in document.text.lower()
    )
    extra = [_negative_control(target.doc_id, reference.doc_id)] if negative_control else None
    return Pipeline(documents, retriever=HybridRetriever(chunks)).run(extra_annotations=extra)


def run(corpus_dir: Path, out_dir: Path, *, negative_control: bool = True) -> tuple[int, int, int]:
    result = build_result(corpus_dir, negative_control=negative_control)
    markdown_path, json_path = write_report(result, out_dir)
    print(f"Wrote {markdown_path}")
    print(f"Wrote {json_path}")
    print(
        f"Findings: {len(result.annotations)} proposed, "
        f"{len(result.published)} publishable, {len(result.rejected)} rejected"
    )
    return len(result.annotations), len(result.published), len(result.rejected)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the verified document pipeline demo.")
    parser.add_argument("--corpus", type=Path, default=Path("data/corpus"), help="Directory of Markdown documents.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("reports/demo"),
        help="Directory for report.md and result.json.",
    )
    parser.add_argument(
        "--no-negative-control",
        action="store_true",
        help="Do not inject the deliberate false quote that demonstrates rejection.",
    )
    args = parser.parse_args(argv)
    try:
        run(args.corpus, args.out, negative_control=not args.no_negative_control)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
