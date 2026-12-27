"""Discovery, requirements, data intelligence, and risk assessment domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from ragforge.domain.common import (
    ConfidenceLevel,
    EvidenceRecord,
    ProvenanceRecord,
    RAGForgeModel,
    RequirementStatus,
    VersionedArtifact,
    utc_now,
)
from ragforge.domain.states import Approval, GateId, StateTransitionRecord, UseCaseState

QuestionnaireSection = Literal["A", "B", "C", "D", "E", "F", "G", "H", "I"]
QuestionInputType = Literal[
    "text",
    "textarea",
    "single_select",
    "multi_select",
    "boolean",
    "number",
    "scale_1_5",
    "structured_list",
]

SourceCategory = Literal[
    "pdf",
    "docx",
    "txt",
    "markdown",
    "confluence",
    "sharepoint",
    "notion",
    "jira",
    "azure_devops",
    "postgresql",
    "sql_server",
    "mysql",
    "mongodb",
    "dynamodb",
    "github",
    "gitlab",
    "azure_blob",
    "amazon_s3",
    "rest_api",
    "graphql_api",
    "images",
    "scans",
    "audio",
    "video",
    "other",
]

Modality = Literal[
    "text",
    "tables",
    "charts",
    "images",
    "scanned_pdf",
    "code",
    "structured_records",
    "audio",
    "video",
]

FreshnessCadence = Literal[
    "static",
    "scheduled_batch",
    "incremental",
    "event_driven",
    "real_time",
    "unknown",
]

RiskTier = Literal["R1", "R2", "R3", "R4"]


class DiscoveryQuestion(RAGForgeModel):
    """Data-driven intake questionnaire definition (Sec 3.2.2, 17.6)."""

    question_id: str = Field(min_length=1)
    section: QuestionnaireSection
    prompt: str = Field(min_length=1)
    help_text: str = ""
    input_type: QuestionInputType
    allowed_values: list[str] = Field(default_factory=list)
    required: bool = False
    allow_unknown: bool = True
    allow_not_applicable: bool = True
    visibility_predicate: str | None = None
    validation_rule: str | None = None
    target_requirement_field: str = Field(min_length=1)
    is_core: bool = True

    @model_validator(mode="after")
    def _validate_select_choices(self) -> DiscoveryQuestion:
        if self.input_type in ("single_select", "multi_select") and not self.allowed_values:
            raise ValueError(
                f"Question '{self.question_id}' with input_type '{self.input_type}' "
                "must define non-empty allowed_values"
            )
        return self


class Requirement(RAGForgeModel):
    """Typed, provenance-attributed requirement record (Sec 3.2.6)."""

    requirement_id: str = Field(min_length=1)
    section: QuestionnaireSection
    field_name: str = Field(min_length=1)
    field_type: str = Field(min_length=1)
    value: Any = None
    provenance: ProvenanceRecord
    confidence: ConfidenceLevel = "medium"
    status: RequirementStatus = "confirmed"
    mandatory: bool = False
    hard_constraint: bool = False
    last_updated: datetime = Field(default_factory=utc_now)


def _default_modalities() -> list[Modality]:
    return ["text"]


class DataSource(RAGForgeModel):
    """Structured inventory record for an enterprise data source (Sec 3.2.2B)."""

    source_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    category: SourceCategory
    owner: str = "unknown"
    access_method: str = "unknown"
    estimated_size: str = "unknown"
    growth_rate: str = "unknown"
    languages: list[str] = Field(default_factory=lambda: ["en"])
    modalities: list[Modality] = Field(default_factory=_default_modalities)
    structure: Literal["unstructured", "semi_structured", "structured", "mixed"] = "unstructured"
    quality_notes: str = ""
    update_frequency: FreshnessCadence = "unknown"
    versioned: bool | None = None
    metadata_fields: list[str] = Field(default_factory=list)
    acl_enforced: bool | None = None
    residency: str | None = None
    status: RequirementStatus = "confirmed"


class DataReadinessEvidence(VersionedArtifact):
    """Observed sample-profiling evidence contract (Sec 3.2.5; retained in MVP 1 per ADR-005)."""

    evidence_report_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    consent_granted: bool = False
    consent_actor: str | None = None
    consent_timestamp: datetime | None = None
    sample_size: int = Field(default=0, ge=0)
    source_ids: list[str] = Field(default_factory=list)
    observed_properties: dict[str, Any] = Field(default_factory=dict)
    contradictions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    confidence: ConfidenceLevel = "unknown"
    retention_policy: str | None = None

    @model_validator(mode="after")
    def _validate_consent_for_observations(self) -> DataReadinessEvidence:
        if self.sample_size > 0 and not self.consent_granted:
            raise ValueError(
                "DataReadinessEvidence with sample_size > 0 requires explicit consent_granted=True"
            )
        if self.consent_granted and not self.consent_actor:
            raise ValueError("consent_actor must be recorded when consent_granted=True")
        return self


class RiskDimensionScores(RAGForgeModel):
    """Consequence-of-failure 1–5 rubric (Sec 3.2.2E & 3.2.4)."""

    severity: int = Field(ge=1, le=5)
    likelihood_of_reliance: int = Field(ge=1, le=5)
    population_affected: int = Field(ge=1, le=5)
    data_sensitivity: int = Field(ge=1, le=5)
    irreversibility: int = Field(ge=1, le=5)
    lack_of_human_oversight: int = Field(ge=1, le=5)


class RiskOverride(RAGForgeModel):
    """Auditable override record when an owner adjusts a provisional risk tier."""

    from_tier: RiskTier
    to_tier: RiskTier
    actor: str = Field(min_length=1)
    approved_by: str = Field(min_length=1)
    timestamp: datetime = Field(default_factory=utc_now)
    rationale: str = Field(min_length=1)


class RiskAssessment(VersionedArtifact):
    """Consequence-based risk classification translating harms into hard constraints."""

    assessment_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    dimensions: RiskDimensionScores
    computed_tier: RiskTier
    effective_tier: RiskTier
    rationale: str = Field(min_length=1)
    concrete_harms: list[str] = Field(default_factory=list)
    prohibited_uses: list[str] = Field(default_factory=list)
    mandatory_safeguards: list[str] = Field(default_factory=list)
    required_reviewers: list[str] = Field(default_factory=list)
    mitigations: list[str] = Field(default_factory=list)
    review_owner: str | None = None
    overrides: list[RiskOverride] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_override_audit(self) -> RiskAssessment:
        if self.effective_tier != self.computed_tier and not self.overrides:
            raise ValueError(
                "effective_tier cannot differ from computed_tier without an auditable RiskOverride record"
            )
        return self


class QualityTarget(RAGForgeModel):
    """Explicit per-metric quality target keeping retrieval, grounding, and citations distinct."""

    metric_name: str = Field(min_length=1)
    target_value: float | None = None
    unit: str = "ratio"
    evaluation_owner: str | None = None
    status: RequirementStatus = "unknown"
    rationale: str = ""


class NonRAGAssessment(RAGForgeModel):
    """Assessment of whether search, SQL, rules, or existing tools solve the problem without RAG."""

    alternatives_evaluated: list[str] = Field(default_factory=list)
    rag_justified: bool | None = None
    rationale: str = ""


class ContradictionRecord(RAGForgeModel):
    """Typed conflict between declared requirements or observed data evidence (Sec 3.2.5, 3.2.7)."""

    contradiction_id: str = Field(min_length=1)
    fields: list[str] = Field(min_length=2)
    description: str = Field(min_length=1)
    severity: Literal["blocking", "warning"] = "blocking"
    resolved: bool = False
    resolution_note: str | None = None
    resolved_by: str | None = None
    resolved_at: datetime | None = None

    @model_validator(mode="after")
    def _validate_resolution_audit(self) -> ContradictionRecord:
        if self.resolved and (not self.resolution_note or not self.resolved_by):
            raise ValueError(
                "Resolved ContradictionRecord requires non-empty resolution_note and resolved_by"
            )
        return self


class OpenQuestion(RAGForgeModel):
    """Tracked clarification item supporting AI follow-ups and per-section delegation."""

    question_id: str = Field(min_length=1)
    section: QuestionnaireSection | None = None
    prompt: str = Field(min_length=1)
    source_ref: str = Field(min_length=1)
    blocking_gate: GateId | None = None
    assigned_to: str | None = None
    status: Literal["open", "answered", "deferred_with_exception"] = "open"
    answer: str | None = None
    answered_by: str | None = None
    answered_at: datetime | None = None

    @model_validator(mode="after")
    def _validate_answered_has_text(self) -> OpenQuestion:
        if self.status == "answered" and not self.answer:
            raise ValueError("OpenQuestion with status='answered' must provide a non-empty answer")
        return self


class UseCaseSpecification(VersionedArtifact):
    """Canonical versioned RAG Use Case Specification (Sec 3.2.6, 17.4)."""

    project_id: str = Field(min_length=1)
    specification_id: str = Field(min_length=1)
    specification_version: int = Field(default=1, ge=1)
    owner: str = Field(min_length=1)
    section_owners: dict[QuestionnaireSection, str] = Field(default_factory=dict)
    state: UseCaseState = "draft"
    current_architecture_summary: str | None = None

    business_objective: str = ""
    personas: list[str] = Field(default_factory=list)
    use_cases: list[str] = Field(default_factory=list)
    representative_queries: list[str] = Field(default_factory=list)
    expected_answers: list[str] = Field(default_factory=list)

    source_inventory: list[DataSource] = Field(default_factory=list)
    modalities: list[Modality] = Field(default_factory=list)
    query_taxonomy: list[str] = Field(default_factory=list)

    success_metrics: list[str] = Field(default_factory=list)
    quality_targets: list[QualityTarget] = Field(default_factory=list)

    failure_consequences: list[str] = Field(default_factory=list)
    risk_assessment: RiskAssessment | None = None
    human_oversight: str = ""

    security_constraints: list[Requirement] = Field(default_factory=list)
    performance_constraints: list[Requirement] = Field(default_factory=list)
    deployment_constraints: list[Requirement] = Field(default_factory=list)
    budget_constraints: list[Requirement] = Field(default_factory=list)

    requirements: list[Requirement] = Field(default_factory=list)
    evidence_records: list[EvidenceRecord] = Field(default_factory=list)
    data_readiness: DataReadinessEvidence | None = None

    assumptions: list[str] = Field(default_factory=list)
    unresolved_questions: list[OpenQuestion] = Field(default_factory=list)
    contradictions: list[ContradictionRecord] = Field(default_factory=list)
    non_rag_alternatives: NonRAGAssessment = Field(default_factory=NonRAGAssessment)

    approval: Approval | None = None
    history: list[StateTransitionRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_approved_state_has_approval(self) -> UseCaseSpecification:
        if self.state == "approved":
            if self.approval is None or self.approval.decision != "approved":
                raise ValueError(
                    "UseCaseSpecification cannot be in state 'approved' without an approved Approval record"
                )
            unresolved_blocking = [
                c.contradiction_id
                for c in self.contradictions
                if c.severity == "blocking" and not c.resolved
            ]
            if unresolved_blocking:
                raise ValueError(
                    "UseCaseSpecification cannot be 'approved' with unresolved blocking "
                    f"contradictions: {unresolved_blocking}"
                )
        return self
