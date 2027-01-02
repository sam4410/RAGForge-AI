"""Typed Pydantic v2 request/response contracts for the RAGForge AI FastAPI REST API (RF-010B)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ragforge.decision import ScoringWeights
from ragforge.domain import (
    EngagementMode,
    QuestionnaireSection,
    RAGForgeModel,
    RequirementStatus,
    RiskTier,
)
from ragforge.execution import AgentAdapterName
from ragforge.experiments import EmpiricalGateId, RAGConfigVariant


class ProjectInitRequest(RAGForgeModel):
    """Initialize a new `.ragforge/` project workspace."""

    project_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    description: str = ""
    engagement_mode: EngagementMode = "greenfield"


class RecordAnswerRequest(RAGForgeModel):
    """Submit or update an adaptive discovery answer."""

    question_id: str = Field(min_length=1)
    value: Any = None
    status: RequirementStatus = "confirmed"
    actor: str = Field(default="owner", min_length=1)
    expected_etag: str | None = None


class IngestBriefRequest(RAGForgeModel):
    """Ingest a natural-language project brief for AI-assisted `assumed` pre-fill."""

    brief_text: str = Field(min_length=1)
    actor: str = Field(default="owner", min_length=1)
    use_offline_fake: bool = True


class ConfirmAnswerRequest(RAGForgeModel):
    """Promote an AI-extracted `assumed` answer to human-confirmed."""

    question_id: str = Field(min_length=1)
    actor: str = Field(default="owner", min_length=1)


class AssignSectionRequest(RAGForgeModel):
    """Assign a section owner for cross-functional enterprise discovery."""

    section: QuestionnaireSection
    assignee: str = Field(min_length=1)
    actor: str = Field(default="owner", min_length=1)


class RiskAssessRequest(RAGForgeModel):
    """Compute deterministic R1–R4 consequence risk assessment."""

    actor: str = Field(default="owner", min_length=1)
    review_owner: str | None = None


class RiskOverrideRequest(RAGForgeModel):
    """Apply an auditable risk-tier override."""

    to_tier: RiskTier
    actor: str = Field(min_length=1)
    approved_by: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    review_owner: str | None = None


class ResolveContradictionRequest(RAGForgeModel):
    """Resolve a blocking discovery contradiction with audit attribution."""

    resolution_note: str = Field(min_length=1)
    resolved_by: str = Field(min_length=1)


class ResolveOpenQuestionRequest(RAGForgeModel):
    """Answer and close an open discovery clarification question."""

    answer: str = Field(min_length=1)
    answered_by: str = Field(min_length=1)


class ApproveG1Request(RAGForgeModel):
    """Approve G1 Discovery baseline and write immutable snapshot."""

    actor: str = Field(min_length=1)
    rationale: str = Field(min_length=1)


class ReopenG1Request(RAGForgeModel):
    """Supersede approved G1 baseline to reopen as draft v+1."""

    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class RecommendRequest(RAGForgeModel):
    """Run deterministic candidate generation and 7D scoring."""

    actor: str = Field(default="owner", min_length=1)
    provisional: bool = False
    weights: ScoringWeights | None = None
    expected_etag: str | None = None


class ReviewDecisionRequest(RAGForgeModel):
    """Transition proposed `ArchitectureDecision` into `under_review`."""

    actor: str = Field(default="owner", min_length=1)
    note: str = "Submitted proposed architecture for formal G4 review."


class ApproveDecisionRequest(RAGForgeModel):
    """Formally approve an `under_review` `ArchitectureDecision` at G4."""

    actor: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    reviewer_signoffs: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)


class RejectDecisionRequest(RAGForgeModel):
    """Reject an `under_review` `ArchitectureDecision`."""

    actor: str = Field(min_length=1)
    rationale: str = Field(min_length=1)


class ReviseDecisionRequest(RAGForgeModel):
    """Request revision on an `under_review` or `approved` decision."""

    actor: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class ExportBlueprintRequest(RAGForgeModel):
    """Export sanitized `SolutionBlueprint` and SpecForge handoff bundle."""

    actor: str = Field(default="owner", min_length=1)
    decision_id: str | None = None


class CompilePlanRequest(RAGForgeModel):
    """Compile an approved `SolutionBlueprint` into embedded SpecForge CSEP specs & DAG waves."""

    actor: str = Field(default="owner", min_length=1)
    blueprint_id: str | None = None
    force: bool = False


class ApproveSpecsRequest(RAGForgeModel):
    """Approve one or more compiled CSEP specification units (`['all']` or explicit spec IDs)."""

    spec_ids: list[str] = Field(min_length=1)
    actor: str = Field(min_length=1)
    note: str | None = None


class ExecuteSpecRequest(RAGForgeModel):
    """Start or dry-run a single approved CSEP specification via a coding agent adapter."""

    spec_id: str = Field(min_length=1)
    agent: AgentAdapterName = "antigravity"
    actor: str = Field(default="owner", min_length=1)
    allow_dirty: bool = False
    retry: bool = False
    dry_run: bool = False


class VerifyExecutionRequest(RAGForgeModel):
    """Run independent L4 Git diff scope guard, L1-L3 commands, and L5 conformance checks."""

    actor: str = Field(default="ragforge-validator", min_length=1)
    unverified_gaps: list[str] | None = None


class ReviewExecutionRequest(RAGForgeModel):
    """Record L6 human acceptance or rejection for a `review-pending` execution."""

    approve: bool
    reviewer: str = Field(min_length=1)
    notes: str | None = None
    accept_findings: bool = False


class CancelExecutionRequest(RAGForgeModel):
    """Cancel the active CSEP execution and release the exclusive workspace lock."""

    actor: str = Field(default="owner", min_length=1)
    reason: str = Field(default="Cancelled via Web Control Plane", min_length=1)
    discard: bool = False


class SeedDatasetRequest(RAGForgeModel):
    """Seed a deterministic starter Loop B GoldenDataset."""

    dataset_id: str = Field(default="GDS-001", min_length=1)
    actor: str = Field(default="owner", min_length=1)


class RunSweepRequest(RAGForgeModel):
    """Run a Loop B hyperparameter sweep over `rag_config.yaml` variants."""

    dataset_id: str = Field(default="GDS-001", min_length=1)
    actor: str = Field(default="owner", min_length=1)
    variants: list[RAGConfigVariant] | None = None
    blueprint_id: str | None = None


class PromoteVariantRequest(RAGForgeModel):
    """Promote a G9-passing Loop B experiment arm into `.ragforge/csep/rag_config.yaml`."""

    run_id: str = Field(min_length=1)
    actor: str = Field(min_length=1)


class EvalCheckRequest(RAGForgeModel):
    """Evaluate deterministic G9 (Empirical Quality) or G10 (Release Readiness) gate."""

    gate: EmpiricalGateId = "G9"
    experiment_id: str | None = None
    run_id: str | None = None
    signoff_actor: str | None = None
    signoff_rationale: str | None = None
