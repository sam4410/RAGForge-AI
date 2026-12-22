# ADR-006: SpecForge Blueprint Contract Alignment

- **Status:** Accepted
- **Date:** 2026-12-21
- **Decision Maker:** Product Owner (Manoj Sharma)

## Context

Read-only inspection of the sibling `AI Development Orchestrator` (**SpecForge**) repository confirmed that SpecForge consumes structured program artifacts (`prd.md`, `requirements.yaml`, `modules.yaml` with `ProgramStructure`, objectives, modules, features, and explicit approval history).

## Decision

In `RF-010A`, alongside RAGForge AI's canonical `SolutionBlueprint` (YAML/JSON + readable Markdown + Mermaid diagrams + `EvaluationPlan`), emit a clean, versioned SpecForge-compatible handoff bundle (`prd.md`, `requirements.yaml`, `modules.yaml`) mapped deterministically from the approved `UseCaseSpecification`, `RiskAssessment`, and `ArchitectureDecision`.

## Consequences

- Approved RAGForge AI blueprints are immediately usable both standalone and as verified inputs to SpecForge's specification decomposition and CSEP execution lifecycle (`ADR-007`).
- No secrets, unredacted samples, or unapproved drafts may appear in exported handoff bundles.
