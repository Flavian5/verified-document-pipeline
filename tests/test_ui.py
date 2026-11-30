"""Tests for the local review UI payload."""

from __future__ import annotations

from pathlib import Path

from verified_pipeline.cli import build_result
from verified_pipeline.corpus import load_corpus
from verified_pipeline.ui import result_payload

CORPUS = Path("data/corpus")


def test_ui_payload_keeps_rejected_evidence_visible() -> None:
    documents = load_corpus(CORPUS)
    result = build_result(CORPUS)
    payload = result_payload(result, documents, elapsed_ms=3)

    assert payload["summary"] == {"proposed": 5, "publishable": 4, "rejected": 1}
    assert payload["result"]["target_id"] == "target-vendor-memo"
    rejected = [row for row in payload["result"]["annotations"] if not row["publishable"]]
    assert len(rejected) == 1
    assert rejected[0]["quote_state"] == "no"
    assert "999 days" in rejected[0]["quote"]
    assert len(payload["documents"]) == 4
