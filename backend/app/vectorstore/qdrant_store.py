"""Qdrant Hybrid Vector Store (Dense + Sparse BM25 + RRF) with Strict RBAC Payload Filtering."""

import re
import uuid
import zlib
from collections import Counter
from typing import Any, Dict, List, Literal, Optional

from qdrant_client import QdrantClient, models

from app.config import get_settings
from app.security import SecurityContext, validate_security_context

TOKEN_PATTERN = re.compile(r"[a-z0-9]{2,}")
STOPWORDS = frozenset(
    {
        "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
        "have", "has", "had", "not", "but", "all", "can", "will", "into", "their",
        "about", "which", "when", "where", "what", "who", "how", "any", "only",
    }
)


def compute_sparse_vector(text: str) -> models.SparseVector:
    """Compute a deterministic BM25-compatible sparse term-frequency vector."""
    tokens = [t for t in TOKEN_PATTERN.findall(text.lower()) if t not in STOPWORDS]
    if not tokens:
        return models.SparseVector(indices=[1], values=[1.0])

    counts = Counter(tokens)
    index_weights: Dict[int, float] = {}
    for token, freq in counts.items():
        # Sublinear TF scaling (1 + log(tf))
        idx = zlib.crc32(token.encode("utf-8")) & 0x7FFFFFFF
        tf_weight = 1.0 + (freq - 1) * 0.35
        index_weights[idx] = index_weights.get(idx, 0.0) + tf_weight

    sorted_items = sorted(index_weights.items())
    return models.SparseVector(
        indices=[k for k, _ in sorted_items],
        values=[v for _, v in sorted_items],
    )


class QdrantHybridStore:
    """Manages Qdrant collection with named dense + sparse vectors and RBAC payload indexes."""

    def __init__(self, client: Optional[QdrantClient] = None) -> None:
        settings = get_settings()
        self.collection_name = settings.qdrant_collection
        self.embedding_dim = settings.embedding_dim

        if client is not None:
            self.client = client
        elif settings.qdrant_url:
            self.client = QdrantClient(
                url=settings.qdrant_url,
                api_key=settings.qdrant_api_key or None,
                timeout=15.0,
            )
        else:
            self.client = QdrantClient(location=settings.qdrant_local_path)

    def ensure_collection(self) -> None:
        """Create hybrid collection and keyword payload indexes if missing."""
        existing = [c.name for c in self.client.get_collections().collections]
        if self.collection_name not in existing:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config={
                    "dense": models.VectorParams(
                        size=self.embedding_dim,
                        distance=models.Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    "sparse": models.SparseVectorParams(
                        modifier=models.Modifier.IDF,
                    )
                },
            )

        # Create keyword payload indexes for O(1) tenant & RBAC filtering
        for field_name in ("tenant_id", "allowed_roles", "doc_id", "chunk_type"):
            try:
                self.client.create_payload_index(
                    collection_name=self.collection_name,
                    field_name=field_name,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )
            except Exception:
                # In-memory Qdrant mode may not require explicit payload index creation
                pass

    @staticmethod
    def build_rbac_filter(ctx: SecurityContext) -> models.Filter:
        """Build mandatory Qdrant Filter enforcing tenant_id and allowed_roles at DB level."""
        validated = validate_security_context(ctx)
        return models.Filter(
            must=[
                models.FieldCondition(
                    key="tenant_id",
                    match=models.MatchValue(value=validated.tenant_id),
                ),
                models.FieldCondition(
                    key="allowed_roles",
                    match=models.MatchAny(any=[validated.role.value]),
                ),
            ]
        )

    def upsert_chunks(
        self,
        ctx: SecurityContext,
        chunks: List[Dict[str, Any]],
    ) -> int:
        """Upsert chunk points into Qdrant with dense + sparse vectors and RBAC metadata."""
        validated = validate_security_context(ctx)
        self.ensure_collection()

        points: List[models.PointStruct] = []
        for chunk in chunks:
            if chunk["tenant_id"] != validated.tenant_id:
                raise PermissionError(
                    f"Cross-tenant upsert blocked: {chunk['tenant_id']} != {validated.tenant_id}"
                )
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, chunk["chunk_id"]))
            sparse_vec = compute_sparse_vector(
                f"{chunk.get('section_title', '')} {chunk['content']}"
            )
            points.append(
                models.PointStruct(
                    id=point_id,
                    vector={
                        "dense": chunk["dense_vector"],
                        "sparse": sparse_vec,
                    },
                    payload={
                        "chunk_id": chunk["chunk_id"],
                        "doc_id": chunk["doc_id"],
                        "doc_title": chunk.get("doc_title", "Untitled"),
                        "tenant_id": chunk["tenant_id"],
                        "allowed_roles": chunk["allowed_roles"],
                        "page_number": chunk["page_number"],
                        "chunk_type": chunk["chunk_type"],
                        "section_title": chunk.get("section_title", "General"),
                        "content": chunk["content"],
                        "raw_markdown": chunk.get("raw_markdown", chunk["content"]),
                    },
                )
            )

        if points:
            self.client.upsert(collection_name=self.collection_name, points=points)
        return len(points)

    def search(
        self,
        ctx: SecurityContext,
        query_text: str,
        query_dense: List[float],
        mode: Literal["dense", "sparse", "hybrid"] = "hybrid",
        top_k: int = 8,
    ) -> List[Dict[str, Any]]:
        """Execute RBAC-filtered vector search inside Qdrant (never post-filtered)."""
        validated = validate_security_context(ctx)
        self.ensure_collection()
        rbac_filter = self.build_rbac_filter(validated)
        query_sparse = compute_sparse_vector(query_text)

        if mode == "dense":
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=query_dense,
                using="dense",
                query_filter=rbac_filter,
                limit=top_k,
                with_payload=True,
            )
        elif mode == "sparse":
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=query_sparse,
                using="sparse",
                query_filter=rbac_filter,
                limit=top_k,
                with_payload=True,
            )
        else:
            # Hybrid Dense + Sparse BM25 with Reciprocal Rank Fusion (RRF) inside Qdrant
            response = self.client.query_points(
                collection_name=self.collection_name,
                prefetch=[
                    models.Prefetch(
                        query=query_dense,
                        using="dense",
                        filter=rbac_filter,
                        limit=max(top_k * 2, 12),
                    ),
                    models.Prefetch(
                        query=query_sparse,
                        using="sparse",
                        filter=rbac_filter,
                        limit=max(top_k * 2, 12),
                    ),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=top_k,
                with_payload=True,
            )

        results: List[Dict[str, Any]] = []
        for point in response.points:
            payload = dict(point.payload or {})
            payload["score"] = float(point.score or 0.0)
            results.append(payload)
        return results

    def health_check(self) -> bool:
        try:
            self.client.get_collections()
            return True
        except Exception:
            return False


_store_instance: Optional[QdrantHybridStore] = None


def get_vector_store() -> QdrantHybridStore:
    global _store_instance
    if _store_instance is None:
        _store_instance = QdrantHybridStore()
    return _store_instance
