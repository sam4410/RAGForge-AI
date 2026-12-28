"""Code-enforced architecture approval workflow (G4) with immutable versioning & audit trail (RF-010A)."""

from __future__ import annotations

import hashlib

from ragforge.domain import (
    Approval,
    ArchitectureDecision,
    Project,
    ProjectStatus,
    StateTransitionRecord,
    dump_json,
    utc_now,
    validate_architecture_transition,
    validate_project_transition,
)
from ragforge.errors import ApprovalRequiredError, GateViolationError
from ragforge.governance.store import AuditEvent, ProjectStore


def compute_decision_hash(decision: ArchitectureDecision) -> str:
    """Compute a deterministic SHA-256 hash of an `ArchitectureDecision` payload."""
    canonical = dump_json(decision, indent=None)
    return f"sha256:{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"


def _advance_project_status(
    project: Project,
    path: list[ProjectStatus],
    *,
    actor: str,
    reason: str,
) -> tuple[ProjectStatus, list[StateTransitionRecord]]:
    current = project.status
    history = list(project.history)
    for nxt in path:
        if current == nxt:
            continue
        validate_project_transition(current, nxt)
        history.append(
            StateTransitionRecord(
                from_state=current,
                to_state=nxt,
                actor=actor,
                reason=reason,
            )
        )
        current = nxt
    return current, history


class ArchitectureApprovalService:
    """Manages legal `ArchitectureDecision` review, approval, rejection, and revision workflows."""

    def __init__(self, store: ProjectStore) -> None:
        self.store = store

    def submit_for_review(
        self,
        decision_id: str,
        *,
        actor: str,
        note: str = "Submitted proposed architecture for formal G4 review.",
        expected_etag: str | None = None,
    ) -> ArchitectureDecision:
        """Transition `ArchitectureDecision` from `proposed` (or `revision_required`) to `under_review`."""
        project = self.store.load_project()
        decision = self.store.load_architecture_decision(decision_id)
        validate_architecture_transition(decision.state, "under_review")

        history = list(decision.history)
        history.append(
            StateTransitionRecord(
                from_state=decision.state,
                to_state="under_review",
                actor=actor,
                reason=note,
            )
        )
        updated_decision = decision.model_copy(
            update={"state": "under_review", "history": history, "updated_at": utc_now()}
        )
        self.store.save_architecture_decision(updated_decision)

        # Advance project cleanly to architecture_proposed if currently in strategy_proposed/approved
        target_path: list[ProjectStatus] = []
        if project.status == "strategy_proposed":
            target_path = ["strategy_approved", "architecture_proposed"]
        elif project.status == "strategy_approved":
            target_path = ["architecture_proposed"]

        if target_path:
            new_status, proj_history = _advance_project_status(
                project, target_path, actor=actor, reason=note
            )
            updated_project = project.model_copy(
                update={
                    "status": new_status,
                    "active_decision_id": decision_id,
                    "next_action": "approve_or_reject_architecture",
                    "history": proj_history,
                }
            )
            self.store.save_project(
                updated_project, expected_etag=expected_etag or project.revision_etag
            )

        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="architecture_submitted_for_review",
                artifact_type="ArchitectureDecision",
                artifact_id=updated_decision.decision_id,
                artifact_version=updated_decision.artifact_version,
                details={"note": note},
            )
        )
        return updated_decision

    def approve(
        self,
        decision_id: str,
        *,
        actor: str,
        rationale: str,
        conditions: list[str] | None = None,
        reviewer_signoffs: list[str] | None = None,
        expected_etag: str | None = None,
    ) -> ArchitectureDecision:
        """Formally approve an `under_review` `ArchitectureDecision` (G4 gate)."""
        if not rationale.strip():
            raise GateViolationError("Architecture approval requires a non-empty audit rationale.")

        project = self.store.load_project()
        if project.active_use_case_version is None:
            raise ApprovalRequiredError(
                "Cannot approve architecture without an approved G1 UseCaseSpecification snapshot."
            )

        spec = self.store.load_use_case_snapshot(project.active_use_case_version)
        decision = self.store.load_architecture_decision(decision_id)
        trace = self.store.load_decision_trace(decision.trace_id)

        if trace.is_provisional_triage:
            raise ApprovalRequiredError(
                "Cannot approve an architecture built from a provisional triage trace. "
                "Re-run `ragforge decision recommend` on the approved G1 snapshot."
            )
        if trace.use_case_version != spec.specification_version:
            raise GateViolationError(
                f"Stale architecture decision: trace '{trace.trace_id}' was built against "
                f"UseCaseSpecification v{trace.use_case_version}, but active approved baseline "
                f"is v{spec.specification_version}. Re-run `ragforge decision recommend` first.",
                details={
                    "trace_use_case_version": trace.use_case_version,
                    "active_use_case_version": spec.specification_version,
                },
            )

        # Enforce required R3/R4 reviewer sign-off awareness
        if spec.risk_assessment is not None and spec.risk_assessment.effective_tier in ("R3", "R4"):
            signoffs = [s.strip() for s in (reviewer_signoffs or []) if s.strip()]
            if not signoffs:
                raise GateViolationError(
                    f"Risk tier {spec.risk_assessment.effective_tier} requires at least one "
                    "named reviewer sign-off (`--reviewer-signoff`) before G4 architecture approval.",
                    details={
                        "risk_tier": spec.risk_assessment.effective_tier,
                        "required_reviewers": spec.risk_assessment.required_reviewers,
                    },
                )

        validate_architecture_transition(decision.state, "approved")

        snapshot_hash = compute_decision_hash(decision)
        approval = Approval(
            approval_id=f"APR-G4-{decision.decision_id}-V{decision.artifact_version}",
            project_id=project.project_id,
            gate="G4",
            target_artifact_type="ArchitectureDecision",
            target_artifact_id=decision.decision_id,
            target_artifact_version=decision.artifact_version,
            decision="approved",
            actor=actor,
            rationale=rationale,
            evidence_refs=[decision.trace_id, *(reviewer_signoffs or [])],
            conditions=list(conditions or []),
            snapshot_hash=snapshot_hash,
        )
        history = list(decision.history)
        history.append(
            StateTransitionRecord(
                from_state=decision.state,
                to_state="approved",
                actor=actor,
                reason=rationale,
            )
        )
        approved_decision = decision.model_copy(
            update={
                "state": "approved",
                "approval": approval,
                "history": history,
                "updated_at": utc_now(),
            }
        )
        self.store.save_architecture_decision(approved_decision)

        # Advance project lifecycle cleanly to architecture_approved
        target_path: list[ProjectStatus] = []
        if project.status == "strategy_proposed":
            target_path = ["strategy_approved", "architecture_proposed", "architecture_approved"]
        elif project.status == "strategy_approved":
            target_path = ["architecture_proposed", "architecture_approved"]
        elif project.status == "architecture_proposed":
            target_path = ["architecture_approved"]

        new_status, proj_history = _advance_project_status(
            project, target_path, actor=actor, reason=f"Approved {decision_id}: {rationale}"
        )
        completed = list(project.completed_gates)
        if "G4" not in completed:
            completed.append("G4")
        pending = [g for g in project.pending_approvals if g != "G4"]

        updated_project = project.model_copy(
            update={
                "status": new_status,
                "current_gate": "G5",
                "completed_gates": completed,
                "pending_approvals": pending,
                "active_decision_id": approved_decision.decision_id,
                "next_action": "export_solution_blueprint",
                "history": proj_history,
            }
        )
        self.store.save_project(
            updated_project, expected_etag=expected_etag or project.revision_etag
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="architecture_approved",
                artifact_type="ArchitectureDecision",
                artifact_id=approved_decision.decision_id,
                artifact_version=approved_decision.artifact_version,
                details={
                    "approval_id": approval.approval_id,
                    "snapshot_hash": snapshot_hash,
                    "candidate_id": approved_decision.selected_candidate.candidate_id,
                    "reviewer_signoffs": reviewer_signoffs or [],
                },
            )
        )
        return approved_decision

    def reject(
        self,
        decision_id: str,
        *,
        actor: str,
        rationale: str,
        expected_etag: str | None = None,
    ) -> ArchitectureDecision:
        """Reject an `under_review` `ArchitectureDecision` with audit attribution."""
        if not rationale.strip():
            raise GateViolationError("Rejecting an architecture decision requires a rationale.")
        project = self.store.load_project()
        decision = self.store.load_architecture_decision(decision_id)
        validate_architecture_transition(decision.state, "rejected")

        approval = Approval(
            approval_id=f"REJ-G4-{decision.decision_id}-V{decision.artifact_version}",
            project_id=project.project_id,
            gate="G4",
            target_artifact_type="ArchitectureDecision",
            target_artifact_id=decision.decision_id,
            target_artifact_version=decision.artifact_version,
            decision="rejected",
            actor=actor,
            rationale=rationale,
            evidence_refs=[decision.trace_id],
        )
        history = list(decision.history)
        history.append(
            StateTransitionRecord(
                from_state=decision.state,
                to_state="rejected",
                actor=actor,
                reason=rationale,
            )
        )
        rejected = decision.model_copy(
            update={
                "state": "rejected",
                "approval": approval,
                "history": history,
                "updated_at": utc_now(),
            }
        )
        self.store.save_architecture_decision(rejected)

        if project.status == "architecture_proposed":
            new_status, proj_history = _advance_project_status(
                project, ["strategy_proposed"], actor=actor, reason=rationale
            )
            self.store.save_project(
                project.model_copy(
                    update={
                        "status": new_status,
                        "next_action": "revise_discovery_or_weights_and_re_recommend",
                        "history": proj_history,
                    }
                ),
                expected_etag=expected_etag or project.revision_etag,
            )

        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="architecture_rejected",
                artifact_type="ArchitectureDecision",
                artifact_id=rejected.decision_id,
                artifact_version=rejected.artifact_version,
                details={"rationale": rationale},
            )
        )
        return rejected

    def request_revision(
        self,
        decision_id: str,
        *,
        actor: str,
        reason: str,
        expected_etag: str | None = None,
    ) -> ArchitectureDecision:
        """Mark an `under_review` or `approved` decision as `revision_required`.

        If the current version is already `approved`, preserves the immutable approved
        file intact and creates version `v+1` in `revision_required` state.
        """
        if not reason.strip():
            raise GateViolationError("Requesting architecture revision requires a non-empty reason.")
        project = self.store.load_project()
        decision = self.store.load_architecture_decision(decision_id)
        validate_architecture_transition(decision.state, "revision_required")

        history = list(decision.history)
        history.append(
            StateTransitionRecord(
                from_state=decision.state,
                to_state="revision_required",
                actor=actor,
                reason=reason,
            )
        )
        next_version = (
            decision.artifact_version + 1
            if decision.state == "approved"
            else decision.artifact_version
        )
        revised = decision.model_copy(
            update={
                "artifact_version": next_version,
                "state": "revision_required",
                "approval": None,
                "history": history,
                "updated_at": utc_now(),
            }
        )
        self.store.save_architecture_decision(revised)

        if project.status == "architecture_approved":
            new_status, proj_history = _advance_project_status(
                project, ["architecture_proposed"], actor=actor, reason=reason
            )
            self.store.save_project(
                project.model_copy(
                    update={
                        "status": new_status,
                        "next_action": "revise_and_resubmit_architecture",
                        "history": proj_history,
                    }
                ),
                expected_etag=expected_etag or project.revision_etag,
            )

        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="architecture_revision_requested",
                artifact_type="ArchitectureDecision",
                artifact_id=revised.decision_id,
                artifact_version=revised.artifact_version,
                details={"reason": reason, "new_version": next_version},
            )
        )
        return revised
