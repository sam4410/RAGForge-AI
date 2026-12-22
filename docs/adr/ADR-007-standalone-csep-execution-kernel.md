# ADR-007: Phase 2 Standalone CSEP Execution Kernel via Version-Pinned `specforge`

- **Status:** Accepted
- **Date:** 2026-12-21
- **Decision Maker:** Product Owner (Manoj Sharma)
- **Supersedes:** Section 17.1 & original `CLAUDE.md` line 38 (which deferred all CSEP integration strictly to an external user-managed tool)

## Context

The Product Owner wants **RAGForge AI** to operate as a **completely independent end-to-end product** where users can move from architecture approval directly into progressive, spec-by-spec RAG application development using **Claude Code** and **Antigravity** coding agents. Simultaneously, the sibling `specforge` package (MIT-licensed, same author) already implements ~13,500+ lines of battle-tested CSEP execution governance (`ExecutionContract`, SQLite WAL locking, Git diff scope guards, `execution_guard.py`, crash recovery, SHA-256 `EvidenceBundle`, and `ClaudeCode`/`Antigravity` adapters) and is actively releasing `v1.9.3` -> `v1.10.x`.

## Decision

Embed `specforge` as an **internal CSEP execution kernel** in **Phase 2 (`RF-012`–`RF-015`)**, isolated cleanly from RAGForge AI's core:

1. **Zero dependency in MVP 1 (`RF-001`–`RF-011`):** Do not add `specforge` to `pyproject.toml` until `RF-012`, avoiding churn while SpecForge ships `v1.9.3` -> `v1.10.x`.
2. **Anti-corruption port (`ragforge.execution.ExecutionKernelPort`):** Domain, workflow, CLI, and Web UI modules never import `specforge` directly. Only one thin adapter (`src/ragforge/infrastructure/csep_specforge.py`) invokes SpecForge's public boundary.
3. **Semver range + exact lock:** In `RF-012`, declare a compatible semver range (e.g., `specforge>=1.10.0,<2.0.0`) in `pyproject.toml` and pin exact resolved releases + hashes in `uv.lock`.
4. **One-command verified upgrades:** Maintain `tests/contract/test_specforge_kernel.py` so bumping to any new published SpecForge release is verified via:
   `uv lock --upgrade-package specforge && uv sync && uv run pytest tests/contract/test_specforge_kernel.py`.

## Consequences

- End users install a single standalone product (**RAGForge AI**) with unified CLI, Next.js Web UI, and Claude Code / Antigravity plugins across Discovery -> Architecture -> CSEP Implementation -> RAG Evaluation.
- Zero duplication of CSEP governance logic; SpecForge improvements flow cleanly into RAGForge AI under explicit contract tests.
