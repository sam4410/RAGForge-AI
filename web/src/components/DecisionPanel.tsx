"use client";

import React, { useState } from "react";
import { Scale, AlertTriangle, CheckCircle2, Sliders, ShieldCheck } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { ArchitectureDecision, DecisionTrace, RiskAssessment } from "@/lib/types";

const DEFAULT_WEIGHTS: Record<string, number> = {
  functional_fit: 0.25,
  quality_potential: 0.2,
  data_compatibility: 0.15,
  security_governance: 0.15,
  scalability_reliability: 0.1,
  latency_cost: 0.1,
  operational_simplicity: 0.05,
};

interface Props {
  actor: string;
  g1Approved: boolean;
  risk: RiskAssessment | null | undefined;
  activeDecision: ArchitectureDecision | null | undefined;
  activeTrace: DecisionTrace | null | undefined;
  onRefresh: () => Promise<void>;
}

export function DecisionPanel({
  actor,
  g1Approved,
  risk,
  activeDecision,
  activeTrace,
  onRefresh,
}: Props) {
  const [provisional, setProvisional] = useState(!g1Approved);
  const [weights, setWeights] = useState<Record<string, number>>(DEFAULT_WEIGHTS);
  const [localTrace, setLocalTrace] = useState<DecisionTrace | null>(null);
  const [localDecision, setLocalDecision] = useState<ArchitectureDecision | null>(null);
  const [rationale, setRationale] = useState("");
  const [signoff, setSignoff] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const trace = localTrace ?? activeTrace ?? null;
  const decision = localDecision ?? activeDecision ?? null;

  async function runRecommend() {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const res = await api.recommend({ actor, provisional, weights });
      setLocalTrace(res.decision_trace);
      setLocalDecision(res.architecture_decision);
      setMsg(
        provisional
          ? "Generated watermarked provisional triage (project governance state unchanged)."
          : `Persisted ${res.architecture_decision.decision_id} (${res.decision_trace.recommended_candidate_id}).`
      );
      if (!provisional) await onRefresh();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function submitReview() {
    if (!decision) return;
    setBusy(true);
    setErr(null);
    try {
      const updated = await api.reviewDecision(decision.decision_id, {
        actor,
        note: "Submitted via Web Form UI for G4 architecture review.",
      });
      setLocalDecision(updated);
      setMsg(`${updated.decision_id} is now under_review.`);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function approveG4() {
    if (!decision || !rationale.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      const updated = await api.approveDecision(decision.decision_id, {
        actor,
        rationale: rationale.trim(),
        reviewer_signoffs: signoff.trim() ? signoff.split(",").map((s) => s.trim()) : [],
        conditions: [],
      });
      setLocalDecision(updated);
      setMsg(`Formally approved ${updated.decision_id} at Gate G4!`);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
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

      {/* Controls & Weight Sliders */}
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Scale className="h-5 w-5 text-brand-600" />
            <h2 className="text-lg font-semibold text-slate-900">
              Deterministic Architecture Decision Engine
            </h2>
          </div>

          <div className="flex items-center gap-3">
            <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={provisional}
                onChange={(e) => setProvisional(e.target.checked)}
              />
              Provisional Triage (read-only draft)
            </label>
            <button
              type="button"
              disabled={busy}
              onClick={runRecommend}
              className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
            >
              {busy ? "Scoring..." : "Run Deterministic Recommendation"}
            </button>
          </div>
        </div>

        {/* 7D Configurable Weights */}
        <details className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <summary className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-700">
            <Sliders className="h-3.5 w-3.5" />
            Customize 7-Dimension Scoring Weights (auto-normalized; never overrides hard constraints)
          </summary>
          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {Object.entries(weights).map(([dim, val]) => (
              <label key={dim} className="block text-xs text-slate-700">
                <div className="flex justify-between">
                  <span>{dim.replaceAll("_", " ")}</span>
                  <span className="font-mono font-semibold">{val.toFixed(2)}</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={0.6}
                  step={0.05}
                  value={val}
                  onChange={(e) =>
                    setWeights((prev) => ({ ...prev, [dim]: parseFloat(e.target.value) }))
                  }
                  className="mt-1 w-full"
                />
              </label>
            ))}
          </div>
        </details>
      </div>

      {/* Results Comparison Matrix */}
      {trace && decision && (
        <div className="space-y-5">
          {trace.is_provisional_triage && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs font-medium text-amber-900">
              <AlertTriangle className="mr-1.5 inline h-4 w-4" />
              PROVISIONAL TRIAGE — UNAPPROVED DRAFT. Approve Gate G1 and run an official
              recommendation before G4 approval or blueprint export.
            </div>
          )}

          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-base font-semibold text-slate-900">
                  {decision.decision_id} — Ranked Archetypes
                </h3>
                <p className="text-xs text-slate-500">
                  Confidence: <strong className="uppercase">{trace.confidence}</strong> · Heuristic
                  planning scores only (never measured benchmarks)
                </p>
              </div>
              <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-800">
                State: {decision.state}
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="p-2.5">Rank</th>
                    <th className="p-2.5">Archetype</th>
                    <th className="p-2.5">Framework</th>
                    <th className="p-2.5">Net Score</th>
                    <th className="p-2.5">Penalty</th>
                    <th className="p-2.5">Est. P95 (ms)</th>
                    <th className="p-2.5">Est. $/mo</th>
                    <th className="p-2.5">Providers</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {trace.viable_candidates.map((c, idx) => (
                    <tr key={c.candidate_id} className={idx === 0 ? "bg-emerald-50/40" : ""}>
                      <td className="p-2.5 font-bold">
                        #{idx + 1} {idx === 0 && <span className="text-emerald-700">★</span>}
                      </td>
                      <td className="p-2.5">
                        <div className="font-semibold text-slate-900">{c.name}</div>
                        <div className="font-mono text-[11px] text-slate-500">{c.candidate_id}</div>
                      </td>
                      <td className="p-2.5 font-mono">{c.orchestration_framework}</td>
                      <td className="p-2.5 font-bold text-slate-900">
                        {c.net_heuristic_score.toFixed(2)}
                      </td>
                      <td className="p-2.5 text-amber-700">-{c.complexity_penalty.toFixed(2)}</td>
                      <td className="p-2.5">
                        {c.cost_latency_estimate
                          ? `${Math.round(c.cost_latency_estimate.p95_latency_ms.low)}–${Math.round(
                              c.cost_latency_estimate.p95_latency_ms.high
                            )} (${Math.round(c.cost_latency_estimate.p95_latency_ms.expected)})`
                          : "-"}
                      </td>
                      <td className="p-2.5">
                        {c.cost_latency_estimate
                          ? `$${Math.round(c.cost_latency_estimate.monthly_cost_usd.low)}–$${Math.round(
                              c.cost_latency_estimate.monthly_cost_usd.high
                            )} ($${Math.round(c.cost_latency_estimate.monthly_cost_usd.expected)})`
                          : "-"}
                      </td>
                      <td className="p-2.5 font-mono text-[11px] text-slate-600">
                        {Object.entries(c.provider_recommendations)
                          .map(([k, v]) => `${k}:${v}`)
                          .join(", ")}
                      </td>
                    </tr>
                  ))}
                  {trace.rejected_candidates.map((r) => (
                    <tr key={r.candidate_id} className="bg-rose-50/40 text-slate-500">
                      <td className="p-2.5 font-semibold text-rose-700">EXCLUDED</td>
                      <td className="p-2.5">
                        <div className="font-medium line-through">{r.name}</div>
                        <div className="text-[11px] text-rose-700">
                          {r.exclusions.map((e) => `${e.rule_id}: ${e.reason}`).join(" | ")}
                        </div>
                      </td>
                      <td className="p-2.5 font-mono">{r.orchestration_framework}</td>
                      <td colSpan={5} className="p-2.5 text-xs text-rose-700">
                        Hard constraint exclusion (never overridden by scores)
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Data-Reality Evidence Gaps & Day-1 Spikes */}
            <div className="grid grid-cols-1 gap-4 pt-2 md:grid-cols-2">
              <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-4 space-y-1.5">
                <h4 className="text-xs font-semibold text-amber-900">
                  Evidence Gaps & Confidence Cap ({trace.confidence.toUpperCase()})
                </h4>
                <ul className="list-disc space-y-1 pl-4 text-xs text-amber-900">
                  {trace.evidence_gaps.length > 0 ? (
                    trace.evidence_gaps.map((g) => <li key={g}>{g}</li>)
                  ) : (
                    <li>Observed profiling & verified providers present.</li>
                  )}
                </ul>
              </div>
              <div className="rounded-lg border border-sky-200 bg-sky-50/60 p-4 space-y-1.5">
                <h4 className="text-xs font-semibold text-sky-900">
                  Mandatory Day-1 Validation Spikes
                </h4>
                <ul className="list-disc space-y-1 pl-4 text-xs text-sky-900">
                  {trace.validation_spikes.map((s) => (
                    <li key={s}>{s}</li>
                  ))}
                </ul>
              </div>
            </div>

            {/* Formal G4 Governance Controls */}
            {!trace.is_provisional_triage && (
              <div className="border-t border-slate-200 pt-4 space-y-3">
                <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <ShieldCheck className="h-4 w-4 text-emerald-600" />
                  Gate G4 — Architecture Governance
                </div>

                {decision.state === "proposed" && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={submitReview}
                    className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
                  >
                    Submit {decision.decision_id} for G4 Review
                  </button>
                )}

                {decision.state === "under_review" && (
                  <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4">
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                      <input
                        type="text"
                        value={rationale}
                        onChange={(e) => setRationale(e.target.value)}
                        placeholder="Owner G4 approval rationale..."
                        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                      />
                      <input
                        type="text"
                        value={signoff}
                        onChange={(e) => setSignoff(e.target.value)}
                        placeholder={
                          risk && (risk.effective_tier === "R3" || risk.effective_tier === "R4")
                            ? `REQUIRED reviewer sign-offs for ${risk.effective_tier} (comma-separated)`
                            : "Optional reviewer sign-offs (comma-separated)"
                        }
                        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                    <button
                      type="button"
                      disabled={busy || !rationale.trim()}
                      onClick={approveG4}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-4 w-4" />
                      Approve Architecture (G4)
                    </button>
                  </div>
                )}

                {decision.state === "approved" && decision.approval && (
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
                    Approved by <strong>{decision.approval.actor}</strong> ({decision.approval.approval_id}) —{" "}
                    {decision.approval.rationale}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
