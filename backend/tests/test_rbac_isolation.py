"""Tests proving strict multi-tenant RBAC isolation inside Qdrant vector queries."""

import pytest
from qdrant_client import QdrantClient

from app.security import Role, SecurityContext, SecurityContextError, validate_security_context
from app.services.clients import GeminiClient
from app.services.retriever import HybridRAGRetriever
from app.services.seed import SEED_DOCUMENTS
from app.vectorstore.qdrant_store import QdrantHybridStore


@pytest.mark.asyncio
async def test_security_context_required():
    """Omitting SecurityContext must raise SecurityContextError."""
    with pytest.raises(SecurityContextError):
        validate_security_context(None)  # type: ignore[arg-type]

    store = QdrantHybridStore(client=QdrantClient(":memory:"))
    with pytest.raises(SecurityContextError):
        store.search(ctx=None, query_text="bonus", query_dense=[0.1] * 768)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_guest_receives_zero_chunks_from_admin_docs():
    """
    RBAC isolation test:
    `Guest` in acme_corp must receive ZERO chunks from Admin-only docs
    (e.g., Executive Compensation & HR Policy 2026) and Finance-only docs.
    """
    store = QdrantHybridStore(client=QdrantClient(":memory:"))
    gemini = GeminiClient()
    store.ensure_collection()

    for doc in SEED_DOCUMENTS:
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
        store.upsert_chunks(SecurityContext(tenant_id=doc["tenant_id"], role=Role.ADMIN), payloads)

    retriever = HybridRAGRetriever(vector_store=store, gemini_client=gemini)

    # 1. Admin CAN retrieve executive HR policy
    admin_res = await retriever.retrieve_chunks(
        ctx=SecurityContext(tenant_id="acme_corp", role=Role.ADMIN),
        query="executive annual performance bonus RSU vesting",
        mode="hybrid",
        top_k=5,
    )
    admin_doc_ids = {c["doc_id"] for c in admin_res["chunks"]}
    assert "doc-acme-hr-exec" in admin_doc_ids

    # 2. Guest MUST receive ZERO chunks from Admin-only or Finance-only docs
    guest_res = await retriever.retrieve_chunks(
        ctx=SecurityContext(tenant_id="acme_corp", role=Role.GUEST),
        query="executive annual performance bonus RSU vesting invoice INV-2026-8841",
        mode="hybrid",
        top_k=10,
    )
    guest_doc_ids = {c["doc_id"] for c in guest_res["chunks"]}
    assert "doc-acme-hr-exec" not in guest_doc_ids
    assert "doc-acme-invoice-q4" not in guest_doc_ids

    # 3. Cross-tenant isolation: acme_corp Admin must NEVER see finedge_labs docs
    cross_res = await retriever.retrieve_chunks(
        ctx=SecurityContext(tenant_id="acme_corp", role=Role.ADMIN),
        query="FinEdge Basel-III CET1 Capital Ratio",
        mode="hybrid",
        top_k=10,
    )
    cross_tenants = {c["tenant_id"] for c in cross_res["chunks"]}
    assert "finedge_labs" not in cross_tenants
