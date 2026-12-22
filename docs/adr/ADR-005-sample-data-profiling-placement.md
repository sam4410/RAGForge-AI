# ADR-005: Sample Data Profiling (`DISC-001F`) Placement

- **Status:** Accepted
- **Date:** 2026-12-21
- **Decision Maker:** Product Owner (Manoj Sharma)

## Context

Section 3.2.5 / `DISC-001F` specifies optional, consent-gated sample-data profiling and evidence reconciliation, while Section 17.2 defines MVP 1 around basic source inventory and architecture intelligence.

## Decision

- Include canonical `DataSource` and `DataReadinessEvidence` Pydantic models and JSON Schemas in **MVP 1 (`RF-003`–`RF-004`)**, preserving provenance, sample-limitation fields, consent flags, and contradiction records.
- Defer actual file parsing and external connector profiling (`DISC-001F`) to **Phase 1.5**.

## Consequences

- MVP 1 avoids heavy document-parsing/OCR dependencies and production-data handling risk while staying 100% forward-compatible when `DISC-001F` is enabled in Phase 1.5.
