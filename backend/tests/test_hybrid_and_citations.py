"""Tests for Hybrid RRF retrieval and Exact Citation Validation (anti-hallucination)."""

import pytest
from qdrant_client import QdrantClient

from app.security import Role, SecurityContext
from app.services.citations import validate_and_prune_citations
from app.services.clients import GeminiClient
from app.services.retriever import HybridRAGRetriever
from app.services.seed import SEED_DOCUMENTS
from app.vectorstore.qdrant_store import QdrantHybridStore


def test_citation_validator_strips_hallucinated_citations():
    """Hallucinated citations not present in retrieved chunks must be stripped and flagged."""
    retrieved = [
        {
            "chunk_id": "acme-inv-p1-tbl",
            "doc_id": "doc-acme-invoice-q4",
            "doc_title": "Q4 Scanned Vendor Invoice Ledger",
            "page_number": 1,
            "section_title": "Q4 Cloud & GPU Infrastructure Invoices",
            "chunk_type": "table",
            "score": 0.92,
            "content": "INV-2026-8841 CoreCompute GPU Cloud $154,070.00",
            "raw_markdown": "| INV-2026-8841 | $154,070.00 |",
        }
    ]
    llm_output = (
        "The CoreCompute invoice total is $154,070.00 [Q4 Scanned Vendor Invoice Ledger, p.1]. "
        "Also see the secret memo [Hallucinated Secret Doc, p.99] and wrong page [Q4 Scanned Vendor Invoice Ledger, p.5]."
    )

    result = validate_and_prune_citations(llm_output, retrieved)
    assert "[Q4 Scanned Vendor Invoice Ledger, p.1]" in result.cleaned_answer
    assert "[Hallucinated Secret Doc, p.99]" not in result.cleaned_answer
    assert "[Q4 Scanned Vendor Invoice Ledger, p.5]" not in result.cleaned_answer
    assert len(result.stripped_citations) == 2
    assert len(result.valid_citations) == 1
    assert result.valid_citations[0]["chunk_id"] == "acme-inv-p1-tbl"


@pytest.mark.asyncio
async def test_hybrid_rrf_retrieval_and_cited_answer():
    """Hybrid RRF + Rerank should surface exact invoice table and produce valid inline citations."""
    store = QdrantHybridStore(client=QdrantClient(":memory:"))
    gemini = GeminiClient()
    store.ensure_collection()

    doc = SEED_DOCUMENTS[0]  # Q4 Scanned Vendor Invoice Ledger
    payloads = []
    for ch in doc["chunks"]:
        vec = await gemini.embed_text(f"{ch['section_title']}\n{ch['content']}")
        payloads.append(
            {
                "chunk_id": ch["chunk_id"],
                "doc_id": doc["id"],
                "doc_title": doc["title"],
                "tenant_id": doc["tenant_id"],
                "allowed_roles": doc["allowed_roles"],
                "page_number": ch["page_number"],
                "chunk_type": ch["chunk_type"],
                "section_title": ch["section_title"],
                "content": ch["content"],
                "raw_markdown": ch["content"],
                "dense_vector": vec,
            }
        )
    store.upsert_chunks(SecurityContext(tenant_id="acme_corp", role=Role.FINANCE), payloads)

    retriever = HybridRAGRetriever(vector_store=store, gemini_client=gemini)
    res = await retriever.query_and_cite(
        db=None,
        ctx=SecurityContext(tenant_id="acme_corp", role=Role.FINANCE),
        question="What is the total due for INV-2026-8841 CoreCompute GPU Cloud?",
        mode="hybrid",
        use_rerank=True,
        top_k=3,
    )

    assert res["stripped_citations"] == []
    assert len(res["citations"]) >= 1
    assert "154,070.00" in res["answer"]
    assert "[Q4 Scanned Vendor Invoice Ledger, p.1]" in res["answer"]
