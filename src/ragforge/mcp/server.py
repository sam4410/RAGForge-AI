"""RAGForge AI Stdio MCP Server (RF-013).

Exposes read-only governance resources (`ragforge://...`) and strictly bounded tools
so AI coding agents (Claude Code, Antigravity) can inspect project/CSEP status, pull
focused spec context packs + `rag_config.yaml` + Dec 2026 LangChain v1.x skill pointers,
submit implementation reports, and run independent L4/L5 verification.

SECURITY INVARIANT:
  MCP tools are model-invoked. Human-authority governance gates (G1 discovery approval,
  G4 architecture decision approval, CSEP spec approval, L6 human execution acceptance,
  and execution cancellation) MUST NEVER be registered as MCP tools.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ragforge import PRODUCT_NAME, __version__
from ragforge.errors import ConfigurationError, RAGForgeError
from ragforge.execution import (
    ALL_CURATED_LANGCHAIN_SKILLS,
    ExecutionPlanningService,
    ExecutionRunnerService,
)
from ragforge.experiments import EmpiricalGateId, ExperimentService
from ragforge.infrastructure.file_store import FileProjectStore

# Explicitly forbidden human-authority operations that MUST NEVER be exposed via MCP.
FORBIDDEN_MCP_ACTIONS: tuple[str, ...] = (
    "approve_g1",
    "approve_architecture",
    "approve_decision",
    "approve_specs",
    "review_execution",
    "accept_execution",
    "reject_execution",
    "authorize_execution",
    "cancel_execution",
    "override_risk",
    "promote_variant",
    "signoff_g10",
)

REGISTERED_MCP_TOOLS: tuple[str, ...] = (
    "ragforge_status",
    "ragforge_plan_next",
    "ragforge_get_spec_context",
    "ragforge_plan_compile",
    "ragforge_submit_implementation_report",
    "ragforge_validate_spec",
    "ragforge_list_langchain_skills",
    "ragforge_list_experiments",
    "ragforge_eval_check",
)

SERVER_INSTRUCTIONS = (
    "RAGForge AI Stdio MCP Server. "
    "Use read-only tools and resources to inspect RAGForge governance status, compiled CSEP DAG waves, "
    "focused spec context packs, `rag_config.yaml`, and curated Dec 2026 LangChain v1.x skills. "
    "Never modify files outside the active ExecutionContract, never edit `.ragforge/` governance state "
    "directly, submit `ragforge_submit_implementation_report` after implementing, and call "
    "`ragforge_validate_spec` to run independent L4/L5 verification. Human governance approvals "
    "(G1, G4, spec approval, L6 sign-off) are intentionally unavailable over MCP and must be performed "
    "by a human via the `ragforge` CLI or Web Form UI."
)


class RagForgeMCPService:
    """Testable service layer backing the RAGForge AI Stdio MCP Server."""

    def __init__(self, workspace: Path | None = None) -> None:
        self.workspace = (workspace or Path(".")).resolve()

    def _store(self) -> FileProjectStore:
        return FileProjectStore(self.workspace)

    def _planner(self) -> ExecutionPlanningService:
        return ExecutionPlanningService(self._store(), self.workspace)

    def _runner(self) -> ExecutionRunnerService:
        return ExecutionRunnerService(self._store(), self.workspace)

    def get_status(self) -> dict[str, Any]:
        """Return project metadata, governance baseline state, CSEP plan summary, and active execution."""
        store = self._store()
        project = store.load_project()
        payload: dict[str, Any] = {
            "product": PRODUCT_NAME,
            "version": __version__,
            "workspace": str(self.workspace),
            "project": {
                "project_id": project.project_id,
                "name": project.name,
                "owner": project.owner,
                "status": str(project.status),
                "active_use_case_version": project.active_use_case_version,
                "active_decision_id": project.active_decision_id,
                "active_blueprint_id": project.active_blueprint_id,
            },
            "csep_compiled": False,
            "plan": None,
            "active_execution": None,
        }
        try:
            plan = self._planner().status()
            scope = self._runner().active_scope()
            payload["csep_compiled"] = True
            payload["plan"] = plan.model_dump(mode="json")
            payload["active_execution"] = scope.model_dump(mode="json") if scope else None
        except RAGForgeError:
            # Workspace has not compiled a CSEP plan yet — still return project governance status.
            pass
        return payload

    def plan_next(self) -> dict[str, Any]:
        """Return next eligible ready specification, DAG waves, and critical path."""
        plan = self._planner().status()
        scope = self._runner().active_scope()
        guidance = (
            f"Finish active execution {scope.execution_id} ({scope.spec_id}) first and run `ragforge_validate_spec`."
            if scope is not None
            else (
                f"Next ready spec is {plan.next_spec_id}. Inspect context via `ragforge_get_spec_context` "
                f"and have a human start execution via `ragforge execute {plan.next_spec_id}`."
                if plan.next_spec_id
                else "No eligible ready spec. Ask a human to approve compiled specs (`ragforge plan approve all --actor <you>`) or resolve blockers."
            )
        )
        return {
            "kernel_name": plan.kernel_name,
            "kernel_version": plan.kernel_version,
            "next_spec_id": plan.next_spec_id,
            "ready": plan.ready,
            "active": plan.active,
            "critical_path": plan.critical_path,
            "waves": [w.model_dump(mode="json") for w in plan.waves],
            "guidance": guidance,
        }

    def get_spec_context(self, spec_id: str) -> dict[str, Any]:
        """Return focused CSEP context markdown, `rag_config.yaml`, recommended skills, and active scope."""
        pack = self._runner().get_spec_context(spec_id)
        return pack.model_dump(mode="json")

    def plan_compile(self, *, actor: str = "mcp-agent", force: bool = False) -> dict[str, Any]:
        """Compile an ALREADY G1/G4-approved SolutionBlueprint into CSEP specs (never bypasses human gates)."""
        compiled = self._planner().compile_plan(actor=actor, force=force)
        return compiled.model_dump(mode="json")

    def submit_implementation_report(
        self,
        *,
        summary: str,
        verified: list[str] | None = None,
        not_verified: list[str] | None = None,
        gotchas: list[str] | None = None,
        follow_ups: list[str] | None = None,
        by: str = "mcp-agent",
    ) -> dict[str, Any]:
        """Submit the coding agent's structured implementation report for the active execution."""
        return self._runner().submit_implementation_report(
            summary=summary,
            verified=verified,
            not_verified=not_verified,
            gotchas=gotchas,
            follow_ups=follow_ups,
            by=by,
        )

    def validate_spec(
        self, *, unverified_gaps: list[str] | None = None
    ) -> dict[str, Any]:
        """Run independent L4/L5 verification and seal the EvidenceBundle (never auto-completes L6)."""
        outcome = self._runner().verify(
            actor="ragforge-mcp-validator", unverified_gaps=unverified_gaps
        )
        return outcome.model_dump(mode="json")

    def list_langchain_skills(self) -> dict[str, Any]:
        """Return the curated Dec 2026 LangChain v1.x skills shipped with RAGForge AI."""
        return {
            "baseline": "LangChain v1.x / LangGraph v1.x / LangSmith (Dec 2026 Handbook)",
            "skills": list(ALL_CURATED_LANGCHAIN_SKILLS),
        }

    def list_experiments(self) -> dict[str, Any]:
        """Return persisted Loop B Golden Datasets, RAGExperiments, and latest G9/G10 reports."""
        svc = ExperimentService(self._store(), self.workspace)
        g9 = svc.load_latest_gate_report("G9")
        g10 = svc.load_latest_gate_report("G10")
        return {
            "datasets": [d.model_dump(mode="json") for d in svc.list_datasets()],
            "experiments": [e.model_dump(mode="json") for e in svc.list_experiments()],
            "latest_g9": g9.model_dump(mode="json") if g9 else None,
            "latest_g10": g10.model_dump(mode="json") if g10 else None,
        }

    def eval_check(
        self,
        *,
        gate: EmpiricalGateId = "G9",
        experiment_id: str | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate G9 or G10 empirical gate read-only (never records human G10 sign-off over MCP)."""
        svc = ExperimentService(self._store(), self.workspace)
        report = svc.check_gate(gate, experiment_id=experiment_id, run_id=run_id)
        return report.model_dump(mode="json")


def create_mcp_server(workspace: Path | None = None) -> Any:
    """Create and configure the RAGForge AI Stdio MCP Server using `mcp>=2.0.0`."""
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
        from mcp.types import ToolAnnotations
    except ImportError as exc:
        raise ConfigurationError(
            "MCP server dependency `mcp` is not installed. "
            "Install the optional execution extra via `uv sync --extra execution`."
        ) from exc

    svc = RagForgeMCPService(workspace=workspace)
    mcp = MCPServer(
        name="ragforge-ai",
        title="RAGForge AI — Enterprise RAG Architecture & CSEP Execution",
        version=__version__,
        instructions=SERVER_INSTRUCTIONS,
    )

    read_only_ann = ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
    governed_write_ann = ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    )

    def tool(**kwargs: Any) -> Callable[[Callable[..., Any]], Any]:
        def register(fn: Callable[..., Any]) -> Any:
            @functools.wraps(fn)
            def relay(*args: Any, **kw: Any) -> Any:
                try:
                    return fn(*args, **kw)
                except (RAGForgeError, ValueError) as exc:
                    raise ToolError(str(exc)) from exc

            return mcp.tool(**kwargs)(relay)

        return register

    @mcp.resource(
        "ragforge://status",
        name="ragforge_workspace_status",
        description="Current RAGForge AI governance status, CSEP DAG waves, and active execution contract.",
        mime_type="application/json",
    )
    def res_status() -> str:
        return json.dumps(svc.get_status(), indent=2)

    @mcp.resource(
        "ragforge://skills/langchain",
        name="ragforge_langchain_skills",
        description="Curated Dec 2026 LangChain v1.x skills shipped with RAGForge AI.",
        mime_type="application/json",
    )
    def res_skills() -> str:
        return json.dumps(svc.list_langchain_skills(), indent=2)

    @tool(
        name="ragforge_status",
        description="Inspect RAGForge AI project status, G1/G4 governance baseline, compiled CSEP DAG, and active execution contract.",
        annotations=read_only_ann,
    )
    def tool_status() -> dict[str, Any]:
        return svc.get_status()

    @tool(
        name="ragforge_plan_next",
        description="Return the next ready CSEP specification ID, topological DAG waves, critical path, and guidance.",
        annotations=read_only_ann,
    )
    def tool_plan_next() -> dict[str, Any]:
        return svc.plan_next()

    @tool(
        name="ragforge_get_spec_context",
        description=(
            "Retrieve the focused CSEP context markdown for a compiled SPEC-*, along with externalized "
            "`rag_config.yaml`, recommended Dec 2026 LangChain v1.x skills, and active contract boundaries."
        ),
        annotations=read_only_ann,
    )
    def tool_get_spec_context(spec_id: str) -> dict[str, Any]:
        return svc.get_spec_context(spec_id)

    @tool(
        name="ragforge_plan_compile",
        description=(
            "Compile an already G1/G4-approved RAGForge SolutionBlueprint into embedded SpecForge CSEP "
            "specifications and DAG waves. Refuses if G1/G4 human approvals are missing."
        ),
        annotations=governed_write_ann,
    )
    def tool_plan_compile(actor: str = "mcp-agent", force: bool = False) -> dict[str, Any]:
        return svc.plan_compile(actor=actor, force=force)

    @tool(
        name="ragforge_submit_implementation_report",
        description=(
            "Submit the coding agent's structured implementation report (summary, verified checks, "
            "unverified items, gotchas, follow-ups) for the active execution before calling `ragforge_validate_spec`."
        ),
        annotations=governed_write_ann,
    )
    def tool_submit_implementation_report(
        summary: str,
        verified: list[str] | None = None,
        not_verified: list[str] | None = None,
        gotchas: list[str] | None = None,
        follow_ups: list[str] | None = None,
        by: str = "mcp-agent",
    ) -> dict[str, Any]:
        return svc.submit_implementation_report(
            summary=summary,
            verified=verified,
            not_verified=not_verified,
            gotchas=gotchas,
            follow_ups=follow_ups,
            by=by,
        )

    @tool(
        name="ragforge_validate_spec",
        description=(
            "Run SpecForge's independent L4 Git diff scope guard, L1-L3 automated checks, and L5 conformance "
            "validation on the active execution, sealing an immutable EvidenceBundle. Never auto-approves L6 human review."
        ),
        annotations=governed_write_ann,
    )
    def tool_validate_spec(unverified_gaps: list[str] | None = None) -> dict[str, Any]:
        return svc.validate_spec(unverified_gaps=unverified_gaps)

    @tool(
        name="ragforge_list_langchain_skills",
        description="List curated Dec 2026 LangChain v1.x, LangGraph v1.x, and LangSmith skills shipped by RAGForge AI.",
        annotations=read_only_ann,
    )
    def tool_list_langchain_skills() -> dict[str, Any]:
        return svc.list_langchain_skills()

    @tool(
        name="ragforge_list_experiments",
        description="List Loop B Golden Datasets, RAGExperiment sweep results, and latest G9/G10 empirical gate reports.",
        annotations=read_only_ann,
    )
    def tool_list_experiments() -> dict[str, Any]:
        return svc.list_experiments()

    @tool(
        name="ragforge_eval_check",
        description=(
            "Check the deterministic G9 (Empirical RAG Quality) or G10 (Release Readiness) gate "
            "against the approved EvaluationPlan thresholds. Never promotes variants or signs off G10."
        ),
        annotations=read_only_ann,
    )
    def tool_eval_check(
        gate: str = "G9",
        experiment_id: str | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        upper = gate.upper()
        if upper not in ("G9", "G10"):
            raise ValueError(f"Unsupported gate '{gate}'. Expected 'G9' or 'G10'.")
        gate_id: EmpiricalGateId = upper  # type: ignore[assignment]
        return svc.eval_check(gate=gate_id, experiment_id=experiment_id, run_id=run_id)

    return mcp


def run_stdio_server(workspace: Path | None = None) -> None:
    """Run the RAGForge AI Stdio MCP Server until EOF."""
    server = create_mcp_server(workspace=workspace)
    server.run(transport="stdio")
