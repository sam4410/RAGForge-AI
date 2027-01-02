"""Execution module: ExecutionKernelPort, embedded SpecForge v1.10.1+ adapter & Blueprint-to-Specs compiler (RF-012)."""

from __future__ import annotations

from ragforge.execution.compiler import (
    build_initial_rag_config,
    build_rag_constitution,
    build_rag_tech_stack,
    compile_blueprint_to_specforge_program,
)
from ragforge.execution.port import (
    CompiledRAGProgram,
    CompiledSpecUnit,
    ExecutionKernelPort,
    KernelInfo,
    KernelPlanStatus,
    KernelPlanWave,
    KernelTaskSummary,
    KernelValidationSummary,
)
from ragforge.execution.service import ExecutionPlanningService
from ragforge.execution.specforge_adapter import SpecForgeKernelAdapter

__all__ = [
    "CompiledRAGProgram",
    "CompiledSpecUnit",
    "ExecutionKernelPort",
    "ExecutionPlanningService",
    "KernelInfo",
    "KernelPlanStatus",
    "KernelPlanWave",
    "KernelTaskSummary",
    "KernelValidationSummary",
    "SpecForgeKernelAdapter",
    "build_initial_rag_config",
    "build_rag_constitution",
    "build_rag_tech_stack",
    "compile_blueprint_to_specforge_program",
]
