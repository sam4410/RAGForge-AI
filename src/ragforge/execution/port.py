"""Provider-neutral CSEP Execution Kernel port and typed planning/execution models (ADR-007, RF-012/RF-013)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import Field

from ragforge.domain import RAGForgeModel

CompiledSpecType = Literal[
    "foundation",
    "database",
    "backend",
    "api",
    "frontend",
    "integration",
    "ai",
    "devops",
    "test",
    "acceptance",
    "docs",
]

AgentAdapterName = Literal["assisted", "claude-code", "antigravity"]


class KernelInfo(RAGForgeModel):
    """Metadata describing the embedded CSEP execution kernel."""

    kernel_name: str = Field(min_length=1)
    kernel_version: str = Field(min_length=1)
    csep_root: str = Field(min_length=1)
    available: bool = True


class CompiledSpecUnit(RAGForgeModel):
    """Single deterministic RAG specification unit compiled from an approved SolutionBlueprint."""

    spec_id: str = Field(min_length=1)
    seq: int = Field(ge=1)
    phase: int = Field(ge=0)
    module: str = Field(min_length=1)
    feature: str = Field(min_length=1)
    title: str = Field(min_length=3)
    spec_type: CompiledSpecType = "ai"
    priority: Literal["critical", "high", "medium", "low"] = "high"
    estimate: Literal["S", "M", "L"] = "M"
    depends_on: list[str] = Field(default_factory=list)
    traces: list[str] = Field(default_factory=list)
    files_create: list[str] = Field(default_factory=list)
    files_modify: list[str] = Field(default_factory=list)
    required_checks: list[str] = Field(default_factory=list)
    rel_path: str = Field(min_length=1)
    markdown_body: str = Field(min_length=1)


class KernelValidationSummary(RAGForgeModel):
    """Deterministic validation report returned by the embedded CSEP kernel."""

    passed: bool
    overall_score: int = Field(ge=0, le=100)
    spec_count: int = Field(ge=0)
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class KernelPlanWave(RAGForgeModel):
    """Single topological execution wave inside the dependency DAG."""

    wave_index: int = Field(ge=0)
    spec_ids: list[str] = Field(default_factory=list)


class KernelTaskSummary(RAGForgeModel):
    """Summary of a single compiled spec's live lifecycle status in the kernel registry."""

    spec_id: str
    seq: int
    phase: int
    module: str | None = None
    title: str
    status: str
    depends_on: list[str] = Field(default_factory=list)


class KernelPlanStatus(RAGForgeModel):
    """Complete DAG plan, wave ordering, critical path, and readiness queue."""

    kernel_name: str
    kernel_version: str
    csep_root: str
    total_specs: int = Field(ge=0)
    order: list[str] = Field(default_factory=list)
    waves: list[KernelPlanWave] = Field(default_factory=list)
    critical_path: list[str] = Field(default_factory=list)
    critical_weight: int = Field(ge=0)
    ready: list[str] = Field(default_factory=list)
    active: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    tasks: list[KernelTaskSummary] = Field(default_factory=list)
    next_spec_id: str | None = None


class CompiledRAGProgram(RAGForgeModel):
    """Result returned after compiling an approved SolutionBlueprint into the CSEP kernel."""

    project_id: str
    blueprint_id: str
    decision_id: str
    kernel_name: str
    kernel_version: str
    csep_root: str
    rag_config_path: str
    spec_ids: list[str] = Field(default_factory=list)
    validation: KernelValidationSummary
    plan: KernelPlanStatus


class ActiveExecutionScope(RAGForgeModel):
    """Active SHA-256 locked CSEP execution contract boundaries."""

    execution_id: str
    spec_id: str
    spec_version: str
    adapter: str
    mode: str
    contract_sha256: str
    allowed_create: list[str] = Field(default_factory=list)
    allowed_modify: list[str] = Field(default_factory=list)
    forbidden_paths: list[str] = Field(default_factory=list)
    protected_paths: list[str] = Field(default_factory=list)
    allow_schema_changes: bool = False
    allow_unrelated_modules: bool = False
    context_bundle_path: str = ""


class PreparedSpecExecution(RAGForgeModel):
    """Prepared CSEP execution contract awaiting authorization."""

    execution_id: str
    spec_id: str
    spec_version: str
    adapter: str
    mode: str
    contract_sha256: str
    context_path: str
    run_state: str
    spec_status: str
    allowed_create: list[str] = Field(default_factory=list)
    allowed_modify: list[str] = Field(default_factory=list)
    forbidden_paths: list[str] = Field(default_factory=list)
    protected_paths: list[str] = Field(default_factory=list)
    required_checks: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SpecExecutionResult(RAGForgeModel):
    """Outcome of starting or dry-running a CSEP specification execution via a coding agent."""

    execution_id: str
    spec_id: str
    spec_version: str
    adapter: str
    mode: str
    status: Literal[
        "prepared_dry_run",
        "awaiting_validation",
        "completed",
        "failed",
        "timed_out",
        "cancelled",
    ]
    run_state: str
    spec_status: str
    contract_sha256: str
    context_path: str
    handoff_path: str | None = None
    transcript_path: str | None = None
    command_preview: list[str] = Field(default_factory=list)
    recommended_skills: list[str] = Field(default_factory=list)
    message: str


class SpecValidationOutcome(RAGForgeModel):
    """Independent L4/L5/L6 validation and sealed evidence bundle outcome."""

    execution_id: str
    spec_id: str
    verdict: Literal["completed", "needs_review", "rework_required"]
    new_status: str
    scope_passed: bool
    scope_violations: list[str] = Field(default_factory=list)
    automated_checks_passed: int = Field(ge=0)
    automated_checks_total: int = Field(ge=0)
    evidence_path: str
    report_path: str
    evidence_sha256: str
    auto_unlocked: list[str] = Field(default_factory=list)


class SpecContextPack(RAGForgeModel):
    """Focused CSEP context pack enriched with RAGForge `rag_config.yaml` and LangChain v1.x skills."""

    spec_id: str
    context_markdown: str
    rag_config_path: str | None = None
    rag_config_yaml: str | None = None
    recommended_skills: list[str] = Field(default_factory=list)
    active_scope: ActiveExecutionScope | None = None


class ExecutionKernelPort(Protocol):
    """Strict isolation seam decoupling RAGForge AI from the embedded SpecForge CSEP kernel."""

    def kernel_info(self, csep_root: Path) -> KernelInfo:
        """Return kernel metadata and availability status."""
        ...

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
        """Initialize the isolated CSEP workspace, write specs/requirements, and validate."""
        ...

    def validate(self, csep_root: Path) -> KernelValidationSummary:
        """Run the kernel's deterministic validator on the compiled CSEP workspace."""
        ...

    def build_plan(self, csep_root: Path, *, write: bool = True) -> KernelPlanStatus:
        """Compute topological DAG waves, critical path, conflicts, and ready queue."""
        ...

    def approve_specs(
        self,
        csep_root: Path,
        *,
        spec_ids: list[str],
        actor: str,
        note: str | None = None,
    ) -> list[str]:
        """Approve one or more compiled specs through the kernel's human-approval state machine."""
        ...

    def status(self, csep_root: Path) -> KernelPlanStatus:
        """Return the current DAG plan and per-spec lifecycle statuses."""
        ...

    def next_ready(self, csep_root: Path) -> str | None:
        """Return the next eligible ready specification ID, or None if none are ready."""
        ...

    def get_spec_context(self, csep_root: Path, spec_id: str) -> str:
        """Return focused CSEP context markdown for a compiled specification."""
        ...

    def active_scope(self, csep_root: Path) -> ActiveExecutionScope | None:
        """Return the active locked ExecutionContract scope, or None if idle."""
        ...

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
        """Run CSEP prechecks, lock workspace, and generate SHA-256 ExecutionContract."""
        ...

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
        """Prepare, authorize, and dispatch a spec execution to a coding agent adapter."""
        ...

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
        """Submit the coding agent's structured implementation report for the active execution."""
        ...

    def validate_execution(
        self,
        csep_root: Path,
        *,
        actor: str = "ragforge-validator",
        unverified_gaps: list[str] | None = None,
    ) -> SpecValidationOutcome:
        """Run independent L4 scope guard, L1-L3 commands, and L5 conformance verification."""
        ...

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
        """Record L6 human acceptance or rejection for a `review-pending` execution."""
        ...

    def cancel_execution(
        self,
        csep_root: Path,
        *,
        actor: str = "owner",
        reason: str = "Cancelled by user",
        discard: bool = False,
    ) -> str:
        """Cancel the active execution and release the exclusive workspace lock."""
        ...
