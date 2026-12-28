---
name: ragforge-blueprint
description: >-
  Guides sanitized SolutionBlueprint export (YAML, JSON, Markdown, Mermaid, EvaluationPlan) and
  SpecForge handoff bundle generation (prd.md, requirements.yaml, modules.yaml) after G4 approval.
  Use when exporting or reviewing an approved RAG architecture blueprint.
---

# RAGForge AI — Sanitized Blueprint & SpecForge Handoff Workflow

## Core Rules (Non-Negotiable)
1. **Strict approval gate:** Never export or present a `SolutionBlueprint` as official unless both `UseCaseSpecification` (Gate G1) and `ArchitectureDecision` (Gate G4) are formally `approved` and version-aligned.
2. **Fail-closed secret & PII sanitization:** Exported files (`blueprint.{yaml,json,md}`, `architecture.mmd`, `specforge-handoff/{prd.md,requirements.yaml,modules.yaml}`) MUST contain zero API keys, DB credentials, private keys, or unredacted PII.
3. **Separate evaluation layers:** Keep `retrieval`, `context`, `generation`, `citations`, `performance`, `economics`, `operations`, and `security` thresholds distinct — never collapse them into a single opaque quality score.
4. **Immutable exports:** Persisted blueprints in `.ragforge/blueprints/` are immutable; requirement changes require reopening G1, running `ragforge gate impact`, re-recommending, re-approving G4, and exporting a fresh versioned blueprint.

## CLI Workflow Reference
- Export blueprint & SpecForge handoff: `ragforge blueprint export --actor <owner> [-o <output-dir>] -w <dir> --json`
- Launch local Web Form UI to inspect/download visually: `ragforge ui -w <dir>` (loopback `127.0.0.1:8000`, zero Node.js required)
