import type {
  AgentAdapterName,
  ArchitectureDecision,
  BriefIngestResponse,
  DecisionTrace,
  EmpiricalGateReport,
  ExecutionStatusResponse,
  ExperimentsOverview,
  GoldenDatasetSummary,
  HealthResponse,
  KernelPlanStatus,
  Project,
  ProjectOverview,
  QuestionnaireSection,
  QuestionsResponse,
  RAGConfigVariant,
  RAGExperiment,
  RequirementStatus,
  RiskAssessment,
  SolutionBlueprint,
  SpecContextPack,
  SpecExecutionResult,
  SpecValidationOutcome,
} from "./types";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(message: string, code = "API_ERROR", status = 500) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      ...(init?.headers ?? {}),
    },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const errObj = body?.error;
    throw new ApiError(
      errObj?.message || body?.detail || `HTTP ${res.status} error`,
      errObj?.code || "HTTP_ERROR",
      res.status
    );
  }
  return body as T;
}

export const api = {
  health: () => apiRequest<HealthResponse>("/api/v1/health"),
  overview: () => apiRequest<ProjectOverview>("/api/v1/project"),
  initProject: (payload: {
    project_id: string;
    name: string;
    owner: string;
    description: string;
    engagement_mode: "greenfield" | "brownfield_audit";
  }) =>
    apiRequest<Project>("/api/v1/projects/init", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getQuestions: (params?: {
    coreOnly?: boolean;
    section?: QuestionnaireSection;
    unansweredOnly?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.coreOnly) qs.set("core_only", "true");
    if (params?.section) qs.set("section", params.section);
    if (params?.unansweredOnly) qs.set("unanswered_only", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<QuestionsResponse>(`/api/v1/discover/questions${suffix}`);
  },

  recordAnswer: (payload: {
    question_id: string;
    value: unknown;
    status: RequirementStatus;
    actor: string;
    expected_etag?: string | null;
  }) =>
    apiRequest<{
      progress: QuestionsResponse["progress"];
      newly_unlocked_question_ids: string[];
      revision_etag: string;
    }>("/api/v1/discover/answers", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  ingestBrief: (payload: { brief_text: string; actor: string; use_offline_fake: boolean }) =>
    apiRequest<BriefIngestResponse>("/api/v1/discover/brief", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  confirmAssumed: (payload: { question_id: string; actor: string }) =>
    apiRequest<{ revision_etag: string }>("/api/v1/discover/confirm", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  assignSection: (payload: { section: QuestionnaireSection; assignee: string; actor: string }) =>
    apiRequest<{ section_owners: Record<string, string> }>("/api/v1/discover/assign-section", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  assessRisk: (payload: { actor: string; review_owner?: string | null }) =>
    apiRequest<RiskAssessment>("/api/v1/risk/assess", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  resolveContradiction: (
    contradictionId: string,
    payload: { resolution_note: string; resolved_by: string }
  ) =>
    apiRequest<unknown>(`/api/v1/gate/contradictions/${encodeURIComponent(contradictionId)}/resolve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  approveG1: (payload: { actor: string; rationale: string }) =>
    apiRequest<{ snapshot_path: string }>("/api/v1/gate/g1/approve", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  reopenG1: (payload: { actor: string; reason: string }) =>
    apiRequest<unknown>("/api/v1/gate/g1/reopen", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  recommend: (payload: {
    actor: string;
    provisional: boolean;
    weights?: Record<string, number>;
  }) =>
    apiRequest<{
      decision_trace: DecisionTrace;
      architecture_decision: ArchitectureDecision;
    }>("/api/v1/decision/recommend", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  reviewDecision: (decisionId: string, payload: { actor: string; note: string }) =>
    apiRequest<ArchitectureDecision>(
      `/api/v1/decision/${encodeURIComponent(decisionId)}/review`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  approveDecision: (
    decisionId: string,
    payload: {
      actor: string;
      rationale: string;
      reviewer_signoffs: string[];
      conditions: string[];
    }
  ) =>
    apiRequest<ArchitectureDecision>(
      `/api/v1/decision/${encodeURIComponent(decisionId)}/approve`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  rejectDecision: (decisionId: string, payload: { actor: string; rationale: string }) =>
    apiRequest<ArchitectureDecision>(
      `/api/v1/decision/${encodeURIComponent(decisionId)}/reject`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  reviseDecision: (decisionId: string, payload: { actor: string; reason: string }) =>
    apiRequest<ArchitectureDecision>(
      `/api/v1/decision/${encodeURIComponent(decisionId)}/revise`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  exportBlueprint: (payload: { actor: string; decision_id?: string | null }) =>
    apiRequest<{
      blueprint: SolutionBlueprint;
      export: { blueprint_id: string; output_dir: string; files_written: string[] };
      markdown: string;
    }>("/api/v1/blueprint/export", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getBlueprint: (blueprintId: string) =>
    apiRequest<{ blueprint: SolutionBlueprint; markdown: string }>(
      `/api/v1/blueprint/${encodeURIComponent(blueprintId)}`
    ),

  // ── Phase 2: CSEP Execution Control Plane ──────────────────────────────────
  executionStatus: () => apiRequest<ExecutionStatusResponse>("/api/v1/execution/status"),

  compilePlan: (payload: { actor: string; blueprint_id?: string | null; force?: boolean }) =>
    apiRequest<{
      project_id: string;
      blueprint_id: string;
      kernel_name: string;
      kernel_version: string;
      spec_ids: string[];
      plan: KernelPlanStatus;
    }>("/api/v1/execution/compile", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  approveSpecs: (payload: { spec_ids: string[]; actor: string; note?: string | null }) =>
    apiRequest<{ transitions: string[]; plan: KernelPlanStatus }>("/api/v1/execution/approve", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getSpecContext: (specId: string) =>
    apiRequest<SpecContextPack>(`/api/v1/execution/specs/${encodeURIComponent(specId)}/context`),

  executeSpec: (payload: {
    spec_id: string;
    agent: AgentAdapterName;
    actor: string;
    allow_dirty?: boolean;
    retry?: boolean;
    dry_run?: boolean;
  }) =>
    apiRequest<SpecExecutionResult>("/api/v1/execution/execute", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  verifyExecution: (payload: { actor: string; unverified_gaps?: string[] | null }) =>
    apiRequest<SpecValidationOutcome>("/api/v1/execution/verify", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  reviewExecution: (
    specId: string,
    payload: {
      approve: boolean;
      reviewer: string;
      notes?: string | null;
      accept_findings?: boolean;
    }
  ) =>
    apiRequest<SpecValidationOutcome>(
      `/api/v1/execution/specs/${encodeURIComponent(specId)}/review`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  cancelExecution: (payload: { actor: string; reason: string; discard?: boolean }) =>
    apiRequest<{ message: string }>("/api/v1/execution/cancel", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // ── Phase 2 Loop B: Empirical RAG Experiment Lab & G9/G10 Gates ────────────
  experimentsOverview: () => apiRequest<ExperimentsOverview>("/api/v1/experiments/overview"),

  seedGoldenDataset: (payload: { dataset_id?: string; actor: string }) =>
    apiRequest<GoldenDatasetSummary>("/api/v1/experiments/datasets/seed", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  runExperimentSweep: (payload: {
    dataset_id: string;
    actor: string;
    variants?: RAGConfigVariant[] | null;
    blueprint_id?: string | null;
  }) =>
    apiRequest<RAGExperiment>("/api/v1/experiments/sweep", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  promoteExperimentVariant: (
    experimentId: string,
    payload: { run_id: string; actor: string }
  ) =>
    apiRequest<{ experiment: RAGExperiment; rag_config_path: string }>(
      `/api/v1/experiments/${encodeURIComponent(experimentId)}/promote`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  checkEmpiricalGate: (payload: {
    gate: "G9" | "G10";
    experiment_id?: string | null;
    run_id?: string | null;
    signoff_actor?: string | null;
    signoff_rationale?: string | null;
  }) =>
    apiRequest<EmpiricalGateReport>("/api/v1/eval/check", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
