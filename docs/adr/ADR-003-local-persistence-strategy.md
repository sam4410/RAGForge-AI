# ADR-003: Local Persistence Strategy (Git-Friendly Versioned YAML/JSON)

- **Status:** Accepted
- **Date:** 2026-12-21
- **Decision Maker:** Product Owner (Manoj Sharma)

## Context

Section 17.4 requires choosing a local persistence implementation after repository inspection, supporting schema versioning, immutable approval snapshots, auditable change history, and safe migration without leaking secrets.

## Decision

Use **Git-friendly versioned YAML/JSON files** inside `.ragforge/` behind a typed `ProjectStore` Protocol:

- Canonical state and artifacts persisted as schema-validated YAML/JSON (`project.yaml`, `state.yaml`, `discovery/`, `decisions/`, `approvals/`, `blueprints/`).
- Immutable versioned snapshots written on every approval (`v1`, `v2`, ...); prior approvals are never silently overwritten.
- Append-only JSONL audit log (`history/audit.jsonl`) recording actor, timestamp, action, artifact version, and override rationale.

## Consequences

- Human-readable, Git-diffable artifacts with zero database setup for local CLI/plugin users.
- Because all workflows depend only on `ProjectStore`, a PostgreSQL/object-storage adapter can be added cleanly later for multi-tenant online SaaS hosting without modifying domain logic.
