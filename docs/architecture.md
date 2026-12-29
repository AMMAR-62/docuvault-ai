# DocuVault AI — Architecture & Production Guardrails

## 1. System Overview

DocuVault AI is designed around **zero-trust multi-tenancy** and **verifiable retrieval**:
- Every vector query requires a validated `SecurityContext(tenant_id, role)` object.
- Tenant and role filters (`tenant_id == X` AND `role IN allowed_roles`) are pushed **directly into Qdrant's `query_points` filter** using keyword payload indexes.
- Hybrid retrieval combines **dense vectors** and **sparse BM25-style IDF vectors** via **Reciprocal Rank Fusion (RRF)**, followed by **Cohere Rerank** (with `tenacity` exponential backoff retries on `429`/`5xx` and automatic RRF fallback).
- Post-processing strips any `[Doc Title, p.X]` citation not present in the retrieved chunk set.

## 2. Database Schema (PostgreSQL / Neon)

- `tenants` — Organization accounts (`acme_corp`, `finedge_labs`)
- `users` — Role-assigned actors (`Admin`, `Finance`, `Engineering`, `Guest`)
- `documents` — Document metadata, `allowed_roles` JSON array, and `ingestion_stage`
- `chunks_metadata` — Page-level text, table Markdown, and figure chunks
- `eval_runs` — Persisted benchmark metrics (`Recall@5`, `MRR`, `Faithfulness`, `Answer Relevance`, `P50/P95 Latency`)
- `audit_logs` — Immutable query audit trail with `tenant_id`, `role`, `retrieved_chunk_ids`, and `latency_ms`
