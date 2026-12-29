"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BarChart3, Building2, FileSearch, ShieldCheck, Sparkles } from "lucide-react";
import { RoleName, TenantId } from "@/lib/api";

interface TopBarProps {
  tenantId: TenantId;
  role: RoleName;
  demoMode: boolean;
  onTenantChange?: (t: TenantId) => void;
  onRoleChange?: (r: RoleName) => void;
}

const TENANTS: Array<{ id: TenantId; label: string }> = [
  { id: "acme_corp", label: "Acme Corp" },
  { id: "finedge_labs", label: "FinEdge Labs" },
];

const ROLES: RoleName[] = ["Admin", "Finance", "Engineering", "Guest"];

export function TopBar({
  tenantId,
  role,
  demoMode,
  onTenantChange,
  onRoleChange,
}: TopBarProps) {
  const pathname = usePathname();

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#0b101b]/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600/20 text-indigo-400 ring-1 ring-indigo-500/40">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-base font-semibold tracking-tight text-white">
                DocuVault AI
              </span>
              {demoMode && (
                <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-300 ring-1 ring-amber-500/30">
                  <Sparkles className="h-3 w-3" /> DEMO_MODE
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400">
              Multi-Tenant Hybrid RAG &amp; Multimodal Document Engine
            </p>
          </div>
        </div>

        <nav className="flex items-center gap-1 rounded-lg bg-slate-900/80 p-1 ring-1 ring-slate-800">
          <Link
            href="/"
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              pathname === "/"
                ? "bg-indigo-600 text-white shadow"
                : "text-slate-300 hover:text-white"
            }`}
          >
            <FileSearch className="h-3.5 w-3.5" />
            Q&amp;A Workspace
          </Link>
          <Link
            href="/evals"
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              pathname === "/evals"
                ? "bg-indigo-600 text-white shadow"
                : "text-slate-300 hover:text-white"
            }`}
          >
            <BarChart3 className="h-3.5 w-3.5" />
            Eval Dashboard
          </Link>
        </nav>

        {onTenantChange && onRoleChange && (
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1.5">
              <Building2 className="h-3.5 w-3.5 text-indigo-400" />
              <select
                aria-label="Tenant Switcher"
                value={tenantId}
                onChange={(e) => onTenantChange(e.target.value as TenantId)}
                className="bg-transparent text-xs font-medium text-slate-100 focus:outline-none"
              >
                {TENANTS.map((t) => (
                  <option key={t.id} value={t.id} className="bg-slate-900">
                    {t.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-900 p-1">
              {ROLES.map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => onRoleChange(r)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                    role === r
                      ? r === "Guest"
                        ? "bg-rose-600 text-white"
                        : "bg-emerald-600 text-white"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {r}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </header>
  );
}
