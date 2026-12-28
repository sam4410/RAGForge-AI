"""Non-RAG baseline evaluator, curated 4–5 archetype composer, and provider matcher (RF-008)."""

from __future__ import annotations

from pydantic import Field

from ragforge.catalog import ProviderRegistry, ProviderVerificationNotice, StrategyCatalog
from ragforge.decision.constraints import ConstraintEngine, NormalizedRequirements
from ragforge.domain import (
    ArchitectureCandidate,
    DeploymentModel,
    OrchestrationFramework,
    RAGForgeModel,
    StrategyDimension,
)

_STRUCTURED_DB_SOURCES = frozenset({"postgresql", "sql_server", "mysql", "mongodb", "dynamodb"})
_CODE_SOURCES = frozenset({"github", "gitlab"})
_PDF_DOC_SOURCES = frozenset({"pdf", "scans", "docx"})

# Maps questionnaire H2 permitted_providers entries to ProviderRegistry LLM provider_ids.
_PERMITTED_LLM_MAP: dict[str, list[str]] = {
    "openai": ["openai"],
    "google_gemini": ["google_gemini"],
    "anthropic": ["anthropic"],
    "azure_openai": ["azure_openai"],
    "aws_bedrock": ["aws_bedrock"],
    "ollama_self_hosted": ["ollama"],
    "any_approved_cloud": ["openai", "google_gemini", "anthropic", "azure_openai", "aws_bedrock"],
}


class CandidateGenerationResult(RAGForgeModel):
    """Deterministic output from Stages A & B (Constraint Filtering + Candidate Generation)."""

    project_id: str
    use_case_version: int
    catalog_version: str
    ruleset_version: str
    provider_registry_version: str
    is_provisional_triage: bool = False
    non_rag_recommended: bool = False
    non_rag_rationale: str = ""
    viable_candidates: list[ArchitectureCandidate] = Field(default_factory=list)
    rejected_candidates: list[ArchitectureCandidate] = Field(default_factory=list)
    rule_ids_evaluated: list[str] = Field(default_factory=list)
    provider_verification_notices: list[ProviderVerificationNotice] = Field(default_factory=list)


def evaluate_non_rag_suitability(reqs: NormalizedRequirements) -> tuple[bool, str, str]:
    """Assess whether non-RAG search or read-only SQL is sufficient before assuming RAG.

    Returns `(recommend_non_rag, non_rag_kind, rationale)` where `non_rag_kind` is
    `'sql'`, `'lexical_search'`, or `'none'`.
    """
    sources = set(reqs.source_categories)
    queries = set(reqs.query_taxonomy)

    if reqs.rag_justified_declared is False:
        kind = "sql" if (sources and sources.issubset(_STRUCTURED_DB_SOURCES)) else "lexical_search"
        return (
            True,
            kind,
            "Discovery (A5) explicitly determined that non-RAG alternatives are sufficient.",
        )

    if (
        sources
        and sources.issubset(_STRUCTURED_DB_SOURCES)
        and "numerical_aggregation" in queries
        and "multi_document_synthesis" not in queries
        and "semantic_search" not in queries
    ):
        return (
            True,
            "sql",
            "All sources are structured databases and queries focus on aggregations/lookups; "
            "read-only SQL/BI analytics is simpler and more accurate than vector RAG.",
        )

    if (
        queries
        and queries.issubset({"exact_identifier_lookup"})
        and "scanned_pdf" not in reqs.modalities
        and "images" not in reqs.modalities
    ):
        return (
            True,
            "lexical_search",
            "Queries are exclusively exact-identifier lookups; standard BM25/enterprise keyword "
            "search satisfies the need without embedding or LLM generation overhead.",
        )

    # Even when RAG is justified, include a lexical baseline if exact lookup is a primary pattern.
    if "exact_identifier_lookup" in queries or sources.issubset(_STRUCTURED_DB_SOURCES):
        kind = "sql" if sources.issubset(_STRUCTURED_DB_SOURCES) and sources else "lexical_search"
        return (
            False,
            kind,
            "RAG appears justified, but a non-RAG baseline is included for objective comparison.",
        )

    return (False, "none", "RAG is justified by unstructured semantic/synthesis requirements.")


def _select_modalities_patterns(reqs: NormalizedRequirements) -> list[str]:
    patterns: list[str] = []
    sources = set(reqs.source_categories)
    mods = set(reqs.modalities)

    if "scanned_pdf" in mods or "tables" in mods or bool(sources & _PDF_DOC_SOURCES):
        patterns.append("document_intelligence_rag")
    if "code" in mods or bool(sources & _CODE_SOURCES):
        patterns.append("code_rag")
    if "images" in mods or "charts" in mods:
        patterns.append("image_text_multimodal_rag")
    if "audio" in mods or "video" in mods:
        patterns.append("audio_video_rag")
    if not patterns:
        patterns.append("text_modality")
    return patterns


def match_providers_for_candidate(
    *,
    is_non_rag: bool,
    patterns_by_dimension: dict[StrategyDimension, list[str]],
    reqs: NormalizedRequirements,
    registry: ProviderRegistry,
) -> dict[str, str]:
    """Deterministically bind compatible providers from `ProviderRegistry` respecting hard constraints."""
    effective_deploy: DeploymentModel | None = (
        "on_premises"
        if reqs.data_residency == "on_premises_only"
        else reqs.deployment_topology
    )
    all_sids = [sid for sids in patterns_by_dimension.values() for sid in sids]
    selected: dict[str, str] = {}

    # 1. LLM & Embeddings (for RAG candidates)
    if not is_non_rag:
        allowed_llms: list[str] = []
        for entry in reqs.permitted_llm_providers:
            for pid in _PERMITTED_LLM_MAP.get(entry, []):
                if pid not in allowed_llms:
                    allowed_llms.append(pid)

        llm_filter = registry.filter_compatible(category="llm", deployment_model=effective_deploy)
        compat_llms = llm_filter.compatible
        if allowed_llms:
            compat_llms = [p for p in compat_llms if p.provider_id in allowed_llms]
        # Prefer operational_implemented=True, then verified, then declaration order
        compat_llms.sort(
            key=lambda p: (
                not p.operational_implemented,
                p.verification_status != "verified",
            )
        )
        if compat_llms:
            selected["llm"] = compat_llms[0].provider_id

        emb_filter = registry.filter_compatible(
            category="embedding", deployment_model=effective_deploy
        )
        if emb_filter.compatible:
            # Prefer matching embedding provider family when available
            llm_id = selected.get("llm", "")
            preferred_emb = next(
                (p for p in emb_filter.compatible if p.provider_id.startswith(llm_id.split("_")[0])),
                emb_filter.compatible[0],
            )
            selected["embedding"] = preferred_emb.provider_id

    # 2. Vector / Lexical / Graph datastores
    needs_hybrid = "hybrid_rag" in all_sids or "graph_vector_hybrid" in all_sids
    needs_vector = needs_hybrid or "vector_dense_rag" in all_sids or "federated_retrieval" in all_sids
    if needs_vector:
        vec_filter = registry.filter_compatible(
            category="vector_database",
            deployment_model=effective_deploy,
            requires_hybrid_search=needs_hybrid,
            requires_acl_filtering=reqs.acl_propagation_required is True,
            requires_tenant_isolation=reqs.tenant_isolation_required is True,
        )
        if vec_filter.compatible:
            selected["vector_database"] = vec_filter.compatible[0].provider_id

    if "lexical_bm25_search" in all_sids:
        lex_filter = registry.filter_compatible(
            category="lexical_search",
            deployment_model=effective_deploy,
            requires_acl_filtering=reqs.acl_propagation_required is True,
        )
        if lex_filter.compatible:
            selected["lexical_search"] = lex_filter.compatible[0].provider_id

    if "graph_rag" in all_sids or "graph_vector_hybrid" in all_sids:
        graph_filter = registry.filter_compatible(
            category="graph_database",
            deployment_model=effective_deploy,
            requires_acl_filtering=reqs.acl_propagation_required is True,
        )
        if graph_filter.compatible:
            selected["graph_database"] = graph_filter.compatible[0].provider_id

    # 3. Reranker
    if "reranking_rag" in all_sids:
        rerank_filter = registry.filter_compatible(
            category="reranker", deployment_model=effective_deploy
        )
        if rerank_filter.compatible:
            selected["reranker"] = rerank_filter.compatible[0].provider_id

    # 4. Document processing
    if "document_intelligence_rag" in all_sids:
        doc_filter = registry.filter_compatible(
            category="document_processing", deployment_model=effective_deploy
        )
        if doc_filter.compatible:
            selected["document_processing"] = doc_filter.compatible[0].provider_id

    # 5. Observability (prefer self-hosted Langfuse on-prem, LangSmith otherwise)
    obs_filter = registry.filter_compatible(
        category="observability", deployment_model=effective_deploy
    )
    if obs_filter.compatible:
        if effective_deploy == "on_premises":
            chosen_obs = next(
                (p for p in obs_filter.compatible if p.provider_id == "langfuse"),
                obs_filter.compatible[0],
            )
        else:
            chosen_obs = next(
                (p for p in obs_filter.compatible if p.provider_id == "langsmith"),
                obs_filter.compatible[0],
            )
        selected["observability"] = chosen_obs.provider_id

    return selected


class CandidateGenerator:
    """Generates 4–5 curated, distinct, catalog-validated architecture archetypes (ADR-008)."""

    def __init__(
        self,
        catalog: StrategyCatalog | None = None,
        registry: ProviderRegistry | None = None,
        constraint_engine: ConstraintEngine | None = None,
    ) -> None:
        self.catalog = catalog or StrategyCatalog.load_default()
        self.registry = registry or ProviderRegistry.load_default()
        self.constraint_engine = constraint_engine or ConstraintEngine()

    def generate(self, reqs: NormalizedRequirements) -> CandidateGenerationResult:
        """Build curated candidates, match providers, and filter against hard constraints."""
        non_rag_rec, non_rag_kind, non_rag_rationale = evaluate_non_rag_suitability(reqs)
        modalities_patterns = _select_modalities_patterns(reqs)
        sources = set(reqs.source_categories)
        queries = set(reqs.query_taxonomy)

        raw_candidates: list[ArchitectureCandidate] = []

        # Archetype 1: Non-RAG Baseline (whenever appropriate or declared)
        if non_rag_kind == "sql":
            sql_patterns: dict[StrategyDimension, list[str]] = {
                "retrieval_architecture": ["structured_sql_rag"],
                "query_transformation": ["no_query_transform"],
                "retrieval_enhancement": ["no_enhancement"],
                "orchestration": ["sequential_chain"],
                "knowledge_modality": ["text_modality"],
                "reasoning_pattern": ["single_hop_qa"],
            }
            raw_candidates.append(
                ArchitectureCandidate(
                    candidate_id="CAND-NONRAG-SQL",
                    name="Non-RAG Baseline: Read-Only SQL / BI Analytics",
                    is_non_rag=True,
                    is_simple_baseline=True,
                    patterns_by_dimension=sql_patterns,
                    orchestration_framework="python_pipeline",
                    tradeoffs=["Exact numerical accuracy; does not cover unstructured prose documents."],
                    risks=["Requires strict read-only DB role and SQL validation guardrails."],
                    provider_recommendations=match_providers_for_candidate(
                        is_non_rag=True,
                        patterns_by_dimension=sql_patterns,
                        reqs=reqs,
                        registry=self.registry,
                    ),
                    graduation_triggers=[
                        "Graduate to Hybrid RAG + Router only if unstructured text documents enter scope."
                    ],
                )
            )
        elif non_rag_kind == "lexical_search":
            lex_patterns: dict[StrategyDimension, list[str]] = {
                "retrieval_architecture": ["lexical_bm25_search"],
                "query_transformation": ["no_query_transform"],
                "retrieval_enhancement": ["no_enhancement"],
                "orchestration": ["sequential_chain"],
                "knowledge_modality": ["text_modality"],
                "reasoning_pattern": ["single_hop_qa"],
            }
            raw_candidates.append(
                ArchitectureCandidate(
                    candidate_id="CAND-NONRAG-SEARCH",
                    name="Non-RAG Baseline: Enterprise Lexical / BM25 Search",
                    is_non_rag=True,
                    is_simple_baseline=True,
                    patterns_by_dimension=lex_patterns,
                    orchestration_framework="none",
                    tradeoffs=["Ultra-low latency & zero LLM cost; weak on semantic paraphrasing."],
                    risks=["Misses conceptual synonyms when user vocabulary diverges from documents."],
                    provider_recommendations=match_providers_for_candidate(
                        is_non_rag=True,
                        patterns_by_dimension=lex_patterns,
                        reqs=reqs,
                        registry=self.registry,
                    ),
                    graduation_triggers=[
                        "Graduate to Hybrid RAG if Recall@10 on paraphrased queries falls below 0.80."
                    ],
                )
            )

        # Archetype 2: Minimal Viable RAG Baseline (Simple Dense Vector RAG)
        baseline_patterns: dict[StrategyDimension, list[str]] = {
            "retrieval_architecture": ["vector_dense_rag"],
            "query_transformation": ["no_query_transform"],
            "retrieval_enhancement": ["no_enhancement"],
            "orchestration": ["sequential_chain"],
            "knowledge_modality": modalities_patterns,
            "reasoning_pattern": ["single_hop_qa"],
        }
        raw_candidates.append(
            ArchitectureCandidate(
                candidate_id="CAND-BASELINE-VECTOR",
                name="Minimal Viable RAG Baseline (Dense Vector + Sequential Chain)",
                is_non_rag=False,
                is_simple_baseline=True,
                patterns_by_dimension=baseline_patterns,
                orchestration_framework="langchain",
                tradeoffs=["Lowest RAG complexity and fastest pilot; weaker on exact identifiers and ranking."],
                risks=["Lower top-K precision on large heterogeneous or acronym-heavy corpora."],
                provider_recommendations=match_providers_for_candidate(
                    is_non_rag=False,
                    patterns_by_dimension=baseline_patterns,
                    reqs=reqs,
                    registry=self.registry,
                ),
                graduation_triggers=[
                    "Add Hybrid BM25 + RRF if exact-term or identifier Recall@10 < 0.85.",
                    "Add Reranking if Recall@20 is strong but top-5 Context Precision < 0.75.",
                ],
            )
        )

        # Archetype 3: Balanced Enterprise Advanced RAG (Hybrid + Reranking + Modality-Aware)
        needs_router = len(sources) >= 2 and (
            bool(sources & _STRUCTURED_DB_SOURCES) or bool(sources & _CODE_SOURCES)
        )
        hybrid_ret = ["hybrid_rag"]
        if bool(sources & _STRUCTURED_DB_SOURCES):
            hybrid_ret.append("structured_sql_rag")
        if reqs.risk_tier in ("R3", "R4"):
            hybrid_ret.append("temporal_event_retrieval")

        hybrid_qtx = (
            ["query_rewriting"]
            if (
                "conversational_followups" in queries
                or "comparison" in queries
                or "multi_document_synthesis" in queries
            )
            else ["self_query_metadata"]
        )
        hybrid_enh = ["reranking_rag"]
        if "document_intelligence_rag" in modalities_patterns and "structured_sql_rag" not in hybrid_ret:
            hybrid_enh.append("parent_child_retrieval")

        hybrid_orch: list[str]
        hybrid_fw: OrchestrationFramework
        if needs_router:
            hybrid_orch = ["router_rag"]
            hybrid_fw = "langchain"
        elif reqs.risk_tier in ("R3", "R4"):
            hybrid_orch = ["corrective_rag"]
            hybrid_fw = "langgraph"
        else:
            hybrid_orch = ["sequential_chain"]
            hybrid_fw = "langchain"

        hybrid_reason = (
            ["comparative_synthesis"]
            if ("comparison" in queries and "query_rewriting" in hybrid_qtx)
            else ["single_hop_qa"]
        )
        hybrid_patterns: dict[StrategyDimension, list[str]] = {
            "retrieval_architecture": hybrid_ret,
            "query_transformation": hybrid_qtx,
            "retrieval_enhancement": hybrid_enh,
            "orchestration": hybrid_orch,
            "knowledge_modality": modalities_patterns,
            "reasoning_pattern": hybrid_reason,
        }
        raw_candidates.append(
            ArchitectureCandidate(
                candidate_id="CAND-ENTERPRISE-HYBRID",
                name="Balanced Enterprise Advanced RAG (Hybrid + Reranking)",
                is_non_rag=False,
                is_simple_baseline=False,
                patterns_by_dimension=hybrid_patterns,
                orchestration_framework=hybrid_fw,
                tradeoffs=["Strong precision & exact-term recall; adds +180–400ms for reranking/rewrite."],
                risks=["Requires tuning dense/sparse fusion weights and preserving metadata ACLs."],
                provider_recommendations=match_providers_for_candidate(
                    is_non_rag=False,
                    patterns_by_dimension=hybrid_patterns,
                    reqs=reqs,
                    registry=self.registry,
                ),
                graduation_triggers=[
                    "Graduate to Graph+Vector Hybrid only if multi-hop Recall@10 remains < 0.80 after chunking and reranking tuning.",
                    "Graduate to LangGraph CRAG if ungrounded abstention failures exceed target threshold.",
                ],
            )
        )

        # Archetype 4: Federated / Corrective Multi-Repository RAG (when multi-repo or R3/R4)
        if len(sources) >= 2 or reqs.risk_tier in ("R3", "R4") or "cross_repository_queries" in queries:
            fed_ret = ["federated_retrieval"] if len(sources) >= 2 else ["hybrid_rag"]
            fed_orch = ["router_rag", "corrective_rag"] if "federated_retrieval" in fed_ret else ["corrective_rag"]
            fed_patterns: dict[StrategyDimension, list[str]] = {
                "retrieval_architecture": fed_ret,
                "query_transformation": ["query_rewriting"],
                "retrieval_enhancement": ["reranking_rag"],
                "orchestration": fed_orch,
                "knowledge_modality": modalities_patterns,
                "reasoning_pattern": ["single_hop_qa"],
            }
            raw_candidates.append(
                ArchitectureCandidate(
                    candidate_id="CAND-FEDERATED-CRAG",
                    name="Federated & Corrective Enterprise RAG (Router + CRAG)",
                    is_non_rag=False,
                    is_simple_baseline=False,
                    patterns_by_dimension=fed_patterns,
                    orchestration_framework="langgraph",
                    tradeoffs=["Handles heterogeneous ACL boundaries and retrieval grading; 2x LLM calls on corrective branch."],
                    risks=["Cross-source score calibration and federated identity propagation complexity."],
                    provider_recommendations=match_providers_for_candidate(
                        is_non_rag=False,
                        patterns_by_dimension=fed_patterns,
                        reqs=reqs,
                        registry=self.registry,
                    ),
                    graduation_triggers=[
                        "Only enable Graph traversal if entity-linking across repositories cannot be solved by metadata foreign keys."
                    ],
                )
            )

        # Archetype 5: High-Recall Graph + Vector Multi-Hop RAG (when multi-hop/synthesis/research)
        if (
            "multi_hop_entity_reasoning" in queries
            or "multi_document_synthesis" in queries
            or "cross_repository_queries" in queries
            or reqs.risk_tier == "R4"
        ):
            gv_reason = (
                ["multi_hop_rag"]
                if "multi_hop_entity_reasoning" in queries
                else ["global_synthesis"]
            )
            gv_orch = ["agentic_rag"] if "multi_hop_entity_reasoning" in queries else ["corrective_rag"]
            gv_patterns: dict[StrategyDimension, list[str]] = {
                "retrieval_architecture": ["graph_vector_hybrid"],
                "query_transformation": ["query_rewriting"],
                "retrieval_enhancement": ["reranking_rag"],
                "orchestration": gv_orch,
                "knowledge_modality": modalities_patterns,
                "reasoning_pattern": gv_reason,
            }
            raw_candidates.append(
                ArchitectureCandidate(
                    candidate_id="CAND-GRAPH-VECTOR-MULTIHOP",
                    name="Graph + Vector Hybrid Multi-Hop RAG (LangGraph)",
                    is_non_rag=False,
                    is_simple_baseline=False,
                    patterns_by_dimension=gv_patterns,
                    orchestration_framework="langgraph",
                    tradeoffs=["Highest multi-hop and entity-linking capability; highest ingestion, latency, and graph ops cost."],
                    risks=["Entity extraction drift, dual vector+graph sync complexity, higher token spend."],
                    provider_recommendations=match_providers_for_candidate(
                        is_non_rag=False,
                        patterns_by_dimension=gv_patterns,
                        reqs=reqs,
                        registry=self.registry,
                    ),
                    graduation_triggers=[
                        "Validate with a controlled Graph+Vector vs Hybrid+Rerank A/B benchmark on 50+ multi-hop queries before production rollout."
                    ],
                )
            )

        # Filter every generated archetype deterministically against hard constraints
        viable: list[ArchitectureCandidate] = []
        rejected: list[ArchitectureCandidate] = []
        rules_seen: list[str] = []
        recommended_provider_ids: list[str] = []

        for candidate in raw_candidates:
            evaluated, rule_ids = self.constraint_engine.evaluate_candidate(
                candidate, reqs, self.catalog, self.registry
            )
            for rid in rule_ids:
                if rid not in rules_seen:
                    rules_seen.append(rid)
            if evaluated.hard_constraints_passed:
                viable.append(evaluated)
                for pid in evaluated.provider_recommendations.values():
                    if pid not in recommended_provider_ids:
                        recommended_provider_ids.append(pid)
            else:
                rejected.append(evaluated)

        notices = self.registry.verification_notices(recommended_provider_ids)
        return CandidateGenerationResult(
            project_id=reqs.project_id,
            use_case_version=reqs.use_case_version,
            catalog_version=self.catalog.version,
            ruleset_version=self.constraint_engine.ruleset_version,
            provider_registry_version=self.registry.version,
            is_provisional_triage=reqs.is_provisional_triage,
            non_rag_recommended=non_rag_rec,
            non_rag_rationale=non_rag_rationale,
            viable_candidates=viable,
            rejected_candidates=rejected,
            rule_ids_evaluated=rules_seen,
            provider_verification_notices=notices,
        )
