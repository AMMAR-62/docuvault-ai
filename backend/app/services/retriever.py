"""Explicit, Inspectable RBAC-Enforced Hybrid Retrieval & Cited Q&A Pipeline."""

import time
import uuid
from typing import Any, Dict, List, Literal, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog
from app.security import SecurityContext, validate_security_context
from app.services.citations import validate_and_prune_citations
from app.services.clients import CohereRerankClient, GeminiClient
from app.vectorstore.qdrant_store import QdrantHybridStore, get_vector_store


class HybridRAGRetriever:
    """
    Executes the 4-stage enterprise retrieval pipeline:
      1. Validate SecurityContext(tenant_id, role)
      2. Qdrant RBAC-filtered Hybrid Search (Dense + Sparse BM25 via RRF)
      3. Cohere Rerank (with graceful fallback to RRF ordering)
      4. Cited Generation + Exact Citation Validation + Audit Log
    """

    def __init__(
        self,
        vector_store: Optional[QdrantHybridStore] = None,
        gemini_client: Optional[GeminiClient] = None,
        rerank_client: Optional[CohereRerankClient] = None,
    ) -> None:
        self.store = vector_store or get_vector_store()
        self.gemini = gemini_client or GeminiClient()
        self.reranker = rerank_client or CohereRerankClient()

    async def retrieve_chunks(
        self,
        ctx: SecurityContext,
        query: str,
        mode: Literal["dense", "sparse", "hybrid"] = "hybrid",
        use_rerank: bool = True,
        top_k: int = 5,
    ) -> Dict[str, Any]:
        """Retrieve authorized chunks only. Raises SecurityContextError if ctx is missing."""
        validated = validate_security_context(ctx)
        t0 = time.perf_counter()

        query_dense = await self.gemini.embed_text(query)
        candidates = self.store.search(
            ctx=validated,
            query_text=query,
            query_dense=query_dense,
            mode=mode,
            top_k=max(top_k * 2, 8) if use_rerank else top_k,
        )

        used_fallback_rrf = False
        if use_rerank and candidates:
            final_chunks, used_fallback_rrf = await self.reranker.rerank(
                query=query,
                candidates=candidates,
                top_n=top_k,
            )
        else:
            final_chunks = candidates[:top_k]

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "chunks": final_chunks,
            "latency_ms": latency_ms,
            "used_fallback_rrf": used_fallback_rrf,
        }

    async def query_and_cite(
        self,
        db: Optional[AsyncSession],
        ctx: SecurityContext,
        question: str,
        mode: Literal["dense", "sparse", "hybrid"] = "hybrid",
        use_rerank: bool = True,
        top_k: int = 5,
    ) -> Dict[str, Any]:
        """Run full RAG pipeline, validate citations, and write audit log."""
        validated = validate_security_context(ctx)
        t0 = time.perf_counter()

        retrieval = await self.retrieve_chunks(
            ctx=validated,
            query=question,
            mode=mode,
            use_rerank=use_rerank,
            top_k=top_k,
        )
        chunks: List[Dict[str, Any]] = retrieval["chunks"]

        raw_answer = await self.gemini.generate_cited_answer(question, chunks)
        validation = validate_and_prune_citations(raw_answer, chunks)
        total_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        if db is not None:
            db.add(
                AuditLog(
                    id=f"aud-{uuid.uuid4().hex[:10]}",
                    tenant_id=validated.tenant_id,
                    user_id=validated.user_id,
                    role=validated.role.value,
                    action=f"rag_query:{mode}",
                    query=question,
                    retrieved_chunk_ids=[c["chunk_id"] for c in chunks],
                    latency_ms=total_latency_ms,
                )
            )
            await db.commit()

        return {
            "answer": validation.cleaned_answer,
            "citations": validation.valid_citations,
            "stripped_citations": validation.stripped_citations,
            "retrieved_chunks": chunks,
            "tenant_id": validated.tenant_id,
            "role": validated.role.value,
            "mode": mode,
            "used_rerank": use_rerank,
            "used_fallback_rrf": retrieval["used_fallback_rrf"],
            "latency_ms": total_latency_ms,
        }
