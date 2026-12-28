"""Application service orchestrating deterministic candidate generation, scoring, and ADR persistence (RF-009)."""

from __future__ import annotations

from ragforge.catalog import ProviderRegistry, StrategyCatalog
from ragforge.decision.candidates import CandidateGenerationResult, CandidateGenerator
from ragforge.decision.constraints import ConstraintEngine, NormalizedRequirements
from ragforge.decision.scoring import ScoringEngine, ScoringWeights
from ragforge.domain import (
    ArchitectureDecision,
    DecisionTrace,
    Project,
    StateTransitionRecord,
    UseCaseSpecification,
    validate_project_transition,
)
from ragforge.errors import ApprovalRequiredError, SchemaValidationError
from ragforge.governance.store import AuditEvent, ProjectStore


class DecisionService:
    """Orchestrates deterministic architecture decision runs bound to `.ragforge/` state."""

    def __init__(
        self,
        store: ProjectStore,
        *,
        catalog: StrategyCatalog | None = None,
        registry: ProviderRegistry | None = None,
        constraint_engine: ConstraintEngine | None = None,
    ) -> None:
        self.store = store
        self.catalog = catalog or StrategyCatalog.load_default()
        self.registry = registry or ProviderRegistry.load_default()
        self.constraint_engine = constraint_engine or ConstraintEngine()
        self.candidate_generator = CandidateGenerator(
            catalog=self.catalog,
            registry=self.registry,
            constraint_engine=self.constraint_engine,
        )
        self.scoring_engine = ScoringEngine(catalog=self.catalog, registry=self.registry)

    def _load_target_spec(self, project: Project, *, provisional: bool) -> UseCaseSpecification:
        if not provisional:
            if project.active_use_case_version is None:
                raise ApprovalRequiredError(
                    "No approved G1 UseCaseSpecification snapshot exists yet. "
                    "Complete G1 approval first or pass provisional=True for an unapproved triage draft.",
                    details={"project_id": project.project_id, "status": project.status},
                )
            return self.store.load_use_case_snapshot(project.active_use_case_version)

        draft = self.store.load_discovery_draft()
        if draft is not None:
            return draft.specification
        if project.active_use_case_version is not None:
            return self.store.load_use_case_snapshot(project.active_use_case_version)
        raise SchemaValidationError(
            "No discovery draft or approved use-case snapshot found in workspace."
        )

    def normalize_and_generate(
        self, *, provisional: bool = False
    ) -> tuple[Project, NormalizedRequirements, CandidateGenerationResult]:
        """Load spec, normalize hard/soft requirements, and generate filtered archetypes."""
        project = self.store.load_project()
        spec = self._load_target_spec(project, provisional=provisional)
        reqs = self.constraint_engine.normalize(spec, allow_provisional=provisional)
        generation = self.candidate_generator.generate(reqs)
        return project, reqs, generation

    def generate_candidates(self, *, provisional: bool = False) -> CandidateGenerationResult:
        """Return deterministic filtered architecture candidates for the workspace."""
        _, _, generation = self.normalize_and_generate(provisional=provisional)
        return generation

    def recommend(
        self,
        *,
        actor: str = "owner",
        provisional: bool = False,
        weights: ScoringWeights | None = None,
        expected_etag: str | None = None,
    ) -> tuple[DecisionTrace, ArchitectureDecision]:
        """Score viable candidates and emit `DecisionTrace` + proposed `ADR-RAG`.

        When `provisional=False`, requires an approved G1 baseline, persists both artifacts
        to `.ragforge/decisions/`, advances `Project.status` cleanly, and writes an audit event.
        When `provisional=True`, returns watermarked triage artifacts WITHOUT mutating
        persisted project governance state.
        """
        project, reqs, generation = self.normalize_and_generate(provisional=provisional)
        existing_decisions = self.store.list_architecture_decisions()
        next_number = len(existing_decisions) + 1

        trace, decision = self.scoring_engine.score_and_recommend(
            generation,
            reqs,
            weights=weights,
            project=project,
            decision_number=next_number,
        )

        if provisional:
            return trace, decision

        # Persist immutable DecisionTrace and proposed ArchitectureDecision
        trace_path = self.store.save_decision_trace(trace)
        decision_path = self.store.save_architecture_decision(decision)

        history = list(project.history)
        target_status = project.status
        if project.status in ("discovery_approved", "data_assessment_approved"):
            validate_project_transition(project.status, "strategy_proposed")
            history.append(
                StateTransitionRecord(
                    from_state=project.status,
                    to_state="strategy_proposed",
                    actor=actor,
                    reason=f"Proposed architecture decision {decision.decision_id} ({decision.selected_candidate.candidate_id}).",
                )
            )
            target_status = "strategy_proposed"

        pending = list(project.pending_approvals)
        if "G4" not in pending:
            pending.append("G4")

        updated_project = project.model_copy(
            update={
                "status": target_status,
                "current_gate": "G4" if project.current_gate in ("G1", "G2", "G3", "G4") else project.current_gate,
                "active_decision_id": decision.decision_id,
                "pending_approvals": pending,
                "next_action": "review_and_approve_architecture",
                "history": history,
            }
        )
        self.store.save_project(updated_project, expected_etag=expected_etag or project.revision_etag)
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="architecture_recommended",
                artifact_type="ArchitectureDecision",
                artifact_id=decision.decision_id,
                artifact_version=decision.artifact_version,
                details={
                    "trace_id": trace.trace_id,
                    "recommended_candidate_id": trace.recommended_candidate_id,
                    "confidence": trace.confidence,
                    "trace_path": trace_path,
                    "decision_path": decision_path,
                },
            )
        )
        return trace, decision
