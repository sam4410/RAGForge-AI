"""Tests for RF-005 (Milestone M2): 1–5 risk rubric, overrides, contradictions, and G1 gate."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ragforge.cli.app import app
from ragforge.discover.service import DiscoveryService
from ragforge.domain import OpenQuestion, RiskDimensionScores
from ragforge.errors import GateViolationError
from ragforge.infrastructure.file_store import FileProjectStore
from ragforge.risk import RiskEngine, compute_provisional_tier

runner = CliRunner()


def _seed_complete_g1_project(
    tmp_path: Path,
    *,
    severity: int = 2,
    irreversibility: int = 2,
    data_sensitivity: int = 2,
    lack_of_human_oversight: int = 2,
    consequential: bool = False,
    review_owner: str | None = None,
) -> tuple[FileProjectStore, DiscoveryService]:
    store = FileProjectStore(tmp_path)
    svc = DiscoveryService(store)
    svc.init_project(
        project_id="PROJ-G1-001",
        name="Enterprise Policy Assistant",
        owner="manoj.sharma",
    )

    answers: list[tuple[str, object]] = [
        ("A1", "Answer employee HR policy questions with verifiable section citations."),
        ("A2", ["Employee", "HR Partner"]),
        ("A3", ["What is the parental leave entitlement?", "How do I submit travel expenses?"]),
        ("A5", "rag_needed"),
        ("B1", ["pdf", "confluence"]),
        ("B2", ["text", "tables"]),
        ("B3", "scheduled_batch"),
        ("B_PDF_1", ["complex_tables", "page_coordinate_citations"]),
        ("C1", ["factual_lookup", "exact_identifier_lookup"]),
        ("D1", True),
        ("D2", True),
        ("D3", "Fabricated policy clauses are unacceptable; owned by AI Lead."),
        ("E1", severity),
        ("E2", 3),
        ("E3", 3),
        ("E4", data_sensitivity),
        ("E5", irreversibility),
        ("E6", lack_of_human_oversight),
        ("E7", ["Incorrect employee benefits advice"]),
        ("E8", consequential),
        ("F1", True),
        ("F2", True),
        ("F3", False),
        ("F4", "eu_only"),
        ("G1", 2000),
        ("H1", "private_cloud"),
        ("H2", ["openai", "google_gemini"]),
        ("I2", "moderate_3_6_engineers"),
    ]
    if consequential or severity >= 4:
        answers.append(("E_CONSEQ_1", "research_only_with_expert_review"))

    for qid, val in answers:
        svc.record_answer(qid, val, actor="manoj.sharma")

    svc.assess_risk(actor="manoj.sharma", review_owner=review_owner)
    return store, svc


def test_risk_rubric_classifies_r1_to_r4_strictly_by_consequences() -> None:
    r1, _ = compute_provisional_tier(
        RiskDimensionScores(
            severity=1,
            likelihood_of_reliance=1,
            population_affected=1,
            data_sensitivity=1,
            irreversibility=1,
            lack_of_human_oversight=1,
        )
    )
    r2, _ = compute_provisional_tier(
        RiskDimensionScores(
            severity=2,
            likelihood_of_reliance=3,
            population_affected=2,
            data_sensitivity=2,
            irreversibility=2,
            lack_of_human_oversight=2,
        )
    )
    r3, _ = compute_provisional_tier(
        RiskDimensionScores(
            severity=4,
            likelihood_of_reliance=3,
            population_affected=3,
            data_sensitivity=3,
            irreversibility=3,
            lack_of_human_oversight=2,
        )
    )
    r4, _ = compute_provisional_tier(
        RiskDimensionScores(
            severity=5,
            likelihood_of_reliance=4,
            population_affected=4,
            data_sensitivity=5,
            irreversibility=5,
            lack_of_human_oversight=3,
        )
    )
    assert (r1, r2, r3, r4) == ("R1", "R2", "R3", "R4")


def test_risk_override_blocks_self_downgrade_from_high_risk() -> None:
    engine = RiskEngine()
    assessment = engine.assess(
        project_id="PROJ-CLINICAL",
        dimensions=RiskDimensionScores(
            severity=5,
            likelihood_of_reliance=4,
            population_affected=4,
            data_sensitivity=5,
            irreversibility=4,
            lack_of_human_oversight=2,
        ),
    )
    assert assessment.computed_tier == "R4"
    assert "domain_expert_reviewer" in assessment.required_reviewers

    # Self-downgrade from R4 -> R2 is blocked
    with pytest.raises(GateViolationError, match="independent reviewer sign-off"):
        engine.apply_override(
            assessment,
            to_tier="R2",
            actor="alice",
            approved_by="alice",
            rationale="Trying to self-downgrade",
        )

    # Independent reviewer sign-off succeeds while preserving computed_tier and override trail
    overridden = engine.apply_override(
        assessment,
        to_tier="R3",
        actor="alice",
        approved_by="chief.clinical.officer",
        rationale="Strictly research-only pilot with mandatory clinician review.",
    )
    assert overridden.computed_tier == "R4"
    assert overridden.effective_tier == "R3"
    assert len(overridden.overrides) == 1
    assert overridden.overrides[0].approved_by == "chief.clinical.officer"


def test_unresolved_hard_constraint_blocks_g1_even_with_high_completeness(tmp_path: Path) -> None:
    store, svc = _seed_complete_g1_project(tmp_path)
    # Mark mandatory residency hard constraint F4 as 'unknown'
    svc.record_answer("F4", None, actor="manoj.sharma", status="unknown")

    report = svc.evaluate_g1()
    assert not report.passed
    assert report.recommended_use_case_state == "blocked"
    assert report.completeness_pct_informational > 80.0  # numeric % NEVER bypasses G1!
    assert any(c.check_id == "G1-05" and not c.passed for c in report.checks)

    with pytest.raises(GateViolationError, match="G1-05"):
        svc.approve_g1(actor="manoj.sharma", rationale="Should fail")
    assert store.list_use_case_snapshots() == []


def test_high_risk_requires_review_owner_before_g1_approval(tmp_path: Path) -> None:
    _, svc = _seed_complete_g1_project(
        tmp_path, severity=5, irreversibility=5, data_sensitivity=5, consequential=True, review_owner=None
    )
    report = svc.evaluate_g1()
    assert not report.passed
    assert any(c.check_id == "G1-03" and not c.passed for c in report.checks)
    assert any("review_owner required for risk tier R4" in r for r in report.blocking_reasons)

    # Recording review_owner unblocks G1-03
    svc.assess_risk(actor="manoj.sharma", review_owner="clinical.safety.lead")
    report_after = svc.evaluate_g1()
    assert report_after.passed


def test_automatic_contradictions_block_g1_until_resolved(tmp_path: Path) -> None:
    _, svc = _seed_complete_g1_project(tmp_path)
    # Trigger latency vs multi-hop AND on-prem vs cloud-only providers
    svc.record_answer("C1", ["multi_hop_entity_reasoning"], actor="manoj.sharma")
    svc.record_answer("G1", 300, actor="manoj.sharma")
    svc.record_answer("H1", "on_premises", actor="manoj.sharma")
    svc.record_answer("H2", ["openai"], actor="manoj.sharma")

    report = svc.evaluate_g1()
    assert not report.passed
    assert report.recommended_use_case_state == "blocked"
    contra_ids = {c.contradiction_id for c in report.detected_contradictions}
    assert "CONTRA-LATENCY-MULTIHOP" in contra_ids
    assert "CONTRA-ONPREM-CLOUD-PROVIDER" in contra_ids

    # Resolve both contradictions with explicit audit rationale
    svc.resolve_contradiction(
        "CONTRA-LATENCY-MULTIHOP",
        resolution_note="Stakeholders accepted 2500ms P95 SLA for multi-hop synthesis.",
        resolved_by="manoj.sharma",
    )
    svc.resolve_contradiction(
        "CONTRA-ONPREM-CLOUD-PROVIDER",
        resolution_note="Will use self-hosted Ollama on-premises for v1 pilot.",
        resolved_by="infosec.lead",
    )
    report_after = svc.evaluate_g1()
    assert report_after.passed


def test_open_blocking_question_blocks_g1(tmp_path: Path) -> None:
    store, svc = _seed_complete_g1_project(tmp_path)
    draft = store.load_discovery_draft()
    assert draft is not None
    updated_spec = draft.specification.model_copy(
        update={
            "unresolved_questions": [
                OpenQuestion(
                    question_id="OQ-G1-01",
                    section="F",
                    prompt="Confirm SharePoint ACL sync mechanism.",
                    source_ref="questionnaire:F1",
                    blocking_gate="G1",
                    status="open",
                )
            ]
        }
    )
    store.save_discovery_draft(draft.model_copy(update={"specification": updated_spec}))

    report = svc.evaluate_g1()
    assert not report.passed
    assert any(c.check_id == "G1-07" and not c.passed for c in report.checks)


def test_g1_approval_seals_immutable_snapshot_and_supports_revision(tmp_path: Path) -> None:
    store, svc = _seed_complete_g1_project(tmp_path)

    approved_v1, snap_path = svc.approve_g1(
        actor="manoj.sharma", rationale="Discovery baseline verified and approved."
    )
    assert approved_v1.state == "approved"
    assert approved_v1.specification_version == 1
    assert approved_v1.approval is not None
    assert approved_v1.approval.snapshot_hash is not None
    assert approved_v1.approval.snapshot_hash.startswith("sha256:")
    assert Path(snap_path).exists()

    project = store.load_project()
    assert project.status == "discovery_approved"
    assert project.current_gate == "G2"
    assert "G1" in project.completed_gates
    assert project.active_use_case_version == 1

    # Reopen for v2 revision: v1 snapshot stays completely immutable
    revised_draft = svc.reopen_for_revision(
        actor="manoj.sharma", reason="Added Jira data source to scope."
    )
    assert revised_draft.specification_version == 2
    assert revised_draft.state == "draft"
    assert store.load_use_case_snapshot(1).state == "approved"

    approved_v2, _ = svc.approve_g1(
        actor="manoj.sharma", rationale="Approved updated v2 discovery baseline."
    )
    assert approved_v2.specification_version == 2
    assert store.list_use_case_snapshots() == [1, 2]


def test_cli_risk_and_g1_gate_workflow(tmp_path: Path) -> None:
    _seed_complete_g1_project(tmp_path)

    r_risk = runner.invoke(
        app, ["risk", "assess", "--actor", "manoj", "--workspace", str(tmp_path), "--json"]
    )
    assert r_risk.exit_code == 0
    assert json.loads(r_risk.stdout)["effective_tier"] == "R2"

    r_check = runner.invoke(
        app, ["gate", "check-g1", "--workspace", str(tmp_path), "--json"]
    )
    assert r_check.exit_code == 0
    assert json.loads(r_check.stdout)["passed"] is True

    r_approve = runner.invoke(
        app,
        [
            "gate",
            "approve-g1",
            "--actor",
            "manoj",
            "--rationale",
            "Approved via CLI",
            "--workspace",
            str(tmp_path),
            "--json",
        ],
    )
    assert r_approve.exit_code == 0
    payload = json.loads(r_approve.stdout)
    assert payload["state"] == "approved"
    assert payload["version"] == 1
