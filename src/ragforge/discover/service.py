"""Application workflow service for adaptive RAGForge Discover intake and save/resume (RF-004)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ragforge.discover.questionnaire import (
    AnswerRecord,
    QuestionnaireEngine,
    QuestionnaireProgress,
)
from ragforge.domain import (
    ConfidenceLevel,
    DataSource,
    DiscoveryQuestion,
    EngagementMode,
    EvidenceCategory,
    Project,
    ProvenanceRecord,
    QuestionnaireSection,
    RAGForgeModel,
    RequirementStatus,
    StateTransitionRecord,
    UseCaseSpecification,
    utc_now,
    validate_project_transition,
)
from ragforge.errors import SchemaValidationError
from ragforge.governance.store import AuditEvent, DiscoveryDraft, ProjectStore


class AnswerUpdateResult(RAGForgeModel):
    """Result returned after recording a validated questionnaire answer."""

    answer: AnswerRecord
    newly_unlocked_question_ids: list[str] = Field(default_factory=list)
    progress: QuestionnaireProgress
    revision_etag: str


class ResumeSummary(RAGForgeModel):
    """Persisted workspace summary preventing repeated confirmed questions on resume."""

    project_id: str
    project_name: str
    project_status: str
    revision_etag: str
    engagement_mode: EngagementMode
    progress: QuestionnaireProgress
    confirmed_question_ids: list[str] = Field(default_factory=list)
    assumed_question_ids: list[str] = Field(default_factory=list)
    unknown_question_ids: list[str] = Field(default_factory=list)
    not_applicable_question_ids: list[str] = Field(default_factory=list)
    next_visible_questions: list[DiscoveryQuestion] = Field(default_factory=list)
    section_owners: dict[QuestionnaireSection, str] = Field(default_factory=dict)


class DiscoveryService:
    """Orchestrates discovery project initialization, adaptive intake, persistence, and resume."""

    def __init__(
        self,
        store: ProjectStore,
        questionnaire: QuestionnaireEngine | None = None,
    ) -> None:
        self.store = store
        self.questionnaire = questionnaire or QuestionnaireEngine.load_default()

    def init_project(
        self,
        *,
        project_id: str,
        name: str,
        owner: str,
        description: str = "",
        engagement_mode: EngagementMode = "greenfield",
    ) -> Project:
        """Initialize a new RAGForge AI project workspace and initial discovery draft."""
        if self.store.exists():
            raise SchemaValidationError(
                "A RAGForge AI project already exists in this workspace. "
                "Use `ragforge discover resume` to continue."
            )

        validate_project_transition("draft", "discovery_in_progress")
        now = utc_now()
        project = Project(
            project_id=project_id,
            name=name,
            owner=owner,
            description=description,
            engagement_mode=engagement_mode,
            status="discovery_in_progress",
            current_gate="G1",
            next_action="complete_discovery_intake",
            history=[
                StateTransitionRecord(
                    from_state="draft",
                    to_state="discovery_in_progress",
                    actor=owner,
                    timestamp=now,
                    reason="Project initialized for RAGForge Discover",
                )
            ],
            created_at=now,
            updated_at=now,
        )
        saved_project = self.store.save_project(project)
        spec = self.questionnaire.compile_use_case_spec(saved_project, {})
        draft = DiscoveryDraft(
            project_id=saved_project.project_id,
            questionnaire_version=self.questionnaire.version,
            answers={},
            specification=spec,
            updated_at=now,
        )
        self.store.save_discovery_draft(draft)
        self.store.append_audit_event(
            AuditEvent(
                actor=owner,
                action="project_initialized",
                artifact_type="Project",
                artifact_id=saved_project.project_id,
                artifact_version=saved_project.artifact_version,
                details={
                    "engagement_mode": engagement_mode,
                    "questionnaire_version": self.questionnaire.version,
                },
            )
        )
        return saved_project

    def _require_draft(self) -> tuple[Project, DiscoveryDraft]:
        project = self.store.load_project()
        draft = self.store.load_discovery_draft()
        if draft is None:
            spec = self.questionnaire.compile_use_case_spec(project, {})
            draft = DiscoveryDraft(
                project_id=project.project_id,
                questionnaire_version=self.questionnaire.version,
                answers={},
                specification=spec,
            )
        return project, draft

    def record_answer(
        self,
        question_id: str,
        value: Any,
        *,
        actor: str,
        status: RequirementStatus = "confirmed",
        provenance_category: EvidenceCategory = "user_declared",
        confidence: ConfidenceLevel = "high",
        source_label: str | None = None,
        expected_etag: str | None = None,
    ) -> AnswerUpdateResult:
        """Validate and persist a single questionnaire answer, computing unlocked follow-ups."""
        project, draft = self._require_draft()
        normalized_value = self.questionnaire.validate_answer(question_id, value, status=status)

        before_visible = {q.question_id for q in self.questionnaire.visible_questions(draft.answers)}

        now = utc_now()
        record = AnswerRecord(
            question_id=question_id,
            value=normalized_value,
            status=status,
            provenance=ProvenanceRecord(
                category=provenance_category,
                source=source_label or f"questionnaire:{question_id}",
                confidence=confidence,
                recorded_at=now,
                reviewer=actor if status == "confirmed" else None,
            ),
            confidence=confidence,
            updated_at=now,
        )

        updated_answers = dict(draft.answers)
        updated_answers[question_id] = record

        after_visible_list = self.questionnaire.visible_questions(updated_answers)
        newly_unlocked = [
            q.question_id for q in after_visible_list if q.question_id not in before_visible
        ]

        compiled_spec = self.questionnaire.compile_use_case_spec(
            project, updated_answers, existing_spec=draft.specification
        )
        updated_project = self.store.save_project(project, expected_etag=expected_etag)
        updated_draft = DiscoveryDraft(
            project_id=updated_project.project_id,
            questionnaire_version=self.questionnaire.version,
            answers=updated_answers,
            specification=compiled_spec,
            updated_at=now,
        )
        self.store.save_discovery_draft(updated_draft)
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="answer_recorded",
                artifact_type="UseCaseSpecification",
                artifact_id=compiled_spec.specification_id,
                artifact_version=compiled_spec.specification_version,
                details={
                    "question_id": question_id,
                    "status": status,
                    "provenance_category": provenance_category,
                    "newly_unlocked": newly_unlocked,
                },
            )
        )
        progress = self.questionnaire.compute_progress(updated_answers)
        return AnswerUpdateResult(
            answer=record,
            newly_unlocked_question_ids=newly_unlocked,
            progress=progress,
            revision_etag=updated_project.revision_etag,
        )

    def add_data_source(
        self,
        source: DataSource,
        *,
        actor: str,
        expected_etag: str | None = None,
    ) -> UseCaseSpecification:
        """Add or update a structured `DataSource` inventory record in the active draft."""
        project, draft = self._require_draft()
        inventory = [s for s in draft.specification.source_inventory if s.source_id != source.source_id]
        inventory.append(source)
        updated_spec = draft.specification.model_copy(
            update={"source_inventory": inventory, "updated_at": utc_now()}
        )
        updated_project = self.store.save_project(project, expected_etag=expected_etag)
        self.store.save_discovery_draft(
            draft.model_copy(update={"specification": updated_spec, "updated_at": utc_now()})
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="data_source_recorded",
                artifact_type="DataSource",
                artifact_id=source.source_id,
                artifact_version=updated_spec.specification_version,
                details={
                    "category": source.category,
                    "project_etag": updated_project.revision_etag,
                },
            )
        )
        return updated_spec

    def assign_section_owner(
        self,
        section: QuestionnaireSection,
        assignee: str,
        *,
        actor: str,
        expected_etag: str | None = None,
    ) -> dict[QuestionnaireSection, str]:
        """Assign an explicit owner to a questionnaire section (per-section delegation, ADR-008)."""
        if not assignee.strip():
            raise SchemaValidationError("Section assignee cannot be empty")
        project, draft = self._require_draft()
        owners = dict(draft.specification.section_owners)
        owners[section] = assignee.strip()
        updated_spec = draft.specification.model_copy(
            update={"section_owners": owners, "updated_at": utc_now()}
        )
        self.store.save_project(project, expected_etag=expected_etag)
        self.store.save_discovery_draft(
            draft.model_copy(update={"specification": updated_spec, "updated_at": utc_now()})
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="section_owner_assigned",
                artifact_type="UseCaseSpecification",
                artifact_id=updated_spec.specification_id,
                artifact_version=updated_spec.specification_version,
                details={"section": section, "assignee": owners[section]},
            )
        )
        return owners

    def list_questions(
        self,
        *,
        core_only: bool = False,
        section: QuestionnaireSection | None = None,
        unanswered_only: bool = False,
    ) -> list[DiscoveryQuestion]:
        """List currently visible questions from persisted state (supports progressive disclosure)."""
        _, draft = self._require_draft()
        visible = self.questionnaire.visible_questions(
            draft.answers, core_only=core_only, section=section
        )
        if unanswered_only:
            return [q for q in visible if q.question_id not in draft.answers]
        return visible

    def resume_summary(self) -> ResumeSummary:
        """Read persisted state and return remaining questions without repeating confirmed items."""
        project, draft = self._require_draft()
        progress = self.questionnaire.compute_progress(draft.answers)
        visible = self.questionnaire.visible_questions(draft.answers)
        unanswered = [q for q in visible if q.question_id not in draft.answers]

        confirmed_ids = sorted(
            qid for qid, rec in draft.answers.items() if rec.status == "confirmed"
        )
        assumed_ids = sorted(
            qid for qid, rec in draft.answers.items() if rec.status == "assumed"
        )
        unknown_ids = sorted(
            qid for qid, rec in draft.answers.items() if rec.status == "unknown"
        )
        na_ids = sorted(
            qid for qid, rec in draft.answers.items() if rec.status == "not_applicable"
        )

        return ResumeSummary(
            project_id=project.project_id,
            project_name=project.name,
            project_status=project.status,
            revision_etag=project.revision_etag,
            engagement_mode=project.engagement_mode,
            progress=progress,
            confirmed_question_ids=confirmed_ids,
            assumed_question_ids=assumed_ids,
            unknown_question_ids=unknown_ids,
            not_applicable_question_ids=na_ids,
            next_visible_questions=unanswered[:5],
            section_owners=draft.specification.section_owners,
        )
