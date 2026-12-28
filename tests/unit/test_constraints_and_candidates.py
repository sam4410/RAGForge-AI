"""Tests for RF-008: constraint normalization, hard-constraint filtering, non-RAG & archetype generation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ragforge.catalog import ProviderRegistry, StrategyCatalog
from ragforge.cli.app import app
from ragforge.decision import CandidateGenerator, ConstraintEngine
from ragforge.discover.service import DiscoveryService
from ragforge.domain import ArchitectureCandidate
from ragforge.errors import ApprovalRequiredError
from ragforge.infrastructure.file_store import FileProjectStore

runner = CliRunner()


def _create_approved_project(
    tmp_path: Path,
    *,
    overrides: dict[str, object] | None = None,
    approve: bool = True,
    review_owner: str | None = "infosec.lead",
) -> tuple[FileProjectStore, DiscoveryService]:
    store = FileProjectStore(tmp_path)
    svc = DiscoveryService(store)
    svc.init_project(project_id="PROJ-DEC-01", name="Decision Test Project", owner="manoj")

    defaults: dict[str, object] = {
        "A1": "Answer enterprise questions accurately with verifiable citations.",
        "A2": ["Employee", "Engineer"],
        "A3": ["What is our leave policy?", "How do we authenticate to API v2?"],
        "A5": "rag_needed",
        "B1": ["pdf", "confluence"],
        "B2": ["text", "tables"],
        "B3": "scheduled_batch",
        "B_PDF_1": ["complex_tables", "page_coordinate_citations"],
        "C1": ["factual_lookup", "exact_identifier_lookup"],
        "D1": True,
        "D2": True,
        "D3": "No hallucinated citations; owned by AI Lead.",
        "E1": 2,
        "E2": 3,
        "E3": 3,
        "E4": 2,
        "E5": 2,
        "E6": 2,
        "E7": ["Incorrect policy citation"],
        "E8": False,
        "F1": True,
        "F2": True,
        "F3": False,
        "F4": "eu_only",
        "G1": 2500,
        "G2": 1000,
        "H1": "private_cloud",
        "H2": ["openai", "google_gemini"],
        "I1": 2000,
        "I2": "moderate_3_6_engineers",
    }
    if overrides:
        defaults.update(overrides)

    # Record B1/B2/E1/E8/F3 first so conditional follow-ups unlock cleanly
    priority_order = ["B1", "B2", "B3", "E1", "E8", "F3"]
    ordered_keys = [k for k in priority_order if k in defaults] + [
        k for k in defaults if k not in priority_order
    ]
    for qid in ordered_keys:
        svc.record_answer(qid, defaults[qid], actor="manoj")

    svc.assess_risk(actor="manoj", review_owner=review_owner)
    if approve:
        svc.approve_g1(actor="manoj", rationale="Approved for decision engine testing.")
    return store, svc


def test_constraint_engine_blocks_unapproved_spec_unless_provisional(tmp_path: Path) -> None:
    store, _ = _create_approved_project(tmp_path, approve=False)
    draft = store.load_discovery_draft()
    assert draft is not None

    engine = ConstraintEngine()
    with pytest.raises(ApprovalRequiredError):
        engine.normalize(draft.specification, allow_provisional=False)

    # Provisional triage succeeds and explicitly marks is_provisional_triage=True
    provisional_reqs = engine.normalize(draft.specification, allow_provisional=True)
    assert provisional_reqs.is_provisional_triage is True


def test_non_rag_sql_baseline_recommended_for_structured_aggregations(tmp_path: Path) -> None:
    store, _ = _create_approved_project(
        tmp_path,
        overrides={
            "A5": "non_rag_sufficient",
            "B1": ["postgresql"],
            "B2": ["structured_records"],
            "B_SQL_1": ["numerical_aggregations", "read_only_db_role_required"],
            "C1": ["numerical_aggregation", "factual_lookup"],
        },
    )
    spec = store.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs = engine.normalize(spec)
    result = CandidateGenerator(constraint_engine=engine).generate(reqs)

    assert result.non_rag_recommended is True
    viable_ids = {c.candidate_id for c in result.viable_candidates}
    assert "CAND-NONRAG-SQL" in viable_ids


def test_hard_latency_and_budget_constraints_exclude_heavy_candidates(tmp_path: Path) -> None:
    store, _ = _create_approved_project(
        tmp_path,
        overrides={
            "C1": ["factual_lookup", "multi_hop_entity_reasoning"],
            "G1": 1000,  # Tight 1000ms latency ceiling excludes Graph+Vector Multi-Hop!
            "I1": 250,   # Tight $250/mo budget ceiling also excludes Graph+Vector!
        },
    )
    spec = store.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs = engine.normalize(spec)
    result = CandidateGenerator(constraint_engine=engine).generate(reqs)

    rejected_by_id = {c.candidate_id: c for c in result.rejected_candidates}
    assert "CAND-GRAPH-VECTOR-MULTIHOP" in rejected_by_id
    rule_ids = {e.rule_id for e in rejected_by_id["CAND-GRAPH-VECTOR-MULTIHOP"].exclusions}
    assert "RULE-LATENCY-001" in rule_ids
    assert "RULE-BUDGET-001" in rule_ids
    assert rejected_by_id["CAND-GRAPH-VECTOR-MULTIHOP"].hard_constraints_passed is False


def test_on_premises_deployment_matches_local_providers_and_excludes_cloud(tmp_path: Path) -> None:
    store, _ = _create_approved_project(
        tmp_path,
        overrides={
            "F4": "on_premises_only",
            "H1": "on_premises",
            "H2": ["ollama_self_hosted"],
        },
    )
    spec = store.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs = engine.normalize(spec)
    result = CandidateGenerator(constraint_engine=engine).generate(reqs)

    assert len(result.viable_candidates) >= 2
    for cand in result.viable_candidates:
        if not cand.is_non_rag:
            assert cand.provider_recommendations["llm"] == "ollama"
            assert cand.provider_recommendations["vector_database"] in ("qdrant", "pgvector")
            assert cand.provider_recommendations["observability"] == "langfuse"


def test_incompatible_provider_or_r4_hyde_is_excluded_with_rule_id(tmp_path: Path) -> None:
    store, _ = _create_approved_project(
        tmp_path,
        overrides={
            "E1": 5,
            "E4": 5,
            "E5": 5,
            "E8": True,
            "E_CONSEQ_1": "research_only_with_expert_review",
            "F4": "on_premises_only",
            "H1": "on_premises",
            "H2": ["ollama_self_hosted"],
        },
    )
    spec = store.load_use_case_snapshot(1)
    engine = ConstraintEngine()
    reqs = engine.normalize(spec)
    catalog = StrategyCatalog.load_default()
    registry = ProviderRegistry.load_default()

    # Construct an R4 candidate attempting HyDE + cloud-only Pinecone on-premises
    bad_cand = ArchitectureCandidate(
        candidate_id="CAND-BAD-R4",
        name="Invalid R4 HyDE + Pinecone On-Prem",
        patterns_by_dimension={
            "retrieval_architecture": ["hybrid_rag"],
            "query_transformation": ["hyde"],
            "orchestration": ["sequential_chain"],
        },
        provider_recommendations={"llm": "ollama", "vector_database": "pinecone"},
    )
    evaluated, _ = engine.evaluate_candidate(bad_cand, reqs, catalog, registry)
    assert evaluated.hard_constraints_passed is False
    excluded_rules = {e.rule_id for e in evaluated.exclusions}
    assert "RULE-DEPLOY-001" in excluded_rules
    assert "RULE-RISK-001" in excluded_rules


def test_cli_decision_candidates_approved_and_provisional(tmp_path: Path) -> None:
    _create_approved_project(tmp_path, approve=False)

    # Without --provisional on unapproved draft -> exits 1 with APPROVAL_REQUIRED
    r_blocked = runner.invoke(app, ["decision", "candidates", "-w", str(tmp_path), "--json"])
    assert r_blocked.exit_code == 1
    assert "APPROVAL_REQUIRED" in r_blocked.stderr

    # With --provisional -> exits 0 watermarked is_provisional_triage=True
    r_prov = runner.invoke(
        app, ["decision", "candidates", "--provisional", "-w", str(tmp_path), "--json"]
    )
    assert r_prov.exit_code == 0
    payload = json.loads(r_prov.stdout)
    assert payload["is_provisional_triage"] is True
    assert len(payload["viable_candidates"]) >= 2
