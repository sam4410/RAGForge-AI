"""Persistence port (`ProjectStore`) and append-only audit event models (ADR-003, ADR-008)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from pydantic import Field

from ragforge.discover.questionnaire import AnswerRecord
from ragforge.domain import (
    SCHEMA_VERSION,
    ArchitectureDecision,
    DecisionTrace,
    Project,
    RAGForgeModel,
    SolutionBlueprint,
    UseCaseSpecification,
    utc_now,
)


class AuditEvent(RAGForgeModel):
    """Append-only governance audit record stored in `.ragforge/history/audit.jsonl`."""

    timestamp: datetime = Field(default_factory=utc_now)
    actor: str = Field(min_length=1)
    action: str = Field(min_length=1)
    artifact_type: str = Field(min_length=1)
    artifact_id: str = Field(min_length=1)
    artifact_version: int = Field(default=1, ge=1)
    details: dict[str, Any] = Field(default_factory=dict)


class DiscoveryDraft(RAGForgeModel):
    """Persisted save/resume state for the active discovery questionnaire."""

    schema_version: str = Field(default=SCHEMA_VERSION)
    project_id: str = Field(min_length=1)
    questionnaire_version: str = Field(min_length=1)
    answers: dict[str, AnswerRecord] = Field(default_factory=dict)
    specification: UseCaseSpecification
    updated_at: datetime = Field(default_factory=utc_now)


class ProjectStore(Protocol):
    """Storage boundary decoupling domain/workflows from local YAML or cloud DB backends."""

    def exists(self) -> bool:
        """Return True if a RAGForge project workspace has been initialized."""
        ...

    def load_project(self) -> Project:
        """Load the persisted `Project` metadata and lifecycle state."""
        ...

    def save_project(self, project: Project, *, expected_etag: str | None = None) -> Project:
        """Persist `Project` with optimistic concurrency check and incremented `revision_etag`."""
        ...

    def load_discovery_draft(self) -> DiscoveryDraft | None:
        """Load the active discovery draft if present."""
        ...

    def save_discovery_draft(self, draft: DiscoveryDraft) -> None:
        """Persist the active discovery draft for save/resume."""
        ...

    def save_use_case_snapshot(self, spec: UseCaseSpecification) -> str:
        """Write an immutable versioned `UseCaseSpecification` snapshot; refuse overwrite."""
        ...

    def load_use_case_snapshot(self, version: int) -> UseCaseSpecification:
        """Load a specific immutable `UseCaseSpecification` snapshot version."""
        ...

    def list_use_case_snapshots(self) -> list[int]:
        """Return sorted version numbers of all persisted immutable snapshots."""
        ...

    def append_audit_event(self, event: AuditEvent) -> None:
        """Append a single audit event without modifying prior entries."""
        ...

    def read_audit_events(self) -> list[AuditEvent]:
        """Read all recorded audit events in chronological order."""
        ...

    def save_decision_trace(self, trace: DecisionTrace) -> str:
        """Persist an immutable `DecisionTrace` artifact; refuse overwrite."""
        ...

    def load_decision_trace(self, trace_id: str) -> DecisionTrace:
        """Load a persisted `DecisionTrace` by ID."""
        ...

    def list_decision_traces(self) -> list[str]:
        """Return sorted IDs of all persisted decision traces."""
        ...

    def save_architecture_decision(self, decision: ArchitectureDecision) -> str:
        """Persist a versioned `ArchitectureDecision` artifact."""
        ...

    def load_architecture_decision(
        self, decision_id: str, *, version: int | None = None
    ) -> ArchitectureDecision:
        """Load a persisted `ArchitectureDecision` (latest version when version is None)."""
        ...

    def list_architecture_decisions(self) -> list[str]:
        """Return sorted unique `decision_id` values persisted in the workspace."""
        ...

    def save_blueprint(self, blueprint: SolutionBlueprint) -> str:
        """Persist an immutable exported `SolutionBlueprint`; refuse overwrite."""
        ...

    def load_blueprint(self, blueprint_id: str) -> SolutionBlueprint:
        """Load a persisted `SolutionBlueprint` by ID."""
        ...

    def list_blueprints(self) -> list[str]:
        """Return sorted IDs of all persisted solution blueprints."""
        ...
