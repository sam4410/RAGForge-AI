"""Deterministic requirement normalization and hard-constraint evaluation engine (RF-008)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ragforge.catalog import ProviderRegistry, StrategyCatalog
from ragforge.domain import (
    ArchitectureCandidate,
    ConstraintExclusion,
    DeploymentModel,
    Modality,
    RAGForgeModel,
    Requirement,
    RiskTier,
    UseCaseSpecification,
)
from ragforge.errors import ApprovalRequiredError

RULESET_VERSION = "1.0.0"

# Minimum conservative latency floor (ms) per pattern for hard-constraint feasibility filtering.
_PATTERN_LATENCY_FLOOR_MS: dict[str, float] = {
    "lexical_bm25_search": 120.0,
    "structured_sql_rag": 350.0,
    "vector_dense_rag": 550.0,
    "hybrid_rag": 650.0,
    "temporal_event_retrieval": 700.0,
    "federated_retrieval": 850.0,
    "graph_rag": 1100.0,
    "graph_vector_hybrid": 1200.0,
    "query_rewriting": 250.0,
    "multi_query_rag": 350.0,
    "hyde": 450.0,
    "self_query_metadata": 250.0,
    "reranking_rag": 180.0,
    "contextual_compression": 250.0,
    "corrective_rag": 650.0,
    "self_rag": 900.0,
    "agentic_rag": 1000.0,
    "multi_hop_rag": 900.0,
    "global_synthesis": 1200.0,
}

# Conservative minimum monthly hosting/inference floor (USD) for hard budget filtering.
_PATTERN_MONTHLY_FLOOR_USD: dict[str, float] = {
    "lexical_bm25_search": 25.0,
    "structured_sql_rag": 40.0,
    "vector_dense_rag": 60.0,
    "hybrid_rag": 90.0,
    "federated_retrieval": 180.0,
    "graph_rag": 320.0,
    "graph_vector_hybrid": 380.0,
    "reranking_rag": 35.0,
    "corrective_rag": 80.0,
    "self_rag": 120.0,
    "agentic_rag": 150.0,
    "document_intelligence_rag": 50.0,
    "image_text_multimodal_rag": 120.0,
    "audio_video_rag": 150.0,
}

_VALID_DEPLOYMENT_MODELS: frozenset[str] = frozenset(
    {"cloud_managed", "private_cloud", "self_hosted", "on_premises", "hybrid"}
)


class NormalizedRequirements(RAGForgeModel):
    """Typed hard-vs-soft requirement projection (NEVER infers absent mandatory values)."""

    project_id: str
    use_case_version: int = Field(ge=1)
    is_provisional_triage: bool = False
    requirement_ids: list[str] = Field(default_factory=list)
    hard_constraint_ids: list[str] = Field(default_factory=list)
    soft_requirement_ids: list[str] = Field(default_factory=list)
    missing_mandatory_fields: list[str] = Field(default_factory=list)

    # Hard constraints (None when absent or unknown — never silently inferred)
    deployment_topology: DeploymentModel | None = None
    permitted_llm_providers: list[str] = Field(default_factory=list)
    data_residency: str | None = None
    acl_propagation_required: bool | None = None
    tenant_isolation_required: bool | None = None
    regulated_or_pii: bool | None = None
    p95_latency_ms: float | None = None
    monthly_budget_usd: float | None = None
    mandatory_citations: bool | None = None
    mandatory_abstention: bool | None = None

    # Functional, data, modality, and operational signals
    source_categories: list[str] = Field(default_factory=list)
    modalities: list[Modality] = Field(default_factory=list)
    query_taxonomy: list[str] = Field(default_factory=list)
    update_frequency: str | None = None
    queries_per_day: float | None = None
    ops_team_capacity: str | None = None
    risk_tier: RiskTier | None = None
    rag_justified_declared: bool | None = None
    has_observed_profiling: bool = False


def _req_by_field(requirements: list[Requirement]) -> dict[str, Requirement]:
    return {r.field_name: r for r in requirements}


def _confirmed_req_value(by_field: dict[str, Requirement], field_name: str) -> Any:
    rec = by_field.get(field_name)
    if rec is None or rec.status not in ("confirmed", "assumed"):
        return None
    return rec.value


def _candidate_strategy_ids(candidate: ArchitectureCandidate) -> list[str]:
    ids: list[str] = []
    for dim_ids in candidate.patterns_by_dimension.values():
        for sid in dim_ids:
            if sid not in ids:
                ids.append(sid)
    return ids


def estimate_floor_latency_ms(candidate: ArchitectureCandidate) -> float:
    """Compute conservative minimum feasible P95 latency floor (ms) for a candidate."""
    sids = _candidate_strategy_ids(candidate)
    if candidate.is_non_rag and not sids:
        return 250.0
    total = sum(_PATTERN_LATENCY_FLOOR_MS.get(sid, 0.0) for sid in sids)
    return max(total, 120.0)


def estimate_floor_monthly_usd(
    candidate: ArchitectureCandidate, queries_per_day: float | None
) -> float:
    """Compute conservative minimum monthly operating cost floor (USD) for budget checks."""
    sids = _candidate_strategy_ids(candidate)
    base = sum(_PATTERN_MONTHLY_FLOOR_USD.get(sid, 0.0) for sid in sids)
    if candidate.is_non_rag and base == 0.0:
        base = 30.0
    if queries_per_day is not None and queries_per_day > 0:
        # Conservative token/query floor scaling
        per_1k_queries = 0.40 if candidate.is_non_rag else (
            3.50 if ("agentic_rag" in sids or "multi_hop_rag" in sids) else 1.20
        )
        monthly_queries = queries_per_day * 30.0
        base += (monthly_queries / 1000.0) * per_1k_queries
    return round(base, 2)


class ConstraintEngine:
    """Normalizes approved discovery specs and evaluates hard constraints deterministically."""

    ruleset_version: str = RULESET_VERSION

    def normalize(
        self,
        spec: UseCaseSpecification,
        *,
        allow_provisional: bool = False,
    ) -> NormalizedRequirements:
        """Normalize an approved `UseCaseSpecification` without inferring missing mandatory values."""
        if not allow_provisional and spec.state != "approved":
            raise ApprovalRequiredError(
                f"Decision engine requires an approved UseCaseSpecification (current state: "
                f"'{spec.state}'). Pass allow_provisional=True only for watermarked triage drafts.",
                details={"specification_id": spec.specification_id, "state": spec.state},
            )

        by_field = _req_by_field(spec.requirements)
        req_ids = [r.requirement_id for r in spec.requirements]
        hard_ids = [r.requirement_id for r in spec.requirements if r.hard_constraint]
        soft_ids = [r.requirement_id for r in spec.requirements if not r.hard_constraint]

        raw_deploy = _confirmed_req_value(by_field, "deployment_topology")
        deployment: DeploymentModel | None = (
            raw_deploy  # type: ignore[assignment]
            if isinstance(raw_deploy, str) and raw_deploy in _VALID_DEPLOYMENT_MODELS
            else None
        )

        raw_providers = _confirmed_req_value(by_field, "permitted_providers")
        permitted_providers = list(raw_providers) if isinstance(raw_providers, list) else []

        raw_residency = _confirmed_req_value(by_field, "data_residency")
        residency = str(raw_residency) if isinstance(raw_residency, str) else None

        risk_tier: RiskTier | None = (
            spec.risk_assessment.effective_tier if spec.risk_assessment is not None else None
        )

        raw_acl = _confirmed_req_value(by_field, "acl_propagation_required")
        acl_req: bool | None = raw_acl if isinstance(raw_acl, bool) else None
        if risk_tier in ("R3", "R4"):
            acl_req = True

        raw_tenant = _confirmed_req_value(by_field, "tenant_isolation_required")
        tenant_req: bool | None = raw_tenant if isinstance(raw_tenant, bool) else None
        if risk_tier in ("R3", "R4") and tenant_req is None:
            tenant_req = True

        raw_pii = _confirmed_req_value(by_field, "regulated_or_pii_data")
        regulated = raw_pii if isinstance(raw_pii, bool) else None

        raw_latency = _confirmed_req_value(by_field, "p95_latency_ms")
        latency_ms = float(raw_latency) if isinstance(raw_latency, (int, float)) else None

        raw_budget = _confirmed_req_value(by_field, "monthly_budget_usd")
        budget_usd = float(raw_budget) if isinstance(raw_budget, (int, float)) else None

        raw_cit = _confirmed_req_value(by_field, "mandatory_citations")
        citations = raw_cit if isinstance(raw_cit, bool) else None

        raw_abs = _confirmed_req_value(by_field, "mandatory_abstention")
        abstention = raw_abs if isinstance(raw_abs, bool) else None

        raw_sources = _confirmed_req_value(by_field, "source_categories")
        source_cats = list(raw_sources) if isinstance(raw_sources, list) else []
        for src in spec.source_inventory:
            if src.category not in source_cats:
                source_cats.append(src.category)

        modalities = list(spec.modalities)
        for src in spec.source_inventory:
            for mod in src.modalities:
                if mod not in modalities:
                    modalities.append(mod)

        raw_freq = _confirmed_req_value(by_field, "update_frequency")
        update_freq = str(raw_freq) if isinstance(raw_freq, str) else None

        raw_qpd = _confirmed_req_value(by_field, "queries_per_day")
        qpd = float(raw_qpd) if isinstance(raw_qpd, (int, float)) else None

        raw_ops = _confirmed_req_value(by_field, "ops_team_capacity")
        ops_cap = str(raw_ops) if isinstance(raw_ops, str) else None

        missing_mandatory: list[str] = []
        for field_label, val in (
            ("deployment_topology", deployment),
            ("permitted_llm_providers", permitted_providers or None),
            ("data_residency", residency),
            ("acl_propagation_required", acl_req),
        ):
            if val is None:
                missing_mandatory.append(field_label)

        has_profiling = (
            spec.data_readiness is not None
            and spec.data_readiness.consent_granted
            and spec.data_readiness.sample_size > 0
        )

        return NormalizedRequirements(
            project_id=spec.project_id,
            use_case_version=spec.specification_version,
            is_provisional_triage=spec.state != "approved",
            requirement_ids=req_ids,
            hard_constraint_ids=hard_ids,
            soft_requirement_ids=soft_ids,
            missing_mandatory_fields=missing_mandatory,
            deployment_topology=deployment,
            permitted_llm_providers=permitted_providers,
            data_residency=residency,
            acl_propagation_required=acl_req,
            tenant_isolation_required=tenant_req,
            regulated_or_pii=regulated,
            p95_latency_ms=latency_ms,
            monthly_budget_usd=budget_usd,
            mandatory_citations=citations,
            mandatory_abstention=abstention,
            source_categories=source_cats,
            modalities=modalities,
            query_taxonomy=list(spec.query_taxonomy),
            update_frequency=update_freq,
            queries_per_day=qpd,
            ops_team_capacity=ops_cap,
            risk_tier=risk_tier,
            rag_justified_declared=spec.non_rag_alternatives.rag_justified,
            has_observed_profiling=has_profiling,
        )

    def evaluate_candidate(
        self,
        candidate: ArchitectureCandidate,
        reqs: NormalizedRequirements,
        catalog: StrategyCatalog,
        registry: ProviderRegistry,
    ) -> tuple[ArchitectureCandidate, list[str]]:
        """Evaluate every hard constraint against a candidate and emit explicit exclusion rules."""
        exclusions: list[ConstraintExclusion] = list(candidate.exclusions)
        rules_evaluated: list[str] = []
        sids = _candidate_strategy_ids(candidate)

        # RULE-COMPAT-001: Strategy composition compatibility & prerequisites
        rules_evaluated.append("RULE-COMPAT-001")
        if sids:
            compat = catalog.check_composition(sids)
            if not compat.compatible:
                exclusions.append(
                    ConstraintExclusion(
                        rule_id="RULE-COMPAT-001",
                        requirement_id="CATALOG-COMPAT",
                        candidate_id=candidate.candidate_id,
                        reason="Incompatible pattern composition or missing prerequisite.",
                        evidence="; ".join([*compat.violations, *compat.missing_prerequisites]),
                    )
                )

        # RULE-MODALITY-001: Mandatory modality coverage
        rules_evaluated.append("RULE-MODALITY-001")
        if not candidate.is_non_rag:
            if (
                "scanned_pdf" in reqs.modalities
                and "document_intelligence_rag" not in sids
            ):
                exclusions.append(
                    ConstraintExclusion(
                        rule_id="RULE-MODALITY-001",
                        requirement_id="REQ-B2",
                        candidate_id=candidate.candidate_id,
                        reason="Scanned PDF modality requires Document Intelligence (OCR/layout) pipeline.",
                        evidence=f"modalities={reqs.modalities}, candidate_strategies={sids}",
                    )
                )
            if (
                ("audio" in reqs.modalities or "video" in reqs.modalities)
                and "audio_video_rag" not in sids
            ):
                exclusions.append(
                    ConstraintExclusion(
                        rule_id="RULE-MODALITY-001",
                        requirement_id="REQ-B2",
                        candidate_id=candidate.candidate_id,
                        reason="Audio/Video modality requires timestamped Audio/Video RAG pipeline.",
                        evidence=f"modalities={reqs.modalities}, candidate_strategies={sids}",
                    )
                )

        # RULE-LATENCY-001: Hard P95 latency ceiling
        rules_evaluated.append("RULE-LATENCY-001")
        if reqs.p95_latency_ms is not None:
            floor_ms = estimate_floor_latency_ms(candidate)
            if floor_ms > reqs.p95_latency_ms:
                exclusions.append(
                    ConstraintExclusion(
                        rule_id="RULE-LATENCY-001",
                        requirement_id="REQ-G1",
                        candidate_id=candidate.candidate_id,
                        reason=(
                            f"Minimum feasible P95 latency floor ({floor_ms:.0f}ms) exceeds "
                            f"hard latency ceiling ({reqs.p95_latency_ms:.0f}ms)."
                        ),
                        evidence=f"strategies={sids}, floor_ms={floor_ms:.0f}",
                    )
                )

        # RULE-BUDGET-001: Hard monthly budget ceiling
        rules_evaluated.append("RULE-BUDGET-001")
        if reqs.monthly_budget_usd is not None:
            floor_usd = estimate_floor_monthly_usd(candidate, reqs.queries_per_day)
            if floor_usd > reqs.monthly_budget_usd:
                exclusions.append(
                    ConstraintExclusion(
                        rule_id="RULE-BUDGET-001",
                        requirement_id="REQ-I1",
                        candidate_id=candidate.candidate_id,
                        reason=(
                            f"Conservative monthly cost floor (${floor_usd:.0f}/mo) exceeds "
                            f"hard budget ceiling (${reqs.monthly_budget_usd:.0f}/mo)."
                        ),
                        evidence=f"strategies={sids}, qpd={reqs.queries_per_day}, floor_usd={floor_usd:.0f}",
                    )
                )

        # RULE-DEPLOY-001 & RULE-ACL-001: Provider deployment, residency, and ACL compatibility
        rules_evaluated.extend(["RULE-DEPLOY-001", "RULE-ACL-001"])
        effective_deploy: DeploymentModel | None = (
            "on_premises"
            if reqs.data_residency == "on_premises_only"
            else reqs.deployment_topology
        )
        for category_key, provider_id in candidate.provider_recommendations.items():
            try:
                provider = registry.get(provider_id)
            except Exception:
                exclusions.append(
                    ConstraintExclusion(
                        rule_id="RULE-DEPLOY-001",
                        requirement_id="REQ-H2",
                        candidate_id=candidate.candidate_id,
                        reason=f"Provider '{provider_id}' for '{category_key}' is not registered.",
                        evidence=f"provider_recommendations={candidate.provider_recommendations}",
                    )
                )
                continue

            if effective_deploy is not None and effective_deploy not in provider.deployment_models:
                exclusions.append(
                    ConstraintExclusion(
                        rule_id="RULE-DEPLOY-001",
                        requirement_id="REQ-H1",
                        candidate_id=candidate.candidate_id,
                        reason=(
                            f"Provider '{provider_id}' ({category_key}) does not support "
                            f"deployment='{effective_deploy}'."
                        ),
                        evidence=f"supported_deployments={provider.deployment_models}",
                    )
                )

            if (
                reqs.acl_propagation_required is True
                and provider.category in ("vector_database", "lexical_search", "graph_database")
                and provider.supports_acl_filtering is not True
            ):
                exclusions.append(
                    ConstraintExclusion(
                        rule_id="RULE-ACL-001",
                        requirement_id="REQ-F1",
                        candidate_id=candidate.candidate_id,
                        reason=(
                            f"Provider '{provider_id}' does not confirm retrieval-time ACL "
                            "filtering required by F1/risk tier."
                        ),
                        evidence=f"supports_acl_filtering={provider.supports_acl_filtering}",
                    )
                )

            if (
                reqs.tenant_isolation_required is True
                and provider.category in ("vector_database", "lexical_search", "graph_database")
                and provider.supports_tenant_isolation is not True
            ):
                exclusions.append(
                    ConstraintExclusion(
                        rule_id="RULE-ACL-001",
                        requirement_id="REQ-F2",
                        candidate_id=candidate.candidate_id,
                        reason=f"Provider '{provider_id}' does not confirm multi-tenant isolation.",
                        evidence=f"supports_tenant_isolation={provider.supports_tenant_isolation}",
                    )
                )

        # RULE-PROVIDER-001: Missing required LLM provider when deployment forbids permitted list
        rules_evaluated.append("RULE-PROVIDER-001")
        if not candidate.is_non_rag and "llm" not in candidate.provider_recommendations:
            exclusions.append(
                ConstraintExclusion(
                    rule_id="RULE-PROVIDER-001",
                    requirement_id="REQ-H2",
                    candidate_id=candidate.candidate_id,
                    reason=(
                        "No compatible LLM provider satisfies both deployment topology "
                        f"('{effective_deploy}') and permitted providers ({reqs.permitted_llm_providers})."
                    ),
                    evidence=f"deployment={effective_deploy}, permitted={reqs.permitted_llm_providers}",
                )
            )

        # RULE-RISK-001: High-risk R4 guardrail against speculative query hallucination (HyDE)
        rules_evaluated.append("RULE-RISK-001")
        if reqs.risk_tier == "R4" and "hyde" in sids:
            exclusions.append(
                ConstraintExclusion(
                    rule_id="RULE-RISK-001",
                    requirement_id="REQ-RISK-R4",
                    candidate_id=candidate.candidate_id,
                    reason="HyDE is excluded for R4 Critical workflows due to hypothetical-document hallucination risk.",
                    evidence="risk_tier=R4, strategy=hyde",
                )
            )

        updated = candidate.model_copy(
            update={
                "hard_constraints_passed": len(exclusions) == 0,
                "exclusions": exclusions,
            }
        )
        return updated, rules_evaluated
