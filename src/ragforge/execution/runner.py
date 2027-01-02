"""Application service orchestrating Phase 2 CSEP coding-agent execution & verification (RF-013)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ragforge.execution.port import (
    ActiveExecutionScope,
    AgentAdapterName,
    ExecutionKernelPort,
    SpecContextPack,
    SpecExecutionResult,
    SpecValidationOutcome,
)
from ragforge.execution.specforge_adapter import SpecForgeKernelAdapter
from ragforge.governance.store import AuditEvent, ProjectStore

_TIER2_SKILL_MAP: dict[str, list[str]] = {
    "CORE": ["langchain-v1-core-and-models", "ragforge-security-guardrails"],
    "INGEST": ["langchain-rag-ingestion-and-retrieval", "langchain-v1-core-and-models"],
    "RET": ["langchain-rag-ingestion-and-retrieval", "ragforge-security-guardrails"],
    "ORCH": [
        "langgraph-stateful-rag",
        "langchain-agents-tools-and-mcp",
        "langchain-v1-core-and-models",
    ],
    "API": ["langchain-v1-core-and-models", "ragforge-security-guardrails"],
    "EVAL": ["langsmith-observability-and-evals", "langchain-rag-ingestion-and-retrieval"],
}

ALL_CURATED_LANGCHAIN_SKILLS: tuple[dict[str, str], ...] = (
    {
        "name": "langchain-v1-core-and-models",
        "path": "plugins/shared/skills/langchain/langchain-v1-core-and-models/SKILL.md",
        "focus": "Chat models, init_chat_model, structured output, Runnable LCEL, streaming.",
    },
    {
        "name": "langchain-rag-ingestion-and-retrieval",
        "path": "plugins/shared/skills/langchain/langchain-rag-ingestion-and-retrieval/SKILL.md",
        "focus": "Streaming lazy_load connectors, chunking, embeddings, hybrid retrieval, ACL pre-filtering.",
    },
    {
        "name": "langgraph-stateful-rag",
        "path": "plugins/shared/skills/langchain/langgraph-stateful-rag/SKILL.md",
        "focus": "StateGraph, CRAG/Agentic RAG routing, checkpointers, interrupts, bounded loops.",
    },
    {
        "name": "langchain-agents-tools-and-mcp",
        "path": "plugins/shared/skills/langchain/langchain-agents-tools-and-mcp/SKILL.md",
        "focus": "langchain.agents.create_agent, typed @tool definitions, MCP adapters, guardrails.",
    },
    {
        "name": "langsmith-observability-and-evals",
        "path": "plugins/shared/skills/langchain/langsmith-observability-and-evals/SKILL.md",
        "focus": "Opt-in PII-redacted LangSmith tracing, golden datasets, retrieval & faithfulness evals.",
    },
)


def recommend_skills_for_spec(spec_id: str) -> list[str]:
    """Select curated Dec 2026 LangChain v1.x skills relevant to a compiled RAG SPEC unit."""
    upper = spec_id.upper()
    for token, skills in _TIER2_SKILL_MAP.items():
        if f"-{token}-" in upper:
            return list(skills)
    return ["langchain-v1-core-and-models", "ragforge-security-guardrails"]


class ExecutionRunnerService:
    """Runs approved RAG specs through Claude Code, Antigravity, or Assisted adapters with audit logging."""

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

    def active_scope(self) -> ActiveExecutionScope | None:
        """Return active locked ExecutionContract scope if an execution is in progress."""
        return self.kernel.active_scope(self.csep_root)

    def get_spec_context(self, spec_id: str) -> SpecContextPack:
        """Build focused CSEP spec context enriched with `rag_config.yaml` and Tier 2 skills."""
        context_md = self.kernel.get_spec_context(self.csep_root, spec_id)
        rag_cfg_path = self.csep_root / "rag_config.yaml"
        rag_cfg_yaml = rag_cfg_path.read_text(encoding="utf-8") if rag_cfg_path.exists() else None
        return SpecContextPack(
            spec_id=spec_id,
            context_markdown=context_md,
            rag_config_path=str(rag_cfg_path) if rag_cfg_path.exists() else None,
            rag_config_yaml=rag_cfg_yaml,
            recommended_skills=recommend_skills_for_spec(spec_id),
            active_scope=self.kernel.active_scope(self.csep_root),
        )

    def execute(
        self,
        spec_id: str,
        *,
        agent: AgentAdapterName = "assisted",
        actor: str = "owner",
        allow_dirty: bool = False,
        retry: bool = False,
        dry_run: bool = False,
        claude_executable: str = "claude",
    ) -> SpecExecutionResult:
        """Execute (or dry-run) a single approved compiled spec via the selected coding agent.

        Note: Live executions record their immutable audit events inside SpecForge's isolated
        `.ragforge/csep/.specforge/execution/execution-history.jsonl` so `.ragforge/history/audit.jsonl`
        is never mutated mid-execution (preserving clean Git diffs for L4 scope verification).
        Validation (`verify`), L6 review (`review`), and `cancel` append summary events to
        `.ragforge/history/audit.jsonl` once the CSEP scope window closes.
        """
        skills = recommend_skills_for_spec(spec_id)
        return self.kernel.execute_spec(
            self.csep_root,
            spec_id,
            adapter=agent,
            actor=actor,
            allow_dirty=allow_dirty,
            retry=retry,
            dry_run=dry_run,
            claude_executable=claude_executable,
            recommended_skills=skills,
        )

    def submit_implementation_report(
        self,
        *,
        summary: str,
        verified: list[str] | None = None,
        not_verified: list[str] | None = None,
        gotchas: list[str] | None = None,
        follow_ups: list[str] | None = None,
        by: str = "agent",
    ) -> dict[str, Any]:
        """Submit the coding agent's structured report before independent L4/L5 verification."""
        return self.kernel.submit_implementation_report(
            self.csep_root,
            summary=summary,
            verified=verified,
            not_verified=not_verified,
            gotchas=gotchas,
            follow_ups=follow_ups,
            by=by,
        )

    def verify(
        self,
        *,
        actor: str = "ragforge-validator",
        unverified_gaps: list[str] | None = None,
    ) -> SpecValidationOutcome:
        """Run SpecForge's independent L4 scope guard, L1-L3 commands, and L5 conformance checks."""
        outcome = self.kernel.validate_execution(
            self.csep_root, actor=actor, unverified_gaps=unverified_gaps
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="csep_execution_validated",
                artifact_type="SpecExecution",
                artifact_id=outcome.spec_id,
                artifact_version=1,
                details={
                    "execution_id": outcome.execution_id,
                    "verdict": outcome.verdict,
                    "scope_passed": outcome.scope_passed,
                    "evidence_sha256": outcome.evidence_sha256,
                },
            )
        )
        return outcome

    def review(
        self,
        spec_id: str,
        *,
        approve: bool,
        reviewer: str,
        notes: str | None = None,
        accept_findings: bool = False,
    ) -> SpecValidationOutcome:
        """Record L6 human acceptance or rejection (unlocking downstream DAG waves on approval)."""
        outcome = self.kernel.review_execution(
            self.csep_root,
            spec_id,
            approve=approve,
            reviewer=reviewer,
            notes=notes,
            accept_findings=accept_findings,
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=reviewer,
                action="csep_execution_approved" if approve else "csep_execution_rejected",
                artifact_type="SpecExecution",
                artifact_id=spec_id,
                artifact_version=1,
                details={
                    "execution_id": outcome.execution_id,
                    "new_status": outcome.new_status,
                    "auto_unlocked": outcome.auto_unlocked,
                },
            )
        )
        return outcome

    def cancel(
        self,
        *,
        actor: str = "owner",
        reason: str = "Cancelled by user",
        discard: bool = False,
    ) -> str:
        """Cancel the active execution and release the exclusive SQLite WAL lock."""
        msg = self.kernel.cancel_execution(
            self.csep_root, actor=actor, reason=reason, discard=discard
        )
        self.store.append_audit_event(
            AuditEvent(
                actor=actor,
                action="csep_execution_cancelled",
                artifact_type="SpecExecution",
                artifact_id="active",
                artifact_version=1,
                details={"reason": reason, "discard": discard, "message": msg},
            )
        )
        return msg
