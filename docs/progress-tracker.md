# RAGForge AI — Plain-Language Progress Tracker

> **Purpose:** A simple, jargon-free log of what has been built in **RAGForge AI**, why each piece matters, and what comes next. Updated at every completed milestone.

---

## What We Are Building (In Plain English)

**RAGForge AI** is a guided assistant that helps teams design and build enterprise-grade RAG (Retrieval-Augmented Generation) applications **the right way** — starting from the business problem rather than jumping straight into coding:

1. **Understand the problem first** — Ask smart, adaptive questions about your business goal, data sources, risks, security, and accuracy needs.
2. **Check if RAG is even needed** — Tell you honestly if plain search, SQL, or simple rules would work better.
3. **Recommend & justify an architecture** — Compare options transparently using repeatable Python rules (not guesswork), explain trade-offs, and get human approval.
4. **Export a clean engineering blueprint** — Produce architecture diagrams, component contracts, security controls, and an evaluation plan.
5. **Build spec-by-spec (Phase 2)** — Hand the approved blueprint directly to an embedded CSEP execution engine so coding agents (**Claude Code** and **Antigravity**) build and test the RAG app safely step by step.

Users will access RAGForge AI through **three unified surfaces**: a **Python CLI**, a **React/Next.js Web Form UI** (works both online and locally), and **Claude Code / Antigravity plugins**.

**Visual Architecture Blueprint:** See [docs/architecture/ragforge_product_architecture.png](architecture/ragforge_product_architecture.png).

---

## Overall Roadmap Status

| Milestone | Plain-English Goal | Status | GitHub Push |
| --- | --- | --- | --- |
| **RF-001** | Review the full product spec, inspect the workspace & sibling SpecForge repo, and lock in 7 key product decisions (`ADR-001`–`ADR-007`). | **Done** | Included in `RF-002` |
| **RF-002** | Set up the project home (isolated Git repo, Python packaging, automated code-quality checks, safe config that hides API keys, starter CLI). | **Done** | Pushed (`dc9c0ac`) |
| **RF-003 (M1)** | Build the strict data "blueprints" (16 schemas + Option A design refinements) and workflow guardrails so every discovery answer, contradiction, open question, cost/latency estimate, risk score, approval, and architecture decision follows a consistent, tamper-proof format. | **Done & Pushed (M1)** | Pushed (`6bb3725`) |
| **RF-004** | Build the 9-section adaptive questionnaire, all 7 conditional follow-up rules (PDF/OCR, Jira+Confluence, SQL, healthcare, code, multimodal, regulated), local `.ragforge/` file saving with ETag locking & immutable snapshots, per-section delegation, and `ragforge init`/`discover` CLI save/resume. | **Done & Pushed** | Pushed (`710f264`) |
| **RF-005 (M2)** | Build the 1–5 consequence risk calculator (`R1`–`R4`), auditable risk overrides, automatic contradiction detection, `G1-01`–`G1-08` completeness/approval gate, immutable SHA-256 discovery snapshots, and `ragforge risk`/`gate` CLI commands. | **Done & Pushed (M2)** | Pushed (`e9da8e5`) |
| **RF-006** | Add Brief-First / AI-assisted clarification (verified OpenAI & Google Gemini via LangChain structured output + handbook Dec 2026 baseline + offline fakes) with anti-fabrication quote verification, prompt-injection fencing, and `ragforge discover ingest-brief` / `confirm` CLI commands. | **Done & Pushed** | Pushed (`b18ca9d`) |
| **RF-007** | Build the versioned 6-dimensional RAG strategy catalogue (33 patterns + symmetric compatibility/prerequisite validator) and handbook-aligned technology provider registry (25 providers with verification & operational honesty flags) + `ragforge catalog` CLI. | **Done & Pushed** | Pushed (`9c4ea43`) |
| **RF-008** | Build deterministic hard-vs-soft constraint normalizer (never infers absent mandatory values), non-RAG baseline evaluator (SQL/BM25), curated 4–5 archetype composer with rule-ID exclusions, provider matching, live-verified Gemini 3.5 Flash Lite flat wire schema, and `ragforge decision candidates` CLI. | **Done & Pushed** | Pushed (`f89078e`) |
| **RF-009 (M3)** | Build the transparent 0–5 weighted scoring engine, deterministic Cost/Latency range estimator, complexity penalty, Data-Reality confidence cap, Day-1 validation spikes, and full `DecisionTrace` / `ADR-RAG` audit trail + `ragforge decision recommend` CLI. | **Done & Pushed (M3)** | Pushed (`f5ee355`) |
| **RF-010A** | Add G4 architecture approvals (`review`/`approve`/`reject`/`revise`), deterministic change-impact analyzer (`gate impact`), fail-closed secret/PII sanitizer, sanitized `SolutionBlueprint` export (YAML/JSON/Markdown/Mermaid/`EvaluationPlan`), and SpecForge handoff bundle (`prd.md`, `requirements.yaml`, `modules.yaml`). | **Done & Pushed** | Pushed (`30f809b`) |
| **RF-010B** | Build the FastAPI REST API (`src/ragforge/api/`), zero-Node `ragforge ui` localhost server, and **React/Next.js/TypeScript/Tailwind Web Form UI** (`web/` with `output: "export"` deployable online and bundled locally). | **Done & Pushed** | Pushed (`c22f977`) |
| **RF-010C (M4)** | Package and validate the **Claude Code** and **Antigravity** plugins from `plugins/shared/` (4 slash commands, 4 core RAGForge governance skills, 5 curated Dec 2026 LangChain v1.x handbook skills, and deterministic `ragforge_guard.py` PreToolUse hook). | **Done & Pushed (M4)** | Pushed (`228f846`) |
| **RF-011 (MVP 1)** | Run 3 canonical enterprise benchmarks (Enterprise Policy, Healthcare Research R4, Tech Docs), full 9-case negative & security matrix (`SEC-01`–`SEC-09`), opt-in redacted LangSmith tracing, and `uv build` release packaging. | **Done & Released (`v0.1.0`)** | Tagged `v0.1.0` |
| **RF-012 (Phase 2)** | Pin & embed **SpecForge `v1.10.1`** behind `ExecutionKernelPort`, build the Blueprint-to-RAG-Specs compiler (with streaming multi-source connectors, Dec 2026 LangChain v1.x constitution, and versioned `rag_config.yaml`), DAG waves, `ragforge plan` CLI, and kernel contract tests. | **Done & Pushed** | Pushed (`fb5e06b`) |
| **RF-013 (Phase 2)** | Build **Claude Code, Antigravity & Assisted** CSEP execution adapters (`ragforge execute`, `ragforge verify`, `ragforge review`, `ragforge cancel`), the **Stdio MCP Server** (`ragforge mcp`, enforcing strict human-authority boundaries), and **Rule 4 live CSEP contract scope enforcement** in `ragforge_guard.py` + plugin `.mcp.json` wiring. | **Done & Pushed** | Pushed (`6a19ac1`) |
| **RF-014 (Phase 2)** | Build **Stage 5 — CSEP Execution Control Plane** in the Next.js Web Form UI (`web/src/components/ExecutionPanel.tsx`, synced into zero-Node `ragforge ui`) plus 8 Phase 2 FastAPI endpoints for DAG waves, human spec approval, live Active Contract Scope, Context/Skills/`rag_config.yaml` inspector, L4/L5 verify, and L6 human review. | **Done & Pushed** | Pushed (`6b8a817`) |
| **RF-015 (Phase 2 Final)** | **Loop B Empirical RAG Lab:** `GoldenDataset`, real chunking/hybrid/reranker/ACL sweep harness (`RAGExperiment`), G9-gated winning `rag_config.yaml` promotion, deterministic **`G9`/`G10`** empirical gates (binary CI exit codes `0`/`2`), CLI + MCP + FastAPI endpoints, and **Stage 6 Experiment Lab Web UI**. | **Done & Released (`v0.2.0`)** | Tagged `v0.2.0` |

---

## Plain-Language Log of Work Completed

### 2026-12-21 — `RF-001`: Product Blueprint & 7 Key Decisions Locked
- Read the complete product specification and inspected the sibling **SpecForge** codebase.
- Agreed on 7 foundational decisions (`docs/adr/ADR-001` through `ADR-007`):
  - Everything is unified under **RAGForge AI** (`ragforge` package, `.ragforge/` state folder).
  - MVP 1 ships **Python CLI + React/Next.js Web Form UI + Claude Code & Antigravity plugins**.
  - Local project state is stored in Git-friendly YAML/JSON files.
  - AI clarification uses LangChain structured output (**OpenAI** & **Google Gemini**) while keeping core decision logic 100% deterministic Python.
  - Phase 2 embeds **SpecForge** behind a clean adapter so RAGForge AI works as a completely independent end-to-end product.

### 2026-12-21 — `RF-002`: Project Home, Safety Defaults & Automated Quality Gate
- **What we built:** Created an isolated Git repository (`RAGForge-AI` on GitHub), configured Python tooling (`uv`, `ruff`, strict `mypy`, `pytest`), added a GitHub Actions CI workflow, recorded all 7 ADRs, built a typed configuration loader that automatically redacts API keys and defaults to offline/localhost-only, and added starter CLI commands (`ragforge version`, `ragforge doctor`, `ragforge config show`).
- **Why it matters:** Every future feature now starts with automated safety checks, zero risk of leaking API keys in logs or CLI output, and repeatable builds.
- **Verification:** `6/6` tests passing, lint clean, strict type-checking clean, pushed to GitHub (`main`).

### 2026-12-22 — `RF-003` (Milestone M1): Shared Data Language & Approval Guardrails
- **What we built:**
  - Created **16 strict data models** covering the entire lifecycle — from a project's initial discovery answers, data sources, and risk scores all the way to architecture candidates, decision traces, evaluation plans, approvals, and exported blueprints.
  - Exported all **16 standard JSON Schema files** (`schemas/*.schema.json`) so the Python CLI, the upcoming Next.js Web UI, and the Claude Code / Antigravity plugins all speak the exact same validated data contract.
  - Built **code-enforced workflow guardrails** (state machines) that physically block shortcuts — for example, a project cannot jump straight from `draft` to `approved`, a risk tier cannot be lowered without a signed override, and a blueprint cannot be exported unless a human owner approved the architecture.
  - Added safe version checking and non-destructive schema migration support (`0.9.0 -> 1.0.0`) while rejecting unknown future breaking versions (`2.0.0`).
- **Why it matters:** Think of `RF-003` as the **steel frame and building code** of RAGForge AI. Because every screen, CLI command, AI helper, and plugin will validate against these exact models, bad or unapproved data can never silently slip through.
- **2026-12-27 Design Critique Upgrades (`ADR-008`):** Before freezing M1, added typed `ContradictionRecord`, `OpenQuestion`, `CostLatencyEstimate` (`low/expected/high` ranges), `graduation_triggers`, `validation_spikes`, `section_owners`, `engagement_mode` (`greenfield` vs. `brownfield_audit`), and optimistic concurrency `revision_etag` — plus locked in Two-Speed Discovery, Data-Reality Confidence Caps, and Dual-Loop Phase 2 CSEP + Empirical RAG Experiments.
- **Verification:** Re-exported all 16 JSON Schemas and verified `ruff`, `mypy --strict`, and `pytest` cleanly before committing Milestone M1 (`6bb3725`).

### 2026-12-27 — `RF-004`: Adaptive 9-Section Questionnaire, Local `.ragforge/` Storage & CLI Save/Resume
- **What we built:**
  - Authored the data-driven **9-section questionnaire (`A`–`I`)** in `src/ragforge/data/questionnaire_v1.yaml` with **all 7 conditional follow-up rules** (PDF/OCR, Jira+Confluence, SQL/NoSQL, healthcare/high-consequence, code repositories, multimodal content, and real-time/regulated data).
  - Built a **safe declarative visibility engine** (no `eval()`) that hides follow-up questions until triggered, supports progressive disclosure (`core_only`), and cleanly distinguishes confirmed answers, `unknown`, and `not_applicable`.
  - Built the **Git-friendly `.ragforge/` local file store** (`FileProjectStore` behind `ProjectStore`) with atomic YAML writes, **ETag optimistic concurrency locking** (prevents accidental overwrites), **immutable versioned snapshots**, and an **append-only JSONL audit log**.
  - Added `DiscoveryService` (including per-section owner delegation) and CLI commands: `ragforge init`, `ragforge discover questions`, `ragforge discover answer`, `ragforge discover resume`, and `ragforge discover assign-section`.
- **Why it matters:** Users can now start a real project, answer questions across sessions without ever repeating confirmed answers, delegate sections (like Security) to specialists, and unlock only the follow-up questions relevant to their actual data sources.
- **Verification:** `17/17` tests passing (`ruff` clean, `mypy --strict` 0 issues across 25 files). Committed & pushed (`710f264`).

### 2026-12-28 — `RF-005` (Milestone M2): Risk Engine, Contradiction Detection & G1 Approval Gate
- **What we built:**
  - Built the **deterministic 1–5 risk rubric** (`src/ragforge/risk/engine.py`) that classifies projects into **`R1`–`R4`** strictly from real consequences (never by industry label alone), automatically emits mandatory safeguards and required reviewers (`security_reviewer`, `domain_expert_reviewer`), and blocks self-downgrading high-risk (`R3`/`R4`) tiers without independent sign-off.
  - Built the **automatic contradiction detector** (`src/ragforge/governance/gates.py`) catching impossible combinations — such as sub-800ms latency with multi-hop reasoning, on-premises residency with cloud-only LLM providers, high-consequence use with zero human oversight, unrealistic budget for high query scale, or high-risk PII with disabled retrieval ACLs.
  - Built the **`G1-01` through `G1-08` Discovery Readiness Gate** — verifying business goals, sources, risk review owners, quality rules, resolved hard constraints, non-RAG justification, zero unresolved contradictions/blocking questions, and profiling consent. Numeric completeness percentage can **never** bypass a failing gate.
  - Wired **immutable SHA-256 approved snapshots** (`v1.yaml`, `v2.yaml`, ...) and safe revision reopening (`reopen-g1`) so past approvals are never silently overwritten, plus `ragforge risk` and `ragforge gate` CLI commands.
- **Why it matters:** Discovery Core (**Milestone M2**) is now complete — bad, contradictory, or unapproved project requirements can never leak into the Architecture Decision Engine.
- **Verification:** `25/25` tests passing (`ruff` clean, `mypy --strict` 0 issues across 29 files). Approved and pushed to GitHub `main` (`e9da8e5`, Milestone M2) + live end-to-end CLI walkthrough passed.

### 2026-12-28 — `RF-006`: Brief-First AI Extraction & Clarification Adapter (OpenAI & Google Gemini)
- **What we built:**
  - Verified live LangChain packages (`langchain-core 1.9.7`, `langchain-openai 1.8.11`, `langchain-google-genai 4.6.1`) under optional extra `[project.optional-dependencies] llm`, keeping core offline installs lightweight.
  - Built the provider-neutral `ClarificationModelPort` (`src/ragforge/discover/clarification.py`) with a **deterministic anti-fabrication verifier**: every AI-proposed answer MUST quote an exact substring present in the user's brief and pass strict schema validation — hallucinated quotes, unknown fields, and invalid types are automatically rejected.
  - Built an **untrusted-input prompt-injection guard** that fences pasted briefs inside `<untrusted_brief>...</untrusted_brief>`, neutralizes tag breakouts, flags injection attempts (`instruction_override`, `forced_approval`, `secret_exfiltration`, `delimiter_escape`), and guarantees AI outputs are **always** tagged `assumed` (`assumption_inferred`) — never overwriting confirmed human answers or auto-approving gates.
  - Added separated prompt template (`src/ragforge/infrastructure/prompts/clarification_v1.md`), verified **OpenAI** (`ChatOpenAI`) and **Google Gemini** (`ChatGoogleGenerativeAI`) structured-output adapters, an offline deterministic fake adapter (`DeterministicFakeClarificationAdapter`), and CLI commands `ragforge discover ingest-brief` and `ragforge discover confirm`.
- **Why it matters:** Users can now paste a rough project brief or PRD to pre-fill draft answers in seconds (beating 9-section questionnaire fatigue from `ADR-008`), while strict Python guardrails make it impossible for an LLM to invent facts or bypass human approvals.
- **Verification:** `32 passed, 1 deselected` (`@pytest.mark.live` opt-in separated, plus automated no-legacy-v0-LangChain-import guard), `ruff` clean, `mypy --strict` 0 issues across 33 files. Aligned with `LangChain_Ecosystem_Comprehensive_Training_Handbook.docx` (Dec 2026 baseline) and pushed to GitHub `main` (`b18ca9d`).

### 2026-12-28 — `RF-007`: 6-Dimensional Strategy Taxonomy & Handbook-Aligned Provider Registry
- **What we built:**
  - Authored `src/ragforge/data/strategies_v1.yaml`: **33 composable RAG strategy patterns** cleanly classified across all **6 architectural dimensions** (`retrieval_architecture`, `query_transformation`, `retrieval_enhancement`, `orchestration`, `knowledge_modality`, `reasoning_pattern`) with explicit compatibility rules, prerequisites, complexity levels (1–5), trade-offs, and required metrics.
  - Authored `src/ragforge/data/providers_v1.yaml`: **25 source-attributed technology providers** (LLMs, embeddings, rerankers, vector/lexical/graph DBs, document parsers, backend, storage, observability) aligned with the December 2026 LangChain Handbook baseline — strictly marking `operational_implemented: true` **only** for `openai` and `google_gemini` and flagging unverified packages (`cohere_rerank`, `neo4j`, `docling`, `pymupdf`, `opensearch`) as `needs_version_validation`.
  - Built `StrategyCatalog` (symmetric incompatibility + prerequisite checking + referential integrity validation), `ProviderRegistry` (deployment/hybrid/ACL/tenant filtering + honesty notices), and CLI commands `ragforge catalog strategies`, `ragforge catalog providers`, and `ragforge catalog check-compat`.
  - Hardened `_atomic_write_text` in `file_store.py` with bounded retry on transient Windows NTFS `PermissionError` locks.
- **Why it matters:** The Architecture Decision Engine (`RF-008` / `RF-009`) now has a clean, data-driven, honest knowledge base to compose valid patterns and match compatible technologies without hardcoding rules in prompts.
- **Verification:** `39 passed, 1 deselected`, `ruff` clean, `mypy --strict` 0 issues across 37 files. Committed and pushed to GitHub `main` (`9c4ea43`).

### 2026-12-28 — `RF-008`: Deterministic Constraint Normalizer, Non-RAG Evaluator & 4–5 Archetype Composer
- **What we built:**
  - Built `ConstraintEngine` (`src/ragforge/decision/constraints.py`): normalizes an approved discovery snapshot (or an explicitly watermarked `--provisional` triage draft) into hard vs. soft constraints without ever guessing missing mandatory values, and runs 7 named hard-constraint exclusion rules (`RULE-COMPAT-001`, `RULE-MODALITY-001`, `RULE-LATENCY-001`, `RULE-BUDGET-001`, `RULE-DEPLOY-001`, `RULE-ACL-001`, `RULE-PROVIDER-001`, `RULE-RISK-001`).
  - Built `evaluate_non_rag_suitability` & `CandidateGenerator` (`src/ragforge/decision/candidates.py`): checks whether plain read-only SQL or keyword/BM25 search solves the problem before assuming RAG, generates 4–5 curated distinct archetypes (preventing combinatorial explosion per `ADR-008`), attaches `graduation_triggers`, and matches compatible providers from `ProviderRegistry` (strictly keeping on-premises workloads on `ollama` + `qdrant`/`pgvector` + `langfuse`).
  - Added `ragforge decision candidates` CLI command supporting both G1-approved snapshots and `--provisional` exploratory triage.
- **Why it matters:** Impossible or non-compliant architectures (violating latency ceilings, budgets, on-prem deployment, ACLs, or R4 safety rules) are now deterministically eliminated with exact rule IDs before scoring ever happens.
- **Verification:** `45 passed, 1 deselected`, `ruff` clean, `mypy --strict` 0 issues across 41 files. Live-verified Google Gemini (`gemini-3.5-flash-lite`) brief extraction + provisional candidates end-to-end and pushed to GitHub `main` (`f89078e`).

### 2026-12-28 — `RF-009` (Milestone M3): Deterministic 7D Scoring, Cost/Latency Ranges, Confidence Cap & `ADR-RAG` Generator
- **What we built:**
  - Built the **deterministic Cost & P95 Latency Range Estimator** (`src/ragforge/decision/economics.py`): computes `low / expected / high` monthly USD and P95 millisecond planning ranges with transparent per-stage latency (`query_transform`, `retrieval`, `rerank`, `orchestration`, `generation`) and per-component cost breakdowns (`llm`, `embeddings`, `reranker`, `vector_or_search_db`, `graph_db`, `document_processing`, `observability`) plus editable assumptions — always clearly tagged `is_planning_estimate: true`.
  - Built the **7-Dimension Scoring Engine & Complexity Penalty** (`src/ragforge/decision/scoring.py`): evaluates only hard-constraint-passing candidates across `functional_fit`, `quality_potential`, `data_compatibility`, `security_governance`, `scalability_reliability`, `latency_cost`, and `operational_simplicity` (configurable via `ScoringWeights`), applies a deterministic complexity penalty against unjustified over-engineering, and guarantees scores **never** override hard-constraint exclusions.
  - Enforced the **Data-Reality Confidence Cap & Day-1 Validation Spikes (`ADR-008`)**: caps recommendation confidence at `medium` (never `high`) when `DataReadinessEvidence` sample profiling is absent, caps provisional triage at `low`, and emits concrete 1–2 day engineering validation spikes (PDF/table parsing, ACL isolation, retrieval recall/latency, Graph vs Hybrid A/B) plus brownfield shadow-evaluation guidance.
  - Added immutable **`DecisionTrace`** and versioned **`ArchitectureDecision` (`ADR-RAG-001`)** persistence to `ProjectStore` / `FileProjectStore` (`.ragforge/decisions/`), `DecisionService` (advancing G1-approved projects to `strategy_proposed` with audit trail while keeping `--provisional` strictly read-only), and the `ragforge decision recommend` CLI command (with `--weights-json` & `--provisional`).
  - Restored `.env.example` including the live-verified `RAGFORGE_GOOGLE_VERTEXAI=false` toggle.
- **Why it matters:** **Milestone M3 (Decision Engine Core)** is now complete — teams get a repeatable, transparent, cost-and-latency-aware architecture recommendation with an immutable audit trace and concrete Day-1 verification spikes, ready for formal owner approval and blueprint export in `RF-010A`.
- **Verification:** `53 passed, 1 deselected`, `ruff` clean, `mypy --strict` 0 issues across 45 files. Approved at Milestone M3 gate and pushed to GitHub `main` (`f5ee355`).

### 2026-12-28 — `RF-010A`: G4 Architecture Approvals, Change-Impact Analyzer, Sanitized Blueprint Exporter & SpecForge Handoff
- **What we built:**
  - Built the **code-enforced G4 Architecture Approval Workflow** (`src/ragforge/governance/approvals.py`): enforces legal state transitions (`proposed -> under_review -> approved | rejected | revision_required`), blocks stale approvals if the G1 specification version drifted, requires named reviewer sign-off (`--reviewer-signoff`) for `R3`/`R4` tiers, seals SHA-256 hashes on approved ADRs, and preserves immutable approved versions by creating `v+1` on revisions.
  - Built the **Deterministic Change-Impact Analyzer** (`src/ragforge/governance/impact.py`): compares specification versions (`v1` vs `v2` or draft), classifies severity (`breaking_hard_constraint`, `risk_tier_changed`, `scope_or_modality_changed`, `soft_requirement_changed`), and lists invalidated downstream artifacts (`DecisionTrace`, `ArchitectureDecision`, `SolutionBlueprint`) + required re-governance actions.
  - Built the **Fail-Closed Secret/PII Sanitizer & Blueprint Exporter** (`src/ragforge/blueprint/`): refuses export on any unapproved or provisional artifact, scrubs API keys (`sk-...`, `AQ.Ab...`, `AIza...`, `AKIA...`, GitHub/Slack/Bearer tokens, DB URL passwords, emails, SSNs) across every exported artifact, generates logical component contracts, syntax-safe Mermaid `flowchart LR` diagrams, layered `EvaluationPlan` thresholds, and readable `blueprint.md`.
  - Built the **`ADR-006` SpecForge Handoff Mapper** (`src/ragforge/blueprint/specforge_mapper.py`): exports sanitized `specforge-handoff/{prd.md, requirements.yaml, modules.yaml}` aligned with SpecForge's `ProgramStructure` and approval history.
  - Added CLI commands: `ragforge decision review|approve|reject|revise`, `ragforge gate impact`, and `ragforge blueprint export`.
- **Why it matters:** Teams can now take a project all the way from Discovery -> Risk -> Recommendation -> Human G4 Approval -> Exportable, Secret-Free Engineering Blueprint + SpecForge Handoff Bundle — laying the exact backend foundation for the Next.js Web Form UI (`RF-010B`) and Claude Code/Antigravity plugins (`RF-010C`).
- **Verification:** `58 passed, 1 deselected`, `ruff` clean, `mypy --strict` 0 issues across 53 files. Committed and pushed to GitHub `main` (`30f809b`).

### 2026-12-28 — `RF-010B`: FastAPI REST API + Next.js/React/Tailwind Web Form UI (`Option N1`)
- **What we built:**
  - Built the **thin FastAPI REST API** (`src/ragforge/api/{app,schemas,__init__}.py`) wrapping all deterministic RAGForge services (workspace init, adaptive 9-section questions/answers, Brief-First AI extraction & confirmation, section owner delegation, R1–R4 risk engine, G1 gate & contradiction resolution, change-impact reports, provisional & official recommendation with custom 7D weights, G4 approvals, and sanitized blueprint/SpecForge export) with strict loopback CORS defaults and typed HTTP error mapping (`409` for governance/approval blocks, `422` for validation errors).
  - Built the **Next.js 15 + React 19 + TypeScript + Tailwind CSS Web Form UI** (`web/` with `output: "export"`):
    - Workspace initialization & live status/risk/ETag header
    - **1. Adaptive Discover**: Brief-First AI drawer, 9-section sidebar, core-only progressive disclosure, section owner assignment, dynamic controls + explicit `Unknown`/`N/A` buttons, live conditional follow-up unlocking
    - **2. Risk & G1 Gate**: deterministic R1–R4 consequence breakdown, mandatory safeguards, `G1-01`–`G1-08` checklist, inline contradiction resolver, and explicit owner G1 approval
    - **3. Recommend & G4**: provisional vs. official toggle, interactive 7D scoring weight sliders, ranked archetype comparison table with P95 latency & monthly cost ranges, Data-Reality confidence cap & Day-1 validation spikes, and G4 review/approval controls
    - **4. Blueprint Export**: one-click sanitized `SolutionBlueprint` + SpecForge handoff export, component grid, Mermaid diagram code preview & download, layered `EvaluationPlan` table, and security controls
  - Added `tools/sync_web_static.py` syncing `web/out/` into `src/ragforge/api/static/` and wired loopback-safe **`ragforge ui`** CLI command (refuses non-loopback binding without explicit `--allow-network`).
- **Why it matters:** Users can now run RAGForge AI both as an **online hosted Next.js web app** (via `NEXT_PUBLIC_API_BASE_URL`) and **100% locally via `ragforge ui`** with **zero Node.js required** at runtime!
- **Verification:** `pnpm typecheck` & `pnpm build` clean (21 static assets synced), `ruff` clean, `mypy --strict` clean, `61 passed, 1 deselected`. Committed and pushed to GitHub `main` (`c22f977`).

### 2026-12-29 — `RF-010C` (Milestone M4): Claude Code & Antigravity Plugins (Tier 1 Core + Tier 2 LangChain v1.x Skills)
- **What we built:**
  - Created the single-source-of-truth **`plugins/shared/`** library containing:
    - **Tier 1 (Core RAGForge Intelligence):** 4 slash commands (`/discover`, `/assess-data`, `/recommend-architecture`, `/generate-blueprint`), 4 core governance skills (`ragforge-discover`, `ragforge-decision`, `ragforge-blueprint`, `ragforge-security-guardrails`), and the deterministic cross-host PreToolUse hook (`ragforge_guard.py`) enforcing immutable `.ragforge/` state protection, unredacted secret blocking, and a strict ban on deprecated LangChain v0.x imports.
    - **Tier 2 (Curated Dec 2026 LangChain v1.x Handbook Skills):** 5 concise, high-signal implementation skills (`langchain-v1-core-and-models`, `langchain-rag-ingestion-and-retrieval`, `langgraph-stateful-rag`, `langchain-agents-tools-and-mcp`, `langsmith-observability-and-evals`) aligned with `LangChain_Ecosystem_Comprehensive_Training_Handbook.docx`.
  - Built **`tools/build_plugins.py`** generating schema-valid **`plugins/claude-code/`** (`.claude-plugin/plugin.json`, `commands/`, `skills/`, `hooks/hooks.json`) and **`plugins/antigravity/`** (`.antigravity-plugin/plugin.json`, `skills/` incl. `ragforge-cmd-*` wrappers, `hooks.json`).
  - Added contract & real subprocess hook tests in `tests/contract/test_plugins_and_hooks.py`.
- **Why it matters:** **Milestone M4 (All 3 Interfaces Complete — Python CLI + Next.js Web Form UI + Claude Code & Antigravity Plugins)** is now delivered from one deterministic core — and coding agents get verified Dec 2026 LangChain v1.x / LangGraph v1.x guardrails the moment they start coding from an exported blueprint!
- **Verification:** `66 passed, 1 deselected`, `ruff` clean across `src`/`tests`/`tools`/`plugins`, `mypy --strict` 0 issues. Approved at Milestone M4 gate and pushed to GitHub `main` (`228f846`).

### 2026-12-29 — `RF-011` (MVP 1 Release Gate): 3 Canonical Benchmarks, 9-Case Security Matrix, Opt-In LangSmith & Release Packaging
- **What we built:**
  - Built the **Opt-In, Redacted LangSmith Observability Adapter** (`src/ragforge/infrastructure/observability.py`): strictly defaults to `NoOpObservabilityAdapter` (offline, zero network calls), uses modern Dec 2026 `LANGSMITH_TRACING=true` env contract when opted in, and scrubs all secrets/PII via `sanitize_value` before any payload touches the LangSmith client.
  - Built the **3 Canonical Enterprise Benchmarks** (`tests/benchmarks/test_canonical_benchmarks.py`, `@pytest.mark.benchmark`):
    1. **Enterprise Policy Assistant** (PDF + Confluence + Jira, EU residency, ACLs, R2, Brief-First -> G1 -> Hybrid/Federated recommendation -> G4 -> 7-file blueprint & SpecForge handoff).
    2. **Healthcare Research Intelligence** (R4 Critical, scanned PDFs + SQL + multi-hop, strict on-prem `ollama` + `langfuse`, self-downgrade rejection, mandatory reviewer sign-off, `human_review_required=True` evaluation plan).
    3. **Technical Documentation Intelligence** (GitHub `code_rag` + Confluence, lean 1–2 engineer team, tight 1600ms SLA & `$650/mo` budget).
  - Built the **9-Case Security & Negative Test Matrix** (`tests/security/test_security_and_negative_matrix.py`, `@pytest.mark.security`, `SEC-01`–`SEC-09`): unapproved draft blocking, illegal state-machine shortcuts, high-risk self-downgrade & reviewer sign-off enforcement, contradiction blocking, prompt-injection & fabrication defense, secret/PII redaction across blueprints/observability/hooks, immutable artifact & ETag concurrency locks, path-traversal rejection, and loopback/CORS/offline defaults.
  - Verified **`uv build`** wheel & sdist packaging confirming all YAML catalogs, prompt templates, and the bundled 21-file Next.js static Web Form UI (`api/static/`) ship inside the wheel.
- **Why it matters:** **RAGForge AI MVP 1 (`RF-001`–`RF-011`) is complete, verified end-to-end across CLI, Web Form UI, Claude Code Plugin, and Antigravity Plugin, and ready for MVP 1 Release Sign-Off!**
- **Verification:** `78 passed, 1 deselected`, `ruff` clean, `mypy --strict` 0 issues across 61 files, `uv build` wheel & sdist verified. Signed off at MVP 1 Release Gate, pushed to GitHub `main`, and tagged **`v0.1.0`**.

### 2027-01-02 — `RF-012` (Phase 2 Start): Embedded SpecForge `v1.10.1` CSEP Kernel & Blueprint-to-RAG-Specs Compiler
- **What we built:**
  - Pinned **`specforge>=1.10.1,<2.0.0`** via `[project.optional-dependencies] execution` and `[tool.uv.sources]` directly to GitHub tag `sam4410/SpecForge@v1.10.1` (`54a0289`), locked reproducibly in `uv.lock` (avoiding the unrelated PyPI `specforge` package).
  - Built the strict isolation seam **`ExecutionKernelPort`** (`src/ragforge/execution/port.py`) and **`SpecForgeKernelAdapter`** (`src/ragforge/execution/specforge_adapter.py`) — the **only** module permitted to import `specforge.*` (enforced by automated contract test!). Isolates SpecForge's runtime inside `.ragforge/csep/.specforge/`.
  - Built the deterministic **Blueprint-to-RAG-Specs Compiler** (`src/ragforge/execution/compiler.py`): translates an approved `SolutionBlueprint` into a RAG + Dec 2026 LangChain v1.x `constitution.md`, `tech-stack.yaml`, versioned `rag_config.yaml` (externalizing empirical Loop B knobs), and 6 atomic, zero-conflict, dependency-ordered RAG `SPEC-*` units (`SPEC-CORE-001` through `SPEC-EVAL-006`) — including **enterprise streaming multi-source connector specs** (`amazon_s3`, `azure_blob`, `confluence`, `jira`, `github`, `pdf`/`scans` via `.lazy_load()`, bounded memory batches, and incremental watermarking so TB-scale corpora never need to fit on a local machine!).
  - Added `ExecutionPlanningService` (`src/ragforge/execution/service.py`), CLI commands (`ragforge plan compile | status | approve | next`), the high-res Dual-Loop Handoff PNG (`docs/architecture/ragforge_specforge_dual_loop_handoff.png`), and kernel contract tests (`tests/contract/test_specforge_kernel.py`).
- **Why it matters:** RAGForge AI can now take any approved MVP 1 blueprint and compile it directly into a validated, DAG-ordered **SpecForge `v1.10.1` CSEP execution plan** — zero blockers, zero manual glue, ready for Claude Code & Antigravity spec-by-spec execution in `RF-013`.
- **Verification:** `83 passed, 1 deselected`, `ruff` clean across `src`/`tests`/`tools`/`plugins`, `mypy --strict` 0 issues across 67 files. Pushed to GitHub `main` (`fb5e06b`).

### 2027-01-02 — `RF-013` (Phase 2): Coding Agent Adapters, Stdio MCP Server (`ragforge mcp`) & Unified CSEP Guard Hook
- **What we built:**
  - Extended **`ExecutionKernelPort`** (`src/ragforge/execution/port.py`) and **`SpecForgeKernelAdapter`** (`src/ragforge/execution/specforge_adapter.py`) with full CSEP execution lifecycle support (`get_spec_context`, `active_scope`, `prepare_execution`, `execute_spec`, `submit_implementation_report`, `validate_execution`, `review_execution`, `cancel_execution`) — while keeping **all** `specforge.*` imports strictly isolated inside `specforge_adapter.py` and isolating CSEP runtime state inside `.ragforge/csep/.specforge/` (zero stray `.specforge/` folders in target repos).
  - Built **RAGForge-aware coding agent adapters** for **Claude Code** (bounded `shell=False` CLI invocation with timeout watchdog + `--dry-run` contract/command preview), **Antigravity** (structured handoff JSON pointing to focused context, `rag_config.yaml`, and MCP tools), and **Assisted** mode — automatically injecting relevant **Dec 2026 Tier 2 LangChain v1.x skills** per spec module.
  - Built `ExecutionRunnerService` (`src/ragforge/execution/runner.py`) and top-level CLI commands: **`ragforge execute <SPEC-ID> --agent claude-code|antigravity|assisted [--dry-run] [--allow-dirty]`**, **`ragforge verify`** (independent L4 Git diff scope guard + L1–L3 automated checks + L5 conformance), **`ragforge review <SPEC-ID> --approve|--reject`** (L6 human acceptance unlocking downstream DAG waves), **`ragforge cancel`**, and **`ragforge mcp`**.
  - Built the **Stdio MCP Server** (`src/ragforge/mcp/server.py`, powered by `mcp>=2.0.0`): exposes 7 governed tools (`ragforge_status`, `ragforge_plan_next`, `ragforge_get_spec_context`, `ragforge_plan_compile`, `ragforge_submit_implementation_report`, `ragforge_validate_spec`, `ragforge_list_langchain_skills`) and read-only `ragforge://` resources while **strictly forbidding** any human-authority approval or cancellation actions over MCP.
  - Upgraded the cross-host **PreToolUse Guard Hook** (`plugins/shared/hooks/ragforge_guard.py`) with **Rule 4 — Active CSEP Contract Scope Enforcement**: live-blocks out-of-scope edits, `protected_paths`, `forbidden_paths`, and CSEP state tampering whenever an execution contract is active, and rebuilt both `plugins/claude-code/` (with `.mcp.json`) and `plugins/antigravity/` (with `mcp_config.json`).
- **Why it matters:** Teams can now execute compiled RAG specs one unit at a time using **Claude Code** or **Antigravity**, backed by live PreToolUse scope guardrails, structured MCP context + LangChain v1.x skills, independent L4/L5 verification, and cryptographic L6 human sign-off!
- **Verification:** `87 passed, 1 deselected` (including 4 live Git + SpecForge `v1.10.1` execution, Rule 4 hook, MCP boundary, and CLI contract tests), `ruff` clean across `src`/`tests`/`tools`/`plugins`, `mypy --strict` 0 issues across 71 files. Pushed to GitHub `main` (`6a19ac1`).

### 2027-01-02 — `RF-014` (Phase 2): Next.js Web Control Plane Execution View & Phase 2 CSEP REST API
- **What we built:**
  - Added **8 Phase 2 CSEP FastAPI REST endpoints** (`src/ragforge/api/app.py`, `schemas.py`): `GET /api/v1/execution/status`, `POST /api/v1/execution/compile`, `POST /api/v1/execution/approve`, `GET /api/v1/execution/specs/{spec_id}/context`, `POST /api/v1/execution/execute`, `POST /api/v1/execution/verify`, `POST /api/v1/execution/specs/{spec_id}/review`, and `POST /api/v1/execution/cancel`.
  - Built **Stage 5 — CSEP Execution Control Plane** (`web/src/components/ExecutionPanel.tsx`, wired into `web/src/app/page.tsx` alongside Stages 1–4):
    - **DAG Waves Board:** Live wave-by-wave view of every compiled RAG spec (`SPEC-CORE-001`..`SPEC-EVAL-006`) with status pills, critical-path badges, dependencies, human spec approval (per-spec or Approve All), and agent launcher (`Antigravity`, `Assisted`, `Claude Code` + `Dry run` & `Allow dirty Git tree` toggles).
    - **Active Locked ExecutionContract Banner:** Live display of SHA-256 contract digest, color-coded `allowed_create` / `allowed_modify` / `forbidden_paths` / `protected_paths`, plus one-click **Run Independent L4/L5 Verify** and **Cancel & Release Lock** actions.
    - **Inline L6 Human Review Drawer:** Approve/reject validated specs with reviewer rationale, automatically unlocking downstream DAG waves.
    - **Context & `rag_config.yaml` Inspector:** Side-by-side preview of each spec's focused CSEP context, recommended Dec 2026 Tier 2 LangChain v1.x skills, and externalized Loop B `rag_config.yaml`.
  - Rebuilt & synced **22 static Next.js assets** (`pnpm typecheck && pnpm build` + `tools/sync_web_static.py`) into `src/ragforge/api/static/` so both online deployments and zero-Node local `ragforge ui` ship the complete 5-stage control plane.
  - Added end-to-end Phase 2 API lifecycle test in `tests/web/test_api_and_static_ui.py` exercising the live embedded SpecForge `v1.10.1` kernel over FastAPI HTTP routes.
- **Why it matters:** Teams can now manage the entire RAGForge AI lifecycle — from adaptive discovery through risk/G1, deterministic architecture selection/G4, blueprint export, AND spec-by-spec CSEP execution + L6 sign-off — inside one unified Web Control Plane!
- **Verification:** `pnpm typecheck` & `pnpm build` clean (22 static assets synced), `ruff` clean across `src`/`tests`/`tools`/`plugins`, `mypy --strict` 0 issues across 71 files, `88 passed, 1 deselected`. Pushed to GitHub `main` (`6b8a817`).

### 2027-01-02 — `RF-015` (Phase 2 Complete): Loop B Empirical RAG Lab, Golden Datasets, `rag_config.yaml` Promotion & `G9`/`G10` Gates
- **What we built:**
  - Built the 100% native RAGForge AI **Loop B Empirical RAG Lab** (`src/ragforge/experiments/{models,harness,gates,service,__init__}.py`, zero SpecForge imports):
    - **Versioned Golden Datasets (`GoldenDataset`):** Checksummed SHA-256 corpora & test cases under `.ragforge/experiments/datasets/`, with a starter dataset seeder covering exact-ID policy queries, technical runbooks, ACL-restricted negative tests, and unanswerable abstention checks.
    - **Deterministic Local Evaluation Harness (`LocalDeterministicRAGEvaluator` behind `ExperimentEvaluatorPort`):** Real text chunking (`chunk_size`, `chunk_overlap`), real tenant/ACL pre-filtering + leak detection, real lexical + n-gram dense + hybrid RRF scoring, second-stage reranking, grounded term/citation verification, abstention accuracy, and stage latency/cost modeling.
    - **Deterministic `G9` & `G10` Gate Evaluators (`gates.py`):** Evaluates every threshold directly from the approved `SolutionBlueprint.evaluation_plan` (zero tolerance for `acl_leakage_rate > 0.0`, mandatory promotion into `rag_config.yaml`, Loop A CSEP completion checks, and mandatory human sign-off for high-risk `R3`/`R4` plans).
    - **G9-Gated `rag_config.yaml` Promotion (The Dual-Loop Bridge):** Refuses promotion of any G9-failing arm; promotes passing winners into `.ragforge/csep/rag_config.yaml` with full provenance (`experiment_id`, `run_id`, `config_sha256`, `promoted_by`).
  - Wired **CLI** (`ragforge experiment seed-dataset|sweep|list|promote`, binary `ragforge eval check --gate G9|G10` exiting `0` on PASS / `2` on FAIL), **MCP** (`ragforge_list_experiments`, `ragforge_eval_check` — strictly forbidding self-promotion or G10 sign-off over MCP), **FastAPI REST API** (`/api/v1/experiments/...`, `/api/v1/eval/check`), and **Next.js Stage 6 — Experiment Lab** (`web/src/components/ExperimentPanel.tsx`, synced into `src/ragforge/api/static/`).
  - Verified end-to-end packaging with `uv build` wheel & sdist.
- **Why it matters:** **Phase 2 (`RF-012`–`RF-015`) is complete!** RAGForge AI now delivers the entire Dual-Loop enterprise RAG platform from informal business problem → adaptive discovery → risk/G1 → deterministic architecture recommendation/G4 → sanitized blueprint → embedded SpecForge `v1.10.1` CSEP coding-agent execution (Loop A) → empirical Golden Dataset sweeps, winning `rag_config.yaml` promotion, and `G9`/`G10` release gates (Loop B)!
- **Verification:** `pnpm typecheck` & `pnpm build` clean (static assets synced), `ruff` clean across `src`/`tests`/`tools`/`plugins`, `mypy --strict` 0 issues across 77 files, `92 passed, 1 deselected`, `uv build` verified.
