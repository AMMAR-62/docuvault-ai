"""FastAPI REST API routes for DocuVault AI."""

from typing import List, Literal, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import AuditLog, ChunkMetadata, Document
from app.db.session import get_db
from app.security import Role, SecurityContext, get_security_context
from app.services.evaluator import EvaluationRunner
from app.services.ingestion import IngestionPipeline
from app.services.retriever import HybridRAGRetriever
from app.services.seed import SEED_TENANTS
from app.vectorstore.qdrant_store import get_vector_store

router = APIRouter()


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    mode: Literal["dense", "sparse", "hybrid"] = "hybrid"
    use_rerank: bool = True
    top_k: int = Field(default=5, ge=1, le=15)


@router.get("/healthz", tags=["Health"])
async def healthz(db: AsyncSession = Depends(get_db)) -> dict:
    """Check PostgreSQL/SQLite and Qdrant connectivity."""
    db_ok = False
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    qdrant_ok = get_vector_store().health_check()
    overall = "ok" if (db_ok and qdrant_ok) else "degraded"
    return {
        "status": overall,
        "database": "connected" if db_ok else "error",
        "qdrant": "connected" if qdrant_ok else "error",
        "demo_mode": get_settings().demo_mode,
    }


@router.get("/api/config", tags=["Config"])
async def get_runtime_config() -> dict:
    settings = get_settings()
    return {
        "app_name": settings.app_name,
        "demo_mode": settings.demo_mode,
        "tenants": SEED_TENANTS,
        "roles": [r.value for r in Role],
    }


@router.get("/api/documents", tags=["Documents"])
async def list_documents(
    ctx: SecurityContext = Depends(get_security_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return documents authorized for the active SecurityContext(tenant_id, role)."""
    rows = (
        await db.execute(
            select(Document)
            .where(Document.tenant_id == ctx.tenant_id)
            .order_by(Document.created_at.desc())
        )
    ).scalars().all()

    authorized = [
        {
            "id": d.id,
            "tenant_id": d.tenant_id,
            "title": d.title,
            "filename": d.filename,
            "doc_type": d.doc_type,
            "allowed_roles": d.allowed_roles,
            "page_count": d.page_count,
            "ingestion_stage": d.ingestion_stage,
            "is_seeded": d.is_seeded,
            "summary": d.summary,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in rows
        if ctx.role.value in (d.allowed_roles or [])
    ]
    return {
        "tenant_id": ctx.tenant_id,
        "role": ctx.role.value,
        "total_visible": len(authorized),
        "documents": authorized,
    }


@router.get("/api/documents/{doc_id}/chunks", tags=["Documents"])
async def get_document_chunks(
    doc_id: str,
    ctx: SecurityContext = Depends(get_security_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return chunks for a document if authorized by tenant_id and role."""
    doc = (
        await db.execute(
            select(Document).where(Document.id == doc_id, Document.tenant_id == ctx.tenant_id)
        )
    ).scalar_one_or_none()
    if doc is None or ctx.role.value not in (doc.allowed_roles or []):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Document not found or access denied for current tenant/role.",
        )

    chunks = (
        await db.execute(
            select(ChunkMetadata)
            .where(ChunkMetadata.doc_id == doc_id, ChunkMetadata.tenant_id == ctx.tenant_id)
            .order_by(ChunkMetadata.page_number.asc())
        )
    ).scalars().all()

    return {
        "doc_id": doc.id,
        "title": doc.title,
        "chunks": [
            {
                "chunk_id": c.id,
                "page_number": c.page_number,
                "chunk_type": c.chunk_type,
                "section_title": c.section_title,
                "content": c.content,
                "raw_markdown": c.raw_markdown,
            }
            for c in chunks
        ],
    }


@router.post("/api/documents/upload", tags=["Documents"])
async def upload_document(
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    allowed_roles: str = Form(default="Admin,Finance,Engineering"),
    ctx: SecurityContext = Depends(get_security_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Ingest PDF/image/Markdown through UPLOAD -> VISION_OCR -> SEMANTIC_CHUNK -> EMBED_AND_INDEX."""
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    roles_list: List[str] = [r.strip() for r in allowed_roles.split(",") if r.strip()]
    pipeline = IngestionPipeline()
    result = await pipeline.ingest_bytes(
        db=db,
        ctx=ctx,
        filename=file.filename or "uploaded_doc.pdf",
        file_bytes=raw_bytes,
        title=title,
        allowed_roles=roles_list,
    )
    return result


@router.post("/api/query", tags=["RAG"])
async def query_documents(
    req: QueryRequest,
    ctx: SecurityContext = Depends(get_security_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Execute RBAC-filtered Hybrid RAG + Rerank + Citation Validation."""
    retriever = HybridRAGRetriever()
    return await retriever.query_and_cite(
        db=db,
        ctx=ctx,
        question=req.question,
        mode=req.mode,
        use_rerank=req.use_rerank,
        top_k=req.top_k,
    )


@router.get("/api/evals", tags=["Evals"])
async def get_eval_runs(db: AsyncSession = Depends(get_db)) -> dict:
    runs = await EvaluationRunner.get_latest_runs(db)
    if not runs:
        runs = await EvaluationRunner().run_all_strategies(db)
    return {"runs": runs}


@router.post("/api/evals/run", tags=["Evals"])
async def trigger_eval_run(db: AsyncSession = Depends(get_db)) -> dict:
    runs = await EvaluationRunner().run_all_strategies(db)
    return {"runs": runs}


@router.get("/api/audit-logs", tags=["Audit"])
async def list_audit_logs(
    ctx: SecurityContext = Depends(get_security_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.tenant_id == ctx.tenant_id)
            .order_by(AuditLog.created_at.desc())
            .limit(25)
        )
    ).scalars().all()
    return {
        "logs": [
            {
                "id": r.id,
                "tenant_id": r.tenant_id,
                "role": r.role,
                "action": r.action,
                "query": r.query,
                "retrieved_chunk_ids": r.retrieved_chunk_ids,
                "latency_ms": r.latency_ms,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }
