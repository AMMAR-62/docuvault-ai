export type TenantId = "acme_corp" | "finedge_labs";
export type RoleName = "Admin" | "Finance" | "Engineering" | "Guest";
export type RetrievalMode = "dense" | "sparse" | "hybrid";

export interface DocumentItem {
  id: string;
  tenant_id: string;
  title: string;
  filename: string;
  doc_type: string;
  allowed_roles: string[];
  page_count: number;
  ingestion_stage: string;
  is_seeded: boolean;
  summary: string;
  created_at?: string;
}

export interface CitationRef {
  citation_label: string;
  chunk_id: string;
  doc_id: string;
  doc_title: string;
  page_number: number;
  section_title: string;
  chunk_type: string;
  score: number;
  content: string;
  raw_markdown: string;
}

export interface QueryResponse {
  answer: string;
  citations: CitationRef[];
  stripped_citations: string[];
  retrieved_chunks: Array<{
    chunk_id: string;
    doc_id: string;
    doc_title: string;
    page_number: number;
    section_title: string;
    chunk_type: string;
    content: string;
    raw_markdown: string;
    score?: number;
    rerank_score?: number;
  }>;
  tenant_id: string;
  role: string;
  mode: RetrievalMode;
  used_rerank: boolean;
  used_fallback_rrf: boolean;
  latency_ms: number;
}

export interface EvalRunItem {
  id: string;
  strategy: string;
  recall_at_5: number;
  mrr: number;
  faithfulness: number;
  answer_relevance: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  sample_count: number;
  created_at?: string;
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function authHeaders(tenantId: TenantId, role: RoleName): Record<string, string> {
  return {
    "X-Tenant-ID": tenantId,
    "X-User-Role": role,
    "X-User-ID": `ui-${tenantId}-${role.toLowerCase()}`,
  };
}

export async function fetchConfig(): Promise<{ demo_mode: boolean }> {
  const res = await fetch(`${API_BASE}/api/config`, { cache: "no-store" });
  if (!res.ok) return { demo_mode: true };
  return res.json();
}

export async function fetchDocuments(
  tenantId: TenantId,
  role: RoleName
): Promise<{ documents: DocumentItem[]; total_visible: number }> {
  const res = await fetch(`${API_BASE}/api/documents`, {
    headers: authHeaders(tenantId, role),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Failed to fetch documents (${res.status})`);
  return res.json();
}

export async function fetchDocumentChunks(
  tenantId: TenantId,
  role: RoleName,
  docId: string
): Promise<{ doc_id: string; title: string; chunks: CitationRef[] }> {
  const res = await fetch(`${API_BASE}/api/documents/${docId}/chunks`, {
    headers: authHeaders(tenantId, role),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Access denied or failed (${res.status})`);
  return res.json();
}

export async function uploadDocument(
  tenantId: TenantId,
  role: RoleName,
  file: File,
  allowedRoles: RoleName[]
): Promise<{ doc_id: string; title: string; chunk_count: number; status: string }> {
  const form = new FormData();
  form.append("file", file);
  form.append("allowed_roles", allowedRoles.join(","));
  const res = await fetch(`${API_BASE}/api/documents/upload`, {
    method: "POST",
    headers: authHeaders(tenantId, role),
    body: form,
  });
  if (!res.ok) throw new Error(`Upload failed (${res.status})`);
  return res.json();
}

export async function queryDocuments(
  tenantId: TenantId,
  role: RoleName,
  question: string,
  mode: RetrievalMode,
  useRerank: boolean
): Promise<QueryResponse> {
  const res = await fetch(`${API_BASE}/api/query`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(tenantId, role),
    },
    body: JSON.stringify({
      question,
      mode,
      use_rerank: useRerank,
      top_k: 5,
    }),
  });
  if (!res.ok) throw new Error(`Query failed (${res.status})`);
  return res.json();
}

export async function fetchEvals(): Promise<{ runs: EvalRunItem[] }> {
  const res = await fetch(`${API_BASE}/api/evals`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to load evals (${res.status})`);
  return res.json();
}

export async function triggerEvals(): Promise<{ runs: EvalRunItem[] }> {
  const res = await fetch(`${API_BASE}/api/evals/run`, { method: "POST" });
  if (!res.ok) throw new Error(`Failed to run evals (${res.status})`);
  return res.json();
}
