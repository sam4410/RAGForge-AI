"use client";

import React, { useEffect, useState } from "react";
import { Compass, ShieldAlert, Scale, FileCode2, Layers, Cpu, FlaskConical } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { HealthResponse, ProjectOverview } from "@/lib/types";
import { DiscoveryWizard } from "@/components/DiscoveryWizard";
import { RiskAndGatePanel } from "@/components/RiskAndGatePanel";
import { DecisionPanel } from "@/components/DecisionPanel";
import { BlueprintPanel } from "@/components/BlueprintPanel";
import { ExecutionPanel } from "@/components/ExecutionPanel";
import { ExperimentPanel } from "@/components/ExperimentPanel";

type TabId = "discover" | "risk_gate" | "decision" | "blueprint" | "execution" | "experiments";

export default function HomePage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<ProjectOverview | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>("discover");
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  // Project Init Form State
  const [projectId, setProjectId] = useState("RAG-001");
  const [projectName, setProjectName] = useState("Enterprise Policy Assistant");
  const [owner, setOwner] = useState("owner");
  const [description, setDescription] = useState("");
  const [mode, setMode] = useState<"greenfield" | "brownfield_audit">("greenfield");
  const [initBusy, setInitBusy] = useState(false);

  async function refresh() {
    try {
      const [h, ov] = await Promise.all([api.health(), api.overview()]);
      setHealth(h);
      setOverview(ov);
      setErr(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not connect to RAGForge AI API.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  async function handleInit(e: React.FormEvent) {
    e.preventDefault();
    setInitBusy(true);
    setErr(null);
    try {
      await api.initProject({
        project_id: projectId.trim(),
        name: projectName.trim(),
        owner: owner.trim(),
        description: description.trim(),
        engagement_mode: mode,
      });
      await refresh();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setInitBusy(false);
    }
  }

  const project = overview?.project ?? null;
  const actor = project?.owner || owner || "owner";

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Header */}
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand-600 text-white shadow-sm">
              <Layers className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-bold text-slate-900">RAGForge AI</h1>
                {health && (
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">
                    v{health.version}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500">
                Enterprise RAG Architecture Intelligence & Governance Control Plane
              </p>
            </div>
          </div>

          {project && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-full bg-slate-100 px-3 py-1 font-medium text-slate-800">
                {project.name} ({project.project_id})
              </span>
              <span className="rounded-full bg-brand-50 px-3 py-1 font-mono font-medium text-brand-700">
                {project.status}
              </span>
              {overview?.risk_assessment && (
                <span className="rounded-full bg-amber-100 px-2.5 py-1 font-bold text-amber-900">
                  {overview.risk_assessment.effective_tier}
                </span>
              )}
              <span className="rounded-full bg-slate-100 px-2.5 py-1 font-mono text-[11px] text-slate-500">
                {project.revision_etag}
              </span>
            </div>
          )}
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
        {loading && (
          <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            Connecting to RAGForge AI workspace...
          </div>
        )}

        {err && (
          <div role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
            {err}
          </div>
        )}

        {!loading && !project && (
          <div className="mx-auto max-w-xl rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
            <h2 className="text-xl font-bold text-slate-900">Initialize a RAGForge AI Workspace</h2>
            <p className="mt-1 text-sm text-slate-600">
              Start a structured, Git-friendly `.ragforge/` architecture project. You can also
              resume this exact workspace anytime from the CLI or Claude Code / Antigravity plugins.
            </p>
            <form onSubmit={handleInit} className="mt-6 space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-semibold text-slate-700">Project ID</label>
                  <input
                    required
                    value={projectId}
                    onChange={(e) => setProjectId(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700">Owner Identity</label>
                  <input
                    required
                    value={owner}
                    onChange={(e) => setOwner(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">Project Name</label>
                <input
                  required
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">Engagement Mode</label>
                <select
                  value={mode}
                  onChange={(e) => setMode(e.target.value as "greenfield" | "brownfield_audit")}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="greenfield">Greenfield — Designing a new RAG system</option>
                  <option value="brownfield_audit">
                    Brownfield Audit — Evaluating & upgrading an existing RAG system
                  </option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  Short Description (optional)
                </label>
                <textarea
                  rows={2}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <button
                type="submit"
                disabled={initBusy}
                className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
              >
                {initBusy ? "Initializing..." : "Initialize Project Workspace"}
              </button>
            </form>
          </div>
        )}

        {!loading && project && overview && (
          <div className="space-y-6">
            {/* 6-Stage Dual-Loop Workflow Stepper (MVP 1 + Phase 2 Loop A & Loop B) */}
            <nav aria-label="Workflow stages" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              {(
                [
                  { id: "discover", label: "1. Adaptive Discover", icon: Compass },
                  { id: "risk_gate", label: "2. Risk & G1 Gate", icon: ShieldAlert },
                  { id: "decision", label: "3. Recommend & G4", icon: Scale },
                  { id: "blueprint", label: "4. Blueprint Export", icon: FileCode2 },
                  { id: "execution", label: "5. CSEP Execution", icon: Cpu },
                  { id: "experiments", label: "6. Experiment Lab", icon: FlaskConical },
                ] as const
              ).map(({ id, label, icon: Icon }) => {
                const active = activeTab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setActiveTab(id)}
                    className={`flex items-center justify-center gap-2 rounded-xl border px-4 py-3 text-xs font-semibold transition ${
                      active
                        ? "border-brand-600 bg-brand-600 text-white shadow-sm"
                        : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {label}
                  </button>
                );
              })}
            </nav>

            {activeTab === "discover" && (
              <DiscoveryWizard
                actor={actor}
                sectionOwners={overview.section_owners ?? {}}
                onRefreshOverview={refresh}
              />
            )}

            {activeTab === "risk_gate" && (
              <RiskAndGatePanel
                actor={actor}
                risk={overview.risk_assessment}
                g1={overview.g1_report}
                onRefresh={refresh}
              />
            )}

            {activeTab === "decision" && (
              <DecisionPanel
                actor={actor}
                g1Approved={project.active_use_case_version !== null}
                risk={overview.risk_assessment}
                activeDecision={overview.active_decision}
                activeTrace={overview.active_trace}
                onRefresh={refresh}
              />
            )}

            {activeTab === "blueprint" && (
              <BlueprintPanel
                actor={actor}
                activeDecision={overview.active_decision}
                activeBlueprint={overview.active_blueprint}
                onRefresh={refresh}
              />
            )}

            {activeTab === "execution" && (
              <ExecutionPanel
                actor={actor}
                activeBlueprint={overview.active_blueprint}
                onRefreshOverview={refresh}
              />
            )}

            {activeTab === "experiments" && (
              <ExperimentPanel
                actor={actor}
                activeBlueprint={overview.active_blueprint}
              />
            )}
          </div>
        )}
      </main>
    </div>
  );
}
