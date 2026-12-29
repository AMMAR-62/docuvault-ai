"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  FileText,
  Layers,
  Lock,
  Search,
  Send,
  ShieldAlert,
  Table2,
  UploadCloud,
} from "lucide-react";
import { TopBar } from "@/components/TopBar";
import {
  CitationRef,
  DocumentItem,
  fetchConfig,
  fetchDocumentChunks,
  fetchDocuments,
  QueryResponse,
  queryDocuments,
  RetrievalMode,
  RoleName,
  TenantId,
  uploadDocument,
} from "@/lib/api";

const STAGES = ["UPLOAD", "VISION_OCR", "SEMANTIC_CHUNK", "EMBED_AND_INDEX"] as const;

const SAMPLE_PROMPTS: Record<TenantId, string[]> = {
  acme_corp: [
    "What is the total amount due for CoreCompute GPU Cloud invoice INV-2026-8841?",
    "What is the executive annual performance bonus percentage and RSU vesting schedule?",
    "What are the API rate limits and P95 latency target for /v2/query?",
  ],
  finedge_labs: [
    "What was FinEdge Labs Q4 2026 CET1 Capital Ratio and Liquidity Coverage Ratio?",
    "How do I install and initialize the FinEdge Python SDK?",
  ],
};

function MarkdownTableOrText({ content }: { content: string }) {
  const lines = content.trim().split("\n");
  const isTable = lines.length >= 2 && lines[0].trim().startsWith("|") && lines[1].includes("---");

  if (!isTable) {
    return <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-200">{content}</p>;
  }

  const parseRow = (line: string) =>
    line
      .trim()
      .replace(/^\|/, "")
      .replace(/\|$/, "")
      .split("|")
      .map((c) => c.trim());

  const headers = parseRow(lines[0]);
  const rows = lines.slice(2).map(parseRow);

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-700/80 bg-slate-950/70">
      <table className="w-full text-left text-xs">
        <thead className="border-b border-slate-700 bg-slate-900/90 text-slate-300">
          <tr>
            {headers.map((h, i) => (
              <th key={i} className="px-3 py-2 font-semibold">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800/80 text-slate-200">
          {rows.map((row, rIdx) => (
            <tr key={rIdx} className="hover:bg-slate-900/50">
              {row.map((cell, cIdx) => (
                <td key={cIdx} className="px-3 py-2 font-mono text-[11px]">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function WorkspacePage() {
  const [tenantId, setTenantId] = useState<TenantId>("acme_corp");
  const [role, setRole] = useState<RoleName>("Finance");
  const [demoMode, setDemoMode] = useState(true);

  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [docsLoading, setDocsLoading] = useState(false);

  const [selectedDocChunks, setSelectedDocChunks] = useState<CitationRef[]>([]);
  const [activeChunkId, setActiveChunkId] = useState<string | null>(null);
  const [sourceHeader, setSourceHeader] = useState<string>("Source Chunk Viewer");

  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState<RetrievalMode>("hybrid");
  const [useRerank, setUseRerank] = useState(true);
  const [queryLoading, setQueryLoading] = useState(false);
  const [lastResponse, setLastResponse] = useState<QueryResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Upload state
  const [isDragging, setIsDragging] = useState(false);
  const [uploadRoles, setUploadRoles] = useState<RoleName[]>(["Admin", "Finance"]);
  const [activeStageIdx, setActiveStageIdx] = useState<number>(-1);
  const [uploadMessage, setUploadMessage] = useState<string | null>(null);

  const loadDocs = useCallback(async () => {
    setDocsLoading(true);
    setErrorMsg(null);
    try {
      const data = await fetchDocuments(tenantId, role);
      setDocuments(data.documents);
      if (data.documents.length > 0) {
        const first = data.documents[0];
        const detail = await fetchDocumentChunks(tenantId, role, first.id);
        setSelectedDocChunks(detail.chunks);
        setSourceHeader(`${detail.title} (${first.allowed_roles.join(", ")})`);
        setActiveChunkId(detail.chunks[0]?.chunk_id ?? null);
      } else {
        setSelectedDocChunks([]);
        setSourceHeader("No Authorized Documents");
        setActiveChunkId(null);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load documents");
    } finally {
      setDocsLoading(false);
    }
  }, [tenantId, role]);

  useEffect(() => {
    fetchConfig().then((c) => setDemoMode(c.demo_mode)).catch(() => {});
  }, []);

  useEffect(() => {
    setLastResponse(null);
    loadDocs();
  }, [loadDocs]);

  const handleSelectDoc = async (doc: DocumentItem) => {
    try {
      const detail = await fetchDocumentChunks(tenantId, role, doc.id);
      setSelectedDocChunks(detail.chunks);
      setSourceHeader(`${detail.title} (${doc.allowed_roles.join(", ")})`);
      setActiveChunkId(detail.chunks[0]?.chunk_id ?? null);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Access denied");
    }
  };

  const handleFileUpload = async (file: File) => {
    setUploadMessage(null);
    setErrorMsg(null);
    setActiveStageIdx(0);
    try {
      for (let i = 1; i <= 2; i++) {
        await new Promise((r) => setTimeout(r, 220));
        setActiveStageIdx(i);
      }
      const res = await uploadDocument(
        tenantId,
        role,
        file,
        uploadRoles.length ? uploadRoles : [role]
      );
      setActiveStageIdx(3);
      setUploadMessage(`Indexed "${res.title}" (${res.chunk_count} chunks)`);
      await loadDocs();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Upload failed");
      setActiveStageIdx(-1);
    }
  };

  const handleQuery = async (promptText?: string) => {
    const q = (promptText ?? question).trim();
    if (!q) return;
    if (promptText) setQuestion(promptText);
    setQueryLoading(true);
    setErrorMsg(null);
    try {
      const res = await queryDocuments(tenantId, role, q, mode, useRerank);
      setLastResponse(res);
      if (res.retrieved_chunks.length > 0) {
        const mapped: CitationRef[] = res.retrieved_chunks.map((c) => ({
          citation_label: `[${c.doc_title}, p.${c.page_number}]`,
          chunk_id: c.chunk_id,
          doc_id: c.doc_id,
          doc_title: c.doc_title,
          page_number: c.page_number,
          section_title: c.section_title,
          chunk_type: c.chunk_type,
          score: Number((c.rerank_score ?? c.score ?? 0).toFixed(4)),
          content: c.content,
          raw_markdown: c.raw_markdown,
        }));
        setSelectedDocChunks(mapped);
        setSourceHeader(`Retrieved Evidence (${mapped.length} authorized chunks)`);
        setActiveChunkId(res.citations[0]?.chunk_id ?? mapped[0].chunk_id);
      } else {
        setSelectedDocChunks([]);
        setSourceHeader("0 Authorized Chunks Retrieved");
        setActiveChunkId(null);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Query failed");
    } finally {
      setQueryLoading(false);
    }
  };

  const renderAnswerWithClickableCitations = (text: string, citations: CitationRef[]) => {
    const parts = text.split(/(\[[^\[\],]+?,\s*p\.\d+\])/g);
    return parts.map((part, idx) => {
      const matched = citations.find(
        (c) => c.citation_label.toLowerCase() === part.toLowerCase()
      );
      if (matched) {
        return (
          <button
            key={idx}
            type="button"
            onClick={() => setActiveChunkId(matched.chunk_id)}
            className="mx-0.5 inline-flex items-center rounded bg-indigo-500/20 px-1.5 py-0.5 font-mono text-xs font-medium text-indigo-300 ring-1 ring-indigo-400/40 hover:bg-indigo-500/35"
          >
            {part}
          </button>
        );
      }
      return <span key={idx}>{part}</span>;
    });
  };

  return (
    <div className="min-h-screen bg-[#090d16]">
      <TopBar
        tenantId={tenantId}
        role={role}
        demoMode={demoMode}
        onTenantChange={setTenantId}
        onRoleChange={setRole}
      />

      <main className="mx-auto max-w-7xl space-y-5 px-4 py-5">
        {errorMsg && (
          <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-2.5 text-sm text-rose-200">
            <ShieldAlert className="h-4 w-4 shrink-0 text-rose-400" />
            {errorMsg}
          </div>
        )}

        {/* Document Manager + Multimodal Ingestion Pipeline */}
        <section className="grid gap-4 lg:grid-cols-12">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 lg:col-span-5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                <UploadCloud className="h-4 w-4 text-indigo-400" />
                Multimodal Ingestion Pipeline
              </h2>
              <span className="text-[11px] text-slate-400">PDF · PNG · JPG · MD</span>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setIsDragging(false);
                const file = e.dataTransfer.files?.[0];
                if (file) handleFileUpload(file);
              }}
              className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-4 text-center transition ${
                isDragging
                  ? "border-indigo-400 bg-indigo-950/30"
                  : "border-slate-700 bg-slate-950/50 hover:border-slate-600"
              }`}
            >
              <p className="text-xs text-slate-300">
                Drag &amp; drop a scanned PDF, invoice image, or Markdown spec
              </p>
              <label className="mt-2 cursor-pointer rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500">
                Choose File
                <input
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.webp,.md,.txt"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleFileUpload(f);
                  }}
                />
              </label>
            </div>

            {/* Allowed Roles Selector for Upload */}
            <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-slate-400">RBAC Roles:</span>
              {(["Admin", "Finance", "Engineering", "Guest"] as RoleName[]).map((r) => {
                const active = uploadRoles.includes(r);
                return (
                  <button
                    key={r}
                    type="button"
                    onClick={() =>
                      setUploadRoles((prev) =>
                        prev.includes(r) ? prev.filter((x) => x !== r) : [...prev, r]
                      )
                    }
                    className={`rounded px-2 py-0.5 text-[11px] font-medium transition ${
                      active
                        ? "bg-indigo-600/30 text-indigo-200 ring-1 ring-indigo-500/50"
                        : "bg-slate-800 text-slate-400"
                    }`}
                  >
                    {r}
                  </button>
                );
              })}
            </div>

            {/* Live Ingestion Stages */}
            <div className="mt-3 grid grid-cols-4 gap-1.5">
              {STAGES.map((stage, idx) => {
                const done = activeStageIdx >= idx;
                return (
                  <div
                    key={stage}
                    className={`rounded border px-2 py-1.5 text-center text-[10px] font-mono transition ${
                      done
                        ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                        : "border-slate-800 bg-slate-950/60 text-slate-500"
                    }`}
                  >
                    {stage}
                  </div>
                );
              })}
            </div>
            {uploadMessage && (
              <p className="mt-2 flex items-center gap-1.5 text-xs text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" /> {uploadMessage}
              </p>
            )}
          </div>

          {/* Authorized Documents List */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 lg:col-span-7">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                <Lock className="h-4 w-4 text-emerald-400" />
                Authorized Vault Documents
                <span className="rounded-full bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
                  {tenantId} · {role}
                </span>
              </h2>
              <span className="text-xs text-slate-400">
                {docsLoading ? "Filtering..." : `${documents.length} visible`}
              </span>
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2">
              {documents.map((doc) => (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => handleSelectDoc(doc)}
                  className="flex flex-col items-start rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-left transition hover:border-indigo-500/50 hover:bg-slate-900"
                >
                  <div className="flex w-full items-start justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-100">
                      <FileText className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
                      {doc.title}
                    </span>
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                      {doc.page_count}p
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] text-slate-400">{doc.summary}</p>
                  <div className="mt-2 flex flex-wrap gap-1">
                    {doc.allowed_roles.map((r) => (
                      <span
                        key={r}
                        className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300 ring-1 ring-emerald-500/30"
                      >
                        {r}
                      </span>
                    ))}
                  </div>
                </button>
              ))}
              {!docsLoading && documents.length === 0 && (
                <div className="col-span-2 rounded-lg border border-dashed border-slate-800 p-6 text-center text-xs text-slate-400">
                  No documents authorized for role <strong className="text-slate-200">{role}</strong> in{" "}
                  <strong className="text-slate-200">{tenantId}</strong>.
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Split-Screen Cited Q&A Workspace */}
        <section className="grid gap-4 lg:grid-cols-12">
          {/* LEFT: Extracted Page / Table Source Viewer */}
          <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/60 p-4 lg:col-span-6">
            <div className="mb-3 flex items-center justify-between border-b border-slate-800 pb-2.5">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                <Table2 className="h-4 w-4 text-amber-400" />
                {sourceHeader}
              </h2>
              <span className="text-[11px] text-slate-400">Exact Chunk Highlight</span>
            </div>

            <div className="max-h-[540px] space-y-3 overflow-y-auto pr-1">
              {selectedDocChunks.map((chunk) => {
                const isHighlighted = chunk.chunk_id === activeChunkId;
                return (
                  <div
                    key={chunk.chunk_id}
                    onClick={() => setActiveChunkId(chunk.chunk_id)}
                    className={`cursor-pointer rounded-lg border p-3 transition ${
                      isHighlighted
                        ? "border-amber-400/70 bg-amber-500/10 ring-1 ring-amber-400/30"
                        : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                    }`}
                  >
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-indigo-300">
                        {chunk.section_title}
                      </span>
                      <div className="flex items-center gap-1.5 font-mono text-[10px]">
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-slate-300">
                          p.{chunk.page_number}
                        </span>
                        <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 text-indigo-300">
                          {chunk.chunk_type}
                        </span>
                        {chunk.score > 0 && (
                          <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-emerald-300">
                            score {chunk.score}
                          </span>
                        )}
                      </div>
                    </div>
                    <MarkdownTableOrText content={chunk.raw_markdown || chunk.content} />
                  </div>
                );
              })}
              {selectedDocChunks.length === 0 && (
                <div className="rounded-lg border border-dashed border-slate-800 p-8 text-center text-xs text-slate-500">
                  Ask a question or select a document to inspect extracted text and Markdown tables.
                </div>
              )}
            </div>
          </div>

          {/* RIGHT: Cited Q&A Chat */}
          <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/60 p-4 lg:col-span-6">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2.5">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                <Search className="h-4 w-4 text-indigo-400" />
                Cited Q&amp;A Workspace
              </h2>
              <div className="flex items-center gap-2 text-xs">
                <select
                  value={mode}
                  onChange={(e) => setMode(e.target.value as RetrievalMode)}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
                >
                  <option value="hybrid">Hybrid (BM25 + Dense RRF)</option>
                  <option value="dense">Dense-Only</option>
                  <option value="sparse">Sparse BM25-Only</option>
                </select>
                <label className="flex items-center gap-1 text-slate-300">
                  <input
                    type="checkbox"
                    checked={useRerank}
                    onChange={(e) => setUseRerank(e.target.checked)}
                    className="rounded border-slate-700 bg-slate-900"
                  />
                  Rerank
                </label>
              </div>
            </div>

            {/* Sample Prompts */}
            <div className="mb-3 flex flex-wrap gap-1.5">
              {SAMPLE_PROMPTS[tenantId].map((p, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => handleQuery(p)}
                  className="rounded-full border border-slate-700/80 bg-slate-950/70 px-2.5 py-1 text-[11px] text-slate-300 transition hover:border-indigo-500/60 hover:text-white"
                >
                  {p}
                </button>
              ))}
            </div>

            {/* Answer Display */}
            <div className="flex-1 space-y-3 overflow-y-auto rounded-lg border border-slate-800 bg-slate-950/60 p-4">
              {queryLoading && (
                <p className="animate-pulse text-xs text-indigo-300">
                  Running Qdrant RBAC filter → Hybrid RRF → Rerank → Citation validation...
                </p>
              )}
              {!queryLoading && !lastResponse && (
                <div className="flex h-48 flex-col items-center justify-center text-center text-xs text-slate-500">
                  <Layers className="mb-2 h-6 w-6 text-slate-600" />
                  <p>
                    Switch roles in the top bar (e.g. <strong>Finance</strong> →{" "}
                    <strong>Guest</strong>) and ask about invoices or executive compensation to
                    watch RBAC isolation in action.
                  </p>
                </div>
              )}
              {!queryLoading && lastResponse && (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                    <span className="rounded bg-slate-800 px-2 py-0.5 font-mono">
                      {lastResponse.latency_ms} ms
                    </span>
                    <span className="rounded bg-indigo-500/15 px-2 py-0.5 text-indigo-300">
                      {lastResponse.mode}
                      {lastResponse.used_rerank ? " + rerank" : ""}
                    </span>
                    {lastResponse.used_fallback_rrf && (
                      <span className="rounded bg-amber-500/15 px-2 py-0.5 text-amber-300">
                        RRF local/fallback
                      </span>
                    )}
                    <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-emerald-300">
                      {lastResponse.citations.length} verified citations
                    </span>
                  </div>

                  <div className="whitespace-pre-wrap text-sm leading-relaxed text-slate-100">
                    {renderAnswerWithClickableCitations(
                      lastResponse.answer,
                      lastResponse.citations
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Query Input */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleQuery();
              }}
              className="mt-3 flex gap-2"
            >
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder={`Ask ${tenantId} (${role})...`}
                className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="submit"
                disabled={queryLoading}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500 disabled:opacity-50"
              >
                <Send className="h-4 w-4" />
                Ask
              </button>
            </form>
          </div>
        </section>
      </main>
    </div>
  );
}
