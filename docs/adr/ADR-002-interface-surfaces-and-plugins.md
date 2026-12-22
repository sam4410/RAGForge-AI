# ADR-002: MVP 1 Multi-Surface Delivery (CLI, Next.js Web UI, Claude Code & Antigravity Plugins)

- **Status:** Accepted
- **Date:** 2026-12-21
- **Decision Maker:** Product Owner (Manoj Sharma)

## Context

RAGForge AI serves both developers working in terminals/coding agents and architects/reviewers collaborating in a browser. The MVP 1 specification requires accessible adaptive discovery, deterministic architecture decisions, and explicit human approval gates.

## Decision

Deliver all three thin interface surfaces in MVP 1 (`RF-004`, `RF-010B`, `RF-010C`), all delegating to the exact same `ragforge` Python application workflow layer (zero business logic in UI or prompt layers):

1. **Python CLI (`src/ragforge/cli/`):** Typer + Rich interactive and non-interactive JSON/YAML commands.
2. **Web Form UI (`web/` + `src/ragforge/api/` — Option N1):** FastAPI REST/SSE backend + **Next.js + React + TypeScript + Tailwind** configured with `output: "export"` (static export) and configurable `NEXT_PUBLIC_API_BASE_URL`. This single frontend supports:
   - **Online hosting** (Vercel / CDN / container pointing at a hosted FastAPI API), and
   - **Local zero-Node runtime** (`ragforge ui` serving pre-built static assets from `127.0.0.1:8000` for local `.ragforge/` workflows and Phase 2 CSEP).
3. **Coding-Agent Plugins (`plugins/shared/` -> `plugins/claude-code/` & `plugins/antigravity/`):**
   - **Claude Code plugin** verified against official Claude Code `2.1.x` conventions (verified 2026-12-21 with local `claude 2.1.323`): `.claude-plugin/plugin.json` at plugin root with `./`-prefixed relative paths for `skills`, `commands`, `agents`, and `hooks`, validated via `claude plugin validate .`.
   - **Antigravity plugin** following native layout (`plugin.json`, root `hooks.json`, `rules/AGENTS.md`, `skills/*/SKILL.md`).

## Verification Record

- **Local toolchain verified (2026-12-21):** Python `3.13.5`, `uv 0.9.18`, `claude 2.1.323`, Node `v24.12.0`, `npm 11.10.1`, `pnpm 10.33.2`.
- **Official reference:** Anthropic Claude Code plugin documentation (`https://docs.anthropic.com/en/docs/claude-code/plugins`).

## Consequences

- Zero duplicated domain rules across CLI, Web UI, and plugins.
- FastAPI (`RF-010B`) and Next.js (`web/`) dependencies are deferred until `RF-010B` so earlier deterministic core increments stay minimal and fast.
