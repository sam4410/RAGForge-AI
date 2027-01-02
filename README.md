# RAGForge AI

**Problem-first, deterministic, architecture-led engineering framework for enterprise Retrieval-Augmented Generation (RAG) applications.**

RAGForge AI guides architects and engineers from an informal business problem through structured discovery, risk assessment, non-RAG feasibility checks, composable multi-dimensional RAG architecture selection, explicit human approvals, and versioned solution blueprints—delivered across a **Python CLI**, **React/Next.js Web Form UI**, and **Claude Code / Antigravity plugins**.

## Current Milestone Status

See [docs/progress-tracker.md](docs/progress-tracker.md) for a plain-language log of everything completed and upcoming.

- `RF-001` Repository assessment, gap analysis, and locked ADRs (`ADR-001`–`ADR-007`) — **Completed**
- `RF-002` Project foundation, CI checks, typed configuration, and ADRs — **Completed & Pushed**
- `RF-003` Canonical schemas, JSON Schema export, state machines, and `ADR-008` refinements (Milestone M1) — **Completed & Pushed**
- `RF-004` Adaptive 9-section questionnaire, 7 conditional branches, `.ragforge/` FileStore, and `discover` CLI — **Completed & Pushed**
- `RF-005` Deterministic 1–5 risk rubric, contradiction detection, G1 gate, and immutable snapshots (Milestone M2) — **Completed & Pushed**
- `RF-006` Brief-First AI clarification adapter (handbook-aligned LangChain OpenAI & Google Gemini + anti-fabrication & prompt-injection guards) — **Completed & Pushed**
- `RF-007` Versioned 6-dimensional strategy catalogue (33 patterns), handbook-aligned provider registry (25 providers), and compatibility engine — **Completed & Pushed**
- `RF-008` Deterministic constraint normalizer, non-RAG evaluator, curated 4–5 archetype composer, provider matcher, and live-verified Gemini 3.5 Flash Lite adapter — **Completed & Pushed**
- `RF-009` Deterministic 7D scoring engine, cost/latency range estimator, complexity penalty, Data-Reality confidence cap, Day-1 validation spikes, `DecisionTrace` & `ADR-RAG` generator (Milestone M3) — **Completed & Pushed**
- `RF-010A` G4 architecture approvals, deterministic change-impact analyzer, fail-closed secret/PII sanitizer, sanitized `SolutionBlueprint` export (YAML/JSON/MD/Mermaid/`EvaluationPlan`), and SpecForge handoff bundle — **Completed & Pushed**
- `RF-010B` FastAPI REST API, loopback-safe `ragforge ui` server, and Next.js 15 / React 19 / TypeScript / Tailwind Web Form UI (`output: "export"` for online & offline local use) — **Completed & Pushed**
- `RF-010C` Claude Code & Antigravity plugin bundles (Tier 1 core commands/skills/hooks + Tier 2 curated Dec 2026 LangChain v1.x handbook skills, Milestone M4) — **Completed & Pushed**
- `RF-011` 3 canonical enterprise benchmarks, 9-case negative & security test matrix (`SEC-01`–`SEC-09`), opt-in redacted LangSmith adapter, and `uv build` release packaging (MVP 1 Release Gate) — **Completed & Tagged (`v0.1.0`)**
- `RF-012` Embedded SpecForge `v1.10.1` CSEP kernel behind `ExecutionKernelPort`, Blueprint-to-RAG-Specs compiler (streaming multi-source connectors, LangChain v1.x constitution, `rag_config.yaml`), DAG waves, `ragforge plan` CLI & contract tests (Phase 2) — **Completed & Pushed**
- `RF-013` Coding Agent Execution Adapters (`Claude Code`, `Antigravity`, `Assisted` via `ragforge execute|verify|review|cancel`), Stdio MCP Server (`ragforge mcp`, zero human-gate bypass), and Unified PreToolUse Scope + RAG Guard Hook (Phase 2) — **Completed & Pushed**
- `RF-014` Next.js Web Control Plane Execution View (Stage 5 CSEP Execution: DAG Waves board, human spec approval, live Active Contract Scope guard card, focused Context/Skills & `rag_config.yaml` inspector, and L6 Human Review UI) + 8 Phase 2 FastAPI REST endpoints — **Completed & Pushed**
- `RF-015` Loop B Empirical RAG Lab (`GoldenDataset`, `LocalDeterministicRAGEvaluator` chunking/hybrid/rerank/ACL sweeps, winning `rag_config.yaml` promotion, deterministic `G9`/`G10` empirical gates, `ragforge experiment` / `ragforge eval check` CLI, MCP tools, FastAPI routes, and Next.js Stage 6 Experiment Lab UI) — **Completed & Tagged (`v0.2.0` — Phase 2 Complete!)**

## Local Development Setup

Requires Python `>=3.12` and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
uv run ruff check src tests
uv run mypy src tests
uv run pytest
uv run ragforge version
uv run ragforge doctor
```

## Architecture Decision Records

See [docs/adr/README.md](docs/adr/README.md) for all approved product and architecture decisions (`ADR-001`–`ADR-007`).
