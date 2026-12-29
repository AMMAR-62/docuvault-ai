"use client";

import React, { useEffect, useState } from "react";
import { Activity, BarChart3, CheckCircle2, Play, Timer } from "lucide-react";
import { TopBar } from "@/components/TopBar";
import { EvalRunItem, fetchConfig, fetchEvals, triggerEvals } from "@/lib/api";

function MetricBar({
  label,
  value,
  colorClass,
}: {
  label: string;
  value: number;
  colorClass: string;
}) {
  const pct = Math.min(100, Math.max(0, Math.round(value * 100)));
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs">
        <span className="text-slate-400">{label}</span>
        <span className="font-mono font-semibold text-slate-100">{pct}%</span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
        <div className={`h-full rounded-full ${colorClass}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export default function EvalsDashboardPage() {
  const [runs, setRuns] = useState<EvalRunItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [demoMode, setDemoMode] = useState(true);

  useEffect(() => {
    fetchConfig().then((c) => setDemoMode(c.demo_mode)).catch(() => {});
    fetchEvals()
      .then((d) => setRuns(d.runs))
      .finally(() => setLoading(false));
  }, []);

  const handleRerun = async () => {
    setRunning(true);
    try {
      const data = await triggerEvals();
      setRuns(data.runs);
    } finally {
      setRunning(false);
    }
  };

  const best = runs[runs.length - 1];

  return (
    <div className="min-h-screen bg-[#090d16]">
      <TopBar tenantId="acme_corp" role="Admin" demoMode={demoMode} />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="flex items-center gap-2 text-xl font-bold text-white">
              <BarChart3 className="h-5 w-5 text-indigo-400" />
              RAG Evaluation &amp; Benchmark Dashboard
            </h1>
            <p className="mt-1 text-xs text-slate-400">
              Comparing Dense-Only vs. Hybrid (BM25 + Dense RRF) vs. Hybrid + Rerank on the Golden
              Multi-Tenant Dataset
            </p>
          </div>
          <button
            type="button"
            onClick={handleRerun}
            disabled={running}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {running ? "Running Golden Evals..." : "Re-run Evaluation Suite"}
          </button>
        </div>

        {/* Summary KPI Cards */}
        {best && (
          <div className="grid gap-4 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <p className="text-xs text-slate-400">Best Recall@5</p>
              <p className="mt-1 font-mono text-2xl font-bold text-emerald-400">
                {(best.recall_at_5 * 100).toFixed(1)}%
              </p>
              <p className="mt-1 text-[11px] text-slate-500">{best.strategy}</p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <p className="text-xs text-slate-400">Mean Reciprocal Rank (MRR)</p>
              <p className="mt-1 font-mono text-2xl font-bold text-indigo-400">
                {best.mrr.toFixed(3)}
              </p>
              <p className="mt-1 text-[11px] text-slate-500">{best.sample_count} golden queries</p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <p className="text-xs text-slate-400">Faithfulness</p>
              <p className="mt-1 font-mono text-2xl font-bold text-amber-400">
                {(best.faithfulness * 100).toFixed(1)}%
              </p>
              <p className="mt-1 text-[11px] text-slate-500">Strict citation grounding</p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <p className="text-xs text-slate-400">P50 / P95 Latency</p>
              <p className="mt-1 font-mono text-2xl font-bold text-sky-400">
                {best.p50_latency_ms.toFixed(1)} / {best.p95_latency_ms.toFixed(1)} ms
              </p>
              <p className="mt-1 text-[11px] text-slate-500">End-to-end retrieval + cite</p>
            </div>
          </div>
        )}

        {/* Strategy Comparison Visual Charts */}
        {loading ? (
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
            Loading evaluation metrics...
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-3">
            {runs.map((run) => (
              <div
                key={run.id}
                className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-5"
              >
                <div>
                  <div className="mb-4 flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-white">{run.strategy}</h2>
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  </div>
                  <div className="space-y-3">
                    <MetricBar
                      label="Recall@5"
                      value={run.recall_at_5}
                      colorClass="bg-emerald-500"
                    />
                    <MetricBar label="MRR" value={run.mrr} colorClass="bg-indigo-500" />
                    <MetricBar
                      label="Faithfulness"
                      value={run.faithfulness}
                      colorClass="bg-amber-500"
                    />
                    <MetricBar
                      label="Answer Relevance"
                      value={run.answer_relevance}
                      colorClass="bg-sky-500"
                    />
                  </div>
                </div>

                <div className="mt-5 flex items-center justify-between border-t border-slate-800 pt-3 font-mono text-xs text-slate-300">
                  <span className="flex items-center gap-1">
                    <Timer className="h-3.5 w-3.5 text-slate-400" />
                    P50: {run.p50_latency_ms}ms
                  </span>
                  <span className="flex items-center gap-1">
                    <Activity className="h-3.5 w-3.5 text-slate-400" />
                    P95: {run.p95_latency_ms}ms
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
