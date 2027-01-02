export type RequirementStatus = "confirmed" | "assumed" | "unknown" | "not_applicable";
export type QuestionnaireSection = "A" | "B" | "C" | "D" | "E" | "F" | "G" | "H" | "I";

export interface HealthResponse {
  status: string;
  product: string;
  version: string;
  workspace_path: string;
  initialized: boolean;
  static_ui_bundled: boolean;
  config: Record<string, unknown>;
}

export interface Project {
  project_id: string;
  name: string;
  owner: string;
  description: string;
  engagement_mode: "greenfield" | "brownfield_audit";
  revision_etag: string;
  status: string;
  current_gate: string;
  completed_gates: string[];
  pending_approvals: string[];
  active_use_case_version: number | null;
  active_decision_id: string | null;
  active_blueprint_id: string | null;
  next_action: string;
}

export interface QuestionDefinition {
  question_id: string;
  section: QuestionnaireSection;
  field_name: string;
  prompt: string;
  help_text: string;
  input_type:
    | "text"
    | "textarea"
    | "single_select"
    | "multi_select"
    | "boolean"
    | "integer"
    | "number"
    | "list_text";
  required: boolean;
  core: boolean;
  hard_constraint: boolean;
  allowed_values: string[];
  min_value: number | null;
  max_value: number | null;
}

export interface AnswerRecord {
  question_id: string;
  value: unknown;
  status: RequirementStatus;
  source: string;
  answered_by: string;
  updated_at: string;
}

export interface DiscoveryProgress {
  total_visible: number;
  answered_count: number;
  confirmed_count: number;
  assumed_count: number;
  unknown_count: number;
  not_applicable_count: number;
  remaining_required_ids: string[];
  completeness_pct: number;
}

export interface QuestionsResponse {
  questions: QuestionDefinition[];
  answers: Record<string, AnswerRecord>;
  progress: DiscoveryProgress;
  revision_etag: string;
}

export interface G1GateCheck {
  check_id: string;
  title: string;
  passed: boolean;
  severity: string;
  details: string;
}

export interface ContradictionRecord {
  contradiction_id: string;
  fields: string[];
  description: string;
  severity: "blocking" | "warning";
  resolved: boolean;
  resolution_note: string | null;
  resolved_by: string | null;
}

export interface G1GateReport {
  passed: boolean;
  recommended_use_case_state: string;
  checks: G1GateCheck[];
  blocking_reasons: string[];
  warnings: string[];
  detected_contradictions: ContradictionRecord[];
  completeness_pct_informational: number;
}

export interface RiskAssessment {
  assessment_id: string;
  computed_tier: "R1" | "R2" | "R3" | "R4";
  effective_tier: "R1" | "R2" | "R3" | "R4";
  rationale: string;
  mandatory_safeguards: string[];
  required_reviewers: string[];
  review_owner: string | null;
  dimensions: {
    severity: number;
    likelihood_of_reliance: number;
    population_affected: number;
    data_sensitivity: number;
    irreversibility: number;
    lack_of_human_oversight: number;
  };
}

export interface RangeEstimate {
  low: number;
  expected: number;
  high: number;
  unit: string;
}

export interface CostLatencyEstimate {
  monthly_cost_usd: RangeEstimate;
  p95_latency_ms: RangeEstimate;
  stage_latency_breakdown_ms: Record<string, number>;
  cost_breakdown_usd: Record<string, number>;
  assumptions: string[];
  is_planning_estimate: true;
}

export interface DimensionScore {
  dimension: string;
  weight: number;
  score: number;
  rationale: string;
}

export interface ConstraintExclusion {
  rule_id: string;
  requirement_id: string;
  candidate_id: string;
  reason: string;
  evidence: string;
}

export interface ArchitectureCandidate {
  candidate_id: string;
  name: string;
  is_non_rag: boolean;
  is_simple_baseline: boolean;
  patterns_by_dimension: Record<string, string[]>;
  orchestration_framework: string;
  dimension_scores: DimensionScore[];
  weighted_score: number;
  complexity_penalty: number;
  net_heuristic_score: number;
  hard_constraints_passed: boolean;
  exclusions: ConstraintExclusion[];
  tradeoffs: string[];
  risks: string[];
  provider_recommendations: Record<string, string>;
  cost_latency_estimate: CostLatencyEstimate | null;
  graduation_triggers: string[];
}

export interface DecisionTrace {
  trace_id: string;
  project_id: string;
  use_case_version: number;
  non_rag_recommended: boolean;
  recommended_candidate_id: string;
  viable_candidates: ArchitectureCandidate[];
  rejected_candidates: ArchitectureCandidate[];
  exclusions: ConstraintExclusion[];
  sensitivity_notes: string[];
  evidence_gaps: string[];
  confidence: "high" | "medium" | "low" | "unknown";
  validation_plan: string[];
  validation_spikes: string[];
  is_provisional_triage: boolean;
  is_heuristic_only: true;
}

export interface ArchitectureDecision {
  decision_id: string;
  project_id: string;
  artifact_version: number;
  title: string;
  state: "proposed" | "under_review" | "approved" | "rejected" | "revision_required";
  trace_id: string;
  selected_candidate: ArchitectureCandidate;
  alternatives_considered: string[];
  rationale: string;
  assumptions: string[];
  risks: string[];
  mitigations: string[];
  provider_selections: Record<string, string>;
  approval: {
    approval_id: string;
    gate: string;
    decision: string;
    actor: string;
    rationale: string;
    snapshot_hash: string | null;
  } | null;
}

export interface SolutionBlueprint {
  blueprint_id: string;
  project_id: string;
  use_case_snapshot_version: number;
  decision_id: string;
  decision_version: number;
  summary: string;
  components: {
    component_id: string;
    name: string;
    layer: string;
    responsibility: string;
    interfaces: string[];
    selected_provider_id: string | null;
  }[];
  mermaid_diagram: string;
  evaluation_plan: {
    plan_id: string;
    thresholds: {
      layer: string;
      metric_name: string;
      threshold: number | null;
      unit: string;
      mandatory_blocker: boolean;
    }[];
    security_tests: string[];
    human_review_required: boolean;
  };
  security_controls: string[];
  validation_spikes: string[];
  sanitized: true;
}

export interface ProjectOverview {
  initialized: boolean;
  project: Project | null;
  resume?: {
    progress: DiscoveryProgress;
    revision_etag: string;
  };
  g1_report?: G1GateReport;
  risk_assessment?: RiskAssessment | null;
  section_owners?: Record<string, string>;
  contradictions?: ContradictionRecord[];
  active_decision?: ArchitectureDecision | null;
  active_trace?: DecisionTrace | null;
  active_blueprint?: SolutionBlueprint | null;
  snapshots?: number[];
  decisions?: string[];
  blueprints?: string[];
}

export interface BriefIngestResponse {
  provider_name: string;
  model_name: string;
  accepted_proposals: {
    question_id: string;
    proposed_value: unknown;
    evidence_quote: string;
    confidence: string;
    rationale: string;
  }[];
  rejected_proposals: {
    question_id: string;
    reason: string;
  }[];
  security_warnings: string[];
}

export type AgentAdapterName = "antigravity" | "claude-code" | "assisted";

export interface KernelInfo {
  kernel_name: string;
  kernel_version: string;
  csep_root: string;
  available: boolean;
}

export interface KernelPlanWave {
  wave_index: number;
  spec_ids: string[];
}

export interface KernelTaskSummary {
  spec_id: string;
  seq: number;
  phase: number;
  module: string | null;
  title: string;
  status: string;
  depends_on: string[];
}

export interface KernelPlanStatus {
  kernel_name: string;
  kernel_version: string;
  csep_root: string;
  total_specs: number;
  order: string[];
  waves: KernelPlanWave[];
  critical_path: string[];
  critical_weight: number;
  ready: string[];
  active: string[];
  conflicts: string[];
  tasks: KernelTaskSummary[];
  next_spec_id: string | null;
}

export interface ActiveExecutionScope {
  execution_id: string;
  spec_id: string;
  spec_version: string;
  adapter: string;
  mode: string;
  contract_sha256: string;
  allowed_create: string[];
  allowed_modify: string[];
  forbidden_paths: string[];
  protected_paths: string[];
  allow_schema_changes: boolean;
  allow_unrelated_modules: boolean;
  context_bundle_path: string;
}

export interface ExecutionStatusResponse {
  compiled: boolean;
  kernel_available: boolean;
  kernel_error: string | null;
  kernel: KernelInfo | null;
  plan: KernelPlanStatus | null;
  active_scope: ActiveExecutionScope | null;
  rag_config_path: string | null;
  rag_config_yaml: string | null;
}

export interface SpecContextPack {
  spec_id: string;
  context_markdown: string;
  rag_config_path: string | null;
  rag_config_yaml: string | null;
  recommended_skills: string[];
  active_scope: ActiveExecutionScope | null;
}

export interface SpecExecutionResult {
  execution_id: string;
  spec_id: string;
  spec_version: string;
  adapter: string;
  mode: string;
  status: string;
  run_state: string;
  spec_status: string;
  contract_sha256: string;
  context_path: string;
  handoff_path: string | null;
  transcript_path: string | null;
  command_preview: string[];
  recommended_skills: string[];
  message: string;
}

export interface SpecValidationOutcome {
  execution_id: string;
  spec_id: string;
  verdict: "completed" | "needs_review" | "rework_required";
  new_status: string;
  scope_passed: boolean;
  scope_violations: string[];
  automated_checks_passed: number;
  automated_checks_total: number;
  evidence_path: string;
  report_path: string;
  evidence_sha256: string;
  auto_unlocked: string[];
}

export interface GoldenDatasetSummary {
  dataset_id: string;
  version: string;
  project_id: string;
  owner: string;
  description: string;
  documents: { doc_id: string; title: string; allowed_principals: string[] }[];
  cases: { case_id: string; query: string; category: string; should_abstain: boolean }[];
  sha256: string;
}

export interface RAGConfigVariant {
  variant_id: string;
  label: string;
  splitter: "recursive_character" | "parent_child" | "semantic";
  chunk_size: number;
  chunk_overlap: number;
  retrieval_mode: "dense_vector" | "hybrid_rrf" | "graph_vector_hybrid" | "sql_readonly";
  top_k: number;
  hybrid_dense_weight: number;
  hybrid_sparse_weight: number;
  reranker_enabled: boolean;
  reranker_top_n: number;
  prompt_version: string;
  acl_pre_filter_enabled: boolean;
}

export interface ExperimentMetrics {
  recall_at_10: number;
  context_precision_at_5: number;
  faithfulness_groundedness: number;
  citation_attribution_accuracy: number;
  abstention_accuracy: number;
  p95_end_to_end_latency_ms: number;
  projected_monthly_cost_usd: number;
  acl_leakage_rate: number;
  cases_evaluated: number;
}

export interface GateCheckItem {
  layer: string;
  metric_name: string;
  actual: number;
  threshold: number;
  operator: ">=" | "<=" | "==";
  unit: string;
  mandatory_blocker: boolean;
  passed: boolean;
}

export interface EmpiricalGateReport {
  gate: "G9" | "G10";
  project_id: string;
  experiment_id: string;
  run_id: string;
  passed: boolean;
  checks: GateCheckItem[];
  blocking_failures: string[];
  advisory_warnings: string[];
  dataset_id: string;
  dataset_version: string;
  config_sha256: string;
  signoff_actor: string | null;
  signoff_rationale: string | null;
}

export interface ExperimentRun {
  run_id: string;
  experiment_id: string;
  variant: RAGConfigVariant;
  metrics: ExperimentMetrics;
  config_sha256: string;
  dataset_sha256: string;
  g9_report: EmpiricalGateReport;
  promoted: boolean;
}

export interface RAGExperiment {
  experiment_id: string;
  project_id: string;
  blueprint_id: string;
  dataset_id: string;
  dataset_version: string;
  baseline_config_version: string;
  actor: string;
  runs: ExperimentRun[];
  recommended_winner_run_id: string | null;
  promoted_run_id: string | null;
}

export interface ExperimentsOverview {
  datasets: GoldenDatasetSummary[];
  experiments: RAGExperiment[];
  default_variants: RAGConfigVariant[];
  latest_g9: EmpiricalGateReport | null;
  latest_g10: EmpiricalGateReport | null;
  rag_config_path: string | null;
  rag_config_yaml: string | null;
}
