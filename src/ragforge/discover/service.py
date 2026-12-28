"""Application workflow service for adaptive RAGForge Discover intake and save/resume (RF-004)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ragforge.discover.clarification import (
    ClarificationModelPort,
    VerifiedExtractionResult,
    sanitize_untrusted_brief,
    verify_and_filter_extraction,
)
from ragforge.discover.questionnaire import (
    AnswerRecord,
    QuestionnaireEngine,
    QuestionnaireProgress,
)
from ragforge.domain import (
    Approval,
    ConfidenceLevel,
    ContradictionRecord,
    DataSource,
    DiscoveryQuestion,
    EngagementMode,
    EvidenceCategory,
    OpenQuestion,
    Project,
    ProvenanceRecord,
    QuestionnaireSection,
    RAGForgeModel,
    RequirementStatus,
    RiskAssessment,
    RiskTier,
    StateTransitionRecord,
    UseCaseSpecification,
    utc_now,
    validate_project_transition,
    validate_use_case_transition,
)
from ragforge.errors import GateViolationError, SchemaValidationError
from ragforge.governance.gates import (
    G1GateReport,
    compute_snapshot_hash,
    detect_contradictions,
    evaluate_g1_gate,
)
from ragforge.governance.store import AuditEvent, DiscoveryDraft, ProjectStore
from ragforge.risk import RiskEngine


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
        risk_engine: RiskEngine | None = None,
    ) -> None:
        self.store = store
        self.questionnaire = questionnaire or QuestionnaireEngine.load_default()
        self.risk_engine = risk_engine or RiskEngine()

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

    def ingest_brief(
        self,
        brief_text: str,
        *,
        adapter: ClarificationModelPort,
        actor: str,
        expected_etag: str | None = None,
    ) -> VerifiedExtractionResult:
        """Extract grounded draft assumptions & follow-up questions from a natural-language brief."""
        project, draft = self._require_draft()
        sanitized, security_warnings = sanitize_untrusted_brief(brief_text)
        visible = self.questionnaire.visible_questions(draft.answers)

        raw_output = adapter.extract_and_clarify(
            brief_text=sanitized,
            visible_questions=visible,
            existing_answers=draft.answers,
        )
        verified = verify_and_filter_extraction(
            raw_brief=sanitized,
            output=raw_output,
            questionnaire=self.questionnaire,
            provider_name=adapter.provider_name,
            model_name=adapter.model_name,
            security_warnings=security_warnings,
        )

        now = utc_now()
        updated_answers = dict(draft.answers)
        applied_qids: list[str] = []
        skipped_confirmed: list[str] = []

        for proposal in verified.accepted_proposals:
            existing = updated_answers.get(proposal.question_id)
            if existing is not None and existing.status == "confirmed":
                skipped_confirmed.append(proposal.question_id)
                continue
            updated_answers[proposal.question_id] = AnswerRecord(
                question_id=proposal.question_id,
                value=proposal.proposed_value,
                status="assumed",
                provenance=ProvenanceRecord(
                    category="assumption_inferred",
                    source=f"ai_brief:{adapter.provider_name}:{adapter.model_name}",
                    confidence=proposal.confidence,
                    recorded_at=now,
                    reviewer=None,
                    prompting_answer_ref=f'brief:"{proposal.evidence_quote[:120]}"',
                    notes=proposal.rationale,
                ),
                confidence=proposal.confidence,
                updated_at=now,
            )
            applied_qids.append(proposal.question_id)

        existing_oqs = {oq.question_id: oq for oq in draft.specification.unresolved_questions}
        for oq in verified.open_questions:
            if oq.question_id not in existing_oqs:
                existing_oqs[oq.question_id] = oq

        merged_assumptions = list(draft.specification.assumptions)
        for assumption in verified.assumptions:
            if assumption not in merged_assumptions:
                merged_assumptions.append(assumption)

        compiled_spec = self.questionnaire.compile_use_case_spec(
            project, updated_answers, existing_spec=draft.specification
        ).model_copy(
            update={
                "unresolved_questions": list(existing_oqs.values()),
                "assumptions": merged_assumptions,
                "updated_at": now,
            }
        )

        self.store.save_project(project, expected_etag=expected_etag)
        self.store.save_discovery_draft(
            DiscoveryDraft(
                project_id=project.project_id,
                questionnaire_version=self.questionnaire.version,
                answers=updated_answers,
                specification=compiled_spec,
                updated_at=now,
            )
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="brief_ingested",
                artifact_type="UseCaseSpecification",
                artifact_id=compiled_spec.specification_id,
                artifact_version=compiled_spec.specification_version,
                details={
                    "provider": adapter.provider_name,
                    "model": adapter.model_name,
                    "applied_assumed_qids": applied_qids,
                    "skipped_confirmed_qids": skipped_confirmed,
                    "rejected_count": len(verified.rejected_proposals),
                    "open_questions_added": len(verified.open_questions),
                    "security_warnings": verified.security_warnings,
                },
            )
        )
        return verified

    def confirm_assumed_answer(
        self,
        question_id: str,
        *,
        actor: str,
        expected_etag: str | None = None,
    ) -> AnswerUpdateResult:
        """Promote an AI-extracted `assumed` draft answer to `confirmed` after human review."""
        _, draft = self._require_draft()
        existing = draft.answers.get(question_id)
        if existing is None:
            raise SchemaValidationError(
                f"No draft answer found for '{question_id}' to confirm."
            )
        return self.record_answer(
            question_id,
            existing.value,
            actor=actor,
            status="confirmed",
            provenance_category="user_declared",
            confidence="high",
            source_label=f"confirmed_from:{existing.provenance.source}",
            expected_etag=expected_etag,
        )

    def assess_risk(
        self,
        *,
        actor: str,
        review_owner: str | None = None,
        prohibited_uses: list[str] | None = None,
        mitigations: list[str] | None = None,
        expected_etag: str | None = None,
    ) -> RiskAssessment:
        """Compute deterministic R1–R4 risk classification and derive mandatory hard constraints."""
        project, draft = self._require_draft()
        dimensions = self.risk_engine.extract_dimensions_from_answers(draft.answers)
        assessment = self.risk_engine.assess(
            project_id=project.project_id,
            dimensions=dimensions,
            concrete_harms=draft.specification.failure_consequences,
            prohibited_uses=prohibited_uses,
            mitigations=mitigations,
            review_owner=review_owner,
        )
        risk_constraints = self.risk_engine.derive_hard_constraints(assessment)
        existing_non_risk = [
            r for r in draft.specification.security_constraints if not r.requirement_id.startswith("REQ-RISK-")
        ]
        all_non_risk = [
            r for r in draft.specification.requirements if not r.requirement_id.startswith("REQ-RISK-")
        ]
        updated_spec = draft.specification.model_copy(
            update={
                "risk_assessment": assessment,
                "security_constraints": [*existing_non_risk, *risk_constraints],
                "requirements": [*all_non_risk, *risk_constraints],
                "updated_at": utc_now(),
            }
        )
        updated_spec = updated_spec.model_copy(
            update={"contradictions": detect_contradictions(draft.answers, updated_spec)}
        )
        self.store.save_project(project, expected_etag=expected_etag)
        self.store.save_discovery_draft(
            draft.model_copy(update={"specification": updated_spec, "updated_at": utc_now()})
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="risk_assessed",
                artifact_type="RiskAssessment",
                artifact_id=assessment.assessment_id,
                artifact_version=assessment.artifact_version,
                details={
                    "computed_tier": assessment.computed_tier,
                    "effective_tier": assessment.effective_tier,
                    "required_reviewers": assessment.required_reviewers,
                },
            )
        )
        return assessment

    def override_risk(
        self,
        *,
        to_tier: RiskTier,
        actor: str,
        approved_by: str,
        rationale: str,
        review_owner: str | None = None,
        expected_etag: str | None = None,
    ) -> RiskAssessment:
        """Apply an auditable risk-tier override and refresh derived hard constraints."""
        project, draft = self._require_draft()
        if draft.specification.risk_assessment is None:
            raise SchemaValidationError(
                "No RiskAssessment exists yet; run risk assessment before applying an override."
            )
        updated_risk = self.risk_engine.apply_override(
            draft.specification.risk_assessment,
            to_tier=to_tier,
            actor=actor,
            approved_by=approved_by,
            rationale=rationale,
        )
        if review_owner is not None:
            updated_risk = updated_risk.model_copy(update={"review_owner": review_owner})

        risk_constraints = self.risk_engine.derive_hard_constraints(updated_risk)
        existing_non_risk = [
            r for r in draft.specification.security_constraints if not r.requirement_id.startswith("REQ-RISK-")
        ]
        all_non_risk = [
            r for r in draft.specification.requirements if not r.requirement_id.startswith("REQ-RISK-")
        ]
        updated_spec = draft.specification.model_copy(
            update={
                "risk_assessment": updated_risk,
                "security_constraints": [*existing_non_risk, *risk_constraints],
                "requirements": [*all_non_risk, *risk_constraints],
                "updated_at": utc_now(),
            }
        )
        updated_spec = updated_spec.model_copy(
            update={"contradictions": detect_contradictions(draft.answers, updated_spec)}
        )
        self.store.save_project(project, expected_etag=expected_etag)
        self.store.save_discovery_draft(
            draft.model_copy(update={"specification": updated_spec, "updated_at": utc_now()})
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="risk_overridden",
                artifact_type="RiskAssessment",
                artifact_id=updated_risk.assessment_id,
                artifact_version=updated_risk.artifact_version,
                details={
                    "computed_tier": updated_risk.computed_tier,
                    "effective_tier": updated_risk.effective_tier,
                    "approved_by": approved_by,
                    "rationale": rationale,
                },
            )
        )
        return updated_risk

    def resolve_contradiction(
        self,
        contradiction_id: str,
        *,
        resolution_note: str,
        resolved_by: str,
        expected_etag: str | None = None,
    ) -> ContradictionRecord:
        """Resolve a recorded or detected blocking contradiction with full audit metadata."""
        project, draft = self._require_draft()
        contradictions = detect_contradictions(draft.answers, draft.specification)
        now = utc_now()
        updated_list: list[ContradictionRecord] = []
        resolved_item: ContradictionRecord | None = None
        for item in contradictions:
            if item.contradiction_id == contradiction_id:
                resolved_item = item.model_copy(
                    update={
                        "resolved": True,
                        "resolution_note": resolution_note,
                        "resolved_by": resolved_by,
                        "resolved_at": now,
                    }
                )
                updated_list.append(resolved_item)
            else:
                updated_list.append(item)

        if resolved_item is None:
            raise SchemaValidationError(
                f"Contradiction '{contradiction_id}' not found in active discovery specification.",
                details={"known_contradictions": [c.contradiction_id for c in contradictions]},
            )

        updated_spec = draft.specification.model_copy(
            update={"contradictions": updated_list, "updated_at": now}
        )
        self.store.save_project(project, expected_etag=expected_etag)
        self.store.save_discovery_draft(
            draft.model_copy(update={"specification": updated_spec, "updated_at": now})
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=resolved_by,
                action="contradiction_resolved",
                artifact_type="ContradictionRecord",
                artifact_id=contradiction_id,
                artifact_version=updated_spec.specification_version,
                details={"resolution_note": resolution_note},
            )
        )
        return resolved_item

    def resolve_open_question(
        self,
        question_id: str,
        *,
        answer: str,
        answered_by: str,
        expected_etag: str | None = None,
    ) -> OpenQuestion:
        """Answer and close an open clarification question with full audit metadata."""
        if not answer.strip():
            raise SchemaValidationError("Answer for open question cannot be empty.")
        project, draft = self._require_draft()
        now = utc_now()
        updated_questions: list[OpenQuestion] = []
        resolved_q: OpenQuestion | None = None
        for item in draft.specification.unresolved_questions:
            if item.question_id == question_id:
                resolved_q = item.model_copy(
                    update={
                        "status": "answered",
                        "answer": answer.strip(),
                        "answered_by": answered_by,
                        "answered_at": now,
                    }
                )
                updated_questions.append(resolved_q)
            else:
                updated_questions.append(item)

        if resolved_q is None:
            raise SchemaValidationError(
                f"OpenQuestion '{question_id}' not found in active discovery specification.",
                details={
                    "known_questions": [
                        q.question_id for q in draft.specification.unresolved_questions
                    ]
                },
            )

        updated_spec = draft.specification.model_copy(
            update={"unresolved_questions": updated_questions, "updated_at": now}
        )
        self.store.save_project(project, expected_etag=expected_etag)
        self.store.save_discovery_draft(
            draft.model_copy(update={"specification": updated_spec, "updated_at": now})
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=answered_by,
                action="open_question_answered",
                artifact_type="OpenQuestion",
                artifact_id=question_id,
                artifact_version=updated_spec.specification_version,
                details={"answer": answer.strip()},
            )
        )
        return resolved_q

    def evaluate_g1(self, *, actor: str = "system") -> G1GateReport:
        """Evaluate G1-01..G1-08, persist detected contradictions, and update draft review state."""
        project, draft = self._require_draft()
        report = evaluate_g1_gate(draft.answers, draft.specification, self.questionnaire)
        now = utc_now()
        spec = draft.specification
        new_history = list(spec.history)
        next_state = spec.state

        if spec.state != "approved" and spec.state != report.recommended_use_case_state:
            validate_use_case_transition(spec.state, report.recommended_use_case_state)
            new_history.append(
                StateTransitionRecord(
                    from_state=spec.state,
                    to_state=report.recommended_use_case_state,
                    actor=actor,
                    timestamp=now,
                    reason=(
                        "G1 gate passed; ready for owner review"
                        if report.passed
                        else "; ".join(report.blocking_reasons)
                    ),
                )
            )
            next_state = report.recommended_use_case_state

        updated_spec = spec.model_copy(
            update={
                "state": next_state,
                "contradictions": report.detected_contradictions,
                "history": new_history,
                "updated_at": now,
            }
        )
        self.store.save_discovery_draft(
            draft.model_copy(update={"specification": updated_spec, "updated_at": now})
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="g1_evaluated",
                artifact_type="UseCaseSpecification",
                artifact_id=updated_spec.specification_id,
                artifact_version=updated_spec.specification_version,
                details={
                    "passed": report.passed,
                    "state": next_state,
                    "blocking_count": len(report.blocking_reasons),
                },
            )
        )
        return report

    def approve_g1(
        self,
        *,
        actor: str,
        rationale: str,
        expected_etag: str | None = None,
    ) -> tuple[UseCaseSpecification, str]:
        """Approve G1 if all criteria pass, seal immutable snapshot, and advance Project to G2."""
        if not actor.strip() or not rationale.strip():
            raise SchemaValidationError("G1 approval requires non-empty actor and rationale.")

        report = self.evaluate_g1(actor=actor)
        if not report.passed:
            raise GateViolationError(
                "Cannot approve G1 Discovery gate; mandatory exit criteria failed: "
                + " | ".join(report.blocking_reasons),
                details={"blocking_reasons": report.blocking_reasons},
            )

        project, draft = self._require_draft()
        spec = draft.specification
        now = utc_now()

        validate_use_case_transition(spec.state, "approved")
        validate_project_transition(project.status, "discovery_approved")

        pre_hash = compute_snapshot_hash(spec)
        approval = Approval(
            approval_id=f"APR-G1-V{spec.specification_version}",
            project_id=project.project_id,
            gate="G1",
            target_artifact_type="UseCaseSpecification",
            target_artifact_id=spec.specification_id,
            target_artifact_version=spec.specification_version,
            decision="approved",
            actor=actor.strip(),
            decided_at=now,
            rationale=rationale.strip(),
            evidence_refs=[c.check_id for c in report.checks],
            snapshot_hash=pre_hash,
            created_at=now,
            updated_at=now,
        )
        approved_spec = spec.model_copy(
            update={
                "state": "approved",
                "approval": approval,
                "history": [
                    *spec.history,
                    StateTransitionRecord(
                        from_state=spec.state,
                        to_state="approved",
                        actor=actor.strip(),
                        timestamp=now,
                        reason=rationale.strip(),
                    ),
                ],
                "updated_at": now,
            }
        )
        snapshot_path = self.store.save_use_case_snapshot(approved_spec)

        completed_gates = list(project.completed_gates)
        if "G1" not in completed_gates:
            completed_gates.append("G1")
        updated_project = project.model_copy(
            update={
                "status": "discovery_approved",
                "current_gate": "G2",
                "completed_gates": completed_gates,
                "active_use_case_version": approved_spec.specification_version,
                "next_action": "assess_data_or_recommend_architecture",
                "history": [
                    *project.history,
                    StateTransitionRecord(
                        from_state=project.status,
                        to_state="discovery_approved",
                        actor=actor.strip(),
                        timestamp=now,
                        reason=f"G1 approved (v{approved_spec.specification_version})",
                    ),
                ],
                "updated_at": now,
            }
        )
        self.store.save_project(updated_project, expected_etag=expected_etag)
        self.store.save_discovery_draft(
            draft.model_copy(update={"specification": approved_spec, "updated_at": now})
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor.strip(),
                action="g1_approved",
                artifact_type="UseCaseSpecification",
                artifact_id=approved_spec.specification_id,
                artifact_version=approved_spec.specification_version,
                details={
                    "approval_id": approval.approval_id,
                    "snapshot_path": snapshot_path,
                    "snapshot_hash": pre_hash,
                },
            )
        )
        return approved_spec, snapshot_path

    def reopen_for_revision(
        self,
        *,
        actor: str,
        reason: str,
        expected_etag: str | None = None,
    ) -> UseCaseSpecification:
        """Create a new draft version (v+1) without ever modifying prior immutable snapshots."""
        if not actor.strip() or not reason.strip():
            raise SchemaValidationError("Reopening discovery requires non-empty actor and reason.")

        project, draft = self._require_draft()
        spec = draft.specification
        if spec.state != "approved":
            raise GateViolationError(
                f"Only an approved UseCaseSpecification can be superseded; current state is '{spec.state}'."
            )

        validate_use_case_transition("approved", "superseded")
        validate_project_transition(project.status, "discovery_in_progress")

        now = utc_now()
        next_version = spec.specification_version + 1
        revised_spec = spec.model_copy(
            update={
                "specification_version": next_version,
                "artifact_version": next_version,
                "state": "draft",
                "approval": None,
                "history": [
                    *spec.history,
                    StateTransitionRecord(
                        from_state="approved",
                        to_state="superseded",
                        actor=actor.strip(),
                        timestamp=now,
                        reason=f"Superseded by v{next_version}: {reason.strip()}",
                    ),
                ],
                "updated_at": now,
            }
        )
        updated_project = project.model_copy(
            update={
                "status": "discovery_in_progress",
                "current_gate": "G1",
                "next_action": f"revise_and_reapprove_discovery_v{next_version}",
                "history": [
                    *project.history,
                    StateTransitionRecord(
                        from_state=project.status,
                        to_state="discovery_in_progress",
                        actor=actor.strip(),
                        timestamp=now,
                        reason=f"Reopened for discovery revision v{next_version}: {reason.strip()}",
                    ),
                ],
                "updated_at": now,
            }
        )
        self.store.save_project(updated_project, expected_etag=expected_etag)
        self.store.save_discovery_draft(
            draft.model_copy(update={"specification": revised_spec, "updated_at": now})
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor.strip(),
                action="use_case_reopened_for_revision",
                artifact_type="UseCaseSpecification",
                artifact_id=revised_spec.specification_id,
                artifact_version=next_version,
                details={
                    "previous_version": spec.specification_version,
                    "new_version": next_version,
                    "reason": reason.strip(),
                },
            )
        )
        return revised_spec
