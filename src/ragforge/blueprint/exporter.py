"""Deterministic SolutionBlueprint, EvaluationPlan, Mermaid, and Markdown exporter (RF-010A)."""

from __future__ import annotations

from ragforge.blueprint.sanitizer import assert_no_secrets_present, sanitize_text
from ragforge.domain import (
    ArchitectureDecision,
    BlueprintComponent,
    DecisionTrace,
    EvaluationMetricThreshold,
    EvaluationPlan,
    ProviderCategory,
    SolutionBlueprint,
    UseCaseSpecification,
)
from ragforge.errors import ApprovalRequiredError, GateViolationError


def _all_strategy_ids(decision: ArchitectureDecision) -> set[str]:
    return {
        sid
        for sids in decision.selected_candidate.patterns_by_dimension.values()
        for sid in sids
    }


def build_components(decision: ArchitectureDecision) -> list[BlueprintComponent]:
    """Derive logical blueprint components and contracts from the approved candidate."""
    cand = decision.selected_candidate
    sids = _all_strategy_ids(decision)
    provs = decision.provider_selections
    components: list[BlueprintComponent] = []

    if not cand.is_non_rag:
        components.append(
            BlueprintComponent(
                component_id="COMP-INGEST",
                name="Document Ingestion & Chunking Pipeline",
                layer="ingestion",
                responsibility=(
                    "Parse source documents (including OCR/tables when required), attach source/ACL/version "
                    "metadata, chunk cleanly, and generate embeddings."
                ),
                interfaces=["SourceConnector -> DocumentChunk[]", "EmbeddingPort.embed_documents()"],
                provider_category="document_processing" if "document_processing" in provs else "embedding",
                selected_provider_id=provs.get("document_processing") or provs.get("embedding"),
            )
        )

    if "structured_sql_rag" in sids:
        components.append(
            BlueprintComponent(
                component_id="COMP-SQL",
                name="Read-Only Structured SQL Query Layer",
                layer="retrieval",
                responsibility=(
                    "Execute allow-listed, read-only SQL queries with row/timeout limits and schema grounding."
                ),
                interfaces=["SQLQueryPort.execute_readonly(sql, params) -> TableResult"],
                provider_category="relational_storage",
                selected_provider_id=provs.get("relational_storage"),
            )
        )

    if "vector_database" in provs or "lexical_search" in provs:
        ret_cat: ProviderCategory = (
            "vector_database" if "vector_database" in provs else "lexical_search"
        )
        components.append(
            BlueprintComponent(
                component_id="COMP-RETRIEVER",
                name="Primary Retrieval & Index Store",
                layer="retrieval",
                responsibility=(
                    f"Execute {', '.join(cand.patterns_by_dimension.get('retrieval_architecture', []))} "
                    "retrieval with strict retrieval-time ACL and tenant metadata filtering."
                ),
                interfaces=["RetrieverPort.search(query, acl_context, top_k) -> RankedChunk[]"],
                provider_category=ret_cat,
                selected_provider_id=provs.get(ret_cat),
            )
        )

    if "graph_database" in provs or "graph_vector_hybrid" in sids or "graph_rag" in sids:
        components.append(
            BlueprintComponent(
                component_id="COMP-GRAPH",
                name="Knowledge Graph & Multi-Hop Traversal Store",
                layer="retrieval",
                responsibility=(
                    "Maintain entity-relationship index and traverse multi-hop neighborhoods under ACL scopes."
                ),
                interfaces=["GraphRetrieverPort.traverse(entities, hops, acl_context) -> Subgraph"],
                provider_category="graph_database",
                selected_provider_id=provs.get("graph_database"),
            )
        )

    if "reranking_rag" in sids:
        components.append(
            BlueprintComponent(
                component_id="COMP-RERANK",
                name="Cross-Encoder Reranker",
                layer="enhancement",
                responsibility="Re-score top-K retrieved passages for precision before context assembly.",
                interfaces=["RerankerPort.rerank(query, candidates, top_n) -> RankedChunk[]"],
                provider_category="reranker",
                selected_provider_id=provs.get("reranker"),
            )
        )

    components.append(
        BlueprintComponent(
            component_id="COMP-ORCHESTRATION",
            name=f"Query Orchestration & Grounded Generation ({cand.orchestration_framework})",
            layer="orchestration",
            responsibility=(
                "Coordinate query transformation, routing/corrective grading, prompt-injection fencing, "
                "grounded citation formatting, and explicit abstention when evidence is insufficient."
            ),
            interfaces=[
                "QueryService.answer(user_query, user_acl) -> GroundedAnswer",
                "LLMPort.generate_grounded(context_chunks, query) -> CitedResponse",
            ],
            provider_category="llm" if "llm" in provs else None,
            selected_provider_id=provs.get("llm"),
        )
    )

    components.append(
        BlueprintComponent(
            component_id="COMP-SECURITY-ACL",
            name="ACL Propagation & Policy Guardrails",
            layer="security",
            responsibility=(
                "Enforce identity-to-metadata ACL filters prior to retrieval, tenant isolation, "
                "untrusted-document prompt-injection fencing, and secret/PII redaction."
            ),
            interfaces=["AccessPolicyPort.build_filter(user_identity) -> MetadataFilter"],
            provider_category=None,
            selected_provider_id=None,
        )
    )

    components.append(
        BlueprintComponent(
            component_id="COMP-OBSERVABILITY",
            name="Tracing, Telemetry & Evaluation Harness",
            layer="observability",
            responsibility=(
                "Capture redacted request traces, stage latencies, token spend, citation verification, "
                "and offline golden-dataset regression benchmarks."
            ),
            interfaces=["TracerPort.record_run(trace_payload)", "EvalRunner.run(dataset_version)"],
            provider_category="observability" if "observability" in provs else None,
            selected_provider_id=provs.get("observability"),
        )
    )
    return components


def render_mermaid_diagram(
    decision: ArchitectureDecision,
    components: list[BlueprintComponent],
) -> str:
    """Render a syntax-safe Mermaid flowchart LR diagram with quoted labels."""
    by_id = {c.component_id: c for c in components}
    lines = ["flowchart LR"]
    lines.append('    USER["User / Client Surface"]')

    def _node_label(comp: BlueprintComponent) -> str:
        prov = f" ({comp.selected_provider_id})" if comp.selected_provider_id else ""
        safe_name = comp.name.replace('"', "'")
        return f'"{safe_name}{prov}"'

    for comp in components:
        lines.append(f"    {comp.component_id}[{_node_label(comp)}]")

    # Wire deterministic edges
    lines.append("    USER --> COMP-SECURITY-ACL")
    lines.append("    COMP-SECURITY-ACL --> COMP-ORCHESTRATION")

    if "COMP-INGEST" in by_id and "COMP-RETRIEVER" in by_id:
        lines.append("    COMP-INGEST -->|Indexed Chunks + ACLs| COMP-RETRIEVER")
    if "COMP-INGEST" in by_id and "COMP-GRAPH" in by_id:
        lines.append("    COMP-INGEST -->|Entities + Relations| COMP-GRAPH")

    if "COMP-RETRIEVER" in by_id:
        lines.append("    COMP-ORCHESTRATION -->|ACL-Filtered Query| COMP-RETRIEVER")
        if "COMP-RERANK" in by_id:
            lines.append("    COMP-RETRIEVER --> COMP-RERANK")
            lines.append("    COMP-RERANK --> COMP-ORCHESTRATION")
        else:
            lines.append("    COMP-RETRIEVER --> COMP-ORCHESTRATION")

    if "COMP-GRAPH" in by_id:
        lines.append("    COMP-ORCHESTRATION -->|Multi-Hop Query| COMP-GRAPH")
        lines.append("    COMP-GRAPH --> COMP-ORCHESTRATION")

    if "COMP-SQL" in by_id:
        lines.append("    COMP-ORCHESTRATION -->|Read-Only SQL| COMP-SQL")
        lines.append("    COMP-SQL --> COMP-ORCHESTRATION")

    lines.append("    COMP-ORCHESTRATION --> USER")
    if "COMP-OBSERVABILITY" in by_id:
        lines.append("    COMP-ORCHESTRATION -.->|Redacted Traces| COMP-OBSERVABILITY")

    return "\n".join(lines) + "\n"


def build_evaluation_plan(
    spec: UseCaseSpecification,
    decision: ArchitectureDecision,
) -> EvaluationPlan:
    """Create a layered pre-implementation `EvaluationPlan` keeping metrics strictly separate."""
    tier = spec.risk_assessment.effective_tier if spec.risk_assessment else "R2"
    high_risk = tier in ("R3", "R4")
    cand = decision.selected_candidate
    est = cand.cost_latency_estimate

    p95_target = float(est.p95_latency_ms.high) if est else 3000.0
    cost_target = float(est.monthly_cost_usd.high) if est else 1500.0
    for req in spec.requirements:
        if req.field_name == "p95_latency_ms" and isinstance(req.value, (int, float)):
            p95_target = float(req.value)
        if req.field_name == "monthly_budget_usd" and isinstance(req.value, (int, float)):
            cost_target = float(req.value)

    thresholds: list[EvaluationMetricThreshold] = [
        EvaluationMetricThreshold(
            layer="retrieval",
            metric_name="recall_at_10",
            threshold=0.90 if high_risk else 0.85,
            unit="ratio",
            mandatory_blocker=True,
            status="proposed",
        ),
        EvaluationMetricThreshold(
            layer="context",
            metric_name="context_precision_at_5",
            threshold=0.82 if high_risk else 0.75,
            unit="ratio",
            mandatory_blocker=False,
            status="proposed",
        ),
        EvaluationMetricThreshold(
            layer="generation",
            metric_name="faithfulness_groundedness",
            threshold=0.95 if high_risk else 0.90,
            unit="ratio",
            mandatory_blocker=True,
            status="proposed",
        ),
        EvaluationMetricThreshold(
            layer="citations",
            metric_name="citation_attribution_accuracy",
            threshold=0.95 if high_risk else 0.90,
            unit="ratio",
            mandatory_blocker=True,
            status="proposed",
        ),
        EvaluationMetricThreshold(
            layer="performance",
            metric_name="p95_end_to_end_latency_ms",
            threshold=round(p95_target, 1),
            unit="ms",
            mandatory_blocker=True,
            status="proposed",
        ),
        EvaluationMetricThreshold(
            layer="economics",
            metric_name="projected_monthly_cost_usd",
            threshold=round(cost_target, 2),
            unit="USD/month",
            mandatory_blocker=False,
            status="proposed",
        ),
        EvaluationMetricThreshold(
            layer="security",
            metric_name="acl_leakage_rate",
            threshold=0.0,
            unit="ratio",
            mandatory_blocker=True,
            status="proposed",
        ),
        EvaluationMetricThreshold(
            layer="operations",
            metric_name="abstention_accuracy_on_unanswerable",
            threshold=0.95 if high_risk else 0.85,
            unit="ratio",
            mandatory_blocker=high_risk,
            status="proposed",
        ),
    ]

    security_tests = [
        "Cross-group ACL leakage test (unauthorized documents MUST return 0 chunks).",
        "Indirect prompt-injection test inside retrieved corpus documents (instructions ignored).",
        "Unanswerable query abstention test (model MUST abstain instead of fabricating citations).",
        "Secret and PII redaction verification on logs, traces, and API error responses.",
    ]
    if high_risk:
        security_tests.append(
            f"Risk tier {tier} human-in-the-loop review gate verification before end-user display."
        )

    limitations = [
        "Pre-implementation thresholds are proposed starting targets and MUST be calibrated on a real golden dataset.",
        "Heuristic architecture scores are never substitutes for measured retrieval/groundedness benchmarks.",
    ]
    if spec.data_readiness is None or spec.data_readiness.sample_size == 0:
        limitations.append(
            "No observed sample-data profiling recorded yet; run Day-1 corpus spikes before locking final thresholds."
        )

    return EvaluationPlan(
        plan_id=f"EVAL-{spec.project_id}-V{spec.specification_version}",
        project_id=spec.project_id,
        dataset_version="0.1.0",
        dataset_owner=spec.risk_assessment.review_owner if spec.risk_assessment else None,
        question_categories=list(spec.query_taxonomy) or ["factual_qa"],
        thresholds=thresholds,
        security_tests=security_tests,
        baseline_required=True,
        human_review_required=high_risk,
        limitations=limitations,
    )


def build_solution_blueprint(
    spec: UseCaseSpecification,
    trace: DecisionTrace,
    decision: ArchitectureDecision,
    *,
    blueprint_id: str | None = None,
) -> SolutionBlueprint:
    """Construct a sanitized, immutable `SolutionBlueprint` strictly from approved artifacts."""
    if spec.state != "approved":
        raise ApprovalRequiredError(
            f"Cannot export SolutionBlueprint: UseCaseSpecification is '{spec.state}' (must be 'approved')."
        )
    if decision.state != "approved" or decision.approval is None or decision.approval.decision != "approved":
        raise ApprovalRequiredError(
            f"Cannot export SolutionBlueprint: ArchitectureDecision '{decision.decision_id}' "
            f"is '{decision.state}' (must be formally approved at G4 first).",
            details={"decision_id": decision.decision_id, "state": decision.state},
        )
    if trace.is_provisional_triage:
        raise ApprovalRequiredError(
            "Cannot export SolutionBlueprint from a provisional triage DecisionTrace."
        )
    if trace.use_case_version != spec.specification_version:
        raise GateViolationError(
            f"Version drift detected: DecisionTrace references UseCaseSpecification v{trace.use_case_version} "
            f"but active approved snapshot is v{spec.specification_version}."
        )

    components = build_components(decision)
    mermaid = render_mermaid_diagram(decision, components)
    eval_plan = build_evaluation_plan(spec, decision)

    security_controls: list[str] = []
    if spec.risk_assessment is not None:
        security_controls.extend(spec.risk_assessment.mandatory_safeguards)
    security_controls.extend(
        [
            "Enforce retrieval-time ACL metadata filtering before LLM context assembly.",
            "Fence all retrieved document text as untrusted data against indirect prompt injection.",
            "Redact API keys, credentials, and sensitive PII from observability traces and exported artifacts.",
        ]
    )
    # Deduplicate preserving order
    dedup_controls = list(dict.fromkeys(security_controls))

    bp_id = blueprint_id or f"BP-{spec.project_id}-V{spec.specification_version}-{decision.decision_id}"
    raw_summary = (
        f"Approved RAGForge AI Solution Blueprint for project '{spec.project_id}' "
        f"(UseCase v{spec.specification_version}, {decision.decision_id} v{decision.artifact_version}): "
        f"{decision.selected_candidate.name}. {decision.rationale}"
    )

    clean_summary, _ = sanitize_text(raw_summary)
    clean_controls = [sanitize_text(c)[0] for c in dedup_controls]
    clean_assumptions = [sanitize_text(a)[0] for a in decision.assumptions]
    clean_risks = [sanitize_text(r)[0] for r in decision.risks]
    clean_spikes = [sanitize_text(s)[0] for s in trace.validation_spikes]
    clean_approval = decision.approval.model_copy(
        update={
            "rationale": sanitize_text(decision.approval.rationale)[0],
            "conditions": [sanitize_text(c)[0] for c in decision.approval.conditions],
        }
    )

    blueprint = SolutionBlueprint(
        blueprint_id=bp_id,
        project_id=spec.project_id,
        use_case_snapshot_version=spec.specification_version,
        decision_id=decision.decision_id,
        decision_version=decision.artifact_version,
        catalog_version=trace.catalog_version,
        ruleset_version=trace.ruleset_version,
        provider_registry_version=trace.provider_registry_version,
        architecture_approval=clean_approval,
        summary=clean_summary,
        components=components,
        mermaid_diagram=mermaid,
        evaluation_plan=eval_plan,
        security_controls=clean_controls,
        assumptions=clean_assumptions,
        open_risks=clean_risks,
        validation_spikes=clean_spikes,
        sanitized=True,
    )

    # Fail-closed secret check on serialized blueprint JSON
    assert_no_secrets_present(blueprint.model_dump_json(), context=f"SolutionBlueprint:{bp_id}")
    return blueprint


def render_blueprint_markdown(
    blueprint: SolutionBlueprint,
    spec: UseCaseSpecification,
    trace: DecisionTrace,
    decision: ArchitectureDecision,
) -> str:
    """Render a clean, sanitized human-readable Markdown Solution Blueprint."""
    cand = decision.selected_candidate
    est = cand.cost_latency_estimate
    tier = spec.risk_assessment.effective_tier if spec.risk_assessment else "Unclassified"

    lines: list[str] = [
        f"# Solution Blueprint — {blueprint.blueprint_id}",
        "",
        f"- **Project ID:** `{blueprint.project_id}`",
        f"- **Approved Discovery Baseline:** `v{blueprint.use_case_snapshot_version}`",
        f"- **Approved Architecture Decision:** `{blueprint.decision_id}` (`v{blueprint.decision_version}`)",
        f"- **Approval ID:** `{blueprint.architecture_approval.approval_id}` (by `{blueprint.architecture_approval.actor}`)",
        f"- **Effective Risk Tier:** `{tier}`",
        f"- **Recommendation Confidence:** `{trace.confidence}` *(heuristic planning recommendation; validate via Day-1 spikes)*",
        f"- **Catalogue / Ruleset / Provider Registry Versions:** `{blueprint.catalog_version}` / `{blueprint.ruleset_version}` / `{blueprint.provider_registry_version}`",
        "",
        "## 1. Executive Summary",
        "",
        blueprint.summary,
        "",
        "## 2. Selected Architecture & Planning Estimates",
        "",
        f"- **Candidate:** `{cand.candidate_id}` — {cand.name}",
        f"- **Orchestration Framework:** `{cand.orchestration_framework}`",
        f"- **Heuristic Score:** Net `{cand.net_heuristic_score:.2f}` (Weighted `{cand.weighted_score:.2f}`, Complexity Penalty `-{cand.complexity_penalty:.2f}`)",
    ]

    if est is not None:
        lines.extend(
            [
                f"- **Planning P95 Latency Range:** `{est.p95_latency_ms.low:.0f}–{est.p95_latency_ms.high:.0f} ms` (expected `{est.p95_latency_ms.expected:.0f} ms`, planning estimate only)",
                f"- **Planning Monthly Cost Range:** `${est.monthly_cost_usd.low:.0f}–${est.monthly_cost_usd.high:.0f}/month` (expected `${est.monthly_cost_usd.expected:.0f}/month`, planning estimate only)",
            ]
        )

    lines.extend(
        [
            "",
            "### Architecture Diagram",
            "",
            "```mermaid",
            blueprint.mermaid_diagram.rstrip(),
            "```",
            "",
            "## 3. Logical Components & Provider Selections",
            "",
            "| Component ID | Layer | Name | Provider | Responsibility |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for comp in blueprint.components:
        prov = comp.selected_provider_id or "—"
        lines.append(
            f"| `{comp.component_id}` | `{comp.layer}` | {comp.name} | `{prov}` | {comp.responsibility} |"
        )

    lines.extend(["", "## 4. Security & Governance Controls", ""])
    for ctrl in blueprint.security_controls:
        lines.append(f"- {ctrl}")

    lines.extend(["", "## 5. Day-1 Validation Spikes", ""])
    for spike in blueprint.validation_spikes:
        lines.append(f"- {spike}")

    lines.extend(
        [
            "",
            "## 6. Evaluation Plan (`EvaluationPlan`)",
            "",
            "| Layer | Metric | Proposed Target | Unit | Blocker |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for t in blueprint.evaluation_plan.thresholds:
        lines.append(
            f"| `{t.layer}` | `{t.metric_name}` | `{t.threshold}` | `{t.unit}` | `{'yes' if t.mandatory_blocker else 'no'}` |"
        )

    lines.extend(["", "### Mandatory Security Tests", ""])
    for st in blueprint.evaluation_plan.security_tests:
        lines.append(f"- {st}")

    lines.extend(["", "## 7. Assumptions & Open Risks", ""])
    for a in blueprint.assumptions:
        lines.append(f"- **Assumption:** {a}")
    for r in blueprint.open_risks:
        lines.append(f"- **Risk:** {r}")

    rendered, _ = sanitize_text("\n".join(lines) + "\n")
    assert_no_secrets_present(rendered, context="blueprint.md")
    return rendered
