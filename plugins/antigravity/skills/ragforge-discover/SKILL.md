---
name: ragforge-discover
description: >-
  Guides adaptive 9-section RAGForge AI Discovery, Brief-First extraction, consequence-based
  R1-R4 risk classification, contradiction resolution, and Gate G1 approval. Use whenever
  starting or resuming RAG requirements discovery or checking G1 readiness.
---

# RAGForge AI — Adaptive Discovery & Gate G1 Workflow

## Core Rules (Non-Negotiable)
1. **Problem-first, never RAG-by-default:** Always evaluate `A5` (whether plain keyword search, read-only SQL, or rules solve the problem without RAG).
2. **Never fabricate or silently infer missing mandatory fields:** Leave unanswered fields unset or mark them `unknown` / `not_applicable` explicitly.
3. **AI-extracted answers are always `assumed`:** Brief-First extraction (`ragforge discover ingest-brief`) requires exact verbatim quotes and MUST be confirmed by a human (`ragforge discover confirm <QID>`) before high-trust reliance.
4. **Consequence-based risk only (`R1`–`R4`):** Risk tier is computed deterministically from E1–E6 consequence scores (`ragforge risk assess`), never from industry labels alone. `R3`/`R4` downgrades require an independent approver (`approved_by != actor`).
5. **Completeness % never bypasses Gate G1:** All 8 exit criteria (`G1-01`–`G1-08`) must pass before `ragforge gate approve-g1` seals an immutable SHA-256 snapshot.

## CLI Workflow Reference
- Initialize workspace: `ragforge init -p <ID> -n "<Name>" -o <Owner> --mode greenfield|brownfield_audit -w <dir>`
- Brief-First intake: `ragforge discover ingest-brief --text "<brief>" -w <dir> --json`
- Resume & list questions: `ragforge discover resume -w <dir>` / `ragforge discover questions --unanswered-only -w <dir>`
- Record answer: `ragforge discover answer <QID> --value "<val>" --status confirmed|unknown|not_applicable -w <dir>`
- Delegate section: `ragforge discover assign-section <A-I> <assignee> -w <dir>`
- Risk & G1 gate: `ragforge risk assess --review-owner <name> -w <dir>` -> `ragforge gate check-g1 -w <dir>`
- Resolve contradiction: `ragforge gate resolve-contradiction <ID> --note "<note>" --by <actor> -w <dir>`
- Approve G1 baseline: `ragforge gate approve-g1 --actor <owner> --rationale "<reason>" -w <dir>`
- Reopen for change request: `ragforge gate reopen-g1 --actor <owner> --reason "<reason>" -w <dir>`
