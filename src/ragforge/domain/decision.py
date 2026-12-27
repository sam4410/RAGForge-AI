"""Decision engine, architecture decision, blueprint, evaluation plan, and project models."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from ragforge.domain.catalog import ProviderCategory, StrategyDimension
from ragforge.domain.common import ConfidenceLevel, RAGForgeModel, VersionedArtifact
from ragforge.domain.states import (
    Approval,
    ArchitectureState,
    GateId,
    ProjectStatus,
    StateTransitionRecord,
)

ScoreDimension = Literal[
    "functional_fit",
    "quality_potential",
    "data_compatibility",
    "security_governance",
    "scalability_reliability",
    "latency_cost",
    "operational_simplicity",
]

OrchestrationFramework = Literal[
    "none",
    "python_pipeline",
    "langchain",
    "langgraph",
]

EvaluationLayer = Literal[
    "retrieval",
    "context",
    "generation",
    "citations",
    "performance",
    "economics",
    "operations",
    "security",
]

EngagementMode = Literal["greenfield", "brownfield_audit"]


class RangeEstimate(RAGForgeModel):
    """Low / expected / high planning range (never presented as a measured SLA)."""

    low: float = Field(ge=0.0)
    expected: float = Field(ge=0.0)
    high: float = Field(ge=0.0)
    unit: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_ordered_bounds(self) -> RangeEstimate:
        if not (self.low <= self.expected <= self.high):
            raise ValueError(
                f"RangeEstimate bounds must satisfy low <= expected <= high "
                f"(got low={self.low}, expected={self.expected}, high={self.high})"
            )
        return self


class CostLatencyEstimate(RAGForgeModel):
    """Deterministic back-of-the-envelope cost and latency planning budget (ADR-008)."""

    monthly_cost_usd: RangeEstimate
    p95_latency_ms: RangeEstimate
    stage_latency_breakdown_ms: dict[str, float] = Field(default_factory=dict)
    cost_breakdown_usd: dict[str, float] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    is_planning_estimate: Literal[True] = True


class DimensionScore(RAGForgeModel):
    """Single weighted heuristic dimension score (0–5 scale; never measured quality)."""

    dimension: ScoreDimension
    weight: float = Field(ge=0.0, le=1.0)
    score: float = Field(ge=0.0, le=5.0)
    rationale: str = Field(min_length=1)


class ConstraintExclusion(RAGForgeModel):
    """Explicit hard-constraint rejection record with rule ID and evidence."""

    rule_id: str = Field(min_length=1)
    requirement_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    evidence: str = Field(min_length=1)


class ArchitectureCandidate(RAGForgeModel):
    """Composable candidate architecture across the 6 strategy dimensions (Sec 5, 17.5)."""

    candidate_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    is_non_rag: bool = False
    is_simple_baseline: bool = False
    patterns_by_dimension: dict[StrategyDimension, list[str]] = Field(default_factory=dict)
    orchestration_framework: OrchestrationFramework = "langchain"
    dimension_scores: list[DimensionScore] = Field(default_factory=list)
    weighted_score: float = Field(default=0.0, ge=0.0, le=5.0)
    complexity_penalty: float = Field(default=0.0, ge=0.0, le=5.0)
    net_heuristic_score: float = Field(default=0.0, ge=0.0, le=5.0)
    hard_constraints_passed: bool = True
    exclusions: list[ConstraintExclusion] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    provider_recommendations: dict[str, str] = Field(default_factory=dict)
    cost_latency_estimate: CostLatencyEstimate | None = None
    graduation_triggers: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_exclusions_consistency(self) -> ArchitectureCandidate:
        if self.exclusions and self.hard_constraints_passed:
            raise ValueError(
                "ArchitectureCandidate with recorded hard-constraint exclusions cannot set "
                "hard_constraints_passed=True"
            )
        return self


class DecisionTrace(VersionedArtifact):
    """Deterministic audit trace linking requirements, rules, candidates, and rationale."""

    trace_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    use_case_version: int = Field(ge=1)
    catalog_version: str = Field(min_length=1)
    ruleset_version: str = Field(min_length=1)
    provider_registry_version: str = Field(min_length=1)
    requirement_ids: list[str] = Field(default_factory=list)
    rule_ids_evaluated: list[str] = Field(default_factory=list)
    non_rag_recommended: bool = False
    recommended_candidate_id: str = Field(min_length=1)
    viable_candidates: list[ArchitectureCandidate] = Field(default_factory=list)
    rejected_candidates: list[ArchitectureCandidate] = Field(default_factory=list)
    exclusions: list[ConstraintExclusion] = Field(default_factory=list)
    sensitivity_notes: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    confidence: ConfidenceLevel = "medium"
    validation_plan: list[str] = Field(default_factory=list)
    validation_spikes: list[str] = Field(default_factory=list)
    is_provisional_triage: bool = False
    is_heuristic_only: Literal[True] = True


class ArchitectureDecision(VersionedArtifact):
    """Versioned ADR capturing the selected architecture and owner approval (Sec 5.6, 17.7)."""

    decision_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    state: ArchitectureState = "proposed"
    trace_id: str = Field(min_length=1)
    selected_candidate: ArchitectureCandidate
    alternatives_considered: list[str] = Field(default_factory=list)
    rationale: str = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    mitigations: list[str] = Field(default_factory=list)
    provider_selections: dict[str, str] = Field(default_factory=dict)
    approval: Approval | None = None
    history: list[StateTransitionRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_approved_state_has_approval(self) -> ArchitectureDecision:
        if self.state == "approved" and (
            self.approval is None or self.approval.decision != "approved"
        ):
            raise ValueError(
                "ArchitectureDecision cannot be in state 'approved' without an approved Approval record"
            )
        return self


class EvaluationMetricThreshold(RAGForgeModel):
    """Explicit pre-experiment metric target keeping evaluation dimensions separate."""

    layer: EvaluationLayer
    metric_name: str = Field(min_length=1)
    threshold: float | None = None
    unit: str = "ratio"
    mandatory_blocker: bool = False
    status: Literal["proposed", "calibrated", "approved"] = "proposed"


class EvaluationPlan(VersionedArtifact):
    """Early evaluation strategy attached to an approved architecture blueprint (Sec 11)."""

    plan_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    dataset_version: str = Field(default="0.1.0", min_length=1)
    dataset_owner: str | None = None
    question_categories: list[str] = Field(default_factory=list)
    thresholds: list[EvaluationMetricThreshold] = Field(default_factory=list)
    security_tests: list[str] = Field(default_factory=list)
    baseline_required: bool = True
    human_review_required: bool = False
    limitations: list[str] = Field(default_factory=list)


class BlueprintComponent(RAGForgeModel):
    """Logical architecture component and contract inside an exported SolutionBlueprint."""

    component_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    layer: str = Field(min_length=1)
    responsibility: str = Field(min_length=1)
    interfaces: list[str] = Field(default_factory=list)
    provider_category: ProviderCategory | None = None
    selected_provider_id: str | None = None


class SolutionBlueprint(VersionedArtifact):
    """Sanitized, immutable export contract bound to approved source versions (Sec 17.4, 17.7)."""

    blueprint_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    use_case_snapshot_version: int = Field(ge=1)
    decision_id: str = Field(min_length=1)
    decision_version: int = Field(ge=1)
    catalog_version: str = Field(min_length=1)
    ruleset_version: str = Field(min_length=1)
    provider_registry_version: str = Field(min_length=1)
    architecture_approval: Approval
    summary: str = Field(min_length=1)
    components: list[BlueprintComponent] = Field(default_factory=list)
    mermaid_diagram: str = Field(min_length=1)
    evaluation_plan: EvaluationPlan
    security_controls: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    open_risks: list[str] = Field(default_factory=list)
    validation_spikes: list[str] = Field(default_factory=list)
    sanitized: Literal[True] = True

    @model_validator(mode="after")
    def _validate_approved_architecture(self) -> SolutionBlueprint:
        if self.architecture_approval.decision != "approved":
            raise ValueError(
                "SolutionBlueprint export requires an approved architecture_approval record"
            )
        return self


class Project(VersionedArtifact):
    """Top-level persisted workspace state for a RAGForge AI project (Sec 10.3, A.3)."""

    project_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    description: str = ""
    engagement_mode: EngagementMode = "greenfield"
    revision_etag: str = Field(default="rev-1", min_length=1)
    status: ProjectStatus = "draft"
    current_gate: GateId = "G1"
    completed_gates: list[GateId] = Field(default_factory=list)
    pending_approvals: list[GateId] = Field(default_factory=list)
    active_use_case_version: int | None = Field(default=None, ge=1)
    active_decision_id: str | None = None
    active_blueprint_id: str | None = None
    blocked_reason: str | None = None
    next_action: str = "start_discovery"
    history: list[StateTransitionRecord] = Field(default_factory=list)
