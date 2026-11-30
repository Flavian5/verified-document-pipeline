from pathlib import Path

import pytest

from verified_pipeline.corpus import chunk_corpus, load_corpus
from verified_pipeline.engine import Pipeline, QuoteVerifier, RuleBasedPremiseExtractor
from verified_pipeline.models import Annotation
from verified_pipeline.report import render_markdown
from verified_pipeline.retrieval import HybridRetriever

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "corpus"


@pytest.fixture()
def documents():
    return load_corpus(CORPUS)


@pytest.fixture()
def retriever(documents):
    return HybridRetriever(chunk_corpus(documents))


def test_bm25_finds_the_policy_change(documents, retriever):
    results = retriever.search("audit log retention days", limit=5)
    assert results
    assert results[0].doc_id == "ref-security-policy-2026"
    assert "365 days" in results[0].text


def test_premise_extracts_material_facts(documents):
    target = next(document for document in documents if document.kind == "target")
    premise = RuleBasedPremiseExtractor().extract(target)
    labels = {fact.label for fact in premise.facts}
    assert "audit log retention" in labels
    assert "encryption at rest" in labels
    assert "penetration test frequency" in labels
    assert "security incident notification" in labels


def test_quote_verifier_rejects_a_fabricated_quote(documents, retriever):
    annotation = Annotation(
        annotation_id="target:false:99",
        kind="false",
        claim="Fabricated claim",
        doc_id="target-vendor-memo",
        ref_doc_id="ref-security-policy-2026",
        quote="Vendors must retain audit logs for 999 days.",
        quote_state="unchecked",
    )
    verified = QuoteVerifier().verify(annotation, {doc.doc_id: doc for doc in documents}, retriever)
    assert verified.quote_state == "no"
    assert not verified.publishable


def test_quote_verifier_rejects_the_wrong_document(documents, retriever):
    annotation = Annotation(
        annotation_id="target:false:98",
        kind="false",
        claim="Wrong source",
        doc_id="target-vendor-memo",
        ref_doc_id="ref-notification-guidance",
        quote="Vendors must retain audit logs for 365 days.",
        quote_state="unchecked",
    )
    verified = QuoteVerifier().verify(annotation, {doc.doc_id: doc for doc in documents}, retriever)
    assert verified.quote_state == "no"


def test_quote_verifier_accepts_whitespace_variation(documents, retriever):
    annotation = Annotation(
        annotation_id="target:false:97",
        kind="false",
        claim="Whitespace check",
        doc_id="target-vendor-memo",
        ref_doc_id="ref-security-policy-2026",
        quote="Vendors must retain   audit logs\nfor 365 days.",
        quote_state="unchecked",
    )
    verified = QuoteVerifier().verify(annotation, {doc.doc_id: doc for doc in documents}, retriever)
    assert verified.quote_state == "verbatim"


def test_pipeline_publishes_only_source_bound_quotes(documents, retriever):
    result = Pipeline(documents, retriever=retriever).run()
    assert result.target_id == "target-vendor-memo"
    assert len(result.premise.facts) >= 4
    assert len(result.annotations) >= 4
    assert result.published
    assert {annotation.kind for annotation in result.annotations} >= {"outdated", "false"}
    for annotation in result.published:
        assert annotation.ref_doc_id
        assert annotation.quote
        source = next(doc for doc in documents if doc.doc_id == annotation.ref_doc_id)
        assert annotation.quote in source.text


def test_negative_control_is_rejected(documents, retriever):
    from verified_pipeline.cli import _negative_control

    target = next(document for document in documents if document.kind == "target")
    reference = next(document for document in documents if document.kind == "reference")
    result = Pipeline(documents, retriever=retriever).run(
        extra_annotations=[_negative_control(target.doc_id, reference.doc_id)]
    )
    rejected = result.rejected
    assert len(rejected) == 1
    assert rejected[0].quote_state == "no"
    assert not rejected[0].publishable


def test_report_contains_publish_and_reject_language(documents, retriever):
    result = Pipeline(documents, retriever=retriever).run()
    report = render_markdown(result)
    assert "# Verified Document Review" in report
    assert "Publishable" in report
    assert "A claim is publishable only when its quote is found verbatim" in report


def test_cap_per_document_keeps_the_context_balanced():
    from verified_pipeline.models import Chunk
    from verified_pipeline.retrieval import cap_per_document

    chunks = [Chunk(chunk_id=f"a:{index}", doc_id="a", title="A", section="S", text="x") for index in range(5)] + [
        Chunk(chunk_id="b:0", doc_id="b", title="B", section="S", text="y")
    ]
    kept = cap_per_document(chunks, per_document=2, limit=8)
    assert [chunk.doc_id for chunk in kept] == ["a", "a", "b"]


def test_cli_demo_writes_a_rejected_row(tmp_path):
    from verified_pipeline.cli import run

    assert run(CORPUS, tmp_path, negative_control=True) == (5, 4, 1)
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "| no | reject |" in report
