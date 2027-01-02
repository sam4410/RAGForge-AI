"""Thin FastAPI REST API + bundled static Next.js Web Form UI server for RAGForge AI (ADR-002, RF-010B)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ragforge import PRODUCT_NAME, __version__
from ragforge.api.schemas import (
    ApproveDecisionRequest,
    ApproveG1Request,
    ApproveSpecsRequest,
    AssignSectionRequest,
    CancelExecutionRequest,
    CompilePlanRequest,
    ConfirmAnswerRequest,
    EvalCheckRequest,
    ExecuteSpecRequest,
    ExportBlueprintRequest,
    IngestBriefRequest,
    ProjectInitRequest,
    PromoteVariantRequest,
    RecommendRequest,
    RecordAnswerRequest,
    RejectDecisionRequest,
    ReopenG1Request,
    ResolveContradictionRequest,
    ResolveOpenQuestionRequest,
    ReviewDecisionRequest,
    ReviewExecutionRequest,
    ReviseDecisionRequest,
    RiskAssessRequest,
    RiskOverrideRequest,
    RunSweepRequest,
    SeedDatasetRequest,
    VerifyExecutionRequest,
)
from ragforge.blueprint import BlueprintService, render_blueprint_markdown
from ragforge.catalog import ProviderRegistry, StrategyCatalog
from ragforge.config import RAGForgeConfig, load_config
from ragforge.decision import DecisionService
from ragforge.discover.clarification import (
    ClarificationModelPort,
    DeterministicFakeClarificationAdapter,
)
from ragforge.discover.service import DiscoveryService
from ragforge.domain import QuestionnaireSection
from ragforge.errors import (
    ApprovalRequiredError,
    ConcurrencyConflictError,
    ConfigurationError,
    GateViolationError,
    ImmutableArtifactError,
    RAGForgeError,
    SchemaValidationError,
    StateTransitionError,
)
from ragforge.execution import ExecutionPlanningService, ExecutionRunnerService
from ragforge.experiments import ExperimentService, default_sweep_variants
from ragforge.governance.approvals import ArchitectureApprovalService
from ragforge.governance.impact import analyze_spec_change
from ragforge.infrastructure.file_store import FileProjectStore
from ragforge.infrastructure.llm_clarification import build_clarification_adapter

DEFAULT_STATIC_DIR = Path(__file__).resolve().parent / "static"


def _status_code_for_error(exc: RAGForgeError) -> int:
    if isinstance(exc, (SchemaValidationError, ConfigurationError)):
        return 422
    if isinstance(
        exc,
        (
            ApprovalRequiredError,
            GateViolationError,
            StateTransitionError,
            ConcurrencyConflictError,
            ImmutableArtifactError,
        ),
    ):
        return 409
    return 400


def create_app(
    workspace_root: Path | None = None,
    *,
    config: RAGForgeConfig | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    """Create a FastAPI app wrapping RAGForge AI's deterministic workflow services."""
    cfg = config or load_config()
    resolved_workspace = (workspace_root or Path(".")).resolve()
    resolved_static = (static_dir or DEFAULT_STATIC_DIR).resolve()

    app = FastAPI(
        title=f"{PRODUCT_NAME} API",
        version=__version__,
        description="Thin REST control plane over RAGForge AI deterministic discovery, risk, decision, and blueprint services.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @app.exception_handler(RAGForgeError)
    async def _handle_ragforge_error(_request: Request, exc: RAGForgeError) -> JSONResponse:
        return JSONResponse(
            status_code=_status_code_for_error(exc),
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    def _store() -> FileProjectStore:
        return FileProjectStore(resolved_workspace, state_dir_name=str(cfg.workspace_dir))

    def _discovery() -> DiscoveryService:
        return DiscoveryService(_store())

    def _decision() -> DecisionService:
        return DecisionService(_store())

    def _approvals() -> ArchitectureApprovalService:
        return ArchitectureApprovalService(_store())

    def _blueprints() -> BlueprintService:
        return BlueprintService(_store(), resolved_workspace)

    # ── Health & Workspace State ────────────────────────────────────────────
    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        store = _store()
        return {
            "status": "ok",
            "product": PRODUCT_NAME,
            "version": __version__,
            "workspace_path": str(resolved_workspace),
            "initialized": store.exists(),
            "static_ui_bundled": (resolved_static / "index.html").exists(),
            "config": cfg.safe_summary(),
        }

    @app.post("/api/v1/projects/init")
    def init_project(payload: ProjectInitRequest) -> dict[str, Any]:
        project = _discovery().init_project(
            project_id=payload.project_id,
            name=payload.name,
            owner=payload.owner,
            description=payload.description,
            engagement_mode=payload.engagement_mode,
        )
        return project.model_dump(mode="json")

    @app.get("/api/v1/project")
    def get_project_overview() -> dict[str, Any]:
        store = _store()
        if not store.exists():
            return {"initialized": False, "project": None}

        project = store.load_project()
        disc = _discovery()
        resume = disc.resume_summary()
        g1_report = disc.evaluate_g1()
        draft = store.load_discovery_draft()

        active_decision = (
            store.load_architecture_decision(project.active_decision_id).model_dump(mode="json")
            if project.active_decision_id
            else None
        )
        active_trace = None
        if project.active_decision_id:
            dec_obj = store.load_architecture_decision(project.active_decision_id)
            try:
                active_trace = store.load_decision_trace(dec_obj.trace_id).model_dump(mode="json")
            except RAGForgeError:
                active_trace = None

        active_blueprint = (
            store.load_blueprint(project.active_blueprint_id).model_dump(mode="json")
            if project.active_blueprint_id
            else None
        )

        return {
            "initialized": True,
            "project": project.model_dump(mode="json"),
            "resume": resume.model_dump(mode="json"),
            "g1_report": g1_report.model_dump(mode="json"),
            "risk_assessment": (
                draft.specification.risk_assessment.model_dump(mode="json")
                if draft and draft.specification.risk_assessment
                else None
            ),
            "section_owners": draft.specification.section_owners if draft else {},
            "contradictions": (
                [c.model_dump(mode="json") for c in draft.specification.contradictions]
                if draft
                else []
            ),
            "open_questions": (
                [q.model_dump(mode="json") for q in draft.specification.unresolved_questions]
                if draft
                else []
            ),
            "active_decision": active_decision,
            "active_trace": active_trace,
            "active_blueprint": active_blueprint,
            "snapshots": store.list_use_case_snapshots(),
            "decisions": store.list_architecture_decisions(),
            "blueprints": store.list_blueprints(),
        }

    # ── Discovery Wizard & Brief-First AI Clarification ─────────────────────
    @app.get("/api/v1/discover/questions")
    def list_discover_questions(
        core_only: Annotated[bool, Query()] = False,
        section: Annotated[QuestionnaireSection | None, Query()] = None,
        unanswered_only: Annotated[bool, Query()] = False,
    ) -> dict[str, Any]:
        store = _store()
        disc = _discovery()
        questions = disc.list_questions(
            core_only=core_only, section=section, unanswered_only=unanswered_only
        )
        draft = store.load_discovery_draft()
        answers = (
            {qid: rec.model_dump(mode="json") for qid, rec in draft.answers.items()}
            if draft
            else {}
        )
        resume = disc.resume_summary()
        return {
            "questions": [q.model_dump(mode="json") for q in questions],
            "answers": answers,
            "progress": resume.progress.model_dump(mode="json"),
            "revision_etag": resume.revision_etag,
        }

    @app.post("/api/v1/discover/answers")
    def record_discover_answer(payload: RecordAnswerRequest) -> dict[str, Any]:
        result = _discovery().record_answer(
            payload.question_id,
            payload.value,
            actor=payload.actor,
            status=payload.status,
            expected_etag=payload.expected_etag,
        )
        return result.model_dump(mode="json")

    @app.post("/api/v1/discover/brief")
    def ingest_brief(payload: IngestBriefRequest) -> dict[str, Any]:
        adapter: ClarificationModelPort
        if payload.use_offline_fake or cfg.llm_provider == "none":
            adapter = DeterministicFakeClarificationAdapter()
        else:
            adapter = build_clarification_adapter(cfg)
        result = _discovery().ingest_brief(
            payload.brief_text, adapter=adapter, actor=payload.actor
        )
        return result.model_dump(mode="json")

    @app.post("/api/v1/discover/confirm")
    def confirm_assumed(payload: ConfirmAnswerRequest) -> dict[str, Any]:
        result = _discovery().confirm_assumed_answer(payload.question_id, actor=payload.actor)
        return result.model_dump(mode="json")

    @app.post("/api/v1/discover/assign-section")
    def assign_section(payload: AssignSectionRequest) -> dict[str, Any]:
        owners = _discovery().assign_section_owner(
            payload.section, payload.assignee, actor=payload.actor
        )
        return {"section_owners": owners}

    # ── Risk Assessment & G1 Gate ───────────────────────────────────────────
    @app.post("/api/v1/risk/assess")
    def assess_risk(payload: RiskAssessRequest) -> dict[str, Any]:
        assessment = _discovery().assess_risk(
            actor=payload.actor, review_owner=payload.review_owner
        )
        return assessment.model_dump(mode="json")

    @app.post("/api/v1/risk/override")
    def override_risk(payload: RiskOverrideRequest) -> dict[str, Any]:
        assessment = _discovery().override_risk(
            to_tier=payload.to_tier,
            actor=payload.actor,
            approved_by=payload.approved_by,
            rationale=payload.rationale,
            review_owner=payload.review_owner,
        )
        return assessment.model_dump(mode="json")

    @app.get("/api/v1/gate/g1")
    def evaluate_g1() -> dict[str, Any]:
        return _discovery().evaluate_g1().model_dump(mode="json")

    @app.post("/api/v1/gate/contradictions/{contradiction_id}/resolve")
    def resolve_contradiction(
        contradiction_id: str, payload: ResolveContradictionRequest
    ) -> dict[str, Any]:
        rec = _discovery().resolve_contradiction(
            contradiction_id,
            resolution_note=payload.resolution_note,
            resolved_by=payload.resolved_by,
        )
        return rec.model_dump(mode="json")

    @app.post("/api/v1/gate/open-questions/{question_id}/resolve")
    def resolve_open_question(
        question_id: str, payload: ResolveOpenQuestionRequest
    ) -> dict[str, Any]:
        rec = _discovery().resolve_open_question(
            question_id,
            answer=payload.answer,
            answered_by=payload.answered_by,
        )
        return rec.model_dump(mode="json")

    @app.post("/api/v1/gate/g1/approve")
    def approve_g1(payload: ApproveG1Request) -> dict[str, Any]:
        spec, snapshot_path = _discovery().approve_g1(
            actor=payload.actor, rationale=payload.rationale
        )
        return {
            "specification": spec.model_dump(mode="json"),
            "snapshot_path": snapshot_path,
        }

    @app.post("/api/v1/gate/g1/reopen")
    def reopen_g1(payload: ReopenG1Request) -> dict[str, Any]:
        spec = _discovery().reopen_for_revision(actor=payload.actor, reason=payload.reason)
        return spec.model_dump(mode="json")

    @app.get("/api/v1/gate/impact")
    def gate_impact(
        from_version: Annotated[int, Query(ge=1)] = 1,
        to_version: Annotated[int | None, Query(ge=1)] = None,
    ) -> dict[str, Any]:
        store = _store()
        project = store.load_project()
        baseline = store.load_use_case_snapshot(from_version)
        if to_version is not None:
            target = store.load_use_case_snapshot(to_version)
        else:
            draft = store.load_discovery_draft()
            if draft is None:
                raise SchemaValidationError("No active discovery draft found; specify to_version.")
            target = draft.specification
        active_dec = (
            store.load_architecture_decision(project.active_decision_id)
            if project.active_decision_id
            else None
        )
        active_bp = (
            store.load_blueprint(project.active_blueprint_id)
            if project.active_blueprint_id
            else None
        )
        report = analyze_spec_change(
            baseline, target, active_decision=active_dec, active_blueprint=active_bp
        )
        return report.model_dump(mode="json")

    # ── Decision Engine & G4 Approvals ──────────────────────────────────────
    @app.post("/api/v1/decision/recommend")
    def decision_recommend(payload: RecommendRequest) -> dict[str, Any]:
        trace, decision = _decision().recommend(
            actor=payload.actor,
            provisional=payload.provisional,
            weights=payload.weights,
            expected_etag=payload.expected_etag,
        )
        return {
            "decision_trace": trace.model_dump(mode="json"),
            "architecture_decision": decision.model_dump(mode="json"),
        }

    @app.get("/api/v1/decision/{decision_id}")
    def get_decision(decision_id: str) -> dict[str, Any]:
        store = _store()
        decision = store.load_architecture_decision(decision_id)
        trace = store.load_decision_trace(decision.trace_id)
        return {
            "decision_trace": trace.model_dump(mode="json"),
            "architecture_decision": decision.model_dump(mode="json"),
        }

    @app.post("/api/v1/decision/{decision_id}/review")
    def submit_decision_review(
        decision_id: str, payload: ReviewDecisionRequest
    ) -> dict[str, Any]:
        updated = _approvals().submit_for_review(
            decision_id, actor=payload.actor, note=payload.note
        )
        return updated.model_dump(mode="json")

    @app.post("/api/v1/decision/{decision_id}/approve")
    def approve_decision(decision_id: str, payload: ApproveDecisionRequest) -> dict[str, Any]:
        approved = _approvals().approve(
            decision_id,
            actor=payload.actor,
            rationale=payload.rationale,
            conditions=payload.conditions,
            reviewer_signoffs=payload.reviewer_signoffs,
        )
        return approved.model_dump(mode="json")

    @app.post("/api/v1/decision/{decision_id}/reject")
    def reject_decision(decision_id: str, payload: RejectDecisionRequest) -> dict[str, Any]:
        rejected = _approvals().reject(
            decision_id, actor=payload.actor, rationale=payload.rationale
        )
        return rejected.model_dump(mode="json")

    @app.post("/api/v1/decision/{decision_id}/revise")
    def revise_decision(decision_id: str, payload: ReviseDecisionRequest) -> dict[str, Any]:
        revised = _approvals().request_revision(
            decision_id, actor=payload.actor, reason=payload.reason
        )
        return revised.model_dump(mode="json")

    # ── Blueprint Export & Catalogs ─────────────────────────────────────────
    @app.post("/api/v1/blueprint/export")
    def export_blueprint(payload: ExportBlueprintRequest) -> dict[str, Any]:
        blueprint, export_res = _blueprints().export(
            actor=payload.actor, decision_id=payload.decision_id
        )
        store = _store()
        spec = store.load_use_case_snapshot(blueprint.use_case_snapshot_version)
        decision = store.load_architecture_decision(
            blueprint.decision_id, version=blueprint.decision_version
        )
        trace = store.load_decision_trace(decision.trace_id)
        markdown = render_blueprint_markdown(blueprint, spec, trace, decision)
        return {
            "blueprint": blueprint.model_dump(mode="json"),
            "export": export_res.model_dump(mode="json"),
            "markdown": markdown,
        }

    @app.get("/api/v1/blueprint/{blueprint_id}")
    def get_blueprint(blueprint_id: str) -> dict[str, Any]:
        store = _store()
        blueprint = store.load_blueprint(blueprint_id)
        spec = store.load_use_case_snapshot(blueprint.use_case_snapshot_version)
        decision = store.load_architecture_decision(
            blueprint.decision_id, version=blueprint.decision_version
        )
        trace = store.load_decision_trace(decision.trace_id)
        markdown = render_blueprint_markdown(blueprint, spec, trace, decision)
        return {
            "blueprint": blueprint.model_dump(mode="json"),
            "markdown": markdown,
        }

    @app.get("/api/v1/catalog/strategies")
    def list_strategies() -> dict[str, Any]:
        cat = StrategyCatalog.load_default()
        return {
            "catalog_version": cat.version,
            "strategies": [s.model_dump(mode="json") for s in cat.all_strategies],
        }

    @app.get("/api/v1/catalog/providers")
    def list_providers() -> dict[str, Any]:
        reg = ProviderRegistry.load_default()
        return {
            "registry_version": reg.version,
            "handbook_baseline": reg.handbook_baseline,
            "providers": [p.model_dump(mode="json") for p in reg.all_providers],
        }

    # ── Phase 2: Embedded SpecForge CSEP Execution Control Plane (RF-014) ───
    def _planner() -> ExecutionPlanningService:
        return ExecutionPlanningService(_store(), resolved_workspace)

    def _runner() -> ExecutionRunnerService:
        return ExecutionRunnerService(_store(), resolved_workspace)

    @app.get("/api/v1/execution/status")
    def execution_status() -> dict[str, Any]:
        planner = _planner()
        runner = _runner()
        rag_cfg_path = planner.csep_root / "rag_config.yaml"
        rag_cfg_yaml = (
            rag_cfg_path.read_text(encoding="utf-8") if rag_cfg_path.exists() else None
        )
        try:
            info = planner.kernel.kernel_info(planner.csep_root)
            kernel_info = info.model_dump(mode="json")
        except ConfigurationError as exc:
            return {
                "compiled": False,
                "kernel_available": False,
                "kernel_error": exc.message,
                "kernel": None,
                "plan": None,
                "active_scope": None,
                "rag_config_path": str(rag_cfg_path) if rag_cfg_path.exists() else None,
                "rag_config_yaml": rag_cfg_yaml,
            }

        try:
            plan = planner.status()
            scope = runner.active_scope()
        except SchemaValidationError:
            return {
                "compiled": False,
                "kernel_available": True,
                "kernel_error": None,
                "kernel": kernel_info,
                "plan": None,
                "active_scope": None,
                "rag_config_path": str(rag_cfg_path) if rag_cfg_path.exists() else None,
                "rag_config_yaml": rag_cfg_yaml,
            }

        return {
            "compiled": True,
            "kernel_available": True,
            "kernel_error": None,
            "kernel": kernel_info,
            "plan": plan.model_dump(mode="json"),
            "active_scope": scope.model_dump(mode="json") if scope else None,
            "rag_config_path": str(rag_cfg_path) if rag_cfg_path.exists() else None,
            "rag_config_yaml": rag_cfg_yaml,
        }

    @app.post("/api/v1/execution/compile")
    def execution_compile(payload: CompilePlanRequest) -> dict[str, Any]:
        compiled = _planner().compile_plan(
            actor=payload.actor,
            blueprint_id=payload.blueprint_id,
            force=payload.force,
        )
        return compiled.model_dump(mode="json")

    @app.post("/api/v1/execution/approve")
    def execution_approve_specs(payload: ApproveSpecsRequest) -> dict[str, Any]:
        transitions = _planner().approve_specs(
            payload.spec_ids, actor=payload.actor, note=payload.note
        )
        plan = _planner().status()
        return {
            "transitions": transitions,
            "plan": plan.model_dump(mode="json"),
        }

    @app.get("/api/v1/execution/specs/{spec_id}/context")
    def execution_spec_context(spec_id: str) -> dict[str, Any]:
        return _runner().get_spec_context(spec_id).model_dump(mode="json")

    @app.post("/api/v1/execution/execute")
    def execution_run_spec(payload: ExecuteSpecRequest) -> dict[str, Any]:
        result = _runner().execute(
            payload.spec_id,
            agent=payload.agent,
            actor=payload.actor,
            allow_dirty=payload.allow_dirty,
            retry=payload.retry,
            dry_run=payload.dry_run,
        )
        return result.model_dump(mode="json")

    @app.post("/api/v1/execution/verify")
    def execution_verify(payload: VerifyExecutionRequest) -> dict[str, Any]:
        outcome = _runner().verify(
            actor=payload.actor, unverified_gaps=payload.unverified_gaps
        )
        return outcome.model_dump(mode="json")

    @app.post("/api/v1/execution/specs/{spec_id}/review")
    def execution_review(spec_id: str, payload: ReviewExecutionRequest) -> dict[str, Any]:
        outcome = _runner().review(
            spec_id,
            approve=payload.approve,
            reviewer=payload.reviewer,
            notes=payload.notes,
            accept_findings=payload.accept_findings,
        )
        return outcome.model_dump(mode="json")

    @app.post("/api/v1/execution/cancel")
    def execution_cancel(payload: CancelExecutionRequest) -> dict[str, Any]:
        msg = _runner().cancel(
            actor=payload.actor, reason=payload.reason, discard=payload.discard
        )
        return {"message": msg}

    # ── Phase 2 Loop B: Empirical RAG Experiment Lab & G9/G10 Gates (RF-015) ─
    def _experiments() -> ExperimentService:
        return ExperimentService(_store(), resolved_workspace)

    @app.get("/api/v1/experiments/overview")
    def experiments_overview() -> dict[str, Any]:
        svc = _experiments()
        g9 = svc.load_latest_gate_report("G9")
        g10 = svc.load_latest_gate_report("G10")
        rag_cfg_yaml = (
            svc.rag_config_path.read_text(encoding="utf-8")
            if svc.rag_config_path.exists()
            else None
        )
        return {
            "datasets": [d.model_dump(mode="json") for d in svc.list_datasets()],
            "experiments": [e.model_dump(mode="json") for e in svc.list_experiments()],
            "default_variants": [v.model_dump(mode="json") for v in default_sweep_variants()],
            "latest_g9": g9.model_dump(mode="json") if g9 else None,
            "latest_g10": g10.model_dump(mode="json") if g10 else None,
            "rag_config_path": str(svc.rag_config_path) if svc.rag_config_path.exists() else None,
            "rag_config_yaml": rag_cfg_yaml,
        }

    @app.post("/api/v1/experiments/datasets/seed")
    def experiments_seed_dataset(payload: SeedDatasetRequest) -> dict[str, Any]:
        ds = _experiments().seed_starter_dataset(
            dataset_id=payload.dataset_id, actor=payload.actor
        )
        return ds.model_dump(mode="json")

    @app.post("/api/v1/experiments/sweep")
    def experiments_run_sweep(payload: RunSweepRequest) -> dict[str, Any]:
        exp = _experiments().run_sweep(
            dataset_id=payload.dataset_id,
            variants=payload.variants,
            actor=payload.actor,
            blueprint_id=payload.blueprint_id,
        )
        return exp.model_dump(mode="json")

    @app.post("/api/v1/experiments/{experiment_id}/promote")
    def experiments_promote(
        experiment_id: str, payload: PromoteVariantRequest
    ) -> dict[str, Any]:
        updated, cfg_path = _experiments().promote_variant(
            experiment_id, payload.run_id, actor=payload.actor
        )
        return {
            "experiment": updated.model_dump(mode="json"),
            "rag_config_path": cfg_path,
        }

    @app.post("/api/v1/eval/check")
    def eval_check_gate(payload: EvalCheckRequest) -> dict[str, Any]:
        report = _experiments().check_gate(
            payload.gate,
            experiment_id=payload.experiment_id,
            run_id=payload.run_id,
            signoff_actor=payload.signoff_actor,
            signoff_rationale=payload.signoff_rationale,
        )
        return report.model_dump(mode="json")

    # ── Bundled Static Next.js Export (Zero-Node `ragforge ui`) ─────────────
    index_html = resolved_static / "index.html"
    if index_html.exists():
        next_assets = resolved_static / "_next"
        if next_assets.exists():
            app.mount("/_next", StaticFiles(directory=str(next_assets)), name="next_assets")

        @app.get("/", include_in_schema=False)
        def serve_index() -> FileResponse:
            return FileResponse(index_html)

    return app
