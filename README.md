# DocuVault AI — Multi-Tenant Hybrid RAG & Multimodal Document Engine

**DocuVault AI** is a production-grade, multi-tenant enterprise RAG platform engineered to solve the four failure modes of typical RAG demos: **scanned PDFs & complex tables**, **cross-tenant / RBAC data leaks**, **keyword/semantic blind spots**, and **unverifiable hallucinated citations**.

---

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion["1. Multimodal Layout-Aware Ingestion"]
        U[Upload PDF / Image / MD] --> V[Gemini Vision OCR / pdfplumber Fallback]
        V --> C[Semantic & Table Chunking<br/>text · table · figure]
        C --> E[Gemini Embeddings + Sparse BM25]
        E --> Q[(Qdrant Hybrid Collection)]
        C --> P[(PostgreSQL / Neon Metadata)]
    end

    subgraph Retrieval["2. Zero-Trust RBAC Hybrid Retrieval"]
        QRY[User Query + SecurityContext<br/>tenant_id, role] --> VAL{Validate<br/>SecurityContext}
        VAL -->|Qdrant Filter: tenant_id & role| HYB[Hybrid Search:<br/>Dense + Sparse BM25 via RRF]
        HYB --> RR[Cohere Rerank v3.5<br/>tenacity 429/5xx Retry + RRF Fallback]
        RR --> GEN[Cited Generation<br/>Doc Title, p.X]
        GEN --> CIT[Citation Validator<br/>Strip Hallucinated Refs]
        CIT --> AUD[(Audit Log)]
    end
```

---

## Key Engineering Pillars

1. **Multimodal Layout-Aware Ingestion (`backend/app/services/ingestion.py`)**
   - Extracts scanned PDFs, images, and embedded tables into clean GitHub-flavored Markdown tables using **Gemini Multimodal Vision**, with a deterministic `pdfplumber` / `pypdf` fallback and `DEMO_MODE=true` replay for zero-key testing.
   - Preserves `tenant_id`, `allowed_roles`, `doc_id`, `page_number`, `chunk_type` (`text` | `table` | `figure`), and `section_title` on every chunk.
2. **Strict Multi-Tenant RBAC Retrieval (`backend/app/security.py`, `backend/app/vectorstore/qdrant_store.py`)**
   - Every retrieval call requires a validated `SecurityContext(tenant_id, role)` and raises `SecurityContextError` if omitted.
   - Tenant and role filters are enforced **inside the Qdrant `query_points` filter** using keyword payload indexes (`tenant_id`, `allowed_roles`) — never post-filtered in Python.
   - Includes a 1-click **Tenant & Role Switcher** in the UI (`Acme Corp` / `FinEdge Labs` × `Admin`, `Finance`, `Engineering`, `Guest`).
3. **Hybrid Search + Reranking (`backend/app/services/retriever.py`, `backend/app/services/clients.py`)**
   - Combines dense vectors and sparse BM25-style IDF vectors in Qdrant using **Reciprocal Rank Fusion (RRF)**.
   - Reranks candidates with **Cohere Rerank v3.5** wrapped in `tenacity` exponential-backoff retries (`429` / `5xx` / timeouts), falling back cleanly to RRF ordering if rate-limited or in `DEMO_MODE`.
4. **Verifiable Inline Citations & Evaluation Dashboard (`backend/app/services/citations.py`, `backend/app/services/evaluator.py`)**
   - Post-processes LLM output to strip any `[Doc Title, p.X]` citation not present in the retrieved chunk set.
   - Built-in `/evals` dashboard comparing **Dense-Only**, **Hybrid (BM25 + Dense RRF)**, and **Hybrid + Rerank** across Recall@5, MRR, Faithfulness, Answer Relevance, and P50/P95 Latency.

---

## Evaluation Benchmark (`DEMO_MODE=true`, Golden Dataset)

Measured via `python evals/run_evals.py` across 6 multi-tenant golden queries:

| Strategy | Recall@5 | MRR | Faithfulness | Answer Relevance | P50 (ms) | P95 (ms) |
| --- | --- | --- | --- | --- | --- | --- |
| Dense-Only | 100.00% | 1.000 | 84.43% | 95.83% | 1.5 | 2.7 |
| Hybrid (BM25 + Dense RRF) | 100.00% | 1.000 | 84.99% | 95.83% | 2.6 | 3.8 |
| Hybrid + Rerank | 100.00% | 1.000 | 84.99% | 95.83% | 2.6 | 3.0 |

---

## Quickstart (Zero-Key Local Demo)

### Option A: Local Python + Next.js
```bash
# 1. Backend (auto-seeds Acme Corp & FinEdge Labs + runs baseline evals)
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 2. Frontend
cd ../frontend
npm install
npm run dev
```
Open `http://localhost:3000` (Workspace) or `http://localhost:3000/evals` (Evaluation Dashboard).

### Option B: Docker Compose (FastAPI + Qdrant + PostgreSQL + Next.js)
```bash
cp .env.example .env
docker compose up --build
```

### Run Verification Tests
```bash
python -m pytest backend/tests -v
```

---

## $0 Cloud Deployment Guide (Qdrant Cloud + Neon + Render + Vercel)

1. **Neon (PostgreSQL):** Create a free project at [neon.tech](https://neon.tech) and copy the `postgresql+asyncpg://...` connection string (Engine uses `pool_pre_ping=True` and `pool_recycle=300` for serverless wake-ups).
2. **Qdrant Cloud:** Create a free 1 GB cluster at [cloud.qdrant.io](https://cloud.qdrant.io) and copy `QDRANT_URL` and `QDRANT_API_KEY`.
3. **Render (Backend API):** Connect this repo to Render using [`render.yaml`](render.yaml), set `DATABASE_URL`, `QDRANT_URL`, `QDRANT_API_KEY`, and optionally `GEMINI_API_KEY` / `COHERE_API_KEY` (set `DEMO_MODE=false` for live keys). Health check: `GET /healthz`.
4. **Vercel (Frontend):** Import `/frontend` in Vercel, set `NEXT_PUBLIC_API_URL` to your Render URL, and deploy.
