"""Provider-neutral CSEP Execution Kernel port and typed planning models (ADR-007, RF-012)."""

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
