---
name: ragforge-decision
description: >-
  Guides deterministic RAGForge AI constraint normalization, 6-dimensional strategy selection,
  7D weighted scoring, Cost/Latency range estimation, Data-Reality confidence caps, and Gate G4
  architecture approvals. Use whenever comparing RAG architectures or reviewing ADR-RAG decisions.
---

# RAGForge AI — Deterministic Architecture Decision & Gate G4 Workflow

## Core Rules (Non-Negotiable)
1. **Deterministic Python engine only:** Never invent heuristic scores, latency numbers, or monthly cost figures in LLM prose. Always execute `ragforge decision candidates` or `ragforge decision recommend`.
2. **Hard constraints are never overridden by scores:** Candidates failing `RULE-COMPAT-001`, `RULE-MODALITY-001`, `RULE-LATENCY-001`, `RULE-BUDGET-001`, `RULE-DEPLOY-001`, `RULE-ACL-001`, `RULE-PROVIDER-001`, or `RULE-RISK-001` remain excluded regardless of weights.
3. **Honest planning ranges (`ADR-008`):** Present P95 latency (`low–high ms`) and monthly cost (`$low–$high/mo`) strictly as deterministic planning estimates (`is_planning_estimate=true`), never as measured SLAs.
4. **Data-Reality Confidence Cap:** Without observed `DataReadinessEvidence` sample profiling, confidence is capped at `medium` (and `low` for `--provisional` triage). Always surface the emitted **Day-1 Validation Spikes**.
5. **Legal G4 state machine:** `proposed -> under_review -> approved | rejected | revision_required`. Direct `proposed -> approved` shortcuts are forbidden. `R3`/`R4` approvals require explicit `--reviewer-signoff`.

## CLI Workflow Reference
- Inspect catalogues: `ragforge catalog strategies`, `ragforge catalog providers`, `ragforge catalog check-compat <ids...>`
- Provisional triage (read-only, watermarked): `ragforge decision recommend --provisional -w <dir>`
- Official recommendation (requires G1): `ragforge decision recommend --actor <owner> [--weights-json '{...}'] -w <dir>`
- Gate G4 review & approval:
  - `ragforge decision review <ADR-ID> --actor <owner> -w <dir>`
  - `ragforge decision approve <ADR-ID> --actor <owner> --rationale "<reason>" [--reviewer-signoff <name>] -w <dir>`
  - `ragforge decision reject <ADR-ID> --actor <reviewer> --rationale "<reason>" -w <dir>`
  - `ragforge decision revise <ADR-ID> --actor <owner> --reason "<reason>" -w <dir>`
- Change-impact check after reopening G1: `ragforge gate impact --from-version 1 -w <dir>`
