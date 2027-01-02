"""SpecForge v1.10.1+ adapter implementing `ExecutionKernelPort` (ADR-007, RF-012/RF-013).

This module is the ONLY place inside RAGForge AI permitted to import `specforge.*`.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Literal

from ragforge.errors import ConfigurationError, GateViolationError, SchemaValidationError
from ragforge.execution.port import (
    ActiveExecutionScope,
    AgentAdapterName,
    CompiledSpecUnit,
    KernelInfo,
    KernelPlanStatus,
    KernelPlanWave,
    KernelTaskSummary,
    KernelValidationSummary,
    PreparedSpecExecution,
    SpecExecutionResult,
    SpecValidationOutcome,
)

_CSEP_RUNTIME_GITIGNORE = (
    "# Embedded SpecForge CSEP runtime directories (ignored by target repo Git scope guard)\n"
    "execution/\n"
    "state/\n"
    "validation/\n"
    "ledger/\n"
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


def _ensure_csep_runtime_gitignore(ws_root: Path) -> None:
    gi = ws_root / ".gitignore"
    if not gi.exists():
        gi.write_text(_CSEP_RUNTIME_GITIGNORE, encoding="utf-8", newline="\n")


def _mode_for_adapter(adapter: AgentAdapterName) -> Literal["assisted", "controlled", "supervised"]:
    if adapter == "claude-code":
        return "controlled"
    return "assisted"


def _build_ragforge_store(ws_root: Path, codebase_root: Path | None = None) -> Any:
    """Create a SpecForge WorkspaceStore whose `repo_root` resolves to the target application workspace."""
    from specforge.persistence.fs_store import WorkspaceStore
    from specforge.persistence.layout import MANIFEST_REL

    class _RAGForgeWorkspaceStore(WorkspaceStore):  # type: ignore[misc]
        def __init__(self, root: Path, app_root: Path | None = None) -> None:
            super().__init__(root)
            self._app_root = app_root.resolve() if app_root is not None else None

        @property
        def repo_root(self) -> Path:
            if self._app_root is not None:
                return self._app_root
            if (self.root / MANIFEST_REL).exists():
                try:
                    manifest = self.load_manifest()
                    if manifest.project.codebase_root:
                        candidate = Path(str(manifest.project.codebase_root))
                        if candidate.is_absolute():
                            return candidate.resolve()
                        return Path((self.root.parent / candidate).resolve())
                except Exception:
                    pass
            return Path(str(super().repo_root))

    return _RAGForgeWorkspaceStore(ws_root, app_root=codebase_root)


def _append_ragforge_context_addendum(
    context_path: Path,
    *,
    csep_root: Path,
    recommended_skills: list[str],
) -> None:
    """Enrich SpecForge's focused context markdown with RAGForge `rag_config.yaml` and Tier 2 skill pointers."""
    if not context_path.exists():
        return
    existing = context_path.read_text(encoding="utf-8")
    if "## RAGForge AI Addendum" in existing:
        return
    rag_cfg_path = csep_root / "rag_config.yaml"
    skills_bullets = "\n".join(f"- `{s}`" for s in recommended_skills) if recommended_skills else "- None"
    addendum = (
        "\n\n---\n\n"
        "## RAGForge AI Addendum (Dual-Loop Engineering Guardrails)\n\n"
        f"- **Externalized RAG Parameters (`Loop B`):** `{rag_cfg_path}`\n"
        "- Never hardcode chunk sizes, overlap, top_k, hybrid alpha, or reranker thresholds in Python source.\n"
        "- Use verified Dec 2026 LangChain v1.x / LangGraph v1.x APIs only.\n"
        "- Recommended RAGForge Tier 2 skills for this unit:\n"
        f"{skills_bullets}\n"
        "- When finished, submit your implementation report via MCP `ragforge_submit_implementation_report` "
        "and run `ragforge verify` (independent L4/L5 verification).\n"
    )
    context_path.write_text(existing + addendum, encoding="utf-8", newline="\n")


def _make_custom_adapter(
    adapter_name: AgentAdapterName,
    *,
    ws_root: Path,
    csep_root: Path,
    claude_executable: str,
    recommended_skills: list[str],
) -> Any:
    """Create a RAGForge-aware SpecForge AgentAdapter that keeps all handoffs/transcripts inside `.ragforge/csep/.specforge/`."""
    from specforge.adapters.base import AdapterRunResult, AdapterStatus
    from specforge.domain.errors import AdapterExecutionError
    from specforge.domain.models import DATABASE_CHANGES, ExecutionContract
    from specforge.persistence.layout import CONTRACTS_DIR_REL, EVIDENCE_DIR_REL, atomic_write_text

    if adapter_name == "assisted":

        class _RAGForgeAssistedAdapter:
            name: str = "assisted"

            def __init__(self) -> None:
                self._statuses: dict[str, AdapterStatus] = {}
                self.last_handoff_path: str | None = None
                self.last_command_preview: list[str] = []

            def execute(
                self, contract: ExecutionContract, context_path: Path, repo_root: Path
            ) -> AdapterRunResult:
                _ = repo_root
                self._statuses[contract.execution_id] = AdapterStatus(
                    execution_id=contract.execution_id,
                    state="awaiting_validation",
                    detail=f"Focused RAGForge context ready at {context_path}",
                )
                return AdapterRunResult(
                    execution_id=contract.execution_id,
                    adapter=self.name,
                    status="awaiting_validation",
                    exit_code=0,
                    message=(
                        f"Execution contract {contract.execution_id} authorized for {contract.spec_id}. "
                        f"Implement strictly within {context_path}, then run `ragforge verify`."
                    ),
                )

            def get_status(self, execution_id: str) -> AdapterStatus:
                return self._statuses.get(
                    execution_id, AdapterStatus(execution_id=execution_id, state="idle")
                )

            def cancel(self, execution_id: str) -> None:
                self._statuses[execution_id] = AdapterStatus(
                    execution_id=execution_id, state="cancelled", detail="Cancelled"
                )

        return _RAGForgeAssistedAdapter()

    if adapter_name == "antigravity":

        class _RAGForgeAntigravityAdapter:
            name: str = "antigravity"

            def __init__(self) -> None:
                self._statuses: dict[str, AdapterStatus] = {}
                self.last_handoff_path: str | None = None
                self.last_command_preview: list[str] = []

            def execute(
                self, contract: ExecutionContract, context_path: Path, repo_root: Path
            ) -> AdapterRunResult:
                _ = repo_root
                handoff_abs = (
                    ws_root / CONTRACTS_DIR_REL / f"{contract.execution_id}-antigravity-handoff.json"
                )
                payload = {
                    "schema_version": 1,
                    "host": "ragforge-ai",
                    "adapter": self.name,
                    "execution_id": contract.execution_id,
                    "spec_id": contract.spec_id,
                    "spec_version": contract.spec_version,
                    "contract_path": str(ws_root / "execution" / "current-execution.json"),
                    "context_bundle_path": str(context_path),
                    "rag_config_path": str(csep_root / "rag_config.yaml"),
                    "recommended_skills": recommended_skills,
                    "allowed_create": contract.scope.allowed_create,
                    "allowed_modify": contract.scope.allowed_modify,
                    "forbidden_paths": contract.scope.forbidden_paths,
                    "protected_paths": contract.scope.protected_paths,
                    "allow_schema_changes": contract.modification_policy.allow_schema_changes,
                    "mcp_tools": [
                        "ragforge_status",
                        "ragforge_get_spec_context",
                        "ragforge_submit_implementation_report",
                        "ragforge_validate_spec",
                    ],
                    "next_command": "ragforge verify",
                }
                atomic_write_text(handoff_abs, json.dumps(payload, indent=2) + "\n")
                self.last_handoff_path = str(handoff_abs)
                self._statuses[contract.execution_id] = AdapterStatus(
                    execution_id=contract.execution_id,
                    state="awaiting_validation",
                    detail=f"Antigravity handoff ready at {handoff_abs}",
                )
                return AdapterRunResult(
                    execution_id=contract.execution_id,
                    adapter=self.name,
                    status="awaiting_validation",
                    exit_code=0,
                    message=(
                        f"Antigravity execution handoff created at {handoff_abs}. "
                        f"Implement `{contract.spec_id}` using `{context_path}` "
                        "(ragforge_guard PreToolUse hook enforces active contract boundaries), "
                        "submit `ragforge_submit_implementation_report`, then run `ragforge verify`."
                    ),
                )

            def get_status(self, execution_id: str) -> AdapterStatus:
                return self._statuses.get(
                    execution_id, AdapterStatus(execution_id=execution_id, state="idle")
                )

            def cancel(self, execution_id: str) -> None:
                self._statuses[execution_id] = AdapterStatus(
                    execution_id=execution_id, state="cancelled", detail="Cancelled"
                )

        return _RAGForgeAntigravityAdapter()

    # Controlled Claude Code CLI adapter (bounded shell=False + watchdog)
    class _RAGForgeClaudeCodeAdapter:
        name: str = "claude-code"

        def __init__(self) -> None:
            self.executable = claude_executable
            self._processes: dict[str, subprocess.Popen[str]] = {}
            self._statuses: dict[str, AdapterStatus] = {}
            self.last_handoff_path: str | None = None
            self.last_command_preview: list[str] = []

        def build_prompt(self, contract: ExecutionContract, context_path: Path) -> str:
            skills_line = ", ".join(recommended_skills) if recommended_skills else "none"
            return (
                f"You are executing RAGForge AI CSEP contract {contract.execution_id} "
                f"for approved specification {contract.spec_id} (v{contract.spec_version}).\n"
                f"Read ONLY the focused execution context at: {context_path}\n"
                f"Load RAG hyperparameters from: {csep_root / 'rag_config.yaml'}\n"
                f"Recommended Tier 2 LangChain v1.x skills: {skills_line}\n"
                f"Strict CSEP boundaries:\n"
                f"- Allowed create: {', '.join(contract.scope.allowed_create) or 'none'}\n"
                f"- Allowed modify: {', '.join(contract.scope.allowed_modify) or 'none'}\n"
                f"- Forbidden paths: {', '.join(contract.scope.forbidden_paths) or 'none'}\n"
                f"- Protected paths: {', '.join(contract.scope.protected_paths) or 'none'}\n"
                f"- Database changes: {DATABASE_CHANGES[contract.modification_policy.allow_schema_changes]}\n"
                "Before finishing, call the `ragforge_submit_implementation_report` MCP tool. "
                "Do NOT mark the specification completed; RAGForge AI will run independent verification."
            )

        def build_argv(self, contract: ExecutionContract, context_path: Path) -> list[str]:
            resolved = shutil.which(self.executable)
            binary = resolved if resolved else self.executable
            return [binary, "-p", self.build_prompt(contract, context_path)]

        def execute(
            self, contract: ExecutionContract, context_path: Path, repo_root: Path
        ) -> AdapterRunResult:
            argv = self.build_argv(contract, context_path)
            self.last_command_preview = argv
            if not Path(self.executable).exists() and shutil.which(self.executable) is None:
                raise AdapterExecutionError(
                    f"Claude Code CLI executable '{self.executable}' not found on PATH. "
                    "Install Claude Code CLI or run with `--agent antigravity` or `--agent assisted`."
                )

            transcript_abs = ws_root / EVIDENCE_DIR_REL / contract.execution_id / "agent.transcript.log"
            transcript_abs.parent.mkdir(parents=True, exist_ok=True)
            try:
                proc = subprocess.Popen(
                    argv,
                    cwd=str(repo_root),
                    shell=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as exc:
                raise AdapterExecutionError(f"Failed to spawn Claude Code CLI: {exc}") from exc

            self._processes[contract.execution_id] = proc
            self._statuses[contract.execution_id] = AdapterStatus(
                execution_id=contract.execution_id,
                state="running",
                pid=proc.pid,
                detail="Claude Code CLI running",
            )
            try:
                stdout, stderr = proc.communicate(timeout=contract.timeout_seconds)
            except subprocess.TimeoutExpired:
                self.cancel(contract.execution_id)
                stdout, stderr = proc.communicate()
                atomic_write_text(
                    transcript_abs,
                    f"=== TIMEOUT ({contract.timeout_seconds}s) ===\n--- STDOUT ---\n{stdout}\n--- STDERR ---\n{stderr}\n",
                )
                return AdapterRunResult(
                    execution_id=contract.execution_id,
                    adapter=self.name,
                    status="timed_out",
                    exit_code=-1,
                    transcript_path=str(transcript_abs),
                    message=f"Claude Code exceeded timeout ({contract.timeout_seconds}s).",
                )
            finally:
                self._processes.pop(contract.execution_id, None)

            atomic_write_text(
                transcript_abs,
                f"=== EXIT CODE: {proc.returncode} ===\n--- STDOUT ---\n{stdout}\n--- STDERR ---\n{stderr}\n",
            )
            if proc.returncode != 0:
                return AdapterRunResult(
                    execution_id=contract.execution_id,
                    adapter=self.name,
                    status="failed",
                    exit_code=proc.returncode,
                    transcript_path=str(transcript_abs),
                    message=f"Claude Code exited non-zero ({proc.returncode}). See {transcript_abs}.",
                )
            return AdapterRunResult(
                execution_id=contract.execution_id,
                adapter=self.name,
                status="completed",
                exit_code=0,
                transcript_path=str(transcript_abs),
                message=f"Claude Code finished execution. Transcript saved to {transcript_abs}.",
            )

        def get_status(self, execution_id: str) -> AdapterStatus:
            proc = self._processes.get(execution_id)
            if proc is not None and proc.poll() is None:
                return AdapterStatus(
                    execution_id=execution_id, state="running", pid=proc.pid, detail="Running"
                )
            return self._statuses.get(
                execution_id, AdapterStatus(execution_id=execution_id, state="idle")
            )

        def cancel(self, execution_id: str) -> None:
            proc = self._processes.get(execution_id)
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            self._statuses[execution_id] = AdapterStatus(
                execution_id=execution_id, state="cancelled", detail="Terminated by RAGForge AI"
            )

    return _RAGForgeClaudeCodeAdapter()


class SpecForgeKernelAdapter:
    """Thin isolation adapter wrapping SpecForge v1.10.1+ CSEP engines inside `.ragforge/csep/.specforge/`."""

    kernel_name: str = "specforge"

    def _ws_root(self, csep_root: Path) -> Path:
        resolved = csep_root.resolve()
        if resolved.name == ".specforge":
            return resolved
        return (resolved / ".specforge").resolve()

    def _csep_parent(self, csep_root: Path) -> Path:
        resolved = csep_root.resolve()
        if resolved.name == ".specforge":
            return resolved.parent
        return resolved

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
        store = _build_ragforge_store(ws_root, codebase_root=Path(codebase_root))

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
        _ensure_csep_runtime_gitignore(ws_root)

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
        from specforge.persistence.layout import MANIFEST_REL
        from specforge.persistence.sqlite_store import SQLiteStore

        ws_root = self._ws_root(csep_root)
        if not (ws_root / MANIFEST_REL).exists():
            raise SchemaValidationError(
                f"No compiled CSEP plan found at '{ws_root}'. Run `ragforge plan compile` first."
            )
        _ensure_csep_runtime_gitignore(ws_root)
        return _build_ragforge_store(ws_root), SQLiteStore(ws_root)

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

    def get_spec_context(self, csep_root: Path, spec_id: str) -> str:
        store, _ = self._open_stores(csep_root)
        from specforge.engines.execution.context_builder import agent_context

        specs, _ = store.load_specs()
        spec = next((s for s in specs if s.id == spec_id and s.meta is not None), None)
        if spec is None:
            raise SchemaValidationError(f"Unknown or invalid compiled specification: '{spec_id}'.")
        return str(agent_context(store, spec))

    def active_scope(self, csep_root: Path) -> ActiveExecutionScope | None:
        store, _ = self._open_stores(csep_root)
        contract = store.load_current_contract()
        if contract is None:
            return None
        return ActiveExecutionScope(
            execution_id=contract.execution_id,
            spec_id=contract.spec_id,
            spec_version=contract.spec_version,
            adapter=str(contract.authorization.adapter),
            mode=str(contract.authorization.execution_mode),
            contract_sha256=str(contract.contract_sha256 or ""),
            allowed_create=list(contract.scope.allowed_create),
            allowed_modify=list(contract.scope.allowed_modify),
            forbidden_paths=list(contract.scope.forbidden_paths),
            protected_paths=list(contract.scope.protected_paths),
            allow_schema_changes=bool(contract.modification_policy.allow_schema_changes),
            allow_unrelated_modules=bool(contract.modification_policy.allow_unrelated_modules),
            context_bundle_path=str(contract.context_bundle_path or ""),
        )

    def prepare_execution(
        self,
        csep_root: Path,
        spec_id: str,
        *,
        adapter: AgentAdapterName = "assisted",
        actor: str = "owner",
        allow_dirty: bool = False,
        retry: bool = False,
    ) -> PreparedSpecExecution:
        store, sqlite = self._open_stores(csep_root)
        from specforge.domain.errors import SpecForgeError
        from specforge.engines.execution.controller import prepare_execution as sf_prepare

        mode = _mode_for_adapter(adapter)
        try:
            prep = sf_prepare(
                store,
                sqlite,
                spec_id,
                mode=mode,
                adapter_name=adapter,
                retry=retry,
                allow_dirty=allow_dirty,
                by=actor,
            )
        except SpecForgeError as exc:
            raise GateViolationError(f"CSEP execution preparation blocked: {exc}") from exc

        c = prep.contract
        return PreparedSpecExecution(
            execution_id=c.execution_id,
            spec_id=c.spec_id,
            spec_version=c.spec_version,
            adapter=str(c.authorization.adapter),
            mode=str(c.authorization.execution_mode),
            contract_sha256=str(c.contract_sha256 or ""),
            context_path=str(prep.context_path),
            run_state=str(prep.run_state),
            spec_status=str(prep.spec_status),
            allowed_create=list(c.scope.allowed_create),
            allowed_modify=list(c.scope.allowed_modify),
            forbidden_paths=list(c.scope.forbidden_paths),
            protected_paths=list(c.scope.protected_paths),
            required_checks=[chk.name for chk in c.validation.required_checks],
            warnings=list(prep.summary.get("warnings") or []),
        )

    def execute_spec(
        self,
        csep_root: Path,
        spec_id: str,
        *,
        adapter: AgentAdapterName = "assisted",
        actor: str = "owner",
        allow_dirty: bool = False,
        retry: bool = False,
        dry_run: bool = False,
        claude_executable: str = "claude",
        recommended_skills: list[str] | None = None,
    ) -> SpecExecutionResult:
        store, sqlite = self._open_stores(csep_root)
        from specforge.domain.errors import SpecForgeError
        from specforge.engines.execution.controller import (
            authorize_execution as sf_authorize,
        )
        from specforge.engines.execution.controller import (
            cancel_execution as sf_cancel,
        )
        from specforge.engines.execution.controller import (
            prepare_execution as sf_prepare,
        )

        skills = list(recommended_skills or [])
        mode = _mode_for_adapter(adapter)
        csep_parent = self._csep_parent(csep_root)
        custom_adapter = _make_custom_adapter(
            adapter,
            ws_root=store.root,
            csep_root=csep_parent,
            claude_executable=claude_executable,
            recommended_skills=skills,
        )

        try:
            prepared = sf_prepare(
                store,
                sqlite,
                spec_id,
                mode=mode,
                adapter_name=adapter,
                retry=retry,
                allow_dirty=allow_dirty,
                by=actor,
            )
            _append_ragforge_context_addendum(
                prepared.context_path,
                csep_root=csep_parent,
                recommended_skills=skills,
            )

            if dry_run:
                cmd_preview: list[str] = []
                if hasattr(custom_adapter, "build_argv"):
                    cmd_preview = list(custom_adapter.build_argv(prepared.contract, prepared.context_path))
                sf_cancel(store, sqlite, reason="Dry-run precheck completed cleanly", by=actor)
                return SpecExecutionResult(
                    execution_id=prepared.contract.execution_id,
                    spec_id=prepared.contract.spec_id,
                    spec_version=prepared.contract.spec_version,
                    adapter=adapter,
                    mode=mode,
                    status="prepared_dry_run",
                    run_state="ready",
                    spec_status="ready",
                    contract_sha256=str(prepared.contract.contract_sha256 or ""),
                    context_path=str(prepared.context_path),
                    command_preview=cmd_preview,
                    recommended_skills=skills,
                    message=(
                        f"Dry-run succeeded for {spec_id} ({prepared.contract.execution_id}, "
                        f"adapter={adapter}, sha256={(prepared.contract.contract_sha256 or '')[:12]}). "
                        "Lock released without spawning external tools."
                    ),
                )

            outcome = sf_authorize(
                store,
                sqlite,
                prepared.contract.execution_id,
                by=actor,
                method="scripted",
                adapter=custom_adapter,
            )
        except SpecForgeError as exc:
            raise GateViolationError(f"CSEP execution failed: {exc}") from exc

        res = outcome.adapter_result
        status_val: Literal[
            "prepared_dry_run",
            "awaiting_validation",
            "completed",
            "failed",
            "timed_out",
            "cancelled",
        ] = (
            res.status
            if res.status in ("awaiting_validation", "completed", "failed", "timed_out", "cancelled")
            else "failed"
        )
        return SpecExecutionResult(
            execution_id=outcome.contract.execution_id,
            spec_id=outcome.contract.spec_id,
            spec_version=outcome.contract.spec_version,
            adapter=adapter,
            mode=mode,
            status=status_val,
            run_state=str(outcome.run_state),
            spec_status=str(outcome.spec_status),
            contract_sha256=str(outcome.contract.contract_sha256 or ""),
            context_path=str(outcome.context_path),
            handoff_path=getattr(custom_adapter, "last_handoff_path", None),
            transcript_path=res.transcript_path,
            command_preview=list(getattr(custom_adapter, "last_command_preview", [])),
            recommended_skills=skills,
            message=res.message,
        )

    def submit_implementation_report(
        self,
        csep_root: Path,
        *,
        summary: str,
        verified: list[str] | None = None,
        not_verified: list[str] | None = None,
        gotchas: list[str] | None = None,
        follow_ups: list[str] | None = None,
        by: str = "agent",
    ) -> dict[str, Any]:
        store, sqlite = self._open_stores(csep_root)
        from specforge.domain.errors import SpecForgeError
        from specforge.engines.ledger.service import (
            submit_implementation_report as sf_submit_report,
        )

        try:
            report = sf_submit_report(
                store,
                sqlite,
                summary=summary,
                verified=verified,
                not_verified=not_verified,
                gotchas=gotchas,
                follow_ups=follow_ups,
                by=by,
            )
        except SpecForgeError as exc:
            raise GateViolationError(f"Implementation report rejected: {exc}") from exc
        return dict(report.model_dump(mode="json"))

    def validate_execution(
        self,
        csep_root: Path,
        *,
        actor: str = "ragforge-validator",
        unverified_gaps: list[str] | None = None,
    ) -> SpecValidationOutcome:
        store, sqlite = self._open_stores(csep_root)
        from specforge.domain.errors import SpecForgeError
        from specforge.engines.validation.engine import validate_execution as sf_validate

        try:
            outcome = sf_validate(store, sqlite, unverified_gaps=unverified_gaps, by=actor)
        except SpecForgeError as exc:
            raise GateViolationError(f"CSEP validation failed: {exc}") from exc

        return self._to_validation_outcome(outcome)

    def review_execution(
        self,
        csep_root: Path,
        spec_id: str,
        *,
        approve: bool,
        reviewer: str,
        notes: str | None = None,
        accept_findings: bool = False,
    ) -> SpecValidationOutcome:
        store, sqlite = self._open_stores(csep_root)
        from specforge.domain.errors import SpecForgeError
        from specforge.engines.validation.engine import review_execution as sf_review

        try:
            outcome = sf_review(
                store,
                sqlite,
                spec_id,
                approve=approve,
                reviewer=reviewer,
                notes=notes,
                accept_findings=accept_findings,
            )
        except SpecForgeError as exc:
            raise GateViolationError(f"CSEP L6 human review failed: {exc}") from exc

        return self._to_validation_outcome(outcome)

    def cancel_execution(
        self,
        csep_root: Path,
        *,
        actor: str = "owner",
        reason: str = "Cancelled by user",
        discard: bool = False,
    ) -> str:
        store, sqlite = self._open_stores(csep_root)
        from specforge.domain.errors import SpecForgeError
        from specforge.engines.execution.controller import cancel_execution as sf_cancel

        try:
            return str(sf_cancel(store, sqlite, reason=reason, by=actor, discard=discard))
        except SpecForgeError as exc:
            raise GateViolationError(f"CSEP cancel failed: {exc}") from exc

    @staticmethod
    def _to_validation_outcome(outcome: Any) -> SpecValidationOutcome:
        b = outcome.bundle
        sc = b.scope_check
        violations = [
            *sc.violations,
            *sc.protected_path_violations,
            *sc.schema_change_violations,
            *sc.secret_scan_violations,
        ]
        passed_checks = sum(1 for c in b.automated_checks if c.passed)
        return SpecValidationOutcome(
            execution_id=b.execution_id,
            spec_id=b.spec_id,
            verdict=b.verdict,
            new_status=str(outcome.new_status),
            scope_passed=bool(sc.passed),
            scope_violations=violations,
            automated_checks_passed=passed_checks,
            automated_checks_total=len(b.automated_checks),
            evidence_path=str(outcome.evidence_path),
            report_path=str(outcome.report_path),
            evidence_sha256=str(b.evidence_sha256 or ""),
            auto_unlocked=list(outcome.auto_unlocked),
        )
