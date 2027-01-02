"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Award,
  CheckCircle2,
  Database,
  FlaskConical,
  Play,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type {
  EmpiricalGateReport,
  ExperimentsOverview,
  RAGExperiment,
  SolutionBlueprint,
} from "@/lib/types";

interface Props {
  actor: string;
  activeBlueprint: SolutionBlueprint | null | undefined;
}

export function ExperimentPanel({ actor, activeBlueprint }: Props) {
  const [data, setData] = useState<ExperimentsOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selectedDatasetId, setSelectedDatasetId] = useState("GDS-001");
  const [selectedExpId, setSelectedExpId] = useState<string | null>(null);
  const [g10Rationale, setG10Rationale] = useState("");
  const [latestGate, setLatestGate] = useState<EmpiricalGateReport | null>(null);

  const loadOverview = useCallback(async () => {
    try {
      const ov = await api.experimentsOverview();
      setData(ov);
      if (ov.datasets.length > 0 && !ov.datasets.some((d) => d.dataset_id === selectedDatasetId)) {
        setSelectedDatasetId(ov.datasets[0].dataset_id);
      }
      if (ov.experiments.length > 0) {
        setSelectedExpId((prev) => prev ?? ov.experiments[ov.experiments.length - 1].experiment_id);
      }
      setLatestGate(ov.latest_g10 ?? ov.latest_g9 ?? null);
      setErr(null);
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setLoading(false);
    }
  }, [selectedDatasetId]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  async function handleSeedDataset() {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const ds = await api.seedGoldenDataset({ dataset_id: "GDS-001", actor });
      setSelectedDatasetId(ds.dataset_id);
      setNotice(
        `Seeded GoldenDataset ${ds.dataset_id} v${ds.version} (${ds.documents.length} docs, ${ds.cases.length} cases incl. ACL & abstention tests).`
      );
      await loadOverview();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleRunSweep() {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const exp = await api.runExperimentSweep({
        dataset_id: selectedDatasetId,
        actor,
        blueprint_id: activeBlueprint?.blueprint_id ?? null,
      });
      setSelectedExpId(exp.experiment_id);
      setNotice(
        `Completed Loop B sweep ${exp.experiment_id} across ${exp.runs.length} variants. ` +
          `Recommended winner: ${exp.recommended_winner_run_id ?? "none passed G9"}.`
      );
      await loadOverview();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handlePromote(exp: RAGExperiment, runId: string) {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const res = await api.promoteExperimentVariant(exp.experiment_id, {
        run_id: runId,
        actor,
      });
      setNotice(`Promoted ${runId} into versioned ${res.rag_config_path}.`);
      await loadOverview();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleCheckGate(gate: "G9" | "G10") {
    setBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const rep = await api.checkEmpiricalGate({
        gate,
        experiment_id: selectedExpId,
        signoff_actor: gate === "G10" && g10Rationale.trim() ? actor : null,
        signoff_rationale: gate === "G10" && g10Rationale.trim() ? g10Rationale.trim() : null,
      });
      setLatestGate(rep);
      setNotice(
        `Gate ${rep.gate} evaluated on ${rep.experiment_id}/${rep.run_id}: ${rep.passed ? "PASS" : "FAIL"}.`
      );
      await loadOverview();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Loading Loop B Empirical RAG Lab...
      </div>
    );
  }

  const datasets = data?.datasets ?? [];
  const experiments = data?.experiments ?? [];
  const currentExp =
    experiments.find((e) => e.experiment_id === selectedExpId) ??
    (experiments.length > 0 ? experiments[experiments.length - 1] : null);

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <FlaskConical className="h-5 w-5 text-brand-600" />
              <h2 className="text-lg font-bold text-slate-900">
                Phase 2 (Loop B) — Empirical RAG Lab &amp; G9 / G10 Gates
              </h2>
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-emerald-700">
                100% Native RAGForge AI
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Sweep chunking, retrieval fusion, reranking, and prompt variants against a versioned
              Golden Dataset, verify separated metrics against <strong>G9</strong>, and promote the
              winning config into{" "}
              <code className="rounded bg-slate-100 px-1 py-0.5 font-mono">rag_config.yaml</code>.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void loadOverview()}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => void handleSeedDataset()}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
            >
              <Database className="h-3.5 w-3.5" />
              Seed Starter Golden Dataset
            </button>
            <button
              type="button"
              onClick={() => void handleRunSweep()}
              disabled={busy || !activeBlueprint || datasets.length === 0}
              className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              Run Loop B Hyperparameter Sweep
            </button>
          </div>
        </div>

        {!activeBlueprint && (
          <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
            Export an approved <strong>SolutionBlueprint</strong> in Stage 4 first so Loop B can
            enforce your project&apos;s exact <code>EvaluationPlan</code> thresholds for G9 &amp; G10.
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

        {/* Golden Datasets Summary */}
        {datasets.length > 0 && (
          <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
            <span className="font-semibold text-slate-700">Active Golden Dataset:</span>
            <select
              value={selectedDatasetId}
              onChange={(e) => setSelectedDatasetId(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 font-mono text-xs"
            >
              {datasets.map((d) => (
                <option key={d.dataset_id} value={d.dataset_id}>
                  {d.dataset_id} v{d.version} ({d.documents.length} docs, {d.cases.length} cases)
                </option>
              ))}
            </select>
            {datasets
              .filter((d) => d.dataset_id === selectedDatasetId)
              .map((d) => (
                <span key={d.dataset_id} className="font-mono text-[11px] text-slate-500">
                  {d.sha256.slice(0, 20)}...
                </span>
              ))}
          </div>
        )}
      </section>

      {/* Experiment Comparison Matrix */}
      {currentExp && (
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Sweep Results — {currentExp.experiment_id} (Dataset {currentExp.dataset_id} v
                {currentExp.dataset_version})
              </h3>
              <p className="text-xs text-slate-500">
                Metrics stay strictly separated across Retrieval, Faithfulness, Citations, Security
                (ACL), Latency, and Cost.
              </p>
            </div>
            {experiments.length > 1 && (
              <select
                value={currentExp.experiment_id}
                onChange={(e) => setSelectedExpId(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
              >
                {experiments.map((e) => (
                  <option key={e.experiment_id} value={e.experiment_id}>
                    {e.experiment_id} ({e.runs.length} arms)
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
                  <th className="py-2 pr-3">Run / Variant</th>
                  <th className="px-2 py-2">Recall@10</th>
                  <th className="px-2 py-2">Prec@5</th>
                  <th className="px-2 py-2">Faithful</th>
                  <th className="px-2 py-2">Citations</th>
                  <th className="px-2 py-2">ACL Leak</th>
                  <th className="px-2 py-2">P95 ms</th>
                  <th className="px-2 py-2">Est $/mo</th>
                  <th className="px-2 py-2">G9 Gate</th>
                  <th className="py-2 pl-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {currentExp.runs.map((run) => {
                  const m = run.metrics;
                  const isWinner = currentExp.recommended_winner_run_id === run.run_id;
                  return (
                    <tr
                      key={run.run_id}
                      className={run.promoted ? "bg-emerald-50/50" : isWinner ? "bg-sky-50/40" : ""}
                    >
                      <td className="py-3 pr-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono font-bold text-slate-900">{run.run_id}</span>
                          {isWinner && (
                            <span className="inline-flex items-center gap-0.5 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                              <Award className="h-3 w-3" />
                              Recommended
                            </span>
                          )}
                          {run.promoted && (
                            <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-900">
                              Promoted to rag_config.yaml
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-600">{run.variant.label}</div>
                        <div className="font-mono text-[10px] text-slate-400">
                          {run.variant.retrieval_mode} | chunk={run.variant.chunk_size} | rerank=
                          {String(run.variant.reranker_enabled)} | {run.variant.prompt_version}
                        </div>
                      </td>
                      <td className="px-2 py-3 font-mono">{m.recall_at_10.toFixed(2)}</td>
                      <td className="px-2 py-3 font-mono">{m.context_precision_at_5.toFixed(2)}</td>
                      <td className="px-2 py-3 font-mono">{m.faithfulness_groundedness.toFixed(2)}</td>
                      <td className="px-2 py-3 font-mono">
                        {m.citation_attribution_accuracy.toFixed(2)}
                      </td>
                      <td
                        className={`px-2 py-3 font-mono font-semibold ${
                          m.acl_leakage_rate === 0 ? "text-emerald-700" : "text-rose-700"
                        }`}
                      >
                        {m.acl_leakage_rate.toFixed(2)}
                      </td>
                      <td className="px-2 py-3 font-mono">{m.p95_end_to_end_latency_ms.toFixed(0)}</td>
                      <td className="px-2 py-3 font-mono">
                        ${m.projected_monthly_cost_usd.toFixed(0)}
                      </td>
                      <td className="px-2 py-3">
                        {run.g9_report.passed ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 font-mono text-[10px] font-bold text-emerald-800">
                            <CheckCircle2 className="h-3 w-3" />
                            PASS
                          </span>
                        ) : (
                          <span
                            title={run.g9_report.blocking_failures.join(" | ")}
                            className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 font-mono text-[10px] font-bold text-rose-800"
                          >
                            <XCircle className="h-3 w-3" />
                            FAIL ({run.g9_report.blocking_failures.length})
                          </span>
                        )}
                      </td>
                      <td className="py-3 pl-2 text-right">
                        <button
                          type="button"
                          disabled={busy || !run.g9_report.passed || run.promoted}
                          onClick={() => void handlePromote(currentExp, run.run_id)}
                          className="rounded-lg bg-slate-900 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-slate-800 disabled:opacity-40"
                        >
                          {run.promoted ? "Active" : "Promote Winner"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* G9 & G10 Deterministic Empirical Gates + Live Promoted rag_config.yaml */}
      {currentExp && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-brand-600" />
              <h3 className="text-sm font-bold text-slate-900">
                G9 (Empirical Quality) &amp; G10 (Release Readiness) Gates
              </h3>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Deterministic threshold checks bound to your approved Blueprint{" "}
              <code>EvaluationPlan</code> and Loop A CSEP completion.
            </p>

            <div className="mt-4 space-y-3">
              <input
                type="text"
                value={g10Rationale}
                onChange={(e) => setG10Rationale(e.target.value)}
                placeholder="Human release sign-off rationale for G10 (mandatory for R3/R4)..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleCheckGate("G9")}
                  className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                >
                  Verify G9 Quality Gate
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleCheckGate("G10")}
                  className="rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                >
                  Verify G10 Release Readiness
                </button>
              </div>
            </div>

            {latestGate && (
              <div className="mt-4 space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-900">
                    {latestGate.gate} Report ({latestGate.experiment_id}/{latestGate.run_id})
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 font-mono text-[11px] font-bold ${
                      latestGate.passed
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-rose-100 text-rose-800"
                    }`}
                  >
                    {latestGate.passed ? "PASS" : "FAIL"}
                  </span>
                </div>
                <ul className="space-y-1">
                  {latestGate.checks.map((c) => (
                    <li key={`${c.layer}-${c.metric_name}`} className="flex justify-between gap-2">
                      <span className="font-mono text-[11px] text-slate-700">
                        [{c.layer}] {c.metric_name}
                      </span>
                      <span
                        className={`font-mono text-[11px] font-semibold ${
                          c.passed ? "text-emerald-700" : "text-rose-700"
                        }`}
                      >
                        {c.actual} ({c.operator} {c.threshold})
                      </span>
                    </li>
                  ))}
                </ul>
                {latestGate.blocking_failures.length > 0 && (
                  <div className="mt-2 rounded-lg border border-rose-200 bg-rose-50 p-2.5 text-[11px] text-rose-800">
                    <strong>Blocking failures:</strong>
                    <ul className="mt-1 list-disc pl-4">
                      {latestGate.blocking_failures.map((f, idx) => (
                        <li key={idx}>{f}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h3 className="text-sm font-bold text-slate-900">
              Promoted Versioned <code>rag_config.yaml</code>
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              The shared contract linking Loop B empirical winners directly into Loop A production
              code.
            </p>
            <pre className="mt-3 max-h-96 overflow-auto rounded-xl bg-slate-950 p-4 font-mono text-[11px] leading-relaxed text-emerald-200">
              {data?.rag_config_yaml ??
                "# Promote a G9-passing variant above to write versioned rag_config.yaml."}
            </pre>
          </section>
        </div>
      )}
    </div>
  );
}
