"""Deterministic back-of-the-envelope cost and P95 latency range estimator (ADR-008 #3, RF-009)."""

from __future__ import annotations

from ragforge.decision.constraints import NormalizedRequirements
from ragforge.domain import ArchitectureCandidate, CostLatencyEstimate, RangeEstimate

DEFAULT_ASSUMED_QPD = 1000.0


def _candidate_strategy_ids(candidate: ArchitectureCandidate) -> set[str]:
    return {sid for sids in candidate.patterns_by_dimension.values() for sid in sids}


def estimate_cost_latency(
    candidate: ArchitectureCandidate,
    reqs: NormalizedRequirements,
) -> CostLatencyEstimate:
    """Compute deterministic low/expected/high P95 latency and monthly cost planning ranges.

    All outputs are explicitly labeled as planning estimates (`is_planning_estimate=True`)
    with transparent stage/component breakdowns and editable assumptions — never measured SLAs.
    """
    sids = _candidate_strategy_ids(candidate)
    qpd = (
        reqs.queries_per_day
        if (reqs.queries_per_day is not None and reqs.queries_per_day > 0)
        else DEFAULT_ASSUMED_QPD
    )
    qpd_assumed = reqs.queries_per_day is None or reqs.queries_per_day <= 0
    monthly_queries = qpd * 30.0
    is_self_hosted_llm = candidate.provider_recommendations.get("llm") == "ollama"

    # 1. Stage-by-stage expected P95 latency breakdown (ms)
    query_transform_ms = 0.0
    if "hyde" in sids:
        query_transform_ms += 450.0
    if "multi_query_rag" in sids:
        query_transform_ms += 360.0
    if "query_rewriting" in sids or "self_query_metadata" in sids:
        query_transform_ms += 240.0

    retrieval_ms = 0.0
    if "graph_vector_hybrid" in sids:
        retrieval_ms += 720.0
    elif "graph_rag" in sids:
        retrieval_ms += 650.0
    elif "federated_retrieval" in sids:
        retrieval_ms += 480.0
    elif "hybrid_rag" in sids:
        retrieval_ms += 240.0
    elif "vector_dense_rag" in sids:
        retrieval_ms += 180.0
    elif "structured_sql_rag" in sids:
        retrieval_ms += 220.0
    elif "lexical_bm25_search" in sids:
        retrieval_ms += 95.0
    else:
        retrieval_ms += 150.0

    if "structured_sql_rag" in sids and ("hybrid_rag" in sids or "federated_retrieval" in sids):
        retrieval_ms += 160.0
    if "temporal_event_retrieval" in sids:
        retrieval_ms += 60.0
    if "parent_child_retrieval" in sids:
        retrieval_ms += 50.0

    rerank_ms = 0.0
    if "reranking_rag" in sids:
        rerank_ms += 190.0
    if "contextual_compression" in sids:
        rerank_ms += 230.0

    orchestration_ms = 40.0
    if "agentic_rag" in sids:
        orchestration_ms = 880.0
    elif "self_rag" in sids:
        orchestration_ms = 760.0
    elif "corrective_rag" in sids:
        orchestration_ms = 520.0
    elif "router_rag" in sids:
        orchestration_ms = 170.0
    elif candidate.orchestration_framework == "none":
        orchestration_ms = 20.0

    if "multi_hop_rag" in sids or "global_synthesis" in sids:
        orchestration_ms += 480.0
    elif "comparative_synthesis" in sids:
        orchestration_ms += 220.0

    if candidate.is_non_rag:
        generation_ms = 120.0 if "structured_sql_rag" in sids else 0.0
    else:
        generation_ms = 480.0
        if "multi_hop_rag" in sids or "global_synthesis" in sids:
            generation_ms += 260.0
        elif "comparative_synthesis" in sids:
            generation_ms += 140.0
        if "image_text_multimodal_rag" in sids:
            generation_ms += 180.0
        if is_self_hosted_llm:
            generation_ms += 160.0

    stage_breakdown = {
        "query_transform": round(query_transform_ms, 1),
        "retrieval": round(retrieval_ms, 1),
        "rerank": round(rerank_ms, 1),
        "orchestration": round(orchestration_ms, 1),
        "generation": round(generation_ms, 1),
    }
    expected_latency = round(sum(stage_breakdown.values()), 1)
    low_latency = round(expected_latency * 0.75, 1)
    high_latency = round(expected_latency * 1.45, 1)

    # 2. Monthly operating cost breakdown (USD)
    if candidate.is_non_rag:
        if "structured_sql_rag" in sids:
            llm_usd = round((monthly_queries / 1000.0) * 0.35 + 20.0, 2)
        else:
            llm_usd = 0.0
        embeddings_usd = 0.0
    else:
        if "agentic_rag" in sids or "multi_hop_rag" in sids or "global_synthesis" in sids:
            per_1k_llm = 5.80
        elif "corrective_rag" in sids or "self_rag" in sids:
            per_1k_llm = 3.40
        elif "router_rag" in sids or "query_rewriting" in sids:
            per_1k_llm = 2.20
        else:
            per_1k_llm = 1.40

        if is_self_hosted_llm:
            # Self-hosted GPU amortization baseline instead of per-token API spend
            llm_usd = round(180.0 + (monthly_queries / 1000.0) * 0.45, 2)
        else:
            llm_usd = round((monthly_queries / 1000.0) * per_1k_llm, 2)
        embeddings_usd = round(15.0 + (monthly_queries / 1000.0) * 0.15, 2)

    reranker_usd = (
        round(20.0 + (monthly_queries / 1000.0) * 0.85, 2) if "reranking_rag" in sids else 0.0
    )

    vector_db_usd = 0.0
    if "vector_database" in candidate.provider_recommendations:
        base_vec = 150.0 if "federated_retrieval" in sids else (110.0 if "hybrid_rag" in sids else 75.0)
        vector_db_usd = round(base_vec + (monthly_queries / 10000.0) * 4.0, 2)
    elif "lexical_search" in candidate.provider_recommendations:
        vector_db_usd = round(45.0 + (monthly_queries / 10000.0) * 2.0, 2)

    graph_db_usd = (
        round(320.0 + (monthly_queries / 10000.0) * 8.0, 2)
        if ("graph_rag" in sids or "graph_vector_hybrid" in sids)
        else 0.0
    )

    doc_proc_usd = 0.0
    if "document_intelligence_rag" in sids:
        doc_proc_usd += 55.0
    if "image_text_multimodal_rag" in sids:
        doc_proc_usd += 110.0
    if "audio_video_rag" in sids:
        doc_proc_usd += 140.0
    doc_proc_usd = round(doc_proc_usd, 2)

    observability_usd = 45.0 if "observability" in candidate.provider_recommendations else 0.0

    cost_breakdown = {
        "llm": llm_usd,
        "embeddings": embeddings_usd,
        "reranker": reranker_usd,
        "vector_or_search_db": vector_db_usd,
        "graph_db": graph_db_usd,
        "document_processing": doc_proc_usd,
        "observability": observability_usd,
    }
    expected_cost = round(sum(cost_breakdown.values()), 2)
    low_cost = round(expected_cost * 0.70, 2)
    high_cost = round(expected_cost * 1.60, 2)

    assumptions = [
        (
            f"Query volume assumed at {int(qpd):,} queries/day ({int(monthly_queries):,}/month) "
            "because G2 was not provided."
            if qpd_assumed
            else f"Query volume modeled from discovery G2: {int(qpd):,} queries/day ({int(monthly_queries):,}/month)."
        ),
        "Assumes ~2,500 input tokens + ~450 output tokens per RAG synthesis turn with ~15% cache hit rate.",
        "Planning estimate only (not a measured benchmark SLA); validate with a Day-1 load and token spike.",
    ]
    if is_self_hosted_llm:
        assumptions.append(
            "Self-hosted Ollama LLM line item models baseline GPU node amortization rather than token API fees."
        )
    if graph_db_usd > 0:
        assumptions.append(
            "Graph DB estimate includes dedicated graph hosting and periodic entity-extraction refresh overhead."
        )

    return CostLatencyEstimate(
        monthly_cost_usd=RangeEstimate(
            low=low_cost, expected=expected_cost, high=high_cost, unit="USD/month"
        ),
        p95_latency_ms=RangeEstimate(
            low=low_latency, expected=expected_latency, high=high_latency, unit="ms"
        ),
        stage_latency_breakdown_ms=stage_breakdown,
        cost_breakdown_usd=cost_breakdown,
        assumptions=assumptions,
        is_planning_estimate=True,
    )
