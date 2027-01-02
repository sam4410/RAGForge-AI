"""Deterministic Blueprint-to-RAG-Specs compiler (streaming multi-source connectors + LangChain v1.x pack, RF-012)."""

from __future__ import annotations

import re
from typing import Any

import yaml

from ragforge.blueprint.specforge_mapper import build_specforge_handoff_bundle
from ragforge.domain import (
    ArchitectureDecision,
    DecisionTrace,
    SolutionBlueprint,
    UseCaseSpecification,
)
from ragforge.errors import ApprovalRequiredError
from ragforge.execution.port import CompiledSpecUnit


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "ragforge-app"


def _source_categories(spec: UseCaseSpecification) -> list[str]:
    cats: list[str] = []
    for req in spec.requirements:
        if req.field_name == "source_categories" and isinstance(req.value, list):
            for item in req.value:
                s = str(item)
                if s not in cats:
                    cats.append(s)
    for src in spec.source_inventory:
        if src.category not in cats:
            cats.append(src.category)
    return cats or ["pdf"]


def _connector_guidance(sources: list[str]) -> list[str]:
    lines: list[str] = []
    if any(s in sources for s in ("amazon_s3", "s3", "azure_blob", "gcs", "sharepoint")):
        lines.append(
            "Object/Cloud Storage (`amazon_s3`/`azure_blob`/`gcs`/`sharepoint`): implement paginated listing and "
            "byte-stream reads via `.lazy_load()` — NEVER sync entire buckets to local disk."
        )
    if "confluence" in sources or "jira" in sources:
        lines.append(
            "SaaS Knowledge (`confluence`/`jira`): implement cursor-paginated delta sync (`updated >= watermark`), "
            "preserving native space/project ACL principals and issue-to-page cross-links."
        )
    if "pdf" in sources or "scans" in sources or "docx" in sources:
        lines.append(
            "Document Intelligence (`pdf`/`scans`/`docx`): stream document parsing in bounded batches with "
            "layout/table extraction and page-number provenance metadata."
        )
    if "github" in sources or "gitlab" in sources:
        lines.append(
            "Code Repositories (`github`/`gitlab`): implement commit-SHA diff sync and AST/symbol-aware chunking "
            "respecting repository ACL permissions."
        )
    if any(s in sources for s in ("postgresql", "sql_server", "mysql", "mongodb", "dynamodb")):
        lines.append(
            "Structured Databases: route live lookups/aggregations via read-only `SQLQueryPort` with AST allow-lists "
            "and row/timeout limits rather than flattening database tables into vector embeddings."
        )
    if not lines:
        lines.append(
            "Streaming `SourceConnectorPort`: yield documents lazily in bounded memory batches (<= 256 chunks/upsert)."
        )
    return lines


def build_rag_constitution(
    spec: UseCaseSpecification,
    decision: ArchitectureDecision,
    blueprint: SolutionBlueprint,
) -> str:
    """Emit a RAG- & LangChain-v1.x-specific SpecForge constitution enforcing enterprise invariants."""
    tier = spec.risk_assessment.effective_tier if spec.risk_assessment else "R2"
    cand = decision.selected_candidate
    return (
        f"# RAGForge AI Target Application Constitution — {spec.project_id}\n\n"
        f"> Compiled deterministically from approved SolutionBlueprint `{blueprint.blueprint_id}` "
        f"(UseCase v{spec.specification_version}, {decision.decision_id} v{decision.artifact_version}, "
        f"Risk Tier `{tier}`, Architecture `{cand.candidate_id}`).\n\n"
        "## Principles\n\n"
        "### CONST-01 — Scope & Architecture Discipline (`MUST`)\n"
        "Every implementation run MUST stay strictly within the authorized ExecutionContract files and "
        f"implement the approved `{cand.candidate_id}` ({cand.orchestration_framework}) architecture.\n\n"
        "### CONST-02 — Verified Dec 2026 LangChain v1.x / LangGraph v1.x Only (`MUST`)\n"
        "Use `langchain>=1.5.3`, `langchain-core>=1.8.5`, `langgraph>=1.3.0`, and `langsmith>=0.16.8`. "
        "Deprecated LangChain v0.x chain/agent APIs and legacy v2 tracing env vars are strictly forbidden; "
        "use `langchain_core` Runnables, `langchain.agents.create_agent`, `langgraph` `StateGraph`, and `LANGSMITH_TRACING=true`.\n\n"
        "### CONST-03 — Retrieval-Time Security, ACLs & Prompt Fencing (`MUST`)\n"
        "Enforce `tenant_id` and `allowed_principals` pre-filters directly in datastore retrieval calls, "
        "fence all retrieved document text inside `<untrusted_context>` XML delimiters, redact secrets/PII, "
        "and abstain explicitly when evidence is insufficient.\n\n"
        "### CONST-04 — Streaming Enterprise Ingestion (`MUST`)\n"
        "All source connectors MUST stream via generator/iterator pagination (`.lazy_load()`), process in "
        "bounded memory batches, and maintain incremental content-hash watermarks (never load TB corpora into RAM).\n\n"
        "### CONST-05 — Externalized `rag_config.yaml` for Loop B Experimentation (`MUST`)\n"
        "All empirical RAG knobs (chunk size, splitter, `top_k`, hybrid weights, reranker `top_n`, prompt "
        "version, model ID) MUST be loaded from versioned `rag_config.yaml` so RAGForge AI Loop B sweeps "
        "can evaluate and promote winning configurations without rewriting deterministic application code.\n"
    )


def build_rag_tech_stack(
    spec: UseCaseSpecification,
    decision: ArchitectureDecision,
) -> dict[str, Any]:
    """Emit verified Dec 2026 LangChain v1.x tech-stack metadata for SpecForge."""
    cand = decision.selected_candidate
    return {
        "schema_version": 1,
        "language": "python",
        "python_version": ">=3.12",
        "package_manager": "uv",
        "orchestration_framework": cand.orchestration_framework,
        "selected_archetype": cand.candidate_id,
        "langchain_baseline": {
            "langchain": ">=1.5.3,<2.0.0",
            "langchain-core": ">=1.8.5,<2.0.0",
            "langgraph": ">=1.3.0,<2.0.0",
            "langsmith": ">=0.16.8,<1.0.0",
        },
        "providers": dict(decision.provider_selections),
        "sources": _source_categories(spec),
        "modalities": list(spec.modalities),
        "risk_tier": spec.risk_assessment.effective_tier if spec.risk_assessment else "R2",
    }


def build_initial_rag_config(
    spec: UseCaseSpecification,
    decision: ArchitectureDecision,
) -> str:
    """Generate the versioned `rag_config.yaml` contract shared by Loop A code and Loop B sweeps."""
    cand = decision.selected_candidate
    sids = {sid for dim in cand.patterns_by_dimension.values() for sid in dim}
    sources = _source_categories(spec)
    retrieval_mode = (
        "graph_vector_hybrid"
        if "graph_vector_hybrid" in sids
        else ("hybrid_rrf" if "hybrid_rag" in sids else ("sql_readonly" if "structured_sql_rag" in sids and cand.is_non_rag else "dense_vector"))
    )
    cfg: dict[str, Any] = {
        "schema_version": "1.0.0",
        "config_version": "0.1.0-baseline",
        "project_id": spec.project_id,
        "selected_candidate_id": cand.candidate_id,
        "ingestion": {
            "streaming_lazy_load": True,
            "batch_size_chunks": 128,
            "incremental_watermarking": True,
            "cleanup_mode": "incremental",
            "connectors": sources,
        },
        "chunking": {
            "splitter": "parent_child" if "parent_child_retrieval" in sids else "recursive_character",
            "chunk_size": 900,
            "chunk_overlap": 140,
            "child_chunk_size": 300 if "parent_child_retrieval" in sids else None,
        },
        "retrieval": {
            "mode": retrieval_mode,
            "top_k": 20 if "reranking_rag" in sids else 8,
            "hybrid_dense_weight": 0.65,
            "hybrid_sparse_weight": 0.35,
            "acl_pre_filter_required": True,
        },
        "reranking": {
            "enabled": "reranking_rag" in sids,
            "provider": decision.provider_selections.get("reranker"),
            "top_n": 6,
        },
        "generation": {
            "provider": decision.provider_selections.get("llm"),
            "prompt_version": "v1",
            "mandatory_citations": True,
            "mandatory_abstention": True,
            "max_rewrite_loops": 2 if "corrective_rag" in sids else 0,
        },
        "observability": {
            "provider": decision.provider_selections.get("observability", "noop"),
            "opt_in_enabled": False,
            "redact_pii_and_secrets": True,
        },
    }
    return yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True)


def compile_blueprint_to_specforge_program(
    spec: UseCaseSpecification,
    trace: DecisionTrace,
    decision: ArchitectureDecision,
    blueprint: SolutionBlueprint,
    *,
    project_name: str,
) -> dict[str, Any]:
    """Deterministically compile approved RAGForge artifacts into SpecForge v1.10.1 program inputs."""
    if spec.state != "approved":
        raise ApprovalRequiredError("Cannot compile CSEP plan: G1 UseCaseSpecification is not approved.")
    if decision.state != "approved" or decision.approval is None:
        raise ApprovalRequiredError("Cannot compile CSEP plan: G4 ArchitectureDecision is not approved.")

    handoff = build_specforge_handoff_bundle(spec, trace, decision, blueprint)
    sources = _source_categories(spec)
    connector_bullets = _connector_guidance(sources)
    cand = decision.selected_candidate
    sids = sorted({sid for dim in cand.patterns_by_dimension.values() for sid in dim})
    provs = decision.provider_selections

    modules = [
        {"id": "MOD-CORE", "name": "RAG Core Foundation & Config", "description": "Typed rag_config.yaml loader, ports, and app bootstrap.", "boundary": "Configuration and core domain contracts only."},
        {"id": "MOD-SEC", "name": "ACL Security & Prompt Guardrails", "description": "Retrieval-time ACL pre-filters, tenant isolation, prompt fencing, redaction.", "boundary": "Access control and security guards only."},
        {"id": "MOD-ING", "name": "Streaming Multi-Source Ingestion", "description": "Paginated streaming connectors, bounded-batch chunking, incremental sync.", "boundary": "Source connectors, document parsing, and indexing."},
        {"id": "MOD-RET", "name": "Retrieval & Reranking Engine", "description": "Primary vector/hybrid/graph/SQL retriever and optional reranker.", "boundary": "Query retrieval and passage ranking."},
        {"id": "MOD-ORC", "name": "Orchestration & Grounded Generation", "description": "LangChain v1.x / LangGraph v1.x synthesis, citations, abstention, and API.", "boundary": "Query execution pipeline and HTTP entrypoint."},
        {"id": "MOD-EVAL", "name": "Loop B Evaluation Adapter & G9 Gate", "description": "Parameterized eval runner hook for RAGForge AI empirical sweeps and G9 checks.", "boundary": "Offline evaluation adapter and opt-in telemetry."},
    ]
    features = [
        {"id": "FEAT-CORE-01", "module": "MOD-CORE", "name": "Typed Config & Ports", "kind": "enabler"},
        {"id": "FEAT-SEC-01", "module": "MOD-SEC", "name": "ACL Pre-Filtering & Fencing", "kind": "enabler"},
        {"id": "FEAT-ING-01", "module": "MOD-ING", "name": "Streaming Connectors & Incremental Indexing", "kind": "capability"},
        {"id": "FEAT-RET-01", "module": "MOD-RET", "name": "Composable Retrieval & Reranking", "kind": "capability"},
        {"id": "FEAT-ORC-01", "module": "MOD-ORC", "name": "Grounded Synthesis & Query API", "kind": "capability"},
        {"id": "FEAT-EVAL-01", "module": "MOD-EVAL", "name": "Loop B Eval Harness & G9 Regression Gate", "kind": "enabler"},
    ]
    objectives = [
        {
            "id": "BO-01",
            "title": f"Deliver {project_name}",
            "outcome": spec.business_objective[:200],
            "success_measures": [
                {"description": "Retrieval and groundedness pass G9 golden-dataset gates", "target": "Recall@10 >= 0.85, Faithfulness >= 0.90, ACL leakage == 0.0"},
            ],
            "delivered_by": ["MOD-ING", "MOD-RET", "MOD-ORC"],
        }
    ]
    requirements = [
        {"id": "FR-001", "title": "Externalized RAG configuration and ports", "module": "MOD-CORE", "feature": "FEAT-CORE-01", "type": "functional", "priority": "must", "description": "Load all chunking, retrieval, reranking, and prompt knobs from versioned rag_config.yaml."},
        {"id": "NFR-001", "title": "Retrieval-time ACL and prompt-injection security", "module": "MOD-SEC", "feature": "FEAT-SEC-01", "type": "non_functional", "priority": "must", "description": "Enforce tenant and principal ACL pre-filters and XML untrusted-context fencing on every query."},
        {"id": "FR-002", "title": "Streaming multi-source ingestion and incremental sync", "module": "MOD-ING", "feature": "FEAT-ING-01", "type": "functional", "priority": "must", "description": f"Stream documents lazily across declared sources ({', '.join(sources)}) in bounded memory batches with incremental watermarking."},
        {"id": "FR-003", "title": "Approved retrieval and reranking strategy", "module": "MOD-RET", "feature": "FEAT-RET-01", "type": "functional", "priority": "must", "description": f"Implement approved {cand.candidate_id} retrieval patterns ({', '.join(sids)}) via configured providers."},
        {"id": "FR-004", "title": "Grounded generation with citations and abstention", "module": "MOD-ORC", "feature": "FEAT-ORC-01", "type": "functional", "priority": "must", "description": f"Execute {cand.orchestration_framework} orchestration using verified LangChain v1.x APIs with verifiable citations and safe abstention."},
        {"id": "NFR-002", "title": "Loop B evaluation adapter and G9 threshold gate", "module": "MOD-EVAL", "feature": "FEAT-EVAL-01", "type": "non_functional", "priority": "must", "description": "Expose deterministic eval adapter accepting overridden rag_config.yaml and opt-in redacted observability."},
    ]

    connector_md = "\n".join(f"- {line}" for line in connector_bullets)

    specs: list[CompiledSpecUnit] = [
        CompiledSpecUnit(
            spec_id="SPEC-CORE-001",
            seq=1,
            phase=0,
            module="MOD-CORE",
            feature="FEAT-CORE-01",
            title="Target RAG App Skeleton, Typed rag_config.yaml Loader & Domain Ports",
            spec_type="foundation",
            priority="critical",
            estimate="S",
            depends_on=[],
            traces=["FR-001"],
            files_create=["src/rag_app/__init__.py", "src/rag_app/config.py", "src/rag_app/ports.py", "rag_config.yaml", "tests/test_core_config.py"],
            required_checks=["lint", "test"],
            rel_path="specifications/phase-00-foundation/001-core-config-and-ports.md",
            markdown_body=(
                "# SPEC-CORE-001 — Target RAG App Skeleton, Typed `rag_config.yaml` Loader & Domain Ports\n\n"
                "## Implementation\n"
                "1. Create `src/rag_app/config.py` loading `rag_config.yaml` into strict Pydantic v2 settings with `SecretStr` credentials.\n"
                "2. Define provider-neutral Protocol ports in `src/rag_app/ports.py`: `SourceConnectorPort`, `AccessPolicyPort`, `RetrieverPort`, `RerankerPort`, and `GeneratorPort`.\n"
                "3. Commit the baseline `rag_config.yaml` generated by RAGForge AI so Loop B empirical experiments can override parameters cleanly.\n"
                "4. Write deterministic unit tests in `tests/test_core_config.py` verifying config validation and secret redaction.\n\n"
                "## Scope Limits\n"
                "- Do not implement concrete vector database or LLM SDK calls in this foundation unit.\n"
                "- Do not modify `.ragforge/` or `.env` files.\n\n"
                "## Check When Done\n"
                "- `ruff check` passes with zero warnings.\n"
                "- `pytest tests/test_core_config.py` passes verifying valid/invalid `rag_config.yaml` parsing and secret redaction.\n"
            ),
        ),
        CompiledSpecUnit(
            spec_id="SPEC-SEC-002",
            seq=2,
            phase=1,
            module="MOD-SEC",
            feature="FEAT-SEC-01",
            title="Retrieval-Time ACL Pre-Filtering, Prompt-Injection Fencing & Redaction",
            spec_type="backend",
            priority="critical",
            estimate="M",
            depends_on=["SPEC-CORE-001"],
            traces=["NFR-001"],
            files_create=["src/rag_app/security.py", "tests/test_security_controls.py"],
            required_checks=["lint", "test"],
            rel_path="specifications/phase-01-ingestion/002-acl-and-prompt-security.md",
            markdown_body=(
                "# SPEC-SEC-002 — Retrieval-Time ACL Pre-Filtering, Prompt-Injection Fencing & Redaction\n\n"
                "## Implementation\n"
                "1. Implement `AccessPolicyFilter` building datastore metadata pre-filters (`tenant_id`, `allowed_principals`) prior to retrieval.\n"
                "2. Implement `fence_untrusted_context(chunks)` wrapping retrieved passages in `<untrusted_context>` tags with breakout escaping.\n"
                "3. Implement secret/PII redaction utilities for logs and trace payloads.\n"
                "4. Add negative security tests in `tests/test_security_controls.py` proving zero cross-tenant leakage and delimiter-escape neutralization.\n\n"
                "## Scope Limits\n"
                "- Do not connect to live external identity providers in unit tests; mock identity claims cleanly.\n"
                "- Do not bypass ACL filters with post-generation prompt instructions.\n\n"
                "## Check When Done\n"
                "- `pytest tests/test_security_controls.py` passes with zero cross-group leakage.\n"
                "- Prompt-injection breakout tags inside sample documents are neutralized deterministically.\n"
            ),
        ),
        CompiledSpecUnit(
            spec_id="SPEC-ING-003",
            seq=3,
            phase=1,
            module="MOD-ING",
            feature="FEAT-ING-01",
            title="Streaming Multi-Source Connectors, Bounded-Batch Chunking & Incremental Indexing",
            spec_type="ai",
            priority="high",
            estimate="L",
            depends_on=["SPEC-CORE-001", "SPEC-SEC-002"],
            traces=["FR-002"],
            files_create=["src/rag_app/ingestion.py", "src/rag_app/connectors.py", "tests/test_streaming_ingestion.py"],
            required_checks=["lint", "test"],
            rel_path="specifications/phase-01-ingestion/003-streaming-ingestion-connectors.md",
            markdown_body=(
                "# SPEC-ING-003 — Streaming Multi-Source Connectors, Bounded-Batch Chunking & Incremental Indexing\n\n"
                "## Implementation\n"
                "1. Implement streaming `SourceConnectorPort` adapters in `src/rag_app/connectors.py` covering declared `B1` sources:\n"
                f"{connector_md}\n"
                "2. Implement `src/rag_app/ingestion.py` using LangChain v1.x `.lazy_load()` generators and `langchain-text-splitters` configured exclusively from `rag_config.yaml`.\n"
                "3. Enforce bounded-batch upserts (`batch_size_chunks` from `rag_config.yaml`) and content-hash incremental watermarking (`SQLRecordManager` pattern) preserving ACL & provenance metadata.\n"
                "4. Write offline streaming unit tests in `tests/test_streaming_ingestion.py` proving bounded batching, deduplication, and deletion tombstoning.\n\n"
                "## Scope Limits\n"
                "- Never download entire cloud buckets or multi-GB corpora onto local disk during ingestion.\n"
                "- Never hardcode chunk sizes or overlap constants outside `rag_config.yaml`.\n\n"
                "## Check When Done\n"
                "- `pytest tests/test_streaming_ingestion.py` passes proving streaming generator execution, incremental no-op re-runs, and ACL metadata preservation.\n"
            ),
        ),
        CompiledSpecUnit(
            spec_id="SPEC-RET-004",
            seq=4,
            phase=2,
            module="MOD-RET",
            feature="FEAT-RET-01",
            title=f"Retrieval & Enhancement Engine ({cand.candidate_id})",
            spec_type="ai",
            priority="high",
            estimate="M",
            depends_on=["SPEC-ING-003"],
            traces=["FR-003"],
            files_create=["src/rag_app/retrieval.py", "tests/test_retrieval_engine.py"],
            required_checks=["lint", "test"],
            rel_path="specifications/phase-02-retrieval/004-retrieval-and-reranking.md",
            markdown_body=(
                f"# SPEC-RET-004 — Retrieval & Enhancement Engine ({cand.candidate_id})\n\n"
                "## Implementation\n"
                f"1. Implement `RetrieverPort` in `src/rag_app/retrieval.py` for patterns `{', '.join(sids)}` targeting configured providers (`{provs}`).\n"
                "2. Read `retrieval.mode`, `retrieval.top_k`, hybrid dense/sparse weights, and `reranking.enabled` / `top_n` strictly from `rag_config.yaml`.\n"
                "3. Enforce `AccessPolicyFilter` on every datastore query prior to returning candidate passages.\n"
                "4. Add unit tests in `tests/test_retrieval_engine.py` verifying ACL pre-filtering, RRF fusion determinism, and optional reranker toggling.\n\n"
                "## Scope Limits\n"
                "- Do not perform live paid API calls inside unit tests; inject deterministic test doubles.\n"
                "- Do not tune empirical retrieval weights inside this code unit (defer to Loop B `RAGExperiment`).\n\n"
                "## Check When Done\n"
                "- `pytest tests/test_retrieval_engine.py` passes with deterministic hybrid/rerank ranking and zero ACL violations.\n"
            ),
        ),
        CompiledSpecUnit(
            spec_id="SPEC-ORC-005",
            seq=5,
            phase=2,
            module="MOD-ORC",
            feature="FEAT-ORC-01",
            title=f"Grounded Generation, Citations, Abstention & Query API ({cand.orchestration_framework})",
            spec_type="ai",
            priority="high",
            estimate="M",
            depends_on=["SPEC-RET-004"],
            traces=["FR-004"],
            files_create=["src/rag_app/orchestration.py", "src/rag_app/api.py", "tests/test_orchestration_api.py"],
            required_checks=["lint", "test"],
            rel_path="specifications/phase-02-retrieval/005-orchestration-and-query-api.md",
            markdown_body=(
                f"# SPEC-ORC-005 — Grounded Generation, Citations, Abstention & Query API ({cand.orchestration_framework})\n\n"
                "## Implementation\n"
                f"1. Build the `{cand.orchestration_framework}` query pipeline in `src/rag_app/orchestration.py` using verified LangChain v1.x (`langchain_core` Runnables / `langgraph` `StateGraph` where required — zero legacy v0.x imports).\n"
                "2. Apply `fence_untrusted_context` before LLM calls, enforce inline source citations, and emit explicit abstention responses when retrieved context is empty or insufficient.\n"
                "3. Expose a clean FastAPI query endpoint in `src/rag_app/api.py` accepting caller identity claims and returning grounded answers with citations.\n"
                "4. Add unit tests in `tests/test_orchestration_api.py` verifying grounded citations, abstention on empty context, and zero v0.x imports.\n\n"
                "## Scope Limits\n"
                "- Never import deprecated LangChain v0.x chain/agent modules; enforce `ragforge_guard.py` v1.x checks.\n"
                "- Never expose raw API keys or internal stack traces in API error responses.\n\n"
                "## Check When Done\n"
                "- `pytest tests/test_orchestration_api.py` passes covering grounded citations, abstention behavior, and API contract validation.\n"
            ),
        ),
        CompiledSpecUnit(
            spec_id="SPEC-EVAL-006",
            seq=6,
            phase=3,
            module="MOD-EVAL",
            feature="FEAT-EVAL-01",
            title="Loop B Evaluation Adapter, Opt-In Telemetry & G9 Regression Gate",
            spec_type="test",
            priority="high",
            estimate="M",
            depends_on=["SPEC-ORC-005"],
            traces=["NFR-002"],
            files_create=["src/rag_app/eval_adapter.py", "tests/test_eval_adapter.py"],
            required_checks=["lint", "test"],
            rel_path="specifications/phase-03-evaluation/006-loop-b-eval-adapter-and-g9-gate.md",
            markdown_body=(
                "# SPEC-EVAL-006 — Loop B Evaluation Adapter, Opt-In Telemetry & G9 Regression Gate\n\n"
                "## Implementation\n"
                "1. Implement `src/rag_app/eval_adapter.py` exposing `evaluate_query(query, acl_context, config_path)` so RAGForge AI Loop B (`ragforge experiment sweep`) can drive controlled sweeps over `rag_config.yaml`.\n"
                "2. Wire strictly opt-in, redacted observability (`LANGSMITH_TRACING=true` or self-hosted Langfuse per `rag_config.yaml`).\n"
                "3. Add unit tests in `tests/test_eval_adapter.py` confirming deterministic config overrides, stage latency instrumentation, and redacted telemetry.\n\n"
                "## Scope Limits\n"
                "- Do not enable external LangSmith tracing by default; default strictly to offline no-op.\n"
                "- Keep retrieval, faithfulness, citation, abstention, and ACL metrics strictly separate.\n\n"
                "## Check When Done\n"
                "- `pytest tests/test_eval_adapter.py` passes confirming Loop B config-override execution and zero secret leakage.\n"
            ),
        ),
    ]

    return {
        "project_name": project_name,
        "project_slug": _slugify(project_name),
        "constitution_md": build_rag_constitution(spec, decision, blueprint),
        "tech_stack": build_rag_tech_stack(spec, decision),
        "rag_config_yaml": build_initial_rag_config(spec, decision),
        "prd_md": handoff.prd_markdown,
        "requirements": requirements,
        "modules": modules,
        "features": features,
        "objectives": objectives,
        "specs": specs,
        "validation_commands": {
            "lint": ["uv", "run", "ruff", "check", "src", "tests"],
            "test": ["uv", "run", "pytest"],
        },
        "protected_paths": [
            ".ragforge/**",
            ".env",
            ".env.*",
            ".specforge/state/**",
            ".specforge/execution/execution-history.jsonl",
            ".specforge/execution/current-execution.json",
            ".specforge/requirements/original-prd.md",
        ],
    }
