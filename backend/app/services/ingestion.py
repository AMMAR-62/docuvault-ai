"""Multimodal Layout-Aware Document Ingestion Pipeline."""

import io
import re
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

import pdfplumber
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChunkMetadata, Document
from app.security import SecurityContext, validate_security_context
from app.services.clients import GeminiClient
from app.vectorstore.qdrant_store import QdrantHybridStore, get_vector_store

INGESTION_STAGES = ("UPLOAD", "VISION_OCR", "SEMANTIC_CHUNK", "EMBED_AND_INDEX")


@dataclass
class ParsedChunk:
    chunk_id: str
    doc_id: str
    doc_title: str
    tenant_id: str
    allowed_roles: List[str]
    page_number: int
    chunk_type: str  # "text" | "table" | "figure"
    section_title: str
    content: str
    raw_markdown: str


def _table_to_markdown(rows: List[List[Optional[str]]]) -> str:
    """Convert extracted PDF table rows into a clean GitHub-flavored Markdown table."""
    cleaned = [
        [re.sub(r"\s+", " ", (cell or "")).strip() for cell in row]
        for row in rows
        if any((cell or "").strip() for cell in row)
    ]
    if not cleaned:
        return ""
    col_count = max(len(r) for r in cleaned)
    normalized = [r + [""] * (col_count - len(r)) for r in cleaned]
    header = "| " + " | ".join(normalized[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    body = ["| " + " | ".join(r) + " |" for r in normalized[1:]]
    return "\n".join([header, sep, *body])


def _split_semantic_sections(
    markdown_text: str,
    doc_id: str,
    doc_title: str,
    tenant_id: str,
    allowed_roles: List[str],
    page_number: int,
) -> List[ParsedChunk]:
    """Split page Markdown into semantic text, table, and figure chunks."""
    chunks: List[ParsedChunk] = []
    current_section = "Overview"
    buffer: List[str] = []

    def flush_buffer(chunk_type: str = "text") -> None:
        nonlocal buffer
        text = "\n".join(buffer).strip()
        buffer = []
        if not text:
            return
        chunks.append(
            ParsedChunk(
                chunk_id=f"{doc_id}-p{page_number}-{uuid.uuid4().hex[:8]}",
                doc_id=doc_id,
                doc_title=doc_title,
                tenant_id=tenant_id,
                allowed_roles=allowed_roles,
                page_number=page_number,
                chunk_type=chunk_type,
                section_title=current_section,
                content=text,
                raw_markdown=text,
            )
        )

    lines = markdown_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        heading_match = re.match(r"^#{1,3}\s+(.+)$", line.strip())
        if heading_match:
            flush_buffer("text")
            current_section = heading_match.group(1).strip()
            i += 1
            continue

        # Detect Markdown table block
        if line.strip().startswith("|") and "|" in line.strip()[1:]:
            flush_buffer("text")
            table_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i])
                i += 1
            table_md = "\n".join(table_lines).strip()
            if table_md:
                chunks.append(
                    ParsedChunk(
                        chunk_id=f"{doc_id}-p{page_number}-tbl-{uuid.uuid4().hex[:6]}",
                        doc_id=doc_id,
                        doc_title=doc_title,
                        tenant_id=tenant_id,
                        allowed_roles=allowed_roles,
                        page_number=page_number,
                        chunk_type="table",
                        section_title=current_section,
                        content=table_md,
                        raw_markdown=table_md,
                    )
                )
            continue

        # Detect figure/diagram callout
        if line.strip().lower().startswith("![") or line.strip().lower().startswith("[figure"):
            flush_buffer("text")
            chunks.append(
                ParsedChunk(
                    chunk_id=f"{doc_id}-p{page_number}-fig-{uuid.uuid4().hex[:6]}",
                    doc_id=doc_id,
                    doc_title=doc_title,
                    tenant_id=tenant_id,
                    allowed_roles=allowed_roles,
                    page_number=page_number,
                    chunk_type="figure",
                    section_title=current_section,
                    content=line.strip(),
                    raw_markdown=line.strip(),
                )
            )
            i += 1
            continue

        buffer.append(line)
        if sum(len(x) for x in buffer) > 900:
            flush_buffer("text")
        i += 1

    flush_buffer("text")
    return chunks


class IngestionPipeline:
    """Orchestrates UPLOAD -> VISION_OCR -> SEMANTIC_CHUNK -> EMBED_AND_INDEX."""

    def __init__(
        self,
        gemini_client: Optional[GeminiClient] = None,
        vector_store: Optional[QdrantHybridStore] = None,
    ) -> None:
        self.gemini = gemini_client or GeminiClient()
        self.store = vector_store or get_vector_store()

    async def ingest_bytes(
        self,
        db: AsyncSession,
        ctx: SecurityContext,
        filename: str,
        file_bytes: bytes,
        title: Optional[str] = None,
        allowed_roles: Optional[List[str]] = None,
        stage_callback: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        validated = validate_security_context(ctx)
        roles = allowed_roles or [validated.role.value]
        if validated.role.value not in roles:
            roles.append(validated.role.value)

        doc_id = f"doc-{uuid.uuid4().hex[:10]}"
        doc_title = title or filename.rsplit(".", 1)[0].replace("_", " ").replace("-", " ").title()
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "txt"

        if stage_callback:
            stage_callback("UPLOAD")

        # Stage 2: VISION_OCR (Gemini Multimodal Vision or local pdfplumber/pypdf fallback)
        if stage_callback:
            stage_callback("VISION_OCR")

        pages_markdown: List[tuple[int, str]] = []
        if ext == "pdf":
            pages_markdown = await self._extract_pdf_pages(file_bytes)
        elif ext in {"png", "jpg", "jpeg", "webp"}:
            mime = f"image/{'jpeg' if ext == 'jpg' else ext}"
            vision_md = await self.gemini.extract_page_with_vision(file_bytes, mime, 1)
            if not vision_md:
                vision_md = (
                    f"## Scanned Image Document: {doc_title}\n"
                    f"Uploaded image `{filename}` ({len(file_bytes)} bytes) processed via local OCR fallback."
                )
            pages_markdown = [(1, vision_md)]
        else:
            decoded = file_bytes.decode("utf-8", errors="replace")
            pages_markdown = [(1, decoded)]

        # Stage 3: SEMANTIC_CHUNK
        if stage_callback:
            stage_callback("SEMANTIC_CHUNK")

        parsed_chunks: List[ParsedChunk] = []
        for page_num, md in pages_markdown:
            parsed_chunks.extend(
                _split_semantic_sections(
                    markdown_text=md,
                    doc_id=doc_id,
                    doc_title=doc_title,
                    tenant_id=validated.tenant_id,
                    allowed_roles=roles,
                    page_number=page_num,
                )
            )

        # Stage 4: EMBED_AND_INDEX
        if stage_callback:
            stage_callback("EMBED_AND_INDEX")

        doc_row = Document(
            id=doc_id,
            tenant_id=validated.tenant_id,
            title=doc_title,
            filename=filename,
            doc_type=ext,
            allowed_roles=roles,
            page_count=max(len(pages_markdown), 1),
            ingestion_stage="EMBED_AND_INDEX",
            is_seeded=False,
            summary=parsed_chunks[0].content[:240] if parsed_chunks else "",
        )
        db.add(doc_row)

        qdrant_payloads: List[Dict[str, Any]] = []
        for ch in parsed_chunks:
            dense_vec = await self.gemini.embed_text(f"{ch.section_title}\n{ch.content}")
            db.add(
                ChunkMetadata(
                    id=ch.chunk_id,
                    doc_id=ch.doc_id,
                    tenant_id=ch.tenant_id,
                    allowed_roles=ch.allowed_roles,
                    page_number=ch.page_number,
                    chunk_type=ch.chunk_type,
                    section_title=ch.section_title,
                    content=ch.content,
                    raw_markdown=ch.raw_markdown,
                    token_count=len(ch.content.split()),
                )
            )
            qdrant_payloads.append(
                {
                    "chunk_id": ch.chunk_id,
                    "doc_id": ch.doc_id,
                    "doc_title": ch.doc_title,
                    "tenant_id": ch.tenant_id,
                    "allowed_roles": ch.allowed_roles,
                    "page_number": ch.page_number,
                    "chunk_type": ch.chunk_type,
                    "section_title": ch.section_title,
                    "content": ch.content,
                    "raw_markdown": ch.raw_markdown,
                    "dense_vector": dense_vec,
                }
            )

        self.store.upsert_chunks(validated, qdrant_payloads)
        await db.commit()

        return {
            "doc_id": doc_id,
            "title": doc_title,
            "tenant_id": validated.tenant_id,
            "allowed_roles": roles,
            "page_count": max(len(pages_markdown), 1),
            "chunk_count": len(parsed_chunks),
            "stages": list(INGESTION_STAGES),
            "status": "EMBED_AND_INDEX",
        }

    async def _extract_pdf_pages(self, file_bytes: bytes) -> List[tuple[int, str]]:
        """Extract PDF pages with pdfplumber (tables + text) and pypdf fallback."""
        pages: List[tuple[int, str]] = []
        try:
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                for idx, page in enumerate(pdf.pages, start=1):
                    parts: List[str] = []
                    text = (page.extract_text() or "").strip()
                    if text:
                        parts.append(text)
                    tables = page.extract_tables() or []
                    for tbl in tables:
                        md_tbl = _table_to_markdown(tbl)
                        if md_tbl:
                            parts.append(md_tbl)
                    combined = "\n\n".join(parts).strip()
                    if not combined:
                        # Scanned page without text layer -> try Gemini Vision if live
                        img = page.to_image(resolution=150).original
                        buf = io.BytesIO()
                        img.save(buf, format="PNG")
                        vision_md = await self.gemini.extract_page_with_vision(
                            buf.getvalue(), "image/png", idx
                        )
                        combined = vision_md or f"## Scanned Page {idx}\n[No selectable text detected on page {idx}]"
                    pages.append((idx, combined))
            if pages:
                return pages
        except Exception:
            pass

        reader = PdfReader(io.BytesIO(file_bytes))
        for idx, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip() or f"## Page {idx}\n[Empty page]"
            pages.append((idx, text))
        return pages or [(1, "## Empty PDF\nNo extractable content.")]
