"use client";

import React, { useState } from "react";
import { FileCode2, Download, ShieldCheck, Layers } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { ArchitectureDecision, SolutionBlueprint } from "@/lib/types";

interface Props {
  actor: string;
  activeDecision: ArchitectureDecision | null | undefined;
  activeBlueprint: SolutionBlueprint | null | undefined;
  onRefresh: () => Promise<void>;
}

export function BlueprintPanel({ actor, activeDecision, activeBlueprint, onRefresh }: Props) {
  const [blueprint, setBlueprint] = useState<SolutionBlueprint | null>(activeBlueprint ?? null);
  const [markdown, setMarkdown] = useState<string>("");
  const [filesWritten, setFilesWritten] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const currentBp = blueprint ?? activeBlueprint ?? null;
  const isApproved = activeDecision?.state === "approved";

  async function handleExport() {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const res = await api.exportBlueprint({
        actor,
        decision_id: activeDecision?.decision_id ?? null,
      });
      setBlueprint(res.blueprint);
      setMarkdown(res.markdown);
      setFilesWritten(res.export.files_written);
      setMsg(
        `Exported sanitized blueprint ${res.blueprint.blueprint_id} + SpecForge handoff bundle (${res.export.files_written.length} files).`
      );
      await onRefresh();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  function downloadFile(filename: string, content: string) {
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-6">
      {err && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          {err}
        </div>
      )}
      {msg && (
        <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {msg}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <FileCode2 className="h-5 w-5 text-brand-600" />
            <div>
              <h2 className="text-lg font-semibold text-slate-900">
                Sanitized Solution Blueprint & SpecForge Handoff (ADR-006)
              </h2>
              <p className="text-xs text-slate-500">
                Exports secret-scrubbed YAML/JSON/Markdown, Mermaid architecture diagram, layered
                EvaluationPlan, and SpecForge handoff (`prd.md`, `requirements.yaml`, `modules.yaml`).
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={busy || !isApproved}
            onClick={handleExport}
            className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
          >
            {busy ? "Exporting..." : "Export Approved Blueprint Bundle"}
          </button>
        </div>

        {!isApproved && (
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            Blueprint export is locked until Gate G4 (`ArchitectureDecision`) is formally approved.
          </div>
        )}

        {filesWritten.length > 0 && (
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
            <div className="font-semibold text-slate-700">Exported Files on Disk:</div>
            <ul className="mt-1 space-y-0.5 font-mono text-[11px] text-slate-600">
              {filesWritten.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {currentBp && (
        <div className="space-y-5">
          {/* Components Grid */}
          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Layers className="h-4 w-4 text-slate-700" />
                <h3 className="text-base font-semibold text-slate-900">
                  {currentBp.blueprint_id} — Logical Architecture Components
                </h3>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => downloadFile("architecture.mmd", currentBp.mermaid_diagram)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  <Download className="h-3.5 w-3.5" />
                  architecture.mmd
                </button>
                {markdown && (
                  <button
                    type="button"
                    onClick={() => downloadFile("blueprint.md", markdown)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Download className="h-3.5 w-3.5" />
                    blueprint.md
                  </button>
                )}
              </div>
            </div>

            <p className="text-sm text-slate-700">{currentBp.summary}</p>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {currentBp.components.map((comp) => (
                <div
                  key={comp.component_id}
                  className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-semibold text-brand-700">
                      {comp.component_id}
                    </span>
                    <span className="rounded bg-white px-2 py-0.5 font-mono text-[11px] text-slate-600 ring-1 ring-slate-200">
                      {comp.selected_provider_id || comp.layer}
                    </span>
                  </div>
                  <div className="text-sm font-semibold text-slate-900">{comp.name}</div>
                  <p className="text-xs text-slate-600">{comp.responsibility}</p>
                </div>
              ))}
            </div>

            {/* Mermaid Code Preview */}
            <div>
              <h4 className="text-xs font-semibold uppercase text-slate-500">
                Mermaid Architecture Diagram (`flowchart LR`)
              </h4>
              <pre className="mt-1.5 overflow-x-auto rounded-lg bg-slate-900 p-4 font-mono text-xs text-emerald-300">
                {currentBp.mermaid_diagram}
              </pre>
            </div>
          </div>

          {/* Layered EvaluationPlan & Security Controls */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-3">
              <h3 className="text-sm font-semibold text-slate-900">
                Layered Evaluation Plan ({currentBp.evaluation_plan.plan_id})
              </h3>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-1.5">Layer</th>
                    <th className="py-1.5">Metric</th>
                    <th className="py-1.5">Target</th>
                    <th className="py-1.5">Blocker</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {currentBp.evaluation_plan.thresholds.map((t) => (
                    <tr key={`${t.layer}-${t.metric_name}`}>
                      <td className="py-1.5 font-mono text-slate-600">{t.layer}</td>
                      <td className="py-1.5 font-medium text-slate-900">{t.metric_name}</td>
                      <td className="py-1.5 font-mono">
                        {t.threshold} {t.unit}
                      </td>
                      <td className="py-1.5">{t.mandatory_blocker ? "YES" : "no"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-emerald-600" />
                <h3 className="text-sm font-semibold text-slate-900">
                  Sanitized Security Controls & Verification Tests
                </h3>
              </div>
              <ul className="list-disc space-y-1.5 pl-4 text-xs text-slate-700">
                {currentBp.security_controls.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
