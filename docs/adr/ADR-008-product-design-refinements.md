# ADR-008: Product Design Refinements from Architecture Critique

- **Status:** Accepted
- **Date:** 2026-12-27
- **Decision Maker:** Product Owner (Manoj Sharma)

## Context

Prior to freezing Milestone M1 (`RF-003`), a critical design review identified seven high-impact adoption, decision-rigor, and execution risks across discovery UX, online/local concurrency, economics transparency, data-reality verification, brownfield projects, and Phase 2 RAG iteration loops.

## Decision

Adopt the following design refinements across MVP 1 and Phase 2:

1. **Structured Discovery Models (Added to `RF-003`):**
   - Typed `ContradictionRecord` (with resolution audit fields; unresolved blocking contradictions legally block `UseCaseSpecification` approval).
   - Typed `OpenQuestion` (with `source_ref`, `blocking_gate`, `assigned_to`, and answer tracking) + `section_owners` for per-section delegation.
   - `Project.engagement_mode` (`greenfield` vs. `brownfield_audit`) and `Project.revision_etag` (optimistic concurrency control for Web API + CLI/plugin writes).
2. **Two-Speed Discovery & Brief-First Intake (`RF-004` / `RF-006` / `RF-010B`):**
   - Support fast brief/document paste to pre-fill `assumption_inferred` draft answers and a clearly watermarked `is_provisional_triage=True` exploratory mode, while strictly requiring full `G1` gate completion before freezing an `ArchitectureDecision` or exporting a `SolutionBlueprint`.
3. **Deterministic Cost/Latency Range Budget & Graduation Triggers (`RF-003` / `RF-008` / `RF-009`):**
   - Attach `CostLatencyEstimate` (`low <= expected <= high` planning ranges + stage/cost breakdown + explicit assumptions) and `graduation_triggers` to `ArchitectureCandidate`.
   - Anchor candidate generation on 4–5 curated architectural archetypes rather than unconstrained Cartesian products.
4. **Data-Reality Confidence Cap & Validation Spikes (`RF-003` / `RF-009` / `RF-010A`):**
   - Whenever `data_readiness` profiling (`DISC-001F`) has not run or critical data properties remain `"unknown"`, cap `DecisionTrace.confidence` at `"medium"` and auto-emit Day-1 `validation_spikes` into `DecisionTrace` and `SolutionBlueprint`.
5. **Dual-Loop Phase 2 Execution (`RF-012`–`RF-015`):**
   - Separate deterministic engineering scaffolding specs (driven by embedded SpecForge CSEP) from empirical RAG quality tuning loops (`RAGExperiment` sweeps against versioned golden datasets).
6. **Clear Surface Ownership (`ADR-002` refinement):**
   - **Next.js Web UI:** Visual discovery wizard, stakeholder delegation/review, side-by-side candidate & cost comparison, Mermaid previews, approvals.
   - **Claude Code & Antigravity Plugins:** In-IDE brief extraction from repo docs, contextual architecture guidance, and Phase 2 CSEP spec execution.
   - **Python CLI (`ragforge`):** Automation, CI/CD gate checks, headless JSON workflows, and launching `ragforge ui` / `ragforge mcp`.

## Consequences

- Prevents breaking schema changes in `RF-005`, `RF-006`, `RF-009`, and `RF-010B` by landing the minimal typed fields before Milestone M1 is frozen.
- Keeps MVP 1 tightly scoped while dramatically increasing real-world enterprise usefulness.
