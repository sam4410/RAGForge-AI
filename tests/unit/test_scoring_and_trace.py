"""Tests for RF-009 (Milestone M3): economics, 7D scoring, confidence cap, spikes, DecisionTrace & ADR."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from ragforge.cli.app import app
from ragforge.decision import (
    CandidateGenerator,
    ConstraintEngine,
    DecisionService,
    ScoringEngine,
    ScoringWeights,
    estimate_cost_latency,
)
from ragforge.discover.service import DiscoveryService
from ragforge.domain import DataReadinessEvidence
from ragforge.errors import ApprovalRequiredError, GateViolationError, ImmutableArtifactError
from ragforge.infrastructure.file_store import FileProjectStore

runner = CliRunner()


def _create_project(
    tmp_path: Path,
    *,
    overrides: dict[str, object] | None = None,
    approve: bool = True,
    review_owner: str | None = "infosec.lead",
    engagement_mode: str = "greenfield",
    with_observed_profiling: bool = False,
) -> tuple[FileProjectStore, DiscoveryService]:
    store = FileProjectStore(tmp_path)
    svc = DiscoveryService(store)
    svc.init_project(
        project_id="PROJ-SCORE-01",
        name="Scoring Test Project",
        owner="manoj",
        engagement_mode=engagement_mode,  # type: ignore[arg-type]
    )

    defaults: dict[str, object] = {
        "A1": "Answer enterprise policy and engineering questions with grounded citations.",
        "A2": ["Employee", "Engineer"],
        "A3": ["What is our EU leave policy?", "How does OAuth token rotation work?"],
        "A5": "rag_needed",
        "B1": ["pdf", "confluence"],
        "B2": ["text", "tables"],
        "B3": "scheduled_batch",
        "B_PDF_1": ["complex_tables", "page_coordinate_citations"],
        "C1": ["factual_lookup", "exact_identifier_lookup"],
        "D1": True,
        "D2": True,
        "D3": "Zero ungrounded citations; owned by AI Lead.",
        "E1": 2,
        "E2": 3,
        "E3": 3,
        "E4": 2,
        "E5": 2,
        "E6": 2,
        "E7": ["Outdated policy quote"],
        "E8": False,
        "F1": True,
        "F2": True,
        "F3": False,
        "F4": "eu_only",
        "G1": 3000,
        "G2": 1000,
        "H1": "private_cloud",
        "H2": ["openai", "google_gemini"],
        "I1": 2500,
        "I2": "moderate_3_6_engineers",
    }
    if overrides:
        defaults.update(overrides)

    priority_order = ["B1", "B2", "B3", "E1", "E8", "F3"]
    ordered_keys = [k for k in priority_order if k in defaults] + [
        k for k in defaults if k not in priority_order
    ]
    for qid in ordered_keys:
        svc.record_answer(qid, defaults[qid], actor="manoj")

    if with_observed_profiling:
        draft = store.load_discovery_draft()
        assert draft is not None
        updated_spec = draft.specification.model_copy(
            update={
                "data_readiness": DataReadinessEvidence(
                    evidence_report_id="DR-001",
                    project_id="PROJ-SCORE-01",
                    consent_granted=True,
                    consent_actor="manoj",
                    sample_size=25,
                    observed_properties={
                        "file_types": ["pdf", "md"],
                        "ocr_required_ratio": 0.05,
                        "table_heavy_ratio": 0.20,
                    },
                    limitations=["Sampled 25 representative files; archived legacy records excluded."],
                    confidence="high",
                )
            }
        )
        store.save_discovery_draft(draft.model_copy(update={"specification": updated_spec}))

    svc.assess_risk(actor="manoj", review_owner=review_owner)
    if approve:
        svc.approve_g1(actor="manoj", rationale="Approved for RF-009 scoring tests.")
    return store, svc


def test_scoring_is_deterministic_and_attaches_valid_cost_latency_ranges(tmp_path: Path) -> None:
    store, _ = _create_project(tmp_path)
    spec = store.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs = engine.normalize(spec)
    gen = CandidateGenerator(constraint_engine=engine).generate(reqs)
    scorer = ScoringEngine()

    trace_a, adr_a = scorer.score_and_recommend(gen, reqs)
    trace_b, adr_b = scorer.score_and_recommend(gen, reqs)

    assert trace_a.recommended_candidate_id == trace_b.recommended_candidate_id
    assert [c.candidate_id for c in trace_a.viable_candidates] == [
        c.candidate_id for c in trace_b.viable_candidates
    ]
    assert [c.net_heuristic_score for c in trace_a.viable_candidates] == [
        c.net_heuristic_score for c in trace_b.viable_candidates
    ]
    assert trace_a.is_heuristic_only is True
    assert adr_a.state == "proposed"
    assert adr_a.approval is None
    assert adr_a.trace_id == trace_a.trace_id == trace_b.trace_id

    for cand in trace_a.viable_candidates:
        assert len(cand.dimension_scores) == 7
        est = cand.cost_latency_estimate
        assert est is not None
        assert est.is_planning_estimate is True
        assert est.monthly_cost_usd.low <= est.monthly_cost_usd.expected <= est.monthly_cost_usd.high
        assert est.p95_latency_ms.low <= est.p95_latency_ms.expected <= est.p95_latency_ms.high
        assert round(sum(est.stage_latency_breakdown_ms.values()), 1) == est.p95_latency_ms.expected
        assert round(sum(est.cost_breakdown_usd.values()), 2) == est.monthly_cost_usd.expected


def test_hard_excluded_candidates_are_never_overridden_by_scoring(tmp_path: Path) -> None:
    store, _ = _create_project(
        tmp_path,
        overrides={
            "C1": ["factual_lookup", "multi_hop_entity_reasoning"],
            "G1": 1000,  # Excludes Graph+Vector Multi-Hop via RULE-LATENCY-001
            "I1": 250,   # Also excludes Graph+Vector Multi-Hop via RULE-BUDGET-001
        },
    )
    spec = store.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs = engine.normalize(spec)
    gen = CandidateGenerator(constraint_engine=engine).generate(reqs)

    # Even with 100% weight on functional_fit, excluded Graph+Vector MUST stay rejected
    extreme_weights = ScoringWeights(
        functional_fit=1.0,
        quality_potential=0.0,
        data_compatibility=0.0,
        security_governance=0.0,
        scalability_reliability=0.0,
        latency_cost=0.0,
        operational_simplicity=0.0,
    )
    trace, _ = ScoringEngine().score_and_recommend(gen, reqs, weights=extreme_weights)

    viable_ids = {c.candidate_id for c in trace.viable_candidates}
    rejected_ids = {c.candidate_id for c in trace.rejected_candidates}
    assert "CAND-GRAPH-VECTOR-MULTIHOP" not in viable_ids
    assert "CAND-GRAPH-VECTOR-MULTIHOP" in rejected_ids
    assert trace.recommended_candidate_id in viable_ids
    assert len(trace.exclusions) >= 2


def test_configurable_weights_and_validation(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        ScoringWeights(
            functional_fit=0.0,
            quality_potential=0.0,
            data_compatibility=0.0,
            security_governance=0.0,
            scalability_reliability=0.0,
            latency_cost=0.0,
            operational_simplicity=0.0,
        )

    store, _ = _create_project(
        tmp_path,
        overrides={
            "B1": ["pdf"],
            "B2": ["text"],
            "B_PDF_1": ["plain_native_text_only"],
            "C1": ["factual_lookup"],
            "I2": "lean_1_2_engineers",
        },
    )
    spec = store.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs = engine.normalize(spec)
    gen = CandidateGenerator(constraint_engine=engine).generate(reqs)
    scorer = ScoringEngine()

    simplicity_weights = ScoringWeights(
        functional_fit=0.10,
        quality_potential=0.05,
        data_compatibility=0.05,
        security_governance=0.05,
        scalability_reliability=0.10,
        latency_cost=0.35,
        operational_simplicity=0.30,
    )
    trace_simple, _ = scorer.score_and_recommend(gen, reqs, weights=simplicity_weights)
    assert trace_simple.recommended_candidate_id == "CAND-BASELINE-VECTOR"


def test_non_rag_sql_wins_for_pure_structured_analytics(tmp_path: Path) -> None:
    store, _ = _create_project(
        tmp_path,
        overrides={
            "A5": "non_rag_sufficient",
            "B1": ["postgresql"],
            "B2": ["structured_records"],
            "B_SQL_1": ["numerical_aggregations", "read_only_db_role_required"],
            "C1": ["numerical_aggregation"],
        },
    )
    spec = store.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs = engine.normalize(spec)
    gen = CandidateGenerator(constraint_engine=engine).generate(reqs)
    trace, adr = ScoringEngine().score_and_recommend(gen, reqs)

    assert trace.non_rag_recommended is True
    assert trace.recommended_candidate_id == "CAND-NONRAG-SQL"
    assert adr.selected_candidate.is_non_rag is True


def test_data_reality_confidence_cap_and_validation_spikes(tmp_path: Path) -> None:
    # Case 1: Without observed profiling -> capped at "medium" + Day-1 spikes emitted
    store_unprofiled, _ = _create_project(tmp_path / "unprofiled", with_observed_profiling=False)
    spec_u = store_unprofiled.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs_u = engine.normalize(spec_u)
    gen_u = CandidateGenerator(constraint_engine=engine).generate(reqs_u)
    trace_u, _ = ScoringEngine().score_and_recommend(gen_u, reqs_u)

    assert trace_u.confidence == "medium"
    assert any("DataReadinessEvidence" in g for g in trace_u.evidence_gaps)
    assert len(trace_u.validation_spikes) >= 2
    assert any("PDF" in s for s in trace_u.validation_spikes)
    assert any("ACL" in s for s in trace_u.validation_spikes)

    # Case 2: Observed profiling + pure verified providers (text-only, lean simple winner) -> "high" permitted
    store_profiled, _ = _create_project(
        tmp_path / "profiled",
        overrides={
            "B1": ["confluence"],
            "B2": ["text"],
            "C1": ["factual_lookup"],
            "I2": "lean_1_2_engineers",
        },
        with_observed_profiling=True,
    )
    spec_p = store_profiled.load_use_case_snapshot(1)
    reqs_p = engine.normalize(spec_p)
    gen_p = CandidateGenerator(constraint_engine=engine).generate(reqs_p)
    # Remove any unverified-provider notices by evaluating pure verified baseline scenario
    gen_verified = gen_p.model_copy(update={"provider_verification_notices": []})
    trace_p, _ = ScoringEngine().score_and_recommend(gen_verified, reqs_p)
    assert trace_p.confidence == "high"


def test_infeasible_hard_constraints_raises_gate_violation(tmp_path: Path) -> None:
    store, _ = _create_project(
        tmp_path,
        overrides={
            "G1": 50,  # Impossible 50ms ceiling excludes every candidate
        },
    )
    spec = store.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs = engine.normalize(spec)
    gen = CandidateGenerator(constraint_engine=engine).generate(reqs)
    assert gen.viable_candidates == []

    with pytest.raises(GateViolationError):
        ScoringEngine().score_and_recommend(gen, reqs)


def test_decision_service_persistence_brownfield_and_provisional_isolation(tmp_path: Path) -> None:
    # Unapproved draft blocks non-provisional recommend, allows provisional without mutating state
    store_draft, _ = _create_project(tmp_path / "draft", approve=False, engagement_mode="brownfield_audit")
    svc_draft = DecisionService(store_draft)

    with pytest.raises(ApprovalRequiredError):
        svc_draft.recommend(actor="manoj", provisional=False)

    prov_trace, prov_adr = svc_draft.recommend(actor="manoj", provisional=True)
    assert prov_trace.is_provisional_triage is True
    assert prov_trace.confidence == "low"
    assert any("Brownfield audit mode" in note for note in prov_trace.sensitivity_notes)
    assert store_draft.list_decision_traces() == []
    assert store_draft.list_architecture_decisions() == []
    assert store_draft.load_project().status == "discovery_in_progress"
    assert "[PROVISIONAL TRIAGE — UNAPPROVED]" in prov_adr.title

    # Approved G1 project persists immutable DecisionTrace + proposed ADR-RAG-001 + audit event
    store_ok, _ = _create_project(tmp_path / "approved", approve=True)
    svc_ok = DecisionService(store_ok)
    trace, adr = svc_ok.recommend(actor="manoj", provisional=False)

    assert adr.decision_id == "ADR-RAG-001"
    assert adr.state == "proposed"
    assert store_ok.load_decision_trace(trace.trace_id).recommended_candidate_id == trace.recommended_candidate_id
    assert store_ok.load_architecture_decision("ADR-RAG-001").trace_id == trace.trace_id

    project_after = store_ok.load_project()
    assert project_after.status == "strategy_proposed"
    assert project_after.active_decision_id == "ADR-RAG-001"
    assert any(ev.action == "architecture_recommended" for ev in store_ok.read_audit_events())

    # Attempting to overwrite an immutable DecisionTrace raises ImmutableArtifactError
    with pytest.raises(ImmutableArtifactError):
        store_ok.save_decision_trace(trace)


def test_cli_decision_recommend_approved_and_weights_override(tmp_path: Path) -> None:
    _create_project(tmp_path, approve=True)

    custom_weights = json.dumps({"latency_cost": 0.40, "operational_simplicity": 0.30})
    res = runner.invoke(
        app,
        [
            "decision",
            "recommend",
            "-w",
            str(tmp_path),
            "--actor",
            "manoj",
            "--weights-json",
            custom_weights,
            "--json",
        ],
    )
    assert res.exit_code == 0, res.stderr
    payload = json.loads(res.stdout)
    assert payload["decision_trace"]["is_heuristic_only"] is True
    assert payload["architecture_decision"]["decision_id"] == "ADR-RAG-001"
    assert payload["architecture_decision"]["state"] == "proposed"
    assert payload["decision_trace"]["confidence"] == "medium"

    # Also test economics directly with missing QPD assumption note
    store = FileProjectStore(tmp_path)
    spec = store.load_use_case_snapshot(1)
    reqs = ConstraintEngine().normalize(spec).model_copy(update={"queries_per_day": None})
    cand = store.load_architecture_decision("ADR-RAG-001").selected_candidate
    est = estimate_cost_latency(cand, reqs)
    assert any("because G2 was not provided" in a for a in est.assumptions)
