"""Application service orchestrating Phase 2 Blueprint-to-CSEP compilation and DAG planning (RF-012)."""

from __future__ import annotations

from pathlib import Path

from ragforge.errors import ApprovalRequiredError, GateViolationError
from ragforge.execution.compiler import compile_blueprint_to_specforge_program
from ragforge.execution.port import (
    CompiledRAGProgram,
    ExecutionKernelPort,
    KernelPlanStatus,
)
from ragforge.execution.specforge_adapter import SpecForgeKernelAdapter
from ragforge.governance.store import AuditEvent, ProjectStore


class ExecutionPlanningService:
    """Compiles approved RAGForge blueprints into the embedded SpecForge CSEP kernel and tracks DAG waves."""

    def __init__(
        self,
        store: ProjectStore,
        workspace_root: Path,
        *,
        kernel: ExecutionKernelPort | None = None,
    ) -> None:
        self.store = store
        self.workspace_root = workspace_root.resolve()
        self.kernel: ExecutionKernelPort = kernel or SpecForgeKernelAdapter()

    @property
    def csep_root(self) -> Path:
        return (self.workspace_root / ".ragforge" / "csep").resolve()

    def compile_plan(
        self,
        *,
        actor: str = "owner",
        blueprint_id: str | None = None,
        force: bool = False,
    ) -> CompiledRAGProgram:
        """Compile the active approved `SolutionBlueprint` into SpecForge CSEP specs & DAG waves."""
        project = self.store.load_project()
        if project.active_use_case_version is None:
            raise ApprovalRequiredError(
                "Cannot compile CSEP plan: G1 Discovery baseline is not approved."
            )
        target_bp_id = blueprint_id or project.active_blueprint_id
        if not target_bp_id:
            raise ApprovalRequiredError(
                "Cannot compile CSEP plan: no approved SolutionBlueprint exported yet. "
                "Run `ragforge blueprint export` first."
            )

        blueprint = self.store.load_blueprint(target_bp_id)
        spec = self.store.load_use_case_snapshot(blueprint.use_case_snapshot_version)
        decision = self.store.load_architecture_decision(
            blueprint.decision_id, version=blueprint.decision_version
        )
        trace = self.store.load_decision_trace(decision.trace_id)

        compiled = compile_blueprint_to_specforge_program(
            spec, trace, decision, blueprint, project_name=project.name
        )

        # Persist initial parameterized rag_config.yaml template alongside CSEP workspace
        self.csep_root.mkdir(parents=True, exist_ok=True)
        rag_config_path = self.csep_root / "rag_config.yaml"
        rag_config_path.write_text(compiled["rag_config_yaml"], encoding="utf-8", newline="\n")

        validation = self.kernel.initialize_program(
            self.csep_root,
            project_name=compiled["project_name"],
            project_slug=compiled["project_slug"],
            codebase_root=str(self.workspace_root),
            constitution_md=compiled["constitution_md"],
            tech_stack=compiled["tech_stack"],
            prd_md=compiled["prd_md"],
            requirements=compiled["requirements"],
            modules=compiled["modules"],
            features=compiled["features"],
            objectives=compiled["objectives"],
            specs=compiled["specs"],
            validation_commands=compiled["validation_commands"],
            protected_paths=compiled["protected_paths"],
            actor=actor,
            force=force,
        )
        if not validation.passed:
            raise GateViolationError(
                f"Compiled CSEP program failed embedded kernel validation ({len(validation.blockers)} blockers): "
                + "; ".join(validation.blockers[:5]),
                details={"blockers": validation.blockers},
            )

        plan = self.kernel.build_plan(self.csep_root, write=True)
        info = self.kernel.kernel_info(self.csep_root)

        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="csep_plan_compiled",
                artifact_type="CompiledRAGProgram",
                artifact_id=blueprint.blueprint_id,
                artifact_version=blueprint.artifact_version,
                details={
                    "kernel_name": info.kernel_name,
                    "kernel_version": info.kernel_version,
                    "spec_count": len(plan.order),
                    "waves": len(plan.waves),
                    "validation_score": validation.overall_score,
                },
            )
        )

        return CompiledRAGProgram(
            project_id=project.project_id,
            blueprint_id=blueprint.blueprint_id,
            decision_id=decision.decision_id,
            kernel_name=info.kernel_name,
            kernel_version=info.kernel_version,
            csep_root=info.csep_root,
            rag_config_path=str(rag_config_path),
            spec_ids=plan.order,
            validation=validation,
            plan=plan,
        )

    def status(self) -> KernelPlanStatus:
        """Return live DAG wave plan and spec lifecycle statuses."""
        return self.kernel.status(self.csep_root)

    def next_ready(self) -> str | None:
        """Return the next eligible ready specification ID."""
        return self.kernel.next_ready(self.csep_root)

    def approve_specs(
        self,
        spec_ids: list[str],
        *,
        actor: str,
        note: str | None = None,
    ) -> list[str]:
        """Approve compiled specs through the kernel's human-approval state machine."""
        messages = self.kernel.approve_specs(
            self.csep_root, spec_ids=spec_ids, actor=actor, note=note
        )
        project = self.store.load_project()
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="csep_specs_approved",
                artifact_type="CompiledRAGProgram",
                artifact_id=project.active_blueprint_id or project.project_id,
                artifact_version=1,
                details={"spec_ids": spec_ids, "transitions": messages},
            )
        )
        return messages
