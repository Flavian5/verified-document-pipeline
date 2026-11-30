"""Render a pipeline result as a Markdown review and a JSON artifact."""

from __future__ import annotations

from pathlib import Path

from .models import Annotation, PipelineResult


def _cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _annotation_row(annotation: Annotation, index: int) -> str:
    status = "publish" if annotation.publishable else "reject"
    source = annotation.ref_doc_id or "—"
    quote = annotation.quote or "—"
    return (
        f"| {index} | {annotation.kind} | {_cell(annotation.claim)} | `{source}` | "
        f"{_cell(quote)} | {annotation.quote_state} | {status} |"
    )


def render_markdown(result: PipelineResult) -> str:
    """A human-readable review that keeps rejected evidence visible."""
    lines = [
        "# Verified Document Review",
        "",
        f"**Target:** `{result.target_id}`",
        "",
        "## Premise",
        "",
        result.premise.text,
        "",
        "## Material facts",
        "",
        "| # | Label | Target value |",
        "|---|---|---|",
    ]
    for index, fact in enumerate(result.premise.facts, start=1):
        lines.append(f"| {index} | {_cell(fact.label)} | {_cell(fact.value)} |")
    if not result.premise.facts:
        lines.append("| — | No material facts found | — |")

    lines += [
        "",
        "## Retrieved context",
        "",
        "| # | Document | Section | Score |",
        "|---|---|---|---|",
    ]
    for index, chunk in enumerate(result.contexts, start=1):
        lines.append(f"| {index} | `{chunk.doc_id}` | {_cell(chunk.section)} | {chunk.score:.4f} |")
    if not result.contexts:
        lines.append("| — | No context retrieved | — | — |")

    lines += [
        "",
        "## Findings",
        "",
        "| # | Kind | Claim | Source | Quote | Quote check | Status |",
        "|---|---|---|---|---|---|---|",
    ]
    if result.annotations:
        lines.extend(_annotation_row(annotation, index) for index, annotation in enumerate(result.annotations, start=1))
    else:
        lines.append("| — | — | No changes proposed | — | — | — | — |")

    lines += [
        "",
        "## Summary",
        "",
        f"- Proposed annotations: **{len(result.annotations)}**",
        f"- Publishable (verbatim quote in the named source): **{len(result.published)}**",
        f"- Rejected or unchecked: **{len(result.rejected)}**",
        "",
        "A claim is publishable only when its quote is found verbatim in the document it names. "
        "A rejected row is kept in the report so the failure is inspectable.",
        "",
    ]
    return "\n".join(lines)


def write_report(result: PipelineResult, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    markdown_path = out_dir / "report.md"
    json_path = out_dir / "result.json"
    markdown_path.write_text(render_markdown(result), encoding="utf-8")
    json_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return markdown_path, json_path
