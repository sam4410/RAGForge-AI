"use client";

import React, { useState } from "react";
import { ShieldAlert, CheckCircle2, XCircle, Lock } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { G1GateReport, RiskAssessment } from "@/lib/types";

interface Props {
  actor: string;
  risk: RiskAssessment | null | undefined;
  g1: G1GateReport | undefined;
  onRefresh: () => Promise<void>;
}

export function RiskAndGatePanel({ actor, risk, g1, onRefresh }: Props) {
  const [reviewOwner, setReviewOwner] = useState(risk?.review_owner ?? "");
  const [rationale, setRationale] = useState("");
  const [resolutionNotes, setResolutionNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function handleAssessRisk() {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const res = await api.assessRisk({
        actor,
        review_owner: reviewOwner.trim() || null,
      });
      setMsg(`Risk classified as ${res.effective_tier} (computed=${res.computed_tier}).`);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleResolveContradiction(cid: string) {
    const note = resolutionNotes[cid]?.trim();
    if (!note) return;
    setBusy(true);
    setErr(null);
    try {
      await api.resolveContradiction(cid, { resolution_note: note, resolved_by: actor });
      setMsg(`Resolved contradiction ${cid}.`);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleApproveG1(e: React.FormEvent) {
    e.preventDefault();
    if (!rationale.trim()) return;
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const res = await api.approveG1({ actor, rationale: rationale.trim() });
      setMsg(`G1 Discovery baseline approved! Snapshot saved at ${res.snapshot_path}`);
      setRationale("");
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

      {/* Consequence-Based Risk Engine Card */}
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-5 w-5 text-amber-600" />
            <h2 className="text-lg font-semibold text-slate-900">
              Consequence-Based Risk Classification (R1–R4)
            </h2>
          </div>
          {risk && (
            <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-bold text-amber-900">
              Effective Tier: {risk.effective_tier}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-[220px]">
            <label className="block text-xs font-medium text-slate-700">
              Named Risk Review Owner (mandatory for R3/R4)
            </label>
            <input
              type="text"
              value={reviewOwner}
              onChange={(e) => setReviewOwner(e.target.value)}
              placeholder="e.g., infosec.lead"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={handleAssessRisk}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            Compute Deterministic Risk Tier
          </button>
        </div>

        {risk && (
          <div className="space-y-3 border-t border-slate-100 pt-4">
            <p className="text-sm text-slate-700">{risk.rationale}</p>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              {Object.entries(risk.dimensions).map(([k, v]) => (
                <div key={k} className="rounded-lg bg-slate-50 p-2.5 text-center">
                  <div className="text-[11px] text-slate-500">{k.replaceAll("_", " ")}</div>
                  <div className="mt-0.5 text-lg font-bold text-slate-900">{v}/5</div>
                </div>
              ))}
            </div>
            <div>
              <h4 className="text-xs font-semibold uppercase text-slate-500">
                Mandatory Safeguards
              </h4>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-xs text-slate-700">
                {risk.mandatory_safeguards.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </div>

      {/* G1-01..G1-08 Gate Checklist */}
      {g1 && (
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold text-slate-900">
              Gate G1 — Discovery Readiness Checks (G1-01 to G1-08)
            </h2>
            <span
              className={`rounded-full px-3 py-1 text-xs font-semibold ${
                g1.passed ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"
              }`}
            >
              {g1.passed ? "READY FOR APPROVAL" : "BLOCKED"}
            </span>
          </div>

          <div className="divide-y divide-slate-100">
            {g1.checks.map((c) => (
              <div key={c.check_id} className="flex items-start gap-3 py-3">
                {c.passed ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                ) : (
                  <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                )}
                <div className="text-sm">
                  <span className="font-mono text-xs font-semibold text-slate-700">
                    {c.check_id}
                  </span>{" "}
                  <span className="font-medium text-slate-900">{c.title}</span>
                  <p className="text-xs text-slate-600">{c.details}</p>
                </div>
              </div>
            ))}
          </div>

          {/* Unresolved Contradictions */}
          {g1.detected_contradictions.filter((c) => !c.resolved).length > 0 && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 space-y-3">
              <h3 className="text-sm font-semibold text-rose-900">
                Blocking Contradictions Detected
              </h3>
              {g1.detected_contradictions
                .filter((c) => !c.resolved)
                .map((c) => (
                  <div key={c.contradiction_id} className="rounded bg-white p-3 space-y-2">
                    <div className="text-xs font-semibold text-rose-800">{c.contradiction_id}</div>
                    <p className="text-xs text-slate-700">{c.description}</p>
                    <div className="flex gap-2">
                      <input
                        type="text"
                        value={resolutionNotes[c.contradiction_id] ?? ""}
                        onChange={(e) =>
                          setResolutionNotes((prev) => ({
                            ...prev,
                            [c.contradiction_id]: e.target.value,
                          }))
                        }
                        placeholder="Document how this contradiction was resolved..."
                        className="flex-1 rounded border border-slate-300 px-2.5 py-1.5 text-xs"
                      />
                      <button
                        type="button"
                        onClick={() => handleResolveContradiction(c.contradiction_id)}
                        className="rounded bg-rose-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-800"
                      >
                        Resolve
                      </button>
                    </div>
                  </div>
                ))}
            </div>
          )}

          {/* Explicit G1 Approval Form */}
          <form onSubmit={handleApproveG1} className="border-t border-slate-100 pt-4 space-y-3">
            <label className="block text-xs font-semibold text-slate-700">
              Owner G1 Approval Rationale (seals immutable SHA-256 snapshot)
            </label>
            <div className="flex flex-wrap gap-3">
              <input
                type="text"
                value={rationale}
                onChange={(e) => setRationale(e.target.value)}
                placeholder="e.g., Discovery reviewed with InfoSec & HR owners; ready for architecture selection."
                className="flex-1 min-w-[260px] rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <button
                type="submit"
                disabled={busy || !g1.passed || !rationale.trim()}
                className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                <Lock className="h-4 w-4" />
                Approve G1 Baseline
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
