"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Cpu,
  FileCode,
  GitBranch,
  Lock,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type {
  AgentAdapterName,
  ExecutionStatusResponse,
  KernelTaskSummary,
  SolutionBlueprint,
  SpecContextPack,
  SpecExecutionResult,
  SpecValidationOutcome,
} from "@/lib/types";

interface Props {
  actor: string;
  activeBlueprint: SolutionBlueprint | null | undefined;
  onRefreshOverview: () => Promise<void>;
}

const STATUS_BADGE: Record<string, string> = {
  draft: "bg-slate-100 text-slate-700 border-slate-200",
  ready: "bg-sky-50 text-sky-800 border-sky-200",
  blocked: "bg-slate-100 text-slate-500 border-slate-200",
  "in-progress": "bg-amber-50 text-amber-800 border-amber-300",
  "review-pending": "bg-violet-50 text-violet-800 border-violet-300",
  "rework-required": "bg-rose-50 text-rose-800 border-rose-300",
  completed: "bg-emerald-50 text-emerald-800 border-emerald-300",
};

export function ExecutionPanel({ actor, activeBlueprint, onRefreshOverview }: Props) {
  const [execState, setExecState] = useState<ExecutionStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Agent launch controls
  const [agent, setAgent] = useState<AgentAdapterName>("antigravity");
  const [dryRun, setDryRun] = useState(false);
  const [allowDirty, setAllowDirty] = useState(false);

  // Context & rag_config inspector
  const [inspectorTab, setInspectorTab] = useState<"context" | "rag_config">("context");
  const [selectedContext, setSelectedContext] = useState<SpecContextPack | null>(null);
  const [contextLoading, setContextLoading] = useState(false);

  // Latest execution / verification telemetry
  const [lastExec, setLastExec] = useState<SpecExecutionResult | null>(null);
  const [lastValidation, setLastValidation] = useState<SpecValidationOutcome | null>(null);

  // Inline L6 review state
  const [reviewSpecId, setReviewSpecId] = useState<string | null>(null);
  const [reviewNotes, setReviewNotes] = useState("");
  const [acceptFindings, setAcceptFindings] = useState(false);

  const loadStatus = useCallback(async () => {
    try {
      const res = await api.executionStatus();
      setExecState(res);
      setErr(null);
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  async function handleCompile(force = false) {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const compiled = await api.compilePlan({
        actor,
        blueprint_id: activeBlueprint?.blueprint_id ?? null,
        force,
      });
      setNotice(
        `Compiled ${compiled.spec_ids.length} RAG specs into ${compiled.kernel_name} v${compiled.kernel_version} (${compiled.plan.waves.length} waves).`
      );
      await loadStatus();
      await onRefreshOverview();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleApprove(specIds: string[]) {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await api.approveSpecs({
        spec_ids: specIds,
        actor,
        note: `Approved via RAGForge Web Control Plane by ${actor}`,
      });
      setNotice(`Approved: ${res.transitions.join("; ")}`);
      await loadStatus();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleInspectContext(specId: string) {
    setContextLoading(true);
    setErr(null);
    setInspectorTab("context");
    try {
      const pack = await api.getSpecContext(specId);
      setSelectedContext(pack);
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setContextLoading(false);
    }
  }

  async function handleExecute(specId: string, retry = false) {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await api.executeSpec({
        spec_id: specId,
        agent,
        actor,
        allow_dirty: allowDirty,
        retry,
        dry_run: dryRun,
      });
      setLastExec(res);
      setNotice(res.message);
      await loadStatus();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleVerify() {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const outcome = await api.verifyExecution({ actor });
      setLastValidation(outcome);
      setNotice(
        `Verified ${outcome.spec_id}: verdict=${outcome.verdict}, scope=${outcome.scope_passed ? "PASS" : "FAIL"}, checks=${outcome.automated_checks_passed}/${outcome.automated_checks_total}.`
      );
      if (outcome.new_status === "review-pending") {
        setReviewSpecId(outcome.spec_id);
      }
      await loadStatus();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleReview(specId: string, approve: boolean) {
    if (!approve && !reviewNotes.trim()) {
      setErr("Rejecting L6 human review requires a reason in the review notes field.");
      return;
    }
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const outcome = await api.reviewExecution(specId, {
        approve,
        reviewer: actor,
        notes: reviewNotes.trim() || (approve ? "Approved in Web Control Plane" : "Rework requested"),
        accept_findings: acceptFindings,
      });
      setLastValidation(outcome);
      setReviewSpecId(null);
      setReviewNotes("");
      setAcceptFindings(false);
      setNotice(
        `L6 review recorded for ${specId}: status=${outcome.new_status}` +
          (outcome.auto_unlocked.length ? ` | Unlocked: ${outcome.auto_unlocked.join(", ")}` : "")
      );
      await loadStatus();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleCancel() {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await api.cancelExecution({
        actor,
        reason: "Cancelled from RAGForge Web Control Plane",
        discard: false,
      });
      setNotice(res.message);
      await loadStatus();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Loading embedded CSEP execution kernel state...
      </div>
    );
  }

  const plan = execState?.plan ?? null;
  const activeScope = execState?.active_scope ?? null;
  const taskMap = new Map<string, KernelTaskSummary>((plan?.tasks ?? []).map((t) => [t.spec_id, t]));
  const criticalSet = new Set(plan?.critical_path ?? []);
  const completedCount = (plan?.tasks ?? []).filter((t) => t.status === "completed").length;
  const draftCount = (plan?.tasks ?? []).filter((t) => t.status === "draft").length;

  return (
    <div className="space-y-6">
      {/* Header & Compile Controls */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Cpu className="h-5 w-5 text-brand-600" />
              <h2 className="text-lg font-bold text-slate-900">
                Phase 2 — CSEP Spec-by-Spec Execution Control Plane
              </h2>
              {execState?.kernel && (
                <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-indigo-700">
                  {execState.kernel.kernel_name} v{execState.kernel.kernel_version}
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Loop A (Deterministic Engineering) runs embedded SpecForge CSEP contracts for Claude
              Code &amp; Antigravity while externalizing Loop B empirical knobs in{" "}
              <code className="rounded bg-slate-100 px-1 py-0.5 font-mono">rag_config.yaml</code>.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void loadStatus()}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            {!execState?.compiled ? (
              <button
                type="button"
                onClick={() => void handleCompile(false)}
                disabled={busy || !activeBlueprint || !execState?.kernel_available}
                className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
              >
                <GitBranch className="h-3.5 w-3.5" />
                Compile Blueprint into CSEP DAG
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void handleCompile(true)}
                disabled={busy || Boolean(activeScope)}
                title={
                  activeScope
                    ? "Finish or cancel active execution before recompiling."
                    : "Recompile specs from the active approved blueprint."
                }
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <GitBranch className="h-3.5 w-3.5" />
                Recompile Plan
              </button>
            )}
          </div>
        </div>

        {!execState?.kernel_available && (
          <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            <strong>Embedded CSEP kernel not installed:</strong> {execState?.kernel_error}
          </div>
        )}

        {execState?.kernel_available && !execState.compiled && !activeBlueprint && (
          <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700">
            Export an approved <strong>SolutionBlueprint</strong> in Stage 4 (
            <em>4. Blueprint Export</em>) first. Once exported, compile it here into atomic,
            dependency-ordered RAG specifications.
          </div>
        )}

        {err && (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800"
          >
            {err}
          </div>
        )}
        {notice && (
          <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
            {notice}
          </div>
        )}

        {plan && (
          <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Completion
              </div>
              <div className="mt-1 text-lg font-bold text-slate-900">
                {completedCount} / {plan.total_specs} specs
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                DAG Waves
              </div>
              <div className="mt-1 text-lg font-bold text-slate-900">
                {plan.waves.length} waves ({plan.conflicts.length} conflicts)
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Next Ready Spec
              </div>
              <div className="mt-1 font-mono text-sm font-bold text-brand-700">
                {plan.next_spec_id ?? "None (approve or complete active)"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Critical Path
              </div>
              <div className="mt-1 text-xs font-semibold text-slate-800">
                {plan.critical_path.length} specs ({plan.critical_weight} pts)
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Active Locked ExecutionContract Scope Banner */}
      {activeScope && (
        <section className="rounded-2xl border-2 border-amber-300 bg-amber-50/70 p-6 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <Lock className="h-4 w-4 text-amber-700" />
                <h3 className="text-sm font-bold text-amber-950">
                  Active Locked ExecutionContract — {activeScope.spec_id} ({activeScope.execution_id})
                </h3>
                <span className="rounded-full bg-amber-200/80 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-amber-950">
                  {activeScope.adapter} / {activeScope.mode}
                </span>
              </div>
              <p className="mt-1 font-mono text-[11px] text-amber-900">
                SHA-256: {activeScope.contract_sha256}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void handleVerify()}
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                Run Independent L4/L5 Verify
              </button>
              <button
                type="button"
                onClick={() => void handleCancel()}
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
              >
                <XCircle className="h-3.5 w-3.5" />
                Cancel &amp; Release Lock
              </button>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
            <div className="rounded-xl border border-emerald-200 bg-white p-3">
              <div className="text-[11px] font-bold uppercase text-emerald-700">
                Allowed Create / Modify
              </div>
              <ul className="mt-1.5 space-y-1 font-mono text-[11px] text-slate-800">
                {[...activeScope.allowed_create, ...activeScope.allowed_modify].map((p) => (
                  <li key={p} className="truncate" title={p}>
                    + {p}
                  </li>
                ))}
              </ul>
            </div>
            <div className="rounded-xl border border-rose-200 bg-white p-3">
              <div className="text-[11px] font-bold uppercase text-rose-700">Forbidden Paths</div>
              <ul className="mt-1.5 space-y-1 font-mono text-[11px] text-slate-700">
                {activeScope.forbidden_paths.map((p) => (
                  <li key={p} className="truncate" title={p}>
                    x {p}
                  </li>
                ))}
              </ul>
            </div>
            <div className="rounded-xl border border-amber-200 bg-white p-3">
              <div className="text-[11px] font-bold uppercase text-amber-800">Protected Paths</div>
              <ul className="mt-1.5 space-y-1 font-mono text-[11px] text-slate-700">
                {activeScope.protected_paths.slice(0, 5).map((p) => (
                  <li key={p} className="truncate" title={p}>
                    ! {p}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>
      )}

      {/* Latest Execution / Validation Result */}
      {(lastValidation || lastExec) && (
        <section className="rounded-xl border border-slate-200 bg-white p-4 text-xs">
          {lastValidation && (
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                Last Validation: {lastValidation.spec_id} ({lastValidation.execution_id}) —{" "}
                <span className="uppercase">{lastValidation.verdict}</span> (status:{" "}
                <code>{lastValidation.new_status}</code>)
              </div>
              <div className="flex flex-wrap gap-4 text-slate-600">
                <span>L4 Scope Guard: {lastValidation.scope_passed ? "PASS" : "FAIL"}</span>
                <span>
                  Automated Checks: {lastValidation.automated_checks_passed}/
                  {lastValidation.automated_checks_total}
                </span>
                <span className="font-mono">
                  Evidence SHA: {lastValidation.evidence_sha256.slice(0, 19)}...
                </span>
              </div>
              {lastValidation.auto_unlocked.length > 0 && (
                <div className="text-emerald-700">
                  Unlocked downstream specs: {lastValidation.auto_unlocked.join(", ")}
                </div>
              )}
              {lastValidation.scope_violations.length > 0 && (
                <ul className="list-disc pl-5 text-rose-700">
                  {lastValidation.scope_violations.map((v, i) => (
                    <li key={i}>{v}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {lastExec && !lastValidation && (
            <div className="space-y-1">
              <div className="font-semibold text-slate-900">
                Last Dispatch: {lastExec.spec_id} ({lastExec.execution_id}) via {lastExec.adapter} —{" "}
                <code>{lastExec.status}</code>
              </div>
              <div className="font-mono text-[11px] text-slate-600">
                Context: {lastExec.context_path}
              </div>
              {lastExec.handoff_path && (
                <div className="font-mono text-[11px] text-slate-600">
                  Handoff JSON: {lastExec.handoff_path}
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Agent Controls & DAG Waves Board */}
      {plan && (
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 pb-4">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Topological Execution Waves (DAG)
              </h3>
              <p className="text-xs text-slate-500">
                Approve draft specs explicitly as human owner, then dispatch one spec at a time.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <label className="flex items-center gap-1.5 font-medium text-slate-700">
                Agent:
                <select
                  value={agent}
                  onChange={(e) => setAgent(e.target.value as AgentAdapterName)}
                  className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold"
                >
                  <option value="antigravity">Antigravity (Handoff + MCP + Hook)</option>
                  <option value="assisted">Assisted (IDE / Human)</option>
                  <option value="claude-code">Claude Code CLI (Controlled)</option>
                </select>
              </label>
              <label className="inline-flex items-center gap-1.5 text-slate-700">
                <input
                  type="checkbox"
                  checked={dryRun}
                  onChange={(e) => setDryRun(e.target.checked)}
                />
                Dry run
              </label>
              <label className="inline-flex items-center gap-1.5 text-slate-700">
                <input
                  type="checkbox"
                  checked={allowDirty}
                  onChange={(e) => setAllowDirty(e.target.checked)}
                />
                Allow dirty Git tree
              </label>
              {draftCount > 0 && (
                <button
                  type="button"
                  onClick={() => void handleApprove(["all"])}
                  disabled={busy}
                  className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  Approve All Draft Specs ({draftCount})
                </button>
              )}
            </div>
          </div>

          <div className="mt-5 space-y-5">
            {plan.waves.map((wave) => (
              <div key={wave.wave_index} className="space-y-2.5">
                <div className="flex items-center gap-2">
                  <span className="rounded-md bg-slate-900 px-2 py-0.5 font-mono text-[11px] font-bold text-white">
                    Wave {wave.wave_index}
                  </span>
                  <span className="text-xs text-slate-500">
                    {wave.spec_ids.length} specification unit(s)
                  </span>
                </div>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {wave.spec_ids.map((specId) => {
                    const task = taskMap.get(specId);
                    if (!task) return null;
                    const badge =
                      STATUS_BADGE[task.status] ?? "bg-slate-100 text-slate-700 border-slate-200";
                    const canRun =
                      !activeScope &&
                      (task.status === "ready" || task.status === "rework-required");
                    const isReviewOpen = reviewSpecId === task.spec_id;

                    return (
                      <div
                        key={task.spec_id}
                        className="rounded-xl border border-slate-200 bg-slate-50/50 p-4"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="font-mono text-xs font-bold text-slate-900">
                                {task.spec_id}
                              </span>
                              <span
                                className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold ${badge}`}
                              >
                                {task.status}
                              </span>
                              {criticalSet.has(task.spec_id) && (
                                <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                                  critical path
                                </span>
                              )}
                            </div>
                            <div className="mt-1 text-sm font-semibold text-slate-900">
                              {task.title}
                            </div>
                            {task.depends_on.length > 0 && (
                              <div className="mt-1 text-[11px] text-slate-500">
                                Depends on:{" "}
                                <span className="font-mono">{task.depends_on.join(", ")}</span>
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            onClick={() => void handleInspectContext(task.spec_id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                          >
                            <FileCode className="h-3.5 w-3.5" />
                            Context &amp; Skills
                          </button>

                          {task.status === "draft" && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void handleApprove([task.spec_id])}
                              className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              Approve Spec
                            </button>
                          )}

                          {canRun && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                void handleExecute(task.spec_id, task.status === "rework-required")
                              }
                              className="inline-flex items-center gap-1 rounded-lg bg-brand-600 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
                            >
                              <Play className="h-3.5 w-3.5" />
                              {task.status === "rework-required"
                                ? `Retry (${agent})`
                                : dryRun
                                  ? `Dry-Run (${agent})`
                                  : `Execute (${agent})`}
                            </button>
                          )}

                          {task.status === "review-pending" && (
                            <button
                              type="button"
                              onClick={() =>
                                setReviewSpecId(isReviewOpen ? null : task.spec_id)
                              }
                              className="inline-flex items-center gap-1 rounded-lg bg-violet-600 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-violet-700"
                            >
                              <ShieldCheck className="h-3.5 w-3.5" />
                              L6 Human Review
                            </button>
                          )}
                        </div>

                        {isReviewOpen && task.status === "review-pending" && (
                          <div className="mt-3 space-y-2 rounded-lg border border-violet-200 bg-violet-50/70 p-3">
                            <div className="text-xs font-bold text-violet-950">
                              L6 Human Acceptance — {task.spec_id}
                            </div>
                            <textarea
                              rows={2}
                              placeholder="Review rationale (required if rejecting)..."
                              value={reviewNotes}
                              onChange={(e) => setReviewNotes(e.target.value)}
                              className="w-full rounded-lg border border-violet-200 bg-white px-2.5 py-1.5 text-xs"
                            />
                            <label className="flex items-center gap-1.5 text-[11px] text-violet-900">
                              <input
                                type="checkbox"
                                checked={acceptFindings}
                                onChange={(e) => setAcceptFindings(e.target.checked)}
                              />
                              Acknowledge empty diff or high-severity L5 findings (if any)
                            </label>
                            <div className="flex flex-wrap gap-2">
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => void handleReview(task.spec_id, true)}
                                className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                              >
                                Approve &amp; Complete Spec
                              </button>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => void handleReview(task.spec_id, false)}
                                className="rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
                              >
                                Reject (Request Rework)
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Inspector: Focused Spec Context + Skills vs Loop B rag_config.yaml */}
      {plan && (
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setInspectorTab("context")}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                  inspectorTab === "context"
                    ? "bg-slate-900 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                Focused Spec Context &amp; Tier 2 Skills
              </button>
              <button
                type="button"
                onClick={() => setInspectorTab("rag_config")}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                  inspectorTab === "rag_config"
                    ? "bg-slate-900 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                Externalized rag_config.yaml (Loop B Contract)
              </button>
            </div>
            {selectedContext && inspectorTab === "context" && (
              <span className="font-mono text-xs font-semibold text-brand-700">
                {selectedContext.spec_id}
              </span>
            )}
          </div>

          {inspectorTab === "context" && (
            <div className="mt-4">
              {contextLoading && (
                <p className="text-xs text-slate-500">Loading focused CSEP context...</p>
              )}
              {!contextLoading && !selectedContext && (
                <p className="text-xs text-slate-500">
                  Click <strong>Context &amp; Skills</strong> on any specification card above to
                  inspect its focused CSEP prompt context and recommended Dec 2026 LangChain v1.x
                  skills.
                </p>
              )}
              {!contextLoading && selectedContext && (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1 text-xs font-semibold text-slate-700">
                      <Sparkles className="h-3.5 w-3.5 text-brand-600" />
                      Recommended LangChain v1.x Skills:
                    </span>
                    {selectedContext.recommended_skills.map((skill) => (
                      <span
                        key={skill}
                        className="rounded-full bg-brand-50 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-brand-700"
                      >
                        {skill}
                      </span>
                    ))}
                  </div>
                  <pre className="max-h-96 overflow-auto rounded-xl bg-slate-950 p-4 font-mono text-[11px] leading-relaxed text-slate-100">
                    {selectedContext.context_markdown}
                  </pre>
                </div>
              )}
            </div>
          )}

          {inspectorTab === "rag_config" && (
            <div className="mt-4 space-y-2">
              {execState?.rag_config_path && (
                <div className="font-mono text-[11px] text-slate-500">
                  {execState.rag_config_path}
                </div>
              )}
              <pre className="max-h-96 overflow-auto rounded-xl bg-slate-950 p-4 font-mono text-[11px] leading-relaxed text-emerald-200">
                {execState?.rag_config_yaml ?? "# rag_config.yaml will be generated on CSEP compile."}
              </pre>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
