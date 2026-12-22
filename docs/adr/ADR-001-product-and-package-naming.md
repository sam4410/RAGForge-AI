# ADR-001: Unified Product, Package, and Workspace Naming

- **Status:** Accepted
- **Date:** 2026-12-21
- **Decision Maker:** Product Owner (Manoj Sharma)
- **Supersedes:** Initial `CLAUDE.md` default name ("Enterprise RAG Architect")

## Context

The v1.0 specification used **Enterprise RAG Architect** in Sections 1–16 while Sections 3.2 and 17 used **RAGForge AI**, **RAGForge Discover**, and increment IDs `RF-001`–`RF-011`. Maintaining two names across user-facing surfaces, CLI commands, and workspace directories creates unnecessary cognitive friction.

## Decision

Unify all branding, packages, CLI entrypoints, plugin identifiers, and workspace folders under **RAGForge AI**:

- **Product name:** `RAGForge AI`
- **Python package:** `ragforge` (`src/ragforge/`)
- **CLI commands:** `ragforge` (short alias `rf`)
- **Workspace state directory:** `.ragforge/`
- **Plugin slug:** `ragforge-ai`

## Consequences

- User-facing copy, CLI output, Web UI branding, plugin manifests, and documentation consistently use **RAGForge AI**.
- `CLAUDE.md` is updated to reflect this approved naming and fix the baseline `.docx` relative path.
