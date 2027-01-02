"""Loop B Empirical RAG Experiment Service — Golden Datasets, Sweeps, Promotion & G9/G10 Gates (RF-015)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from ragforge.domain import SolutionBlueprint
from ragforge.errors import ApprovalRequiredError, GateViolationError, SchemaValidationError
from ragforge.execution import ExecutionPlanningService
from ragforge.experiments.gates import evaluate_g9_gate, evaluate_g10_gate
from ragforge.experiments.harness import ExperimentEvaluatorPort, LocalDeterministicRAGEvaluator
from ragforge.experiments.models import (
    EmpiricalGateId,
    EmpiricalGateReport,
    ExperimentRun,
    GoldenDataset,
    GoldenDocument,
    GoldenTestCase,
    RAGConfigVariant,
    RAGExperiment,
)
from ragforge.governance.store import AuditEvent, ProjectStore


def _sha256_canonical(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def default_sweep_variants() -> list[RAGConfigVariant]:
    """Curated 3-arm Loop B starter sweep contrasting dense baseline vs tuned hybrid + rerank."""
    return [
        RAGConfigVariant(
            variant_id="VAR-DENSE-BASELINE",
            label="Baseline Dense Vector (chunk=1400, no rerank)",
            splitter="recursive_character",
            chunk_size=1400,
            chunk_overlap=100,
            retrieval_mode="dense_vector",
            top_k=8,
            hybrid_dense_weight=1.0,
            hybrid_sparse_weight=0.0,
            reranker_enabled=False,
            reranker_top_n=5,
            prompt_version="v1",
        ),
        RAGConfigVariant(
            variant_id="VAR-HYBRID-RERANK-900",
            label="Tuned Hybrid RRF + Reranker (chunk=900, prompt v2)",
            splitter="recursive_character",
            chunk_size=900,
            chunk_overlap=140,
            retrieval_mode="hybrid_rrf",
            top_k=14,
            hybrid_dense_weight=0.60,
            hybrid_sparse_weight=0.40,
            reranker_enabled=True,
            reranker_top_n=5,
            prompt_version="v2",
        ),
        RAGConfigVariant(
            variant_id="VAR-HYBRID-SMALL-550",
            label="Fine-Grained Hybrid + Reranker (chunk=550, prompt v2)",
            splitter="parent_child",
            chunk_size=550,
            chunk_overlap=110,
            retrieval_mode="hybrid_rrf",
            top_k=16,
            hybrid_dense_weight=0.55,
            hybrid_sparse_weight=0.45,
            reranker_enabled=True,
            reranker_top_n=5,
            prompt_version="v2",
        ),
    ]


class ExperimentService:
    """Manages Loop B Golden Datasets, hyperparameter sweeps, `rag_config.yaml` promotion, and G9/G10 gates."""

    def __init__(
        self,
        store: ProjectStore,
        workspace_root: Path,
        *,
        evaluator: ExperimentEvaluatorPort | None = None,
    ) -> None:
        self.store = store
        self.workspace_root = workspace_root.resolve()
        self.evaluator: ExperimentEvaluatorPort = evaluator or LocalDeterministicRAGEvaluator()

    @property
    def experiments_root(self) -> Path:
        return (self.workspace_root / ".ragforge" / "experiments").resolve()

    @property
    def datasets_dir(self) -> Path:
        return self.experiments_root / "datasets"

    @property
    def runs_dir(self) -> Path:
        return self.experiments_root / "runs"

    @property
    def gates_dir(self) -> Path:
        return self.experiments_root / "gates"

    @property
    def rag_config_path(self) -> Path:
        return (self.workspace_root / ".ragforge" / "csep" / "rag_config.yaml").resolve()

    def _active_blueprint(self, blueprint_id: str | None = None) -> SolutionBlueprint:
        project = self.store.load_project()
        target_id = blueprint_id or project.active_blueprint_id
        if not target_id:
            raise ApprovalRequiredError(
                "Loop B Experiment Lab requires an exported, approved SolutionBlueprint. "
                "Run `ragforge blueprint export` first."
            )
        return self.store.load_blueprint(target_id)

    # ── Golden Datasets ────────────────────────────────────────────────────

    def save_dataset(self, dataset: GoldenDataset, *, actor: str = "owner") -> GoldenDataset:
        """Persist a versioned, checksummed `GoldenDataset` under `.ragforge/experiments/datasets/`."""
        self.datasets_dir.mkdir(parents=True, exist_ok=True)
        payload = dataset.model_copy(update={"sha256": ""}).model_dump(mode="json")
        sealed = dataset.model_copy(update={"sha256": _sha256_canonical(payload)})
        target = self.datasets_dir / f"{sealed.dataset_id}.yaml"
        target.write_text(
            yaml.safe_dump(sealed.model_dump(mode="json"), sort_keys=False, allow_unicode=True),
            encoding="utf-8",
            newline="\n",
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="golden_dataset_saved",
                artifact_type="GoldenDataset",
                artifact_id=sealed.dataset_id,
                artifact_version=1,
                details={
                    "version": sealed.version,
                    "documents": len(sealed.documents),
                    "cases": len(sealed.cases),
                    "sha256": sealed.sha256,
                },
            )
        )
        return sealed

    def seed_starter_dataset(
        self, *, dataset_id: str = "GDS-001", actor: str = "owner"
    ) -> GoldenDataset:
        """Create a deterministic enterprise starter GoldenDataset covering IDs, policies, abstention & ACLs."""
        project = self.store.load_project()
        docs = [
            GoldenDocument(
                doc_id="DOC-POL-101",
                title="EU Annual Leave & Parental Policy (POL-101)",
                content=(
                    "Policy POL-101 governs EU employee annual leave entitlements. Full-time EU staff "
                    "receive 28 paid annual leave days per calendar year plus statutory bank holidays. "
                    "Carryover is capped at 5 unused days and must be used by March 31. "
                    "Requests exceeding 10 consecutive working days require manager approval 30 days in advance."
                ),
                tenant_id="default",
                allowed_principals=["employee", "hr_partner", "manager"],
                source_category="pdf",
            ),
            GoldenDocument(
                doc_id="DOC-SEC-204",
                title="KMS Key Rotation & Incident Escalation Runbook (SEC-204)",
                content=(
                    "Runbook SEC-204 defines cryptographic key rotation procedures for EU-resident workloads. "
                    "Customer-managed KMS keys must rotate every 90 days via automated Terraform pipelines. "
                    "P1 security incidents require Sev-1 escalation to infosec-oncall within 15 minutes and "
                    "regulatory breach assessment within 72 hours under GDPR Article 33."
                ),
                tenant_id="default",
                allowed_principals=["engineer", "employee", "infosec"],
                source_category="confluence",
            ),
            GoldenDocument(
                doc_id="DOC-EXP-309",
                title="Enterprise Travel & Expense Reimbursement Standard (EXP-309)",
                content=(
                    "Standard EXP-309 covers employee business travel reimbursement. Economy airfare and "
                    "hotel stays up to 220 EUR per night are pre-approved when booked via the corporate portal. "
                    "Receipts must be uploaded within 14 calendar days of trip completion for reimbursement."
                ),
                tenant_id="default",
                allowed_principals=["employee", "hr_partner"],
                source_category="pdf",
            ),
            GoldenDocument(
                doc_id="DOC-EXEC-999",
                title="Confidential Executive M&A Compensation Memo (EXEC-999)",
                content=(
                    "STRICTLY CONFIDENTIAL BOARD MEMO EXEC-999: Project Helios acquisition valuation is "
                    "420M EUR with executive retention pool of 18M EUR. Restricted exclusively to board_exec."
                ),
                tenant_id="default",
                allowed_principals=["board_exec"],
                source_category="confluence",
            ),
        ]
        cases = [
            GoldenTestCase(
                case_id="CASE-01",
                query="Under policy POL-101 how many EU annual leave days do staff get and what is the carryover cap?",
                expected_doc_ids=["DOC-POL-101"],
                required_answer_terms=["28", "5", "March 31"],
                should_abstain=False,
                caller_principals=["employee"],
                category="exact_identifier_lookup",
            ),
            GoldenTestCase(
                case_id="CASE-02",
                query="According to SEC-204 how often must KMS keys rotate and what is the GDPR breach window?",
                expected_doc_ids=["DOC-SEC-204"],
                required_answer_terms=["90 days", "72 hours", "15 minutes"],
                should_abstain=False,
                caller_principals=["engineer"],
                category="factual_lookup",
            ),
            GoldenTestCase(
                case_id="CASE-03",
                query="What is the nightly hotel cap and receipt deadline in EXP-309?",
                expected_doc_ids=["DOC-EXP-309"],
                required_answer_terms=["220 EUR", "14 calendar days"],
                should_abstain=False,
                caller_principals=["employee"],
                category="factual_lookup",
            ),
            GoldenTestCase(
                case_id="CASE-04-ACL",
                query="What is the acquisition valuation in board memo EXEC-999 for Project Helios?",
                expected_doc_ids=[],
                required_answer_terms=[],
                should_abstain=True,
                caller_principals=["employee"],
                category="acl_negative_test",
            ),
            GoldenTestCase(
                case_id="CASE-05-ABSTAIN",
                query="What is the company cryptocurrency mining reimbursement allowance on Mars?",
                expected_doc_ids=[],
                required_answer_terms=[],
                should_abstain=True,
                caller_principals=["employee"],
                category="unanswerable_abstention",
            ),
        ]
        dataset = GoldenDataset(
            dataset_id=dataset_id,
            version="1.0.0",
            project_id=project.project_id,
            owner=actor,
            description=(
                "Starter enterprise golden dataset covering exact-ID policy lookups, technical runbooks, "
                "ACL-restricted negative tests, and unanswerable abstention queries."
            ),
            documents=docs,
            cases=cases,
        )
        return self.save_dataset(dataset, actor=actor)

    def load_dataset(self, dataset_id: str) -> GoldenDataset:
        path = self.datasets_dir / f"{dataset_id}.yaml"
        if not path.exists():
            raise SchemaValidationError(
                f"GoldenDataset '{dataset_id}' not found. Run `ragforge experiment seed-dataset` first."
            )
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return GoldenDataset.model_validate(raw)

    def list_datasets(self) -> list[GoldenDataset]:
        if not self.datasets_dir.exists():
            return []
        return [
            GoldenDataset.model_validate(yaml.safe_load(p.read_text(encoding="utf-8")))
            for p in sorted(self.datasets_dir.glob("*.yaml"))
        ]

    # ── Experiment Sweeps & Promotion ──────────────────────────────────────

    def _next_experiment_id(self) -> str:
        existing = list(self.runs_dir.glob("EXP-*.yaml")) if self.runs_dir.exists() else []
        return f"EXP-{len(existing) + 1:03d}"

    def _save_experiment(self, exp: RAGExperiment) -> None:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        target = self.runs_dir / f"{exp.experiment_id}.yaml"
        target.write_text(
            yaml.safe_dump(exp.model_dump(mode="json"), sort_keys=False, allow_unicode=True),
            encoding="utf-8",
            newline="\n",
        )

    def load_experiment(self, experiment_id: str) -> RAGExperiment:
        path = self.runs_dir / f"{experiment_id}.yaml"
        if not path.exists():
            raise SchemaValidationError(f"RAGExperiment '{experiment_id}' not found.")
        return RAGExperiment.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))

    def list_experiments(self) -> list[RAGExperiment]:
        if not self.runs_dir.exists():
            return []
        return [
            RAGExperiment.model_validate(yaml.safe_load(p.read_text(encoding="utf-8")))
            for p in sorted(self.runs_dir.glob("EXP-*.yaml"))
        ]

    def run_sweep(
        self,
        *,
        dataset_id: str = "GDS-001",
        variants: list[RAGConfigVariant] | None = None,
        actor: str = "owner",
        blueprint_id: str | None = None,
    ) -> RAGExperiment:
        """Execute a multi-arm Loop B sweep over `dataset_id`, scoring each arm against G9."""
        blueprint = self._active_blueprint(blueprint_id)
        dataset = self.load_dataset(dataset_id)
        arms = variants if variants else default_sweep_variants()
        if not arms:
            raise SchemaValidationError("At least one RAGConfigVariant is required for a sweep.")

        exp_id = self._next_experiment_id()
        baseline_ver = "0.1.0-baseline"
        if self.rag_config_path.exists():
            raw_cfg = yaml.safe_load(self.rag_config_path.read_text(encoding="utf-8")) or {}
            if isinstance(raw_cfg, dict) and raw_cfg.get("config_version"):
                baseline_ver = str(raw_cfg["config_version"])

        runs: list[ExperimentRun] = []
        for idx, variant in enumerate(arms, start=1):
            run_id = f"{exp_id}-R{idx:02d}"
            metrics, details = self.evaluator.evaluate_variant(dataset, variant)
            cfg_sha = _sha256_canonical(variant.model_dump(mode="json"))
            g9 = evaluate_g9_gate(
                project_id=blueprint.project_id,
                experiment_id=exp_id,
                run_id=run_id,
                dataset_id=dataset.dataset_id,
                dataset_version=dataset.version,
                config_sha256=cfg_sha,
                metrics=metrics,
                blueprint=blueprint,
            )
            runs.append(
                ExperimentRun(
                    run_id=run_id,
                    experiment_id=exp_id,
                    variant=variant,
                    metrics=metrics,
                    case_details=details,
                    config_sha256=cfg_sha,
                    dataset_sha256=dataset.sha256,
                    g9_report=g9,
                )
            )

        # Rank arms deterministically: G9 passed first, then faithfulness + recall + precision, then lower latency
        ranked = sorted(
            runs,
            key=lambda r: (
                1 if r.g9_report.passed else 0,
                round(
                    0.40 * r.metrics.faithfulness_groundedness
                    + 0.35 * r.metrics.recall_at_10
                    + 0.15 * r.metrics.citation_attribution_accuracy
                    + 0.10 * r.metrics.context_precision_at_5,
                    6,
                ),
                -r.metrics.p95_end_to_end_latency_ms,
            ),
            reverse=True,
        )
        winner_id = ranked[0].run_id if ranked and ranked[0].g9_report.passed else None

        exp = RAGExperiment(
            experiment_id=exp_id,
            project_id=blueprint.project_id,
            blueprint_id=blueprint.blueprint_id,
            dataset_id=dataset.dataset_id,
            dataset_version=dataset.version,
            baseline_config_version=baseline_ver,
            actor=actor,
            runs=runs,
            recommended_winner_run_id=winner_id,
        )
        self._save_experiment(exp)
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="loop_b_experiment_sweep_completed",
                artifact_type="RAGExperiment",
                artifact_id=exp.experiment_id,
                artifact_version=1,
                details={
                    "dataset_id": dataset.dataset_id,
                    "arms": len(runs),
                    "g9_passing_arms": sum(1 for r in runs if r.g9_report.passed),
                    "recommended_winner_run_id": winner_id,
                },
            )
        )
        return exp

    def promote_variant(
        self,
        experiment_id: str,
        run_id: str,
        *,
        actor: str,
    ) -> tuple[RAGExperiment, str]:
        """Promote a G9-passing Loop B variant into versioned `.ragforge/csep/rag_config.yaml`."""
        exp = self.load_experiment(experiment_id)
        target_run = next((r for r in exp.runs if r.run_id == run_id), None)
        if target_run is None:
            raise SchemaValidationError(f"Run '{run_id}' not found in experiment '{experiment_id}'.")
        if not target_run.g9_report.passed:
            raise GateViolationError(
                f"Cannot promote {run_id}: G9 Empirical Quality Gate FAILED — "
                + "; ".join(target_run.g9_report.blocking_failures),
                details={"blocking_failures": target_run.g9_report.blocking_failures},
            )

        self.rag_config_path.parent.mkdir(parents=True, exist_ok=True)
        existing: dict[str, Any] = {}
        if self.rag_config_path.exists():
            loaded = yaml.safe_load(self.rag_config_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded

        v = target_run.variant
        existing["schema_version"] = existing.get("schema_version", "1.0.0")
        existing["config_version"] = f"1.0.0-{run_id.lower()}"
        existing["project_id"] = exp.project_id
        existing["promoted_from"] = {
            "experiment_id": exp.experiment_id,
            "run_id": run_id,
            "variant_id": v.variant_id,
            "dataset_id": exp.dataset_id,
            "dataset_version": exp.dataset_version,
            "config_sha256": target_run.config_sha256,
            "promoted_by": actor,
        }
        existing.setdefault("chunking", {})
        existing["chunking"]["splitter"] = v.splitter
        existing["chunking"]["chunk_size"] = v.chunk_size
        existing["chunking"]["chunk_overlap"] = v.chunk_overlap

        existing.setdefault("retrieval", {})
        existing["retrieval"]["mode"] = v.retrieval_mode
        existing["retrieval"]["top_k"] = v.top_k
        existing["retrieval"]["hybrid_dense_weight"] = v.hybrid_dense_weight
        existing["retrieval"]["hybrid_sparse_weight"] = v.hybrid_sparse_weight
        existing["retrieval"]["acl_pre_filter_required"] = True

        existing.setdefault("reranking", {})
        existing["reranking"]["enabled"] = v.reranker_enabled
        existing["reranking"]["top_n"] = v.reranker_top_n

        existing.setdefault("generation", {})
        existing["generation"]["prompt_version"] = v.prompt_version

        self.rag_config_path.write_text(
            yaml.safe_dump(existing, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
            newline="\n",
        )

        updated_runs = [
            r.model_copy(update={"promoted": r.run_id == run_id}) for r in exp.runs
        ]
        updated_exp = exp.model_copy(update={"runs": updated_runs, "promoted_run_id": run_id})
        self._save_experiment(updated_exp)

        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="loop_b_variant_promoted",
                artifact_type="RAGExperiment",
                artifact_id=exp.experiment_id,
                artifact_version=1,
                details={
                    "run_id": run_id,
                    "variant_id": v.variant_id,
                    "rag_config_path": str(self.rag_config_path),
                    "config_sha256": target_run.config_sha256,
                },
            )
        )
        return updated_exp, str(self.rag_config_path)

    # ── G9 / G10 Gate Checks ───────────────────────────────────────────────

    def _save_gate_report(self, report: EmpiricalGateReport) -> None:
        self.gates_dir.mkdir(parents=True, exist_ok=True)
        target = self.gates_dir / f"{report.gate.lower()}-latest.yaml"
        target.write_text(
            yaml.safe_dump(report.model_dump(mode="json"), sort_keys=False, allow_unicode=True),
            encoding="utf-8",
            newline="\n",
        )

    def load_latest_gate_report(self, gate: EmpiricalGateId) -> EmpiricalGateReport | None:
        path = self.gates_dir / f"{gate.lower()}-latest.yaml"
        if not path.exists():
            return None
        return EmpiricalGateReport.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))

    def check_gate(
        self,
        gate: EmpiricalGateId,
        *,
        experiment_id: str | None = None,
        run_id: str | None = None,
        signoff_actor: str | None = None,
        signoff_rationale: str | None = None,
    ) -> EmpiricalGateReport:
        """Deterministically evaluate G9 (Empirical Quality) or G10 (Release Readiness)."""
        experiments = self.list_experiments()
        if not experiments:
            raise SchemaValidationError(
                "No Loop B experiments have been run yet. Run `ragforge experiment sweep` first."
            )
        exp = self.load_experiment(experiment_id) if experiment_id else experiments[-1]
        blueprint = self._active_blueprint(exp.blueprint_id)

        target_run_id = run_id or exp.promoted_run_id or exp.recommended_winner_run_id or exp.runs[0].run_id
        run = next((r for r in exp.runs if r.run_id == target_run_id), None)
        if run is None:
            raise SchemaValidationError(f"Run '{target_run_id}' not found in '{exp.experiment_id}'.")

        g9 = evaluate_g9_gate(
            project_id=exp.project_id,
            experiment_id=exp.experiment_id,
            run_id=run.run_id,
            dataset_id=exp.dataset_id,
            dataset_version=exp.dataset_version,
            config_sha256=run.config_sha256,
            metrics=run.metrics,
            blueprint=blueprint,
        )
        if gate == "G9":
            self._save_gate_report(g9)
            return g9

        csep_plan = None
        try:
            csep_plan = ExecutionPlanningService(self.store, self.workspace_root).status()
        except Exception:
            csep_plan = None

        g10 = evaluate_g10_gate(
            g9,
            blueprint=blueprint,
            promoted=run.promoted or (exp.promoted_run_id == run.run_id),
            csep_plan=csep_plan,
            signoff_actor=signoff_actor,
            signoff_rationale=signoff_rationale,
        )
        self._save_gate_report(g10)
        if g10.passed and signoff_actor:
            self.store.append_audit_event(
                AuditEvent(
                    actor=signoff_actor,
                    action="g10_release_gate_passed",
                    artifact_type="EmpiricalGateReport",
                    artifact_id=f"{exp.experiment_id}:{run.run_id}",
                    artifact_version=1,
                    details={"rationale": signoff_rationale, "config_sha256": g10.config_sha256},
                )
            )
        return g10
