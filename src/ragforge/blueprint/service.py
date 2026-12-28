"""Application service orchestrating sanitized SolutionBlueprint persistence & export bundles (RF-010A)."""

from __future__ import annotations

from pathlib import Path

from ragforge.blueprint.exporter import build_solution_blueprint, render_blueprint_markdown
from ragforge.blueprint.specforge_mapper import build_specforge_handoff_bundle
from ragforge.domain import (
    RAGForgeModel,
    SolutionBlueprint,
    StateTransitionRecord,
    dump_json,
    dump_yaml,
    validate_project_transition,
)
from ragforge.errors import ApprovalRequiredError, SchemaValidationError
from ragforge.governance.store import AuditEvent, ProjectStore


class BlueprintExportResult(RAGForgeModel):
    """Structured summary of all files written by a sanitized blueprint export."""

    blueprint_id: str
    output_dir: str
    persisted_blueprint_path: str
    files_written: list[str]


class BlueprintService:
    """Builds, persists, and exports sanitized SolutionBlueprints and SpecForge handoff bundles."""

    def __init__(self, store: ProjectStore, workspace_root: Path) -> None:
        self.store = store
        self.workspace_root = workspace_root.resolve()

    def export(
        self,
        *,
        actor: str = "owner",
        decision_id: str | None = None,
        output_dir: Path | None = None,
        expected_etag: str | None = None,
    ) -> tuple[SolutionBlueprint, BlueprintExportResult]:
        """Build, persist, and export an approved `SolutionBlueprint` + SpecForge handoff bundle."""
        project = self.store.load_project()
        if project.active_use_case_version is None:
            raise ApprovalRequiredError(
                "Cannot export blueprint before G1 Discovery baseline is approved."
            )
        target_decision_id = decision_id or project.active_decision_id
        if not target_decision_id:
            raise ApprovalRequiredError(
                "Cannot export blueprint: no ArchitectureDecision exists. Run `ragforge decision recommend` and approve it first."
            )

        spec = self.store.load_use_case_snapshot(project.active_use_case_version)
        decision = self.store.load_architecture_decision(target_decision_id)
        trace = self.store.load_decision_trace(decision.trace_id)

        # Build sanitized blueprint (enforces G1 + G4 approvals and version alignment)
        existing_blueprints = self.store.list_blueprints()
        bp_seq = len(existing_blueprints) + 1
        blueprint_id = f"BP-{project.project_id}-V{spec.specification_version}-{bp_seq:03d}"

        blueprint = build_solution_blueprint(spec, trace, decision, blueprint_id=blueprint_id)
        blueprint_md = render_blueprint_markdown(blueprint, spec, trace, decision)
        handoff = build_specforge_handoff_bundle(spec, trace, decision, blueprint)

        persisted_path = self.store.save_blueprint(blueprint)

        export_root = (
            output_dir.resolve()
            if output_dir is not None
            else (self.workspace_root / ".ragforge" / "exports" / blueprint.blueprint_id).resolve()
        )
        if ".." in Path(export_root).parts:
            raise SchemaValidationError(f"Invalid output_dir '{export_root}'")

        handoff_dir = export_root / "specforge-handoff"
        handoff_dir.mkdir(parents=True, exist_ok=True)

        files_to_write: list[tuple[Path, str]] = [
            (export_root / "blueprint.yaml", dump_yaml(blueprint)),
            (export_root / "blueprint.json", dump_json(blueprint, indent=2)),
            (export_root / "blueprint.md", blueprint_md),
            (export_root / "architecture.mmd", blueprint.mermaid_diagram),
            (handoff_dir / "prd.md", handoff.prd_markdown),
            (handoff_dir / "requirements.yaml", handoff.requirements_yaml),
            (handoff_dir / "modules.yaml", handoff.modules_yaml),
        ]
        written_paths: list[str] = []
        for path, content in files_to_write:
            path.write_text(content, encoding="utf-8", newline="\n")
            written_paths.append(str(path))

        # Advance project lifecycle to blueprint_approved
        history = list(project.history)
        current_status = project.status
        for nxt in ("blueprint_in_progress", "blueprint_approved"):
            if current_status == nxt:
                continue
            if current_status == "architecture_approved" and nxt == "blueprint_in_progress":
                validate_project_transition(current_status, nxt)
                history.append(
                    StateTransitionRecord(
                        from_state=current_status,
                        to_state=nxt,
                        actor=actor,
                        reason=f"Generating SolutionBlueprint {blueprint.blueprint_id}.",
                    )
                )
                current_status = nxt
            elif current_status == "blueprint_in_progress" and nxt == "blueprint_approved":
                validate_project_transition(current_status, nxt)
                history.append(
                    StateTransitionRecord(
                        from_state=current_status,
                        to_state=nxt,
                        actor=actor,
                        reason=f"Exported sanitized SolutionBlueprint {blueprint.blueprint_id}.",
                    )
                )
                current_status = nxt

        completed = list(project.completed_gates)
        if "G5" not in completed:
            completed.append("G5")

        updated_project = project.model_copy(
            update={
                "status": current_status,
                "completed_gates": completed,
                "active_blueprint_id": blueprint.blueprint_id,
                "next_action": "execute_day1_validation_spikes_or_hand_off_to_specforge",
                "history": history,
            }
        )
        self.store.save_project(
            updated_project, expected_etag=expected_etag or project.revision_etag
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="blueprint_exported",
                artifact_type="SolutionBlueprint",
                artifact_id=blueprint.blueprint_id,
                artifact_version=blueprint.artifact_version,
                details={
                    "decision_id": decision.decision_id,
                    "output_dir": str(export_root),
                    "files_count": len(written_paths),
                },
            )
        )

        return blueprint, BlueprintExportResult(
            blueprint_id=blueprint.blueprint_id,
            output_dir=str(export_root),
            persisted_blueprint_path=persisted_path,
            files_written=written_paths,
        )
