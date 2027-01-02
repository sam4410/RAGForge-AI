"""SpecForge v1.10.1+ adapter implementing `ExecutionKernelPort` (ADR-007, RF-012).

This module is the ONLY place inside RAGForge AI permitted to import `specforge.*`.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from ragforge.errors import ConfigurationError, GateViolationError, SchemaValidationError
from ragforge.execution.port import (
    CompiledSpecUnit,
    KernelInfo,
    KernelPlanStatus,
    KernelPlanWave,
    KernelTaskSummary,
    KernelValidationSummary,
)


def _import_specforge() -> Any:
    try:
        import specforge
    except ImportError as exc:
        raise ConfigurationError(
            "Embedded SpecForge CSEP kernel is not installed. "
            "Install the optional execution extra via `uv sync --extra execution`."
        ) from exc
    return specforge


class SpecForgeKernelAdapter:
    """Thin isolation adapter wrapping SpecForge v1.10.1+ CSEP engines inside `.ragforge/csep/.specforge/`."""

    kernel_name: str = "specforge"

    def _ws_root(self, csep_root: Path) -> Path:
        resolved = csep_root.resolve()
        if resolved.name == ".specforge":
            return resolved
        return (resolved / ".specforge").resolve()

    def kernel_info(self, csep_root: Path) -> KernelInfo:
        sf = _import_specforge()
        return KernelInfo(
            kernel_name=self.kernel_name,
            kernel_version=str(getattr(sf, "__version__", "unknown")),
            csep_root=str(self._ws_root(csep_root)),
            available=True,
        )

    def initialize_program(
        self,
        csep_root: Path,
        *,
        project_name: str,
        project_slug: str,
        codebase_root: str,
        constitution_md: str,
        tech_stack: dict[str, Any],
        prd_md: str,
        requirements: list[dict[str, Any]],
        modules: list[dict[str, Any]],
        features: list[dict[str, Any]],
        objectives: list[dict[str, Any]],
        specs: list[CompiledSpecUnit],
        validation_commands: dict[str, list[str]],
        protected_paths: list[str],
        actor: str,
        force: bool = False,
    ) -> KernelValidationSummary:
        _import_specforge()
        from specforge.domain.models import (
            ApprovalDecision,
            AuditEvent,
            ClarificationRegister,
            ExecutionPolicy,
            FeatureRecord,
            LinkEntry,
            ModificationPolicy,
            ModuleRecord,
            ObjectiveRecord,
            ProgramDefinition,
            ProgramStructure,
            ProjectInfo,
            ProjectManifest,
            Provenance,
            RequirementRecord,
            RequirementRepository,
            ScopeDefinition,
            SpecFiles,
            SpecificationFrontMatter,
            SpecValidationConfig,
            SuccessMeasure,
        )
        from specforge.engines.intelligence.approvals import record_baseline, record_upgrade
        from specforge.engines.planning.planner import build_plan as sf_build_plan
        from specforge.engines.specifications.service import sync_registry
        from specforge.persistence.fs_store import WorkspaceStore
        from specforge.persistence.layout import (
            CONSTITUTION_REL,
            CONVENTIONS_REL,
            MANIFEST_REL,
            SPECS_DIR_REL,
            TECH_STACK_REL,
            atomic_write_text,
            dump_yaml,
        )
        from specforge.persistence.sqlite_store import SQLiteStore

        ws_root = self._ws_root(csep_root)
        if (ws_root / MANIFEST_REL).exists():
            if not force:
                raise GateViolationError(
                    f"CSEP workspace already initialized at '{ws_root}'. Pass force=True to recompile."
                )
            shutil.rmtree(ws_root)

        ws_root.mkdir(parents=True, exist_ok=True)
        store = WorkspaceStore(ws_root)

        for sub in (
            "project",
            "requirements/clarifications",
            SPECS_DIR_REL,
            "planning",
            "execution/contracts",
            "execution/change-requests",
            "execution/evidence",
            "validation/reports",
            "state",
        ):
            store.path(sub).mkdir(parents=True, exist_ok=True)

        store.ensure_state_gitignore()

        manifest = ProjectManifest(
            project=ProjectInfo(
                name=project_name,
                slug=project_slug,
                category="enterprise-rag",
                domain="rag-application",
                mode="greenfield",
                preset="lean",
                codebase_root=codebase_root,
            ),
            execution_policy=ExecutionPolicy(
                default_adapter="assisted",
                protected_paths=list(protected_paths),
            ),
            validation_commands=validation_commands,
        )
        store.save_manifest(manifest)

        # Write RAG-specific constitution, tech-stack, conventions, and immutable PRD
        atomic_write_text(store.path(CONSTITUTION_REL), constitution_md)
        store.record_constitution_integrity(manifest)
        atomic_write_text(store.path(TECH_STACK_REL), dump_yaml(tech_stack))
        atomic_write_text(
            store.path(CONVENTIONS_REL),
            "# RAGForge AI Target Application Conventions\n\n"
            "- Keep domain ports independent of LLM/vector provider SDKs.\n"
            "- Use verified Dec 2026 LangChain v1.x / LangGraph v1.x APIs only (zero legacy v0.x imports).\n"
            "- Externalize all empirical RAG parameters into `rag_config.yaml` for Loop B experiments.\n"
            "- Enforce retrieval-time ACL metadata pre-filtering and untrusted-context XML fencing.\n",
        )
        store.save_original_prd(prd_md, manifest)

        # Build approved ProgramStructure (with real ApprovalDecision records so STR001 passes!)
        approval_entry = ApprovalDecision(
            decision="approved",
            by=actor,
            version="1.0.0",
            reason="Compiled deterministically from G1/G4-approved RAGForge AI SolutionBlueprint.",
        )
        prov = Provenance(origin="parser", source_file="requirements/original-prd.md", basis="explicit")

        mod_records = [
            ModuleRecord(
                id=str(m["id"]),
                name=str(m["name"]),
                description=str(m.get("description", "")),
                boundary=str(m.get("boundary", "")),
                approval="approved",
                history=[approval_entry],
                provenance=prov,
            )
            for m in modules
        ]
        feat_records = [
            FeatureRecord(
                id=str(f["id"]),
                module=str(f["module"]),
                name=str(f["name"]),
                description=str(f.get("description", "")),
                kind="enabler" if f.get("kind") == "enabler" else "capability",
                approval="approved",
                history=[approval_entry],
                provenance=prov,
            )
            for f in features
        ]
        obj_records = [
            ObjectiveRecord(
                id=str(o["id"]),
                title=str(o["title"]),
                outcome=str(o["outcome"]),
                success_measures=[
                    SuccessMeasure(description=str(sm["description"]), target=str(sm["target"]))
                    for sm in o["success_measures"]
                ],
                delivered_by=[
                    LinkEntry(
                        target=str(t),
                        approval="approved",
                        history=[approval_entry],
                        provenance=prov,
                    )
                    for t in o.get("delivered_by", [])
                ],
                approval="approved",
                history=[approval_entry],
                provenance=prov,
            )
            for o in objectives
        ]

        program = ProgramStructure(
            program=ProgramDefinition(
                scope=f"Enterprise RAG application compiled from RAGForge AI blueprint for {project_name}.",
                approval="approved",
                history=[approval_entry],
                provenance=prov,
            ),
            objectives=obj_records,
            modules=mod_records,
            features=feat_records,
        )
        store.save_program(program)

        req_records = [
            RequirementRecord(
                id=str(r["id"]),
                title=str(r["title"]),
                domain=str(r.get("domain", "rag")),
                module=r.get("module"),
                feature=r.get("feature"),
                type=r.get("type", "functional"),
                priority=r.get("priority", "must"),
                status="approved",
                description=str(r["description"]),
                acceptance_criteria=list(r.get("acceptance_criteria", [])),
                history=[approval_entry],
                provenance=prov,
            )
            for r in requirements
        ]
        store.save_requirements(RequirementRepository(requirements=req_records))
        store.save_clarifications(ClarificationRegister())

        # Save each compiled SPEC unit with canonical SpecForge front matter
        for unit in specs:
            meta = SpecificationFrontMatter(
                id=unit.spec_id,
                seq=unit.seq,
                title=unit.title,
                version="1.0.0",
                phase=unit.phase,
                domain="rag",
                module=unit.module,
                feature=unit.feature,
                type=unit.spec_type,
                priority=unit.priority,
                estimate=unit.estimate,
                depends_on=list(unit.depends_on),
                traces=list(unit.traces),
                constitution_rules=["CONST-01", "CONST-02", "CONST-03"],
                context=["project/constitution.md"],
                scope=ScopeDefinition(
                    included=[unit.title],
                    excluded=["Unrelated application modules and empirical Loop B hyperparameter sweeps"],
                ),
                files=SpecFiles(
                    create=list(unit.files_create),
                    modify=list(unit.files_modify),
                    forbidden=[".ragforge/**", ".env", ".env.*"],
                ),
                modification_policy=ModificationPolicy(
                    allow_new_files=True,
                    allow_unrelated_modules=False,
                    allow_schema_changes=False,
                ),
                validation=SpecValidationConfig(
                    required_checks=list(unit.required_checks),
                    human_review_criteria=[
                        "Verify zero deprecated LangChain v0.x imports and strict ACL/fencing compliance."
                    ],
                ),
            )
            store.save_spec(unit.rel_path, meta, unit.markdown_body)

        # Initialize TaskRegistry, SQLite runtime index, audit baseline, and plan artifacts
        registry = store.create_default_registry(project_slug)
        store.save_registry(registry)
        sqlite = SQLiteStore(ws_root)
        sqlite.sync_registry(registry)

        init_ev = AuditEvent(
            event_id=store.next_event_id(),
            event_type="project_initialized",
            actor=actor,
            note="Compiled RAGForge AI SolutionBlueprint into embedded SpecForge CSEP workspace.",
        )
        store.append_event(init_ev)
        sqlite.record_event(init_ev)
        record_baseline(store, sqlite)
        record_upgrade(store, sqlite)

        sync_registry(store, sqlite)
        sf_build_plan(store, sqlite, write=True)
        return self.validate(csep_root)

    def _open_stores(self, csep_root: Path) -> tuple[Any, Any]:
        _import_specforge()
        from specforge.persistence.fs_store import WorkspaceStore
        from specforge.persistence.layout import MANIFEST_REL
        from specforge.persistence.sqlite_store import SQLiteStore

        ws_root = self._ws_root(csep_root)
        if not (ws_root / MANIFEST_REL).exists():
            raise SchemaValidationError(
                f"No compiled CSEP plan found at '{ws_root}'. Run `ragforge plan compile` first."
            )
        return WorkspaceStore(ws_root), SQLiteStore(ws_root)

    def validate(self, csep_root: Path) -> KernelValidationSummary:
        store, _ = self._open_stores(csep_root)
        from specforge.engines.specifications.validator import validate_workspace

        report = validate_workspace(store)
        return KernelValidationSummary(
            passed=bool(report.passed),
            overall_score=int(report.overall_score),
            spec_count=int(report.spec_count),
            blockers=[f"[{f.code}] {f.file or '-'}: {f.message}" for f in report.blockers],
            warnings=[f"[{f.code}] {f.file or '-'}: {f.message}" for f in report.warnings],
        )

    def build_plan(self, csep_root: Path, *, write: bool = True) -> KernelPlanStatus:
        sf = _import_specforge()
        store, sqlite = self._open_stores(csep_root)
        from specforge.engines.planning.planner import build_plan as sf_build_plan
        from specforge.engines.specifications.service import sync_registry

        plan = sf_build_plan(store, sqlite, write=write)
        registry = sync_registry(store, sqlite)
        tasks = [
            KernelTaskSummary(
                spec_id=t.id,
                seq=t.seq,
                phase=t.phase,
                module=t.module,
                title=t.title,
                status=t.status,
                depends_on=list(t.depends_on),
            )
            for t in sorted(registry.tasks, key=lambda item: (item.seq, item.id))
        ]
        waves = [
            KernelPlanWave(wave_index=idx, spec_ids=list(batch))
            for idx, batch in enumerate(plan.batches)
        ]
        conflicts = [
            f"{c.spec_a} <-> {c.spec_b} ({c.kind}: {c.resource})" for c in plan.conflicts
        ]
        return KernelPlanStatus(
            kernel_name=self.kernel_name,
            kernel_version=str(getattr(sf, "__version__", "unknown")),
            csep_root=str(store.root),
            total_specs=len(tasks),
            order=list(plan.order),
            waves=waves,
            critical_path=list(plan.critical_path),
            critical_weight=int(plan.critical_weight),
            ready=list(plan.ready),
            active=list(plan.active),
            conflicts=conflicts,
            tasks=tasks,
            next_spec_id=plan.ready[0] if plan.ready else None,
        )

    def approve_specs(
        self,
        csep_root: Path,
        *,
        spec_ids: list[str],
        actor: str,
        note: str | None = None,
    ) -> list[str]:
        store, sqlite = self._open_stores(csep_root)
        from specforge.domain.errors import SpecForgeError
        from specforge.engines.specifications.service import approve_specs as sf_approve_specs

        try:
            return list(
                sf_approve_specs(
                    store,
                    sqlite,
                    spec_ids=spec_ids,
                    by=actor,
                    note=note or f"Approved via RAGForge AI by {actor}",
                )
            )
        except SpecForgeError as exc:
            raise GateViolationError(f"SpecForge approval blocked: {exc}") from exc

    def status(self, csep_root: Path) -> KernelPlanStatus:
        return self.build_plan(csep_root, write=False)

    def next_ready(self, csep_root: Path) -> str | None:
        return self.status(csep_root).next_spec_id
