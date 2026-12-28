"""Code-enforced lifecycle state machines and immutable approval contracts (Sec 3.2.7, 17.7, A.3)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from ragforge.domain.common import RAGForgeModel, VersionedArtifact, utc_now
from ragforge.errors import StateTransitionError

GateId = Literal["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10"]

UseCaseState = Literal[
    "draft",
    "clarification_required",
    "ready_for_review",
    "approved",
    "blocked",
    "superseded",
]

ArchitectureState = Literal[
    "proposed",
    "under_review",
    "approved",
    "rejected",
    "revision_required",
]

ProjectStatus = Literal[
    "draft",
    "discovery_in_progress",
    "discovery_approved",
    "data_assessment_approved",
    "strategy_proposed",
    "strategy_approved",
    "architecture_proposed",
    "architecture_approved",
    "blueprint_in_progress",
    "blueprint_approved",
    "implementation_in_progress",
    "evaluation_in_progress",
    "production_readiness_review",
    "released",
    "blocked",
    "archived",
]

ApprovalDecisionKind = Literal[
    "approved",
    "rejected",
    "revision_required",
    "override_approved",
    "superseded",
]

USE_CASE_TRANSITIONS: dict[UseCaseState, frozenset[UseCaseState]] = {
    "draft": frozenset({"clarification_required", "ready_for_review", "blocked"}),
    "clarification_required": frozenset({"draft", "ready_for_review", "blocked"}),
    "ready_for_review": frozenset({"clarification_required", "approved", "blocked"}),
    "approved": frozenset({"superseded"}),
    "blocked": frozenset({"draft", "clarification_required", "ready_for_review"}),
    "superseded": frozenset(),
}

ARCHITECTURE_TRANSITIONS: dict[ArchitectureState, frozenset[ArchitectureState]] = {
    "proposed": frozenset({"under_review"}),
    "under_review": frozenset({"approved", "rejected", "revision_required"}),
    "revision_required": frozenset({"proposed", "under_review"}),
    "approved": frozenset({"revision_required"}),
    "rejected": frozenset({"proposed"}),
}

PROJECT_TRANSITIONS: dict[ProjectStatus, frozenset[ProjectStatus]] = {
    "draft": frozenset({"discovery_in_progress", "blocked", "archived"}),
    "discovery_in_progress": frozenset({"discovery_approved", "blocked", "archived"}),
    "discovery_approved": frozenset(
        {"data_assessment_approved", "strategy_proposed", "discovery_in_progress", "blocked", "archived"}
    ),
    "data_assessment_approved": frozenset({"strategy_proposed", "blocked", "archived"}),
    "strategy_proposed": frozenset({"strategy_approved", "discovery_in_progress", "blocked", "archived"}),
    "strategy_approved": frozenset({"architecture_proposed", "blocked", "archived"}),
    "architecture_proposed": frozenset(
        {"architecture_approved", "strategy_proposed", "discovery_in_progress", "blocked", "archived"}
    ),
    "architecture_approved": frozenset(
        {"blueprint_in_progress", "architecture_proposed", "discovery_in_progress", "blocked", "archived"}
    ),
    "blueprint_in_progress": frozenset({"blueprint_approved", "blocked", "archived"}),
    "blueprint_approved": frozenset(
        {"implementation_in_progress", "blueprint_in_progress", "discovery_in_progress", "blocked", "archived"}
    ),
    "implementation_in_progress": frozenset({"evaluation_in_progress", "blocked", "archived"}),
    "evaluation_in_progress": frozenset(
        {"production_readiness_review", "implementation_in_progress", "blocked", "archived"}
    ),
    "production_readiness_review": frozenset({"released", "implementation_in_progress", "blocked", "archived"}),
    "released": frozenset({"archived", "discovery_in_progress"}),
    "blocked": frozenset(
        {
            "draft",
            "discovery_in_progress",
            "discovery_approved",
            "data_assessment_approved",
            "strategy_proposed",
            "strategy_approved",
            "architecture_proposed",
            "architecture_approved",
            "blueprint_in_progress",
            "implementation_in_progress",
            "evaluation_in_progress",
            "production_readiness_review",
            "archived",
        }
    ),
    "archived": frozenset(),
}


def validate_use_case_transition(current: UseCaseState, target: UseCaseState) -> None:
    """Validate that a `UseCaseSpecification` transition is legally permitted."""
    if target not in USE_CASE_TRANSITIONS[current]:
        raise StateTransitionError(
            f"Illegal use-case state transition: '{current}' -> '{target}'",
            details={
                "entity": "UseCaseSpecification",
                "from_state": current,
                "to_state": target,
                "allowed_targets": sorted(USE_CASE_TRANSITIONS[current]),
            },
        )


def validate_architecture_transition(current: ArchitectureState, target: ArchitectureState) -> None:
    """Validate that an `ArchitectureDecision` transition is legally permitted."""
    if target not in ARCHITECTURE_TRANSITIONS[current]:
        raise StateTransitionError(
            f"Illegal architecture state transition: '{current}' -> '{target}'",
            details={
                "entity": "ArchitectureDecision",
                "from_state": current,
                "to_state": target,
                "allowed_targets": sorted(ARCHITECTURE_TRANSITIONS[current]),
            },
        )


def validate_project_transition(current: ProjectStatus, target: ProjectStatus) -> None:
    """Validate that a `Project` lifecycle transition is legally permitted."""
    if target not in PROJECT_TRANSITIONS[current]:
        raise StateTransitionError(
            f"Illegal project status transition: '{current}' -> '{target}'",
            details={
                "entity": "Project",
                "from_state": current,
                "to_state": target,
                "allowed_targets": sorted(PROJECT_TRANSITIONS[current]),
            },
        )


class StateTransitionRecord(RAGForgeModel):
    """Immutable audit entry for any lifecycle state change."""

    from_state: str = Field(min_length=1)
    to_state: str = Field(min_length=1)
    actor: str = Field(min_length=1)
    timestamp: datetime = Field(default_factory=utc_now)
    reason: str = Field(min_length=1)


class Approval(VersionedArtifact):
    """Recorded human owner/reviewer decision bound to an exact artifact version."""

    approval_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    gate: GateId
    target_artifact_type: str = Field(min_length=1)
    target_artifact_id: str = Field(min_length=1)
    target_artifact_version: int = Field(ge=1)
    decision: ApprovalDecisionKind
    actor: str = Field(min_length=1)
    decided_at: datetime = Field(default_factory=utc_now)
    rationale: str = Field(min_length=1)
    evidence_refs: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    snapshot_hash: str | None = None
