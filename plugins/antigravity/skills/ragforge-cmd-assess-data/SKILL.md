---
name: ragforge-cmd-assess-data
description: >-
  Assess declared data sources, modalities, conditional follow-up gaps, Data-Reality confidence caps, and Day-1 validation spikes.
---

# `/assess-data` — RAGForge AI Data & Corpus Readiness Assessment

Inspect the project's declared sources, modalities, and data-readiness gaps before committing to an architecture.

## Procedure
1. **Inspect Current Discovery State:**
   - Run `ragforge discover resume -w <workspace> --json` and `ragforge discover questions --section B -w <workspace> --json`.
2. **Verify Conditional Modality Follow-Ups:**
   - Ensure triggered Section B follow-ups are answered: `B_PDF_1` (PDF/OCR/tables), `B_JIRA_CONF_1` (Jira+Confluence), `B_SQL_1` (SQL/NoSQL), `B_CODE_1` (Code repos), `B_MM_1` (Multimodal), and `F_REG_1` (Regulated/PII).
3. **Enforce Data-Reality Honesty (`ADR-005`, `ADR-008`):**
   - Check whether observed `DataReadinessEvidence` profiling (`consent_granted=true`, `sample_size > 0`, documented `limitations`) has been recorded.
   - If absent, explicitly inform the user that recommendation confidence will be **capped at `medium`** (never `high`) and enumerate the concrete **Day-1 Validation Spikes** required before production provisioning (PDF/table OCR verification, ACL metadata isolation test, and 25–50 query recall/latency benchmark).
4. **Never Inspect Unconsented Files:**
   - Do not scan local customer data files unless the user explicitly grants consent and specifies the sample scope.
