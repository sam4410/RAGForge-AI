"""Comprehensive positive, negative, migration, and state-machine tests for RF-003 schemas."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from ragforge.domain import (
    CANONICAL_MODELS,
    SCHEMA_VERSION,
    Approval,
    ArchitectureCandidate,
    ArchitectureDecision,
    BlueprintComponent,
    ConstraintExclusion,
    ContradictionRecord,
    CostLatencyEstimate,
    DataReadinessEvidence,
    DataSource,
    DecisionTrace,
    DimensionScore,
    DiscoveryQuestion,
    EvaluationMetricThreshold,
    EvaluationPlan,
    EvidenceRecord,
    NonRAGAssessment,
    OpenQuestion,
    Project,
    ProvenanceRecord,
    ProviderCapability,
    QualityTarget,
    RangeEstimate,
    Requirement,
    RiskAssessment,
    RiskDimensionScores,
    RiskOverride,
    SolutionBlueprint,
    StateTransitionRecord,
    StrategyPattern,
    UseCaseSpecification,
    dump_json,
    dump_yaml,
    export_json_schemas,
    load_json,
    load_yaml,
    migrate_payload,
    validate_architecture_transition,
    validate_payload,
    validate_project_transition,
    validate_use_case_transition,
)
from ragforge.errors import SchemaValidationError, StateTransitionError


def _sample_approval(decision: str = "approved") -> Approval:
    return Approval(
        approval_id="APR-001",
        project_id="PROJ-001",
        gate="G4",
        target_artifact_type="ArchitectureDecision",
        target_artifact_id="ADR-RAG-001",
        target_artifact_version=1,
        decision=decision,  # type: ignore[arg-type]
        actor="manoj.sharma",
        rationale="Satisfies all mandatory ACL and latency constraints.",
        evidence_refs=["TRACE-001"],
        snapshot_hash="sha256:abc123",
    )


def _sample_provenance() -> ProvenanceRecord:
    return ProvenanceRecord(
        category="user_declared",
        source="questionnaire:A1",
        confidence="high",
    )


def _sample_candidate() -> ArchitectureCandidate:
    return ArchitectureCandidate(
        candidate_id="CAND-HYBRID-001",
        name="Hybrid RAG + Reranking",
        is_simple_baseline=False,
        patterns_by_dimension={
            "retrieval_architecture": ["hybrid_rag"],
            "retrieval_enhancement": ["reranking_rag"],
            "orchestration": ["sequential_chain"],
        },
        orchestration_framework="langchain",
        dimension_scores=[
            DimensionScore(
                dimension="functional_fit",
                weight=0.25,
                score=4.5,
                rationale="Strong lexical + semantic coverage for policy docs.",
            ),
            DimensionScore(
                dimension="security_governance",
                weight=0.15,
                score=4.8,
                rationale="Enforces retrieval-time metadata ACL filtering.",
            ),
        ],
        weighted_score=4.6,
        complexity_penalty=0.2,
        net_heuristic_score=4.4,
        hard_constraints_passed=True,
        tradeoffs=["Higher index maintenance than dense-only vector search."],
        provider_recommendations={"vector_database": "qdrant", "llm": "openai"},
        cost_latency_estimate=CostLatencyEstimate(
            monthly_cost_usd=RangeEstimate(low=350.0, expected=600.0, high=1100.0, unit="USD/month"),
            p95_latency_ms=RangeEstimate(low=900.0, expected=1450.0, high=2200.0, unit="ms"),
            stage_latency_breakdown_ms={"retrieval": 180.0, "rerank": 220.0, "generation": 1050.0},
            cost_breakdown_usd={"llm": 420.0, "vector_db": 120.0, "reranker": 60.0},
            assumptions=["25,000 queries/month", "avg 4k context tokens"],
        ),
        graduation_triggers=[
            "Graduate to Graph+Vector only if multi-hop Recall@10 remains below 0.80 after chunk tuning."
        ],
    )


def _sample_models() -> dict[str, Any]:
    approval = _sample_approval("approved")
    candidate = _sample_candidate()
    req = Requirement(
        requirement_id="REQ-SEC-001",
        section="F",
        field_name="acl_propagation",
        field_type="boolean",
        value=True,
        provenance=_sample_provenance(),
        confidence="high",
        status="confirmed",
        mandatory=True,
        hard_constraint=True,
    )
    source = DataSource(
        source_id="SRC-001",
        name="HR Policies PDF Library",
        category="pdf",
        owner="HR Operations",
        access_method="SharePoint read-only API",
        modalities=["text", "tables"],
        update_frequency="scheduled_batch",
        versioned=True,
        acl_enforced=True,
        residency="EU",
    )
    readiness = DataReadinessEvidence(
        evidence_report_id="DRE-001",
        project_id="PROJ-001",
        consent_granted=True,
        consent_actor="manoj.sharma",
        sample_size=25,
        source_ids=["SRC-001"],
        observed_properties={"ocr_needed": False, "table_density": "medium"},
        limitations=["Sample limited to 25 recent HR PDFs."],
        confidence="medium",
    )
    risk = RiskAssessment(
        assessment_id="RISK-001",
        project_id="PROJ-001",
        dimensions=RiskDimensionScores(
            severity=3,
            likelihood_of_reliance=4,
            population_affected=3,
            data_sensitivity=3,
            irreversibility=2,
            lack_of_human_oversight=3,
        ),
        computed_tier="R2",
        effective_tier="R3",
        rationale="Elevated to R3 due to HR legal liability on incorrect leave policy answers.",
        concrete_harms=["Incorrect employee benefits guidance"],
        mandatory_safeguards=["retrieval_time_acl", "mandatory_citations", "safe_abstention"],
        required_reviewers=["security_reviewer"],
        overrides=[
            RiskOverride(
                from_tier="R2",
                to_tier="R3",
                actor="manoj.sharma",
                approved_by="security.lead",
                rationale="HR compliance policy requires R3 controls.",
            )
        ],
    )
    evidence = EvidenceRecord(
        evidence_id="EV-001",
        category="user_declared",
        summary="Users must only see documents matching their AD group.",
        source_ref="questionnaire:F2",
        confidence="high",
    )
    use_case = UseCaseSpecification(
        project_id="PROJ-001",
        specification_id="UCS-001",
        owner="manoj.sharma",
        section_owners={"F": "infosec.lead"},
        state="approved",
        business_objective="Help employees answer HR policy questions with verifiable citations.",
        personas=["Employee", "HR Partner"],
        use_cases=["Policy Q&A"],
        representative_queries=["What is the parental leave policy in Germany?"],
        expected_answers=["Cite Section 4.2 of the DE Employee Handbook."],
        source_inventory=[source],
        modalities=["text", "tables"],
        query_taxonomy=["factual_lookup", "exact_identifier_lookup"],
        success_metrics=["Reduce HR ticket volume by 30%"],
        quality_targets=[
            QualityTarget(
                metric_name="recall_at_10",
                target_value=0.9,
                unit="ratio",
                evaluation_owner="ai.lead",
                status="confirmed",
            )
        ],
        failure_consequences=["Incorrect compliance advice"],
        risk_assessment=risk,
        human_oversight="HR escalation for policy exceptions",
        security_constraints=[req],
        requirements=[req],
        evidence_records=[evidence],
        data_readiness=readiness,
        unresolved_questions=[
            OpenQuestion(
                question_id="OQ-001",
                section="F",
                prompt="Confirm exact EU data region for backup snapshots.",
                source_ref="questionnaire:F6",
                blocking_gate="G4",
                assigned_to="infosec.lead",
                status="answered",
                answer="eu-central-1 (Frankfurt)",
                answered_by="infosec.lead",
            )
        ],
        contradictions=[
            ContradictionRecord(
                contradiction_id="CONTRA-001",
                fields=["G.p95_latency_ms", "C.multi_hop"],
                description="Sub-500ms latency conflicts with multi-hop iterative retrieval.",
                severity="blocking",
                resolved=True,
                resolution_note="Relaxed P95 latency SLA to 2000ms for multi-hop queries.",
                resolved_by="manoj.sharma",
            )
        ],
        non_rag_alternatives=NonRAGAssessment(
            alternatives_evaluated=["Enterprise keyword search"],
            rag_justified=True,
            rationale="Keyword search fails on semantic policy phrasing across multi-page PDFs.",
        ),
        approval=Approval(
            approval_id="APR-G1-001",
            project_id="PROJ-001",
            gate="G1",
            target_artifact_type="UseCaseSpecification",
            target_artifact_id="UCS-001",
            target_artifact_version=1,
            decision="approved",
            actor="manoj.sharma",
            rationale="Discovery baseline confirmed.",
        ),
        history=[
            StateTransitionRecord(
                from_state="ready_for_review",
                to_state="approved",
                actor="manoj.sharma",
                reason="G1 passed",
            )
        ],
    )
    eval_plan = EvaluationPlan(
        plan_id="EVAL-001",
        project_id="PROJ-001",
        dataset_owner="ai.lead",
        question_categories=["factual", "unanswerable", "adversarial"],
        thresholds=[
            EvaluationMetricThreshold(
                layer="retrieval",
                metric_name="recall_at_10",
                threshold=0.9,
                mandatory_blocker=True,
                status="proposed",
            )
        ],
        security_tests=["retrieval_acl_bypass", "prompt_injection_source_doc"],
    )
    trace = DecisionTrace(
        trace_id="TRACE-001",
        project_id="PROJ-001",
        use_case_version=1,
        catalog_version="1.0.0",
        ruleset_version="1.0.0",
        provider_registry_version="1.0.0",
        requirement_ids=["REQ-SEC-001"],
        rule_ids_evaluated=["RULE-ACL-001"],
        recommended_candidate_id=candidate.candidate_id,
        viable_candidates=[candidate],
        confidence="high",
        validation_plan=["Run 50-query HR policy golden set before pilot."],
        validation_spikes=["Inspect 20 HR PDFs to confirm native text vs scanned tables."],
    )
    decision = ArchitectureDecision(
        decision_id="ADR-RAG-001",
        project_id="PROJ-001",
        title="Select Hybrid RAG with Reranking and ACL Filtering",
        state="approved",
        trace_id=trace.trace_id,
        selected_candidate=candidate,
        alternatives_considered=["CAND-VANILLA-001"],
        rationale="Best balance of exact policy ID matching and semantic recall.",
        provider_selections={"vector_database": "qdrant", "llm": "openai"},
        approval=approval,
    )
    blueprint = SolutionBlueprint(
        blueprint_id="BP-001",
        project_id="PROJ-001",
        use_case_snapshot_version=1,
        decision_id=decision.decision_id,
        decision_version=1,
        catalog_version="1.0.0",
        ruleset_version="1.0.0",
        provider_registry_version="1.0.0",
        architecture_approval=approval,
        summary="Approved Hybrid RAG architecture with retrieval-time ACL enforcement.",
        components=[
            BlueprintComponent(
                component_id="COMP-RET-001",
                name="Hybrid Retriever",
                layer="retrieval",
                responsibility="Execute ACL-filtered BM25 + dense vector retrieval.",
                interfaces=["RetrieverPort"],
                provider_category="vector_database",
                selected_provider_id="qdrant",
            )
        ],
        mermaid_diagram="flowchart LR\n  Q[Query] --> R[Hybrid Retriever] --> G[Grounded Generator]",
        evaluation_plan=eval_plan,
        security_controls=["Retrieval-time ACL enforcement", "Prompt-injection isolation"],
        validation_spikes=["Verify SharePoint group ACL propagation on 5 test accounts."],
    )
    return {
        "project": Project(
            project_id="PROJ-001",
            name="Enterprise Policy Assistant",
            owner="manoj.sharma",
            engagement_mode="greenfield",
            revision_etag="rev-4",
            status="architecture_approved",
            current_gate="G5",
            completed_gates=["G1", "G2", "G3", "G4"],
            pending_approvals=["G5"],
            active_use_case_version=1,
            active_decision_id="ADR-RAG-001",
            active_blueprint_id="BP-001",
            next_action="approve_blueprint",
        ),
        "discovery_question": DiscoveryQuestion(
            question_id="Q-B1",
            section="B",
            prompt="Which data sources are in scope?",
            input_type="multi_select",
            allowed_values=["pdf", "confluence", "jira"],
            required=True,
            target_requirement_field="source_inventory",
        ),
        "requirement": req,
        "use_case_specification": use_case,
        "data_source": source,
        "data_readiness_evidence": readiness,
        "risk_assessment": risk,
        "evidence_record": evidence,
        "strategy_pattern": StrategyPattern(
            strategy_id="hybrid_rag",
            name="Hybrid RAG",
            dimension="retrieval_architecture",
            description="Combines lexical BM25 and dense vector retrieval.",
            capabilities=["lexical_retrieval", "semantic_retrieval"],
            complexity_level=2,
        ),
        "architecture_candidate": candidate,
        "decision_trace": trace,
        "architecture_decision": decision,
        "provider_capability": ProviderCapability(
            provider_id="qdrant",
            name="Qdrant",
            category="vector_database",
            capabilities=["vector_search", "metadata_filtering", "hybrid_search"],
            deployment_models=["cloud_managed", "self_hosted", "on_premises"],
            supports_metadata_filtering=True,
            supports_hybrid_search=True,
            supports_tenant_isolation=True,
            supports_acl_filtering=True,
            official_docs_url="https://qdrant.tech/documentation/",
            verification_status="needs_version_validation",
            last_verified=date(2026, 12, 21),
            operational_implemented=False,
        ),
        "solution_blueprint": blueprint,
        "approval": approval,
        "evaluation_plan": eval_plan,
    }


def test_all_canonical_models_round_trip_json_and_yaml() -> None:
    samples = _sample_models()
    assert set(samples.keys()) == set(CANONICAL_MODELS.keys())

    for name, instance in samples.items():
        model_cls = CANONICAL_MODELS[name]
        reloaded_json = load_json(dump_json(instance), model_cls)
        reloaded_yaml = load_yaml(dump_yaml(instance), model_cls)
        assert reloaded_json == instance
        assert reloaded_yaml == instance


def test_negative_schema_validations() -> None:
    # Unknown extra field is rejected
    with pytest.raises(SchemaValidationError):
        validate_payload(
            Project,
            {
                "schema_version": SCHEMA_VERSION,
                "project_id": "P-1",
                "name": "Test",
                "owner": "alice",
                "unexpected_extra": True,
            },
        )

    # Unsupported major version is rejected
    with pytest.raises(SchemaValidationError, match="Unsupported schema_version"):
        validate_payload(
            Project,
            {
                "schema_version": "2.0.0",
                "project_id": "P-1",
                "name": "Test",
                "owner": "alice",
            },
        )

    # Missing schema_version on versioned artifact is rejected
    with pytest.raises(SchemaValidationError, match="Missing required 'schema_version'"):
        validate_payload(
            Project,
            {"project_id": "P-1", "name": "Test", "owner": "alice"},
        )

    # Multi-select question without allowed_values is rejected
    with pytest.raises(ValueError, match="allowed_values"):
        DiscoveryQuestion(
            question_id="Q-BAD",
            section="B",
            prompt="Pick one",
            input_type="multi_select",
            allowed_values=[],
            target_requirement_field="source_inventory",
        )

    # Observed sample profiling without consent is rejected
    with pytest.raises(ValueError, match="consent_granted=True"):
        DataReadinessEvidence(
            evidence_report_id="DRE-BAD",
            project_id="PROJ-001",
            consent_granted=False,
            sample_size=10,
        )

    # Silent risk tier override without audit record is rejected
    with pytest.raises(ValueError, match="RiskOverride"):
        RiskAssessment(
            assessment_id="RISK-BAD",
            project_id="PROJ-001",
            dimensions=RiskDimensionScores(
                severity=4,
                likelihood_of_reliance=4,
                population_affected=4,
                data_sensitivity=4,
                irreversibility=4,
                lack_of_human_oversight=4,
            ),
            computed_tier="R4",
            effective_tier="R1",
            rationale="Downgraded silently",
        )

    # Approved use case without approval record is rejected
    with pytest.raises(ValueError, match="Approval record"):
        UseCaseSpecification(
            project_id="PROJ-001",
            specification_id="UCS-BAD",
            owner="alice",
            state="approved",
        )

    # Candidate with hard-constraint exclusions cannot claim hard_constraints_passed=True
    with pytest.raises(ValueError, match="hard_constraints_passed=True"):
        ArchitectureCandidate(
            candidate_id="CAND-BAD",
            name="Invalid",
            hard_constraints_passed=True,
            exclusions=[
                ConstraintExclusion(
                    rule_id="RULE-RES-001",
                    requirement_id="REQ-RES-001",
                    candidate_id="CAND-BAD",
                    reason="Violates EU residency",
                    evidence="US-only managed endpoint",
                )
            ],
        )

    # SolutionBlueprint with non-approved architecture approval is rejected
    samples = _sample_models()
    with pytest.raises(ValueError, match="approved architecture_approval"):
        SolutionBlueprint(
            blueprint_id="BP-BAD",
            project_id="PROJ-001",
            use_case_snapshot_version=1,
            decision_id="ADR-RAG-001",
            decision_version=1,
            catalog_version="1.0.0",
            ruleset_version="1.0.0",
            provider_registry_version="1.0.0",
            architecture_approval=_sample_approval("rejected"),
            summary="Should fail",
            mermaid_diagram="flowchart LR\n  A --> B",
            evaluation_plan=samples["evaluation_plan"],
        )

    # Malformed JSON / YAML fail cleanly with SchemaValidationError
    with pytest.raises(SchemaValidationError):
        load_json("{not valid json", Project)
    with pytest.raises(SchemaValidationError):
        load_yaml(":::bad: [yaml", Project)


def test_option_a_schema_invariants() -> None:
    # Unresolved blocking contradiction blocks approved UseCaseSpecification
    with pytest.raises(ValueError, match="unresolved blocking contradictions"):
        UseCaseSpecification(
            project_id="PROJ-001",
            specification_id="UCS-BLOCKED",
            owner="alice",
            state="approved",
            approval=_sample_approval("approved"),
            contradictions=[
                ContradictionRecord(
                    contradiction_id="C-1",
                    fields=["F.residency", "H.provider"],
                    description="EU residency conflicts with US-only LLM endpoint.",
                    severity="blocking",
                    resolved=False,
                )
            ],
        )

    # Resolved contradiction requires audit note + actor
    with pytest.raises(ValueError, match="resolution_note"):
        ContradictionRecord(
            contradiction_id="C-2",
            fields=["A.scope", "G.budget"],
            description="Scope exceeds budget.",
            resolved=True,
        )

    # Answered OpenQuestion requires answer text
    with pytest.raises(ValueError, match="non-empty answer"):
        OpenQuestion(
            question_id="OQ-BAD",
            prompt="What is the retention window?",
            source_ref="questionnaire:F4",
            status="answered",
            answer=None,
        )

    # RangeEstimate enforces low <= expected <= high
    with pytest.raises(ValueError, match="low <= expected <= high"):
        RangeEstimate(low=500.0, expected=200.0, high=1000.0, unit="USD/month")

    # Brownfield engagement mode is accepted on Project
    brownfield = Project(
        project_id="PROJ-BF-001",
        name="Upgrade Existing Legal RAG",
        owner="manoj.sharma",
        engagement_mode="brownfield_audit",
        revision_etag="rev-1",
    )
    assert brownfield.engagement_mode == "brownfield_audit"
    assert brownfield.revision_etag == "rev-1"


def test_legacy_v0_9_payload_migrates_safely_without_mutating_input() -> None:
    legacy_payload: dict[str, Any] = {
        "schema_version": "0.9.0",
        "project_id": "PROJ-LEGACY",
        "name": "Legacy Project",
        "owner": "manoj.sharma",
    }
    migrated = migrate_payload("project", legacy_payload)
    assert migrated["schema_version"] == SCHEMA_VERSION
    assert legacy_payload["schema_version"] == "0.9.0"  # original untouched

    project = validate_payload(Project, legacy_payload)
    assert project.schema_version == SCHEMA_VERSION
    assert project.project_id == "PROJ-LEGACY"


def test_legal_and_illegal_state_transitions() -> None:
    # Valid transitions succeed
    validate_use_case_transition("draft", "ready_for_review")
    validate_use_case_transition("ready_for_review", "approved")
    validate_use_case_transition("approved", "superseded")
    validate_architecture_transition("proposed", "under_review")
    validate_architecture_transition("under_review", "approved")
    validate_project_transition("draft", "discovery_in_progress")
    validate_project_transition("discovery_in_progress", "discovery_approved")

    # Illegal jumps raise StateTransitionError
    with pytest.raises(StateTransitionError):
        validate_use_case_transition("draft", "approved")
    with pytest.raises(StateTransitionError):
        validate_use_case_transition("superseded", "draft")
    with pytest.raises(StateTransitionError):
        validate_architecture_transition("proposed", "approved")
    with pytest.raises(StateTransitionError):
        validate_project_transition("draft", "blueprint_approved")
    with pytest.raises(StateTransitionError):
        validate_project_transition("archived", "draft")


def test_exported_json_schemas_are_valid_and_validate_samples(tmp_path: Path) -> None:
    written = export_json_schemas(tmp_path)
    assert len(written) == len(CANONICAL_MODELS)

    samples = _sample_models()
    for name, instance in samples.items():
        schema_path = tmp_path / f"{name}.schema.json"
        assert schema_path.exists()
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.validate(instance=instance.model_dump(mode="json"), schema=schema)
