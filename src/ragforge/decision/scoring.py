"""Deterministic 7-dimension scoring engine, complexity penalty, confidence cap, DecisionTrace & ADR generator (RF-009)."""

from __future__ import annotations

from pydantic import Field, model_validator

from ragforge.catalog import ProviderRegistry, StrategyCatalog
from ragforge.decision.candidates import CandidateGenerationResult
from ragforge.decision.constraints import NormalizedRequirements
from ragforge.decision.economics import estimate_cost_latency
from ragforge.domain import (
    ArchitectureCandidate,
    ArchitectureDecision,
    ConfidenceLevel,
    ConstraintExclusion,
    DecisionTrace,
    DimensionScore,
    Project,
    RAGForgeModel,
    ScoreDimension,
)
from ragforge.errors import GateViolationError

DEFAULT_WEIGHTS: dict[ScoreDimension, float] = {
    "functional_fit": 0.25,
    "quality_potential": 0.20,
    "data_compatibility": 0.15,
    "security_governance": 0.15,
    "scalability_reliability": 0.10,
    "latency_cost": 0.10,
    "operational_simplicity": 0.05,
}

_STRUCTURED_DB_SOURCES = frozenset({"postgresql", "sql_server", "mysql", "mongodb", "dynamodb"})
_CODE_SOURCES = frozenset({"github", "gitlab"})


class ScoringWeights(RAGForgeModel):
    """Configurable per-project scoring weights (defaults per Section 5.3)."""

    functional_fit: float = Field(default=0.25, ge=0.0)
    quality_potential: float = Field(default=0.20, ge=0.0)
    data_compatibility: float = Field(default=0.15, ge=0.0)
    security_governance: float = Field(default=0.15, ge=0.0)
    scalability_reliability: float = Field(default=0.10, ge=0.0)
    latency_cost: float = Field(default=0.10, ge=0.0)
    operational_simplicity: float = Field(default=0.05, ge=0.0)

    @model_validator(mode="after")
    def _validate_positive_total(self) -> ScoringWeights:
        total = (
            self.functional_fit
            + self.quality_potential
            + self.data_compatibility
            + self.security_governance
            + self.scalability_reliability
            + self.latency_cost
            + self.operational_simplicity
        )
        if total <= 0.0:
            raise ValueError("ScoringWeights must have a strictly positive sum.")
        return self

    def normalized(self) -> dict[ScoreDimension, float]:
        """Return weights normalized to sum to 1.0."""
        raw: dict[ScoreDimension, float] = {
            "functional_fit": self.functional_fit,
            "quality_potential": self.quality_potential,
            "data_compatibility": self.data_compatibility,
            "security_governance": self.security_governance,
            "scalability_reliability": self.scalability_reliability,
            "latency_cost": self.latency_cost,
            "operational_simplicity": self.operational_simplicity,
        }
        total = sum(raw.values())
        return {dim: val / total for dim, val in raw.items()}


def _clamp(value: float, low: float = 0.0, high: float = 5.0) -> float:
    return round(max(low, min(high, value)), 2)


def _candidate_strategy_ids(candidate: ArchitectureCandidate) -> set[str]:
    return {sid for sids in candidate.patterns_by_dimension.values() for sid in sids}


class ScoringEngine:
    """Deterministic multi-criteria scorer that never overrides hard-constraint exclusions."""

    def __init__(
        self,
        catalog: StrategyCatalog | None = None,
        registry: ProviderRegistry | None = None,
    ) -> None:
        self.catalog = catalog or StrategyCatalog.load_default()
        self.registry = registry or ProviderRegistry.load_default()

    def _total_complexity(self, sids: set[str]) -> int:
        total = 0
        for sid in sids:
            try:
                total += self.catalog.get(sid).complexity_level
            except Exception:
                total += 1
        return total

    def _score_functional_fit(
        self,
        candidate: ArchitectureCandidate,
        sids: set[str],
        reqs: NormalizedRequirements,
        non_rag_recommended: bool,
    ) -> tuple[float, str]:
        queries = set(reqs.query_taxonomy)
        score = 3.2
        reasons: list[str] = []

        if candidate.is_non_rag:
            if non_rag_recommended:
                score = 4.7
                reasons.append("Directly satisfies non-RAG suitability finding without RAG overhead.")
            else:
                score = 2.0
                reasons.append("Non-RAG baseline cannot satisfy semantic/synthesis query requirements.")
            return _clamp(score), " ".join(reasons)

        if non_rag_recommended:
            score -= 0.9
            reasons.append("RAG architecture adds unnecessary retrieval/generation layers for a non-RAG workload.")

        if "multi_hop_entity_reasoning" in queries:
            if "graph_vector_hybrid" in sids or "multi_hop_rag" in sids:
                score += 1.4
                reasons.append("Graph+Vector multi-hop directly fits relational entity reasoning.")
            elif "hybrid_rag" in sids or "federated_retrieval" in sids:
                score += 0.2
                reasons.append("Hybrid/federated retrieval partially covers multi-hop via rewrite+rerank.")
            else:
                score -= 1.0
                reasons.append("Simple dense vector search underperforms on multi-hop entity reasoning.")

        if "multi_document_synthesis" in queries or "comparison" in queries:
            if "reranking_rag" in sids and ("query_rewriting" in sids or "global_synthesis" in sids):
                score += 0.8
                reasons.append("Query rewriting + reranking supports multi-document synthesis/comparison.")
            elif candidate.is_simple_baseline:
                score -= 0.4
                reasons.append("Single-hop baseline lacks synthesis/reranking support.")

        if "exact_identifier_lookup" in queries:
            if "hybrid_rag" in sids or "federated_retrieval" in sids or "lexical_bm25_search" in sids:
                score += 0.6
                reasons.append("Hybrid/lexical matching preserves exact identifier lookup recall.")
            elif "vector_dense_rag" in sids:
                score -= 0.7
                reasons.append("Dense-only vector search struggles with exact codes/IDs.")

        if "conversational_followups" in queries:
            if "query_rewriting" in sids:
                score += 0.4
                reasons.append("Query rewriting handles conversational follow-up coreference.")
            else:
                score -= 0.3
                reasons.append("No query rewriting for multi-turn follow-ups.")

        if not queries or queries.issubset({"factual_qa"}):
            if candidate.is_simple_baseline:
                score += 1.1
                reasons.append("Minimal dense RAG cleanly satisfies straightforward factual Q&A.")
            elif "hybrid_rag" in sids:
                score += 0.9
                reasons.append("Hybrid+reranking cleanly fits factual Q&A with stronger precision.")

        if not reasons:
            reasons.append("General alignment with declared query profile.")
        return _clamp(score), " ".join(reasons)

    def _score_quality_potential(
        self,
        candidate: ArchitectureCandidate,
        sids: set[str],
        reqs: NormalizedRequirements,
    ) -> tuple[float, str]:
        if candidate.is_non_rag:
            if "structured_sql_rag" in sids:
                return 4.4, "Read-only SQL produces exact deterministic answers for structured data."
            return 3.2, "Lexical BM25 gives exact keyword hits without generative hallucination risk."

        score = 2.8
        reasons: list[str] = []
        if "hybrid_rag" in sids or "graph_vector_hybrid" in sids or "federated_retrieval" in sids:
            score += 0.8
            reasons.append("Hybrid/multi-index retrieval strengthens candidate recall.")
        if "reranking_rag" in sids:
            score += 0.6
            reasons.append("Cross-encoder reranking improves top-K precision.")
        if "parent_child_retrieval" in sids:
            score += 0.3
            reasons.append("Parent-child chunk expansion preserves surrounding context.")
        if "corrective_rag" in sids or "self_rag" in sids:
            score += 0.5
            reasons.append("Corrective retrieval grading strengthens abstention and grounding.")
        if "temporal_event_retrieval" in sids:
            score += 0.2
            reasons.append("Temporal filtering reduces stale-policy citation errors.")

        if (reqs.mandatory_citations or reqs.mandatory_abstention) and candidate.is_simple_baseline:
            score -= 0.5
            reasons.append("Baseline lacks reranking/corrective verification for strict grounding targets.")
        if reqs.risk_tier in ("R3", "R4") and "corrective_rag" not in sids and "agentic_rag" not in sids:
            score -= 0.4
            reasons.append("High-risk tier benefits from explicit corrective retrieval grading.")

        if not reasons:
            reasons.append("Baseline dense retrieval quality potential.")
        return _clamp(score), " ".join(reasons)

    def _score_data_compatibility(
        self,
        candidate: ArchitectureCandidate,
        sids: set[str],
        reqs: NormalizedRequirements,
    ) -> tuple[float, str]:
        sources = set(reqs.source_categories)
        mods = set(reqs.modalities)
        score = 3.4
        reasons: list[str] = []

        if candidate.is_non_rag:
            if "structured_sql_rag" in sids and sources and sources.issubset(_STRUCTURED_DB_SOURCES):
                return 4.8, "100% structured database sources match read-only SQL architecture."
            if "lexical_bm25_search" in sids and not (mods & {"scanned_pdf", "images", "audio", "video"}):
                return 3.8, "Text-only corpus fits lexical indexing cleanly."
            return 2.2, "Non-RAG baseline has limited coverage for rich unstructured/multimodal corpora."

        if "document_intelligence_rag" in sids and ("scanned_pdf" in mods or "tables" in mods or "pdf" in sources):
            score += 0.7
            reasons.append("Document Intelligence handles PDF layout, tables, and OCR.")
        if "code_rag" in sids and ("code" in mods or bool(sources & _CODE_SOURCES)):
            score += 0.6
            reasons.append("AST-aware code chunking fits repository sources.")
        if "structured_sql_rag" in sids and bool(sources & _STRUCTURED_DB_SOURCES):
            score += 0.6
            reasons.append("Structured SQL path covers relational tables without flattening rows into prose.")
        if len(sources) >= 3:
            if "federated_retrieval" in sids or "router_rag" in sids:
                score += 0.6
                reasons.append("Federated/routed retrieval handles 3+ heterogeneous enterprise repositories.")
            elif candidate.is_simple_baseline:
                score -= 0.6
                reasons.append("Single flat dense index struggles across 3+ heterogeneous sources.")

        if not reasons:
            reasons.append("Covers declared source categories and modalities.")
        return _clamp(score), " ".join(reasons)

    def _score_security_governance(
        self,
        candidate: ArchitectureCandidate,
        sids: set[str],
        reqs: NormalizedRequirements,
    ) -> tuple[float, str]:
        score = 3.5
        reasons: list[str] = []

        if candidate.is_non_rag:
            score += 0.8
            reasons.append("Eliminates LLM prompt-injection and generative data-leakage surface.")
        else:
            if reqs.acl_propagation_required:
                score += 0.5
                reasons.append("Matched datastore supports retrieval-time ACL metadata filtering.")
            if "corrective_rag" in sids or "temporal_event_retrieval" in sids:
                score += 0.5
                reasons.append("Includes explicit retrieval grading/temporal governance controls.")
            if "agentic_rag" in sids and reqs.risk_tier in ("R3", "R4"):
                score -= 0.6
                reasons.append("Agentic tool loops expand audit and prompt-injection governance surface under R3/R4.")
            if candidate.provider_recommendations.get("observability") in ("langsmith", "langfuse"):
                score += 0.3
                reasons.append(
                    f"Traceability wired via {candidate.provider_recommendations['observability']}."
                )

        if reqs.data_residency == "on_premises_only" or reqs.deployment_topology == "on_premises":
            reasons.append("All matched providers respect on-premises deployment boundary.")
            score += 0.2

        return _clamp(score), " ".join(reasons)

    def _score_scalability_reliability(
        self,
        candidate: ArchitectureCandidate,
        sids: set[str],
        reqs: NormalizedRequirements,
    ) -> tuple[float, str]:
        score = 3.8
        reasons: list[str] = []
        if candidate.is_non_rag:
            score = 4.6
            reasons.append("Stateless search/SQL scales predictably with minimal moving parts.")
            return _clamp(score), " ".join(reasons)

        if "hybrid_rag" in sids or "vector_dense_rag" in sids:
            score += 0.4
            reasons.append("Standard vector/hybrid datastore scales horizontally.")
        if "graph_vector_hybrid" in sids or "graph_rag" in sids:
            score -= 0.7
            reasons.append("Dual graph+vector synchronization increases write/refresh failure modes.")
        if "federated_retrieval" in sids:
            score -= 0.3
            reasons.append("Federated fan-out introduces cross-source tail latency dependencies.")
        if reqs.update_frequency in ("near_real_time", "streaming"):
            if "graph_vector_hybrid" in sids:
                score -= 0.5
                reasons.append("Near-real-time updates amplify graph entity-extraction lag.")
            else:
                score += 0.2
                reasons.append("Incremental vector/hybrid indexing supports frequent updates.")
        return _clamp(score), " ".join(reasons)

    def _score_latency_cost(
        self,
        candidate: ArchitectureCandidate,
        reqs: NormalizedRequirements,
    ) -> tuple[float, str]:
        est = candidate.cost_latency_estimate
        assert est is not None
        exp_ms = est.p95_latency_ms.expected
        exp_usd = est.monthly_cost_usd.expected

        # Latency sub-score (0..5)
        if reqs.p95_latency_ms is not None and reqs.p95_latency_ms > 0:
            ratio_l = exp_ms / reqs.p95_latency_ms
            if ratio_l <= 0.55:
                lat_score = 4.8
            elif ratio_l <= 0.80:
                lat_score = 4.1
            elif ratio_l <= 1.0:
                lat_score = 3.2
            else:
                lat_score = 2.0
            lat_note = f"Expected P95 {exp_ms:.0f}ms vs target {reqs.p95_latency_ms:.0f}ms."
        else:
            if exp_ms <= 600:
                lat_score = 4.8
            elif exp_ms <= 1400:
                lat_score = 4.0
            elif exp_ms <= 2400:
                lat_score = 3.1
            else:
                lat_score = 2.1
            lat_note = f"Expected P95 {exp_ms:.0f}ms (no hard target declared)."

        # Cost sub-score (0..5)
        if reqs.monthly_budget_usd is not None and reqs.monthly_budget_usd > 0:
            ratio_c = exp_usd / reqs.monthly_budget_usd
            if ratio_c <= 0.45:
                cost_score = 4.8
            elif ratio_c <= 0.75:
                cost_score = 4.0
            elif ratio_c <= 1.0:
                cost_score = 3.0
            else:
                cost_score = 1.9
            cost_note = f"Expected ${exp_usd:.0f}/mo vs budget ${reqs.monthly_budget_usd:.0f}/mo."
        else:
            if exp_usd <= 150:
                cost_score = 4.7
            elif exp_usd <= 450:
                cost_score = 3.9
            elif exp_usd <= 900:
                cost_score = 2.9
            else:
                cost_score = 2.0
            cost_note = f"Expected ${exp_usd:.0f}/mo (no hard budget declared)."

        combined = _clamp((lat_score + cost_score) / 2.0)
        return combined, f"{lat_note} {cost_note}"

    def _score_operational_simplicity(
        self,
        candidate: ArchitectureCandidate,
        sids: set[str],
        reqs: NormalizedRequirements,
    ) -> tuple[float, str]:
        complexity = self._total_complexity(sids)
        if candidate.is_non_rag:
            score = 4.8
            reason = f"Non-RAG baseline minimizes infrastructure (catalog complexity={complexity})."
        elif candidate.is_simple_baseline:
            score = 4.4
            reason = f"Single-chain baseline is straightforward to deploy (complexity={complexity})."
        elif "graph_vector_hybrid" in sids or "graph_rag" in sids:
            score = 1.8
            reason = f"Graph+Vector + LangGraph requires dedicated graph ops & sync (complexity={complexity})."
        elif candidate.orchestration_framework == "langgraph":
            score = 2.8
            reason = f"Stateful LangGraph orchestration adds moderate operational overhead (complexity={complexity})."
        else:
            score = 3.6
            reason = f"Balanced LangChain hybrid pipeline with standard managed/self-hosted stores (complexity={complexity})."

        if reqs.ops_team_capacity == "lean_1_2_engineers" and not candidate.is_simple_baseline and not candidate.is_non_rag:
            score -= 0.5
            reason += " Adjusted for lean 1–2 engineer ops capacity."
        return _clamp(score), reason

    def _compute_complexity_penalty(
        self,
        candidate: ArchitectureCandidate,
        sids: set[str],
        reqs: NormalizedRequirements,
        non_rag_recommended: bool,
    ) -> float:
        if candidate.is_non_rag or candidate.is_simple_baseline:
            return 0.0

        queries = set(reqs.query_taxonomy)
        sources = set(reqs.source_categories)
        penalty = 0.0

        if ("graph_vector_hybrid" in sids or "graph_rag" in sids) and "multi_hop_entity_reasoning" not in queries:
            penalty += 0.55
        if "agentic_rag" in sids and not (
            "multi_hop_entity_reasoning" in queries or "cross_repository_queries" in queries
        ):
            penalty += 0.40
        if "federated_retrieval" in sids and len(sources) <= 1:
            penalty += 0.35
        if (
            "corrective_rag" in sids
            and reqs.risk_tier in (None, "R1")
            and not reqs.mandatory_abstention
        ):
            penalty += 0.25
        if non_rag_recommended:
            penalty += 0.45

        total_complexity = self._total_complexity(sids)
        if reqs.ops_team_capacity == "lean_1_2_engineers" and total_complexity >= 14:
            penalty += 0.30
        elif total_complexity >= 18:
            penalty += 0.15

        return round(min(2.0, penalty), 4)

    def score_candidate(
        self,
        candidate: ArchitectureCandidate,
        reqs: NormalizedRequirements,
        *,
        weights: ScoringWeights | None = None,
        non_rag_recommended: bool = False,
    ) -> ArchitectureCandidate:
        """Attach deterministic CostLatencyEstimate, 7 DimensionScores, and complexity penalty."""
        norm_weights = (weights or ScoringWeights()).normalized()
        est = estimate_cost_latency(candidate, reqs)
        working = candidate.model_copy(update={"cost_latency_estimate": est})
        sids = _candidate_strategy_ids(working)

        dim_results: list[tuple[ScoreDimension, float, str]] = [
            ("functional_fit", *self._score_functional_fit(working, sids, reqs, non_rag_recommended)),
            ("quality_potential", *self._score_quality_potential(working, sids, reqs)),
            ("data_compatibility", *self._score_data_compatibility(working, sids, reqs)),
            ("security_governance", *self._score_security_governance(working, sids, reqs)),
            ("scalability_reliability", *self._score_scalability_reliability(working, sids, reqs)),
            ("latency_cost", *self._score_latency_cost(working, reqs)),
            ("operational_simplicity", *self._score_operational_simplicity(working, sids, reqs)),
        ]

        dimension_scores = [
            DimensionScore(
                dimension=dim,
                weight=round(norm_weights[dim], 4),
                score=score,
                rationale=rationale,
            )
            for dim, score, rationale in dim_results
        ]
        weighted = round(sum(norm_weights[d.dimension] * d.score for d in dimension_scores), 4)
        penalty = self._compute_complexity_penalty(working, sids, reqs, non_rag_recommended)
        net_score = round(max(0.0, weighted - penalty), 4)

        return working.model_copy(
            update={
                "dimension_scores": dimension_scores,
                "weighted_score": min(5.0, weighted),
                "complexity_penalty": penalty,
                "net_heuristic_score": min(5.0, net_score),
            }
        )

    def _build_confidence_and_spikes(
        self,
        winner: ArchitectureCandidate,
        reqs: NormalizedRequirements,
        generation: CandidateGenerationResult,
    ) -> tuple[ConfidenceLevel, list[str], list[str]]:
        """Apply ADR-008 #5 Data-Reality Confidence Cap and generate Day-1 Validation Spikes."""
        evidence_gaps: list[str] = []
        spikes: list[str] = []
        sids = _candidate_strategy_ids(winner)
        sources = set(reqs.source_categories)
        mods = set(reqs.modalities)

        # Data-Reality Confidence Cap
        if not reqs.has_observed_profiling:
            evidence_gaps.append(
                "No sample-data profiling observed (DataReadinessEvidence absent); "
                "recommendation confidence is capped at 'medium' until Day-1 corpus checks run."
            )
        if reqs.missing_mandatory_fields:
            evidence_gaps.append(
                f"Unresolved mandatory discovery fields: {', '.join(reqs.missing_mandatory_fields)}."
            )
        if generation.provider_verification_notices:
            unverified = [n.provider_id for n in generation.provider_verification_notices]
            evidence_gaps.append(
                f"Provider registry entries requiring local version/capability validation: {', '.join(unverified)}."
            )
        if reqs.is_provisional_triage:
            evidence_gaps.append(
                "Generated in provisional triage mode before G1 Discovery approval."
            )

        # Determine capped confidence level
        if reqs.is_provisional_triage or len(reqs.missing_mandatory_fields) >= 2:
            confidence: ConfidenceLevel = "low"
        elif not reqs.has_observed_profiling or reqs.missing_mandatory_fields or generation.provider_verification_notices:
            confidence = "medium"
        else:
            confidence = "high"

        # Concrete Day-1 Validation Spikes (1–2 day engineering spikes before full build)
        if "pdf" in sources or "scanned_pdf" in mods or "tables" in mods or "document_intelligence_rag" in sids:
            spikes.append(
                "Spike 1 (PDF/Table Parsing): Run parser on 10–20 representative PDFs/tables and verify "
                "OCR accuracy, table structure preservation, and chunk boundary integrity."
            )
        if reqs.acl_propagation_required or reqs.tenant_isolation_required:
            spikes.append(
                "Spike 2 (ACL & Tenant Isolation): Index documents from 2 distinct permission groups and "
                "assert zero cross-group retrieval leakage via metadata filters."
            )
        if not winner.is_non_rag:
            spikes.append(
                "Spike 3 (Retrieval Recall & Latency): Benchmark top-10 recall, P95 end-to-end latency, "
                "and token cost on 25–50 real stakeholder queries against the simple baseline."
            )
        if "graph_vector_hybrid" in sids or "graph_rag" in sids:
            spikes.append(
                "Spike 4 (Graph vs Hybrid A/B): Measure entity-extraction accuracy and compare Graph+Vector "
                "multi-hop recall against Hybrid+Reranking before committing to graph operations."
            )
        if "structured_sql_rag" in sids:
            spikes.append(
                "Spike 4 (Read-Only SQL Safety): Verify least-privilege DB role, query timeout, and "
                "SQL AST allow-list enforcement against adversarial queries."
            )
        if not spikes:
            spikes.append(
                "Spike 1 (Baseline Benchmark): Validate query latency and hit precision on 25 representative queries."
            )

        return confidence, evidence_gaps, spikes

    def score_and_recommend(
        self,
        generation: CandidateGenerationResult,
        reqs: NormalizedRequirements,
        *,
        weights: ScoringWeights | None = None,
        project: Project | None = None,
        decision_number: int = 1,
    ) -> tuple[DecisionTrace, ArchitectureDecision]:
        """Score viable candidates deterministically and produce `DecisionTrace` + proposed `ADR-RAG`."""
        all_exclusions: list[ConstraintExclusion] = [
            exc for rej in generation.rejected_candidates for exc in rej.exclusions
        ]

        if not generation.viable_candidates:
            reasons = "; ".join(f"{e.candidate_id}:{e.rule_id} ({e.reason})" for e in all_exclusions)
            raise GateViolationError(
                "No architecture candidates survived hard-constraint filtering. "
                f"Resolve conflicting constraints first: {reasons}",
                details={"exclusions": [e.model_dump(mode="json") for e in all_exclusions]},
            )

        # Score ONLY viable candidates; rejected candidates are NEVER overridden by scores.
        scored_viable = [
            self.score_candidate(
                cand,
                reqs,
                weights=weights,
                non_rag_recommended=generation.non_rag_recommended,
            )
            for cand in generation.viable_candidates
        ]
        scored_viable.sort(
            key=lambda c: (
                -c.net_heuristic_score,
                -c.weighted_score,
                c.complexity_penalty,
                c.candidate_id,
            )
        )

        # Attach planning cost/latency estimates to rejected candidates for transparency (no scores!)
        rejected_with_est = [
            rej.model_copy(update={"cost_latency_estimate": estimate_cost_latency(rej, reqs)})
            for rej in generation.rejected_candidates
        ]

        winner = scored_viable[0]
        confidence, evidence_gaps, validation_spikes = self._build_confidence_and_spikes(
            winner, reqs, generation
        )

        # Sensitivity & trade-off notes
        sensitivity_notes: list[str] = []
        if len(scored_viable) >= 2:
            runner_up = scored_viable[1]
            margin = round(winner.net_heuristic_score - runner_up.net_heuristic_score, 4)
            if margin <= 0.30:
                sensitivity_notes.append(
                    f"Close decision margin ({margin:.2f} pts) between '{winner.candidate_id}' "
                    f"({winner.net_heuristic_score:.2f}) and runner-up '{runner_up.candidate_id}' "
                    f"({runner_up.net_heuristic_score:.2f}); shifting latency/ops weights could flip ranking."
                )
            else:
                sensitivity_notes.append(
                    f"Clear lead (+{margin:.2f} pts) over runner-up '{runner_up.candidate_id}' "
                    f"({runner_up.net_heuristic_score:.2f})."
                )
        if winner.complexity_penalty > 0:
            sensitivity_notes.append(
                f"Winner carries complexity_penalty={winner.complexity_penalty:.2f}; validate graduation triggers."
            )
        if project is not None and project.engagement_mode == "brownfield_audit":
            sensitivity_notes.append(
                "Brownfield audit mode: treat recommended candidate as target upgrade delta against "
                "the current production RAG baseline and run side-by-side shadow evaluation first."
            )

        validation_plan = [
            "Execute Day-1 Validation Spikes before committing to production infrastructure provisioning.",
            "Build a versioned golden evaluation dataset (>=30 representative & edge-case queries) covering declared query taxonomy.",
            *winner.graduation_triggers,
        ]

        trace_id = (
            f"TRACE-{reqs.project_id}-V{reqs.use_case_version}-PROVISIONAL"
            if reqs.is_provisional_triage
            else f"TRACE-{reqs.project_id}-V{reqs.use_case_version}-D{decision_number:03d}"
        )
        trace = DecisionTrace(
            trace_id=trace_id,
            project_id=reqs.project_id,
            use_case_version=reqs.use_case_version,
            catalog_version=generation.catalog_version,
            ruleset_version=generation.ruleset_version,
            provider_registry_version=generation.provider_registry_version,
            requirement_ids=reqs.requirement_ids,
            rule_ids_evaluated=generation.rule_ids_evaluated,
            non_rag_recommended=generation.non_rag_recommended,
            recommended_candidate_id=winner.candidate_id,
            viable_candidates=scored_viable,
            rejected_candidates=rejected_with_est,
            exclusions=all_exclusions,
            sensitivity_notes=sensitivity_notes,
            evidence_gaps=evidence_gaps,
            confidence=confidence,
            validation_plan=validation_plan,
            validation_spikes=validation_spikes,
            is_provisional_triage=reqs.is_provisional_triage,
            is_heuristic_only=True,
        )

        decision_id = f"ADR-RAG-{decision_number:03d}"
        alternatives = [
            f"{c.candidate_id} ({c.name}) — net={c.net_heuristic_score:.2f}"
            for c in scored_viable[1:]
        ] + [
            f"{r.candidate_id} ({r.name}) — EXCLUDED: {', '.join(e.rule_id for e in r.exclusions)}"
            for r in rejected_with_est
        ]

        est = winner.cost_latency_estimate
        est_summary = (
            f"Planning estimate: P95 {est.p95_latency_ms.low:.0f}–{est.p95_latency_ms.high:.0f}ms "
            f"(expected {est.p95_latency_ms.expected:.0f}ms), "
            f"monthly cost ${est.monthly_cost_usd.low:.0f}–${est.monthly_cost_usd.high:.0f}/mo "
            f"(expected ${est.monthly_cost_usd.expected:.0f}/mo)."
            if est is not None
            else ""
        )
        provisional_prefix = "[PROVISIONAL TRIAGE — UNAPPROVED] " if reqs.is_provisional_triage else ""
        rationale = (
            f"{provisional_prefix}Selected '{winner.name}' ({winner.candidate_id}) with deterministic "
            f"net_heuristic_score={winner.net_heuristic_score:.2f} (weighted={winner.weighted_score:.2f}, "
            f"complexity_penalty={winner.complexity_penalty:.2f}, confidence={confidence}). "
            f"{generation.non_rag_rationale} {est_summary}"
        ).strip()

        assumptions = list(winner.assumptions)
        if est is not None:
            assumptions.extend(est.assumptions)
        assumptions.extend(evidence_gaps)

        mitigations = [
            *validation_spikes,
            *winner.graduation_triggers,
        ]

        decision = ArchitectureDecision(
            decision_id=decision_id,
            project_id=reqs.project_id,
            title=f"{provisional_prefix}{winner.name}",
            state="proposed",
            trace_id=trace.trace_id,
            selected_candidate=winner,
            alternatives_considered=alternatives,
            rationale=rationale,
            assumptions=assumptions,
            risks=list(winner.risks),
            mitigations=mitigations,
            provider_selections=dict(winner.provider_recommendations),
            approval=None,
            history=[],
        )
        return trace, decision
