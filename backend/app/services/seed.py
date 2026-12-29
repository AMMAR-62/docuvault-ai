"""Pre-seeded Multi-Tenant Enterprise Documents & Golden Baseline Eval Runs."""

from typing import Any, Dict, List
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChunkMetadata, Document, EvalRun, Tenant, User
from app.security import Role, SecurityContext
from app.services.clients import GeminiClient
from app.vectorstore.qdrant_store import QdrantHybridStore, get_vector_store

SEED_TENANTS = [
    {"id": "acme_corp", "name": "Acme Corp", "plan": "enterprise"},
    {"id": "finedge_labs", "name": "FinEdge Labs", "plan": "enterprise"},
]

SEED_USERS = [
    {"id": "u-acme-admin", "tenant_id": "acme_corp", "email": "admin@acme.io", "display_name": "Elena Vance (Admin)", "role": "Admin"},
    {"id": "u-acme-fin", "tenant_id": "acme_corp", "email": "cfo@acme.io", "display_name": "Marcus Chen (Finance)", "role": "Finance"},
    {"id": "u-acme-eng", "tenant_id": "acme_corp", "email": "eng@acme.io", "display_name": "Priya Patel (Engineering)", "role": "Engineering"},
    {"id": "u-acme-guest", "tenant_id": "acme_corp", "email": "guest@acme.io", "display_name": "External Auditor (Guest)", "role": "Guest"},
    {"id": "u-fin-admin", "tenant_id": "finedge_labs", "email": "admin@finedge.ai", "display_name": "David Kim (Admin)", "role": "Admin"},
    {"id": "u-fin-fin", "tenant_id": "finedge_labs", "email": "risk@finedge.ai", "display_name": "Sofia Rossi (Finance)", "role": "Finance"},
    {"id": "u-fin-eng", "tenant_id": "finedge_labs", "email": "dev@finedge.ai", "display_name": "Liam O'Connor (Engineering)", "role": "Engineering"},
    {"id": "u-fin-guest", "tenant_id": "finedge_labs", "email": "guest@finedge.ai", "display_name": "Partner Guest (Guest)", "role": "Guest"},
]

SEED_DOCUMENTS: List[Dict[str, Any]] = [
    {
        "id": "doc-acme-invoice-q4",
        "tenant_id": "acme_corp",
        "title": "Q4 Scanned Vendor Invoice Ledger",
        "filename": "acme_q4_scanned_invoices.pdf",
        "doc_type": "pdf",
        "allowed_roles": ["Admin", "Finance"],
        "page_count": 2,
        "summary": "OCR-extracted Q4 vendor invoices, line-item tax tables, and wire settlement terms.",
        "chunks": [
            {
                "chunk_id": "acme-inv-p1-tbl",
                "page_number": 1,
                "chunk_type": "table",
                "section_title": "Q4 Cloud & GPU Infrastructure Invoices",
                "content": (
                    "| Invoice ID | Vendor | Service Period | Net Amount (USD) | Tax (8.5%) | Total Due | Status |\n"
                    "| --- | --- | --- | --- | --- | --- | --- |\n"
                    "| INV-2026-8841 | CoreCompute GPU Cloud | Oct-Dec 2026 | $142,000.00 | $12,070.00 | $154,070.00 | Approved |\n"
                    "| INV-2026-8892 | Snowflake Enterprise | Q4 2026 | $38,500.00 | $3,272.50 | $41,772.50 | Paid |\n"
                    "| INV-2026-8904 | VectorScale Managed | Nov-Dec 2026 | $14,200.00 | $1,207.00 | $15,407.00 | Pending Wire |"
                ),
            },
            {
                "chunk_id": "acme-inv-p2-txt",
                "page_number": 2,
                "chunk_type": "text",
                "section_title": "Wire Settlement & Dual-Approval Controls",
                "content": (
                    "All vendor invoices exceeding $50,000 require dual sign-off from the VP of Finance "
                    "and Procurement Controller within 15 business days. CoreCompute GPU Cloud invoice "
                    "INV-2026-8841 ($154,070.00 total) is scheduled for ACH batch settlement on January 5, 2027."
                ),
            },
        ],
    },
    {
        "id": "doc-acme-hr-exec",
        "tenant_id": "acme_corp",
        "title": "Executive Compensation & HR Policy 2026",
        "filename": "acme_exec_hr_policy_confidential.pdf",
        "doc_type": "pdf",
        "allowed_roles": ["Admin"],
        "page_count": 2,
        "summary": "Strictly confidential Admin-only executive bonus bands, equity refreshers, and severance policy.",
        "chunks": [
            {
                "chunk_id": "acme-hr-p1-txt",
                "page_number": 1,
                "chunk_type": "text",
                "section_title": "Executive Bonus & Equity Refresh Bands",
                "content": (
                    "CONFIDENTIAL (Admin Only): Vice Presidents and C-Suite executives are eligible for "
                    "a 35% annual performance bonus tied to net ARR retention above 122%. Annual RSU "
                    "refreshers vest quarterly over 4 years with a 1-year double-trigger acceleration clause."
                ),
            },
            {
                "chunk_id": "acme-hr-p2-tbl",
                "page_number": 2,
                "chunk_type": "table",
                "section_title": "Executive Severance Schedule",
                "content": (
                    "| Tier | Base Continuation | COBRA Coverage | Pro-Rata Bonus |\n"
                    "| --- | --- | --- | --- |\n"
                    "| C-Suite | 12 Months | 12 Months | 100% Target |\n"
                    "| VP / SVP | 6 Months | 6 Months | 50% Target |"
                ),
            },
        ],
    },
    {
        "id": "doc-acme-api-spec",
        "tenant_id": "acme_corp",
        "title": "DocuVault Core API & Webhook Spec v2.4",
        "filename": "acme_api_spec_v24.pdf",
        "doc_type": "pdf",
        "allowed_roles": ["Admin", "Finance", "Engineering", "Guest"],
        "page_count": 2,
        "summary": "Public technical API specification covering authentication, rate limits, and webhook retries.",
        "chunks": [
            {
                "chunk_id": "acme-api-p1-txt",
                "page_number": 1,
                "chunk_type": "text",
                "section_title": "Authentication & Rate Limiting",
                "content": (
                    "All API requests must include `Authorization: Bearer <token>` and `X-Tenant-ID`. "
                    "Standard enterprise tenants receive 1,200 requests per minute with burst capacity "
                    "up to 2,000 RPM. Exceeding quota returns HTTP 429 with a `Retry-After` header."
                ),
            },
            {
                "chunk_id": "acme-api-p2-tbl",
                "page_number": 2,
                "chunk_type": "table",
                "section_title": "Endpoint SLA & Latency Targets",
                "content": (
                    "| Endpoint | Method | P50 Latency | P95 Latency | Max Payload |\n"
                    "| --- | --- | --- | --- | --- |\n"
                    "| /v2/ingest | POST | 420 ms | 1,450 ms | 50 MB |\n"
                    "| /v2/query | POST | 185 ms | 520 ms | 64 KB |\n"
                    "| /v2/webhooks/replay | POST | 95 ms | 240 ms | 1 MB |"
                ),
            },
        ],
    },
    {
        "id": "doc-finedge-basel",
        "tenant_id": "finedge_labs",
        "title": "FinEdge Basel-III Capital Adequacy Report",
        "filename": "finedge_basel3_capital_2026.pdf",
        "doc_type": "pdf",
        "allowed_roles": ["Admin", "Finance"],
        "page_count": 1,
        "summary": "FinEdge Labs CET1 capital ratio, Tier-1 leverage, and liquidity coverage tables.",
        "chunks": [
            {
                "chunk_id": "finedge-basel-p1-tbl",
                "page_number": 1,
                "chunk_type": "table",
                "section_title": "CET1 & Liquidity Coverage Ratios",
                "content": (
                    "| Metric | Q3 2026 | Q4 2026 | Regulatory Minimum |\n"
                    "| --- | --- | --- | --- |\n"
                    "| CET1 Capital Ratio | 14.2% | 14.8% | 10.5% |\n"
                    "| Liquidity Coverage Ratio (LCR) | 131% | 136% | 100% |"
                ),
            }
        ],
    },
    {
        "id": "doc-finedge-sdk",
        "tenant_id": "finedge_labs",
        "title": "FinEdge Public Developer SDK Guide",
        "filename": "finedge_sdk_quickstart.md",
        "doc_type": "md",
        "allowed_roles": ["Admin", "Engineering", "Guest"],
        "page_count": 1,
        "summary": "Developer quickstart for FinEdge Python & TypeScript streaming SDK.",
        "chunks": [
            {
                "chunk_id": "finedge-sdk-p1-txt",
                "page_number": 1,
                "chunk_type": "text",
                "section_title": "SDK Installation & Streaming Client",
                "content": (
                    "Install the FinEdge SDK via `pip install finedge-sdk`. Initialize `FinEdgeClient(api_key=...)` "
                    "and call `client.stream_quotes(symbols=['AAPL', 'MSFT'])` with automatic exponential backoff."
                ),
            }
        ],
    },
]


async def seed_database_and_vectors(
    db: AsyncSession,
    vector_store: QdrantHybridStore | None = None,
    gemini_client: GeminiClient | None = None,
) -> None:
    """Idempotently seed tenants, users, multi-tenant documents, and vector chunks."""
    store = vector_store or get_vector_store()
    gemini = gemini_client or GeminiClient()
    store.ensure_collection()

    existing_tenants = (await db.execute(select(Tenant.id))).scalars().all()
    if not existing_tenants:
        for t in SEED_TENANTS:
            db.add(Tenant(**t))
        for u in SEED_USERS:
            db.add(User(**u))
        await db.commit()

    existing_docs = set((await db.execute(select(Document.id))).scalars().all())
    for doc_def in SEED_DOCUMENTS:
        if doc_def["id"] not in existing_docs:
            db.add(
                Document(
                    id=doc_def["id"],
                    tenant_id=doc_def["tenant_id"],
                    title=doc_def["title"],
                    filename=doc_def["filename"],
                    doc_type=doc_def["doc_type"],
                    allowed_roles=doc_def["allowed_roles"],
                    page_count=doc_def["page_count"],
                    ingestion_stage="EMBED_AND_INDEX",
                    is_seeded=True,
                    summary=doc_def["summary"],
                )
            )
            for ch in doc_def["chunks"]:
                db.add(
                    ChunkMetadata(
                        id=ch["chunk_id"],
                        doc_id=doc_def["id"],
                        tenant_id=doc_def["tenant_id"],
                        allowed_roles=doc_def["allowed_roles"],
                        page_number=ch["page_number"],
                        chunk_type=ch["chunk_type"],
                        section_title=ch["section_title"],
                        content=ch["content"],
                        raw_markdown=ch["content"],
                        token_count=len(ch["content"].split()),
                    )
                )

        # Always ensure vectors are present in Qdrant (critical for :memory: mode on restart)
        qdrant_chunks: List[Dict[str, Any]] = []
        for ch in doc_def["chunks"]:
            dense_vec = await gemini.embed_text(f"{ch['section_title']}\n{ch['content']}")
            qdrant_chunks.append(
                {
                    "chunk_id": ch["chunk_id"],
                    "doc_id": doc_def["id"],
                    "doc_title": doc_def["title"],
                    "tenant_id": doc_def["tenant_id"],
                    "allowed_roles": doc_def["allowed_roles"],
                    "page_number": ch["page_number"],
                    "chunk_type": ch["chunk_type"],
                    "section_title": ch["section_title"],
                    "content": ch["content"],
                    "raw_markdown": ch["content"],
                    "dense_vector": dense_vec,
                }
            )
        ctx = SecurityContext(tenant_id=doc_def["tenant_id"], role=Role.ADMIN)
        store.upsert_chunks(ctx, qdrant_chunks)

    await db.commit()
