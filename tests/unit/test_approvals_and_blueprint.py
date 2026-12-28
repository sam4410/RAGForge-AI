"""Tests for RF-010A: G4 approvals, change-impact analyzer, sanitized blueprint & SpecForge handoff."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from ragforge.blueprint import BlueprintService, assert_no_secrets_present, sanitize_text
from ragforge.cli.app import app
from ragforge.decision import DecisionService
from ragforge.discover.service import DiscoveryService
from ragforge.domain import SolutionBlueprint, load_json, load_yaml
from ragforge.errors import (
    ApprovalRequiredError,
    GateViolationError,
    ImmutableArtifactError,
    StateTransitionError,
)
from ragforge.governance.approvals import ArchitectureApprovalService
from ragforge.governance.impact import analyze_spec_change
from ragforge.infrastructure.file_store import FileProjectStore

runner = CliRunner()


def _bootstrap_recommended_project(
    tmp_path: Path,
    *,
    overrides: dict[str, object] | None = None,
    review_owner: str | None = "infosec.lead",
) -> tuple[FileProjectStore, DiscoveryService, DecisionService]:
    store = FileProjectStore(tmp_path)
    disc = DiscoveryService(store)
    disc.init_project(project_id="PROJ-BP-01", name="Blueprint Policy Assistant", owner="manoj")

    defaults: dict[str, object] = {
        "A1": "Answer enterprise HR policy questions with verifiable citations.",
        "A2": ["Employee", "HR Partner"],
        "A3": ["What is our parental leave policy?", "How do I submit an expense report?"],
        "A5": "rag_needed",
        "B1": ["pdf", "confluence"],
        "B2": ["text", "tables"],
        "B3": "scheduled_batch",
        "B_PDF_1": ["complex_tables", "page_coordinate_citations"],
        "C1": ["factual_lookup", "exact_identifier_lookup"],
        "D1": True,
        "D2": True,
        "D3": "Zero hallucinated citations; owned by AI Lead.",
        "E1": 2,
        "E2": 3,
        "E3": 3,
        "E4": 2,
        "E5": 2,
        "E6": 2,
        "E7": ["Incorrect leave calculation"],
        "E8": False,
        "F1": True,
        "F2": True,
        "F3": False,
        "F4": "eu_only",
        "G1": 2800,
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
        disc.record_answer(qid, defaults[qid], actor="manoj")

    disc.assess_risk(actor="manoj", review_owner=review_owner)
    disc.approve_g1(actor="manoj", rationale="G1 baseline approved.")

    dec_svc = DecisionService(store)
    dec_svc.recommend(actor="manoj")
    return store, disc, dec_svc


def test_architecture_approval_state_machine_and_immutable_revision(tmp_path: Path) -> None:
    store, _, _ = _bootstrap_recommended_project(tmp_path)
    approvals = ArchitectureApprovalService(store)

    # Illegal direct shortcut: proposed -> approved MUST raise StateTransitionError
    with pytest.raises(StateTransitionError):
        approvals.approve("ADR-RAG-001", actor="manoj", rationale="Skipping review")

    # Legal transition: proposed -> under_review -> approved
    in_review = approvals.submit_for_review("ADR-RAG-001", actor="manoj")
    assert in_review.state == "under_review"
    assert store.load_project().status == "architecture_proposed"

    approved = approvals.approve(
        "ADR-RAG-001",
        actor="manoj",
        rationale="Reviewed latency/cost bounds and Day-1 spikes.",
        conditions=["Complete PDF parsing spike before production rollout"],
    )
    assert approved.state == "approved"
    assert approved.approval is not None
    assert approved.approval.gate == "G4"
    assert approved.approval.snapshot_hash is not None
    assert approved.approval.snapshot_hash.startswith("sha256:")
    assert store.load_project().status == "architecture_approved"

    # Attempting to overwrite the immutable approved ADR v1 MUST fail
    with pytest.raises(ImmutableArtifactError):
        store.save_architecture_decision(approved)

    # Requesting revision on approved ADR creates v2 in revision_required while preserving v1
    revised = approvals.request_revision(
        "ADR-RAG-001", actor="manoj", reason="Budget target revised downward."
    )
    assert revised.artifact_version == 2
    assert revised.state == "revision_required"
    assert store.load_architecture_decision("ADR-RAG-001", version=1).state == "approved"


def test_high_risk_r3_r4_requires_reviewer_signoff_and_rejects_stale_spec(tmp_path: Path) -> None:
    store, disc, _ = _bootstrap_recommended_project(
        tmp_path,
        overrides={
            "E1": 5,
            "E4": 4,
            "E5": 4,
            "E8": True,
            "E_CONSEQ_1": "individual_decision_support_mandatory_human_signoff",
        },
        review_owner="ciso.reviewer",
    )
    approvals = ArchitectureApprovalService(store)
    approvals.submit_for_review("ADR-RAG-001", actor="manoj")

    # Missing reviewer_signoffs on R4 MUST raise GateViolationError
    with pytest.raises(GateViolationError, match="reviewer sign-off"):
        approvals.approve("ADR-RAG-001", actor="manoj", rationale="Approved alone")

    # Now reopen G1 and approve v2 -> ADR-RAG-001 (built against v1) is stale and MUST fail!
    disc.reopen_for_revision(actor="manoj", reason="Updated latency SLA")
    disc.record_answer("G1", 2200, actor="manoj")
    disc.approve_g1(actor="manoj", rationale="Approved v2 baseline")

    with pytest.raises(GateViolationError, match="Stale architecture decision"):
        approvals.approve(
            "ADR-RAG-001",
            actor="manoj",
            rationale="Trying to approve stale v1 decision",
            reviewer_signoffs=["ciso.reviewer"],
        )


def test_unapproved_blueprint_export_rejected_and_approved_export_roundtrips(tmp_path: Path) -> None:
    store, _, _ = _bootstrap_recommended_project(tmp_path)
    bp_svc = BlueprintService(store, tmp_path)

    # Unapproved ADR MUST block blueprint export
    with pytest.raises(ApprovalRequiredError):
        bp_svc.export(actor="manoj")

    approvals = ArchitectureApprovalService(store)
    approvals.submit_for_review("ADR-RAG-001", actor="manoj")
    approvals.approve("ADR-RAG-001", actor="manoj", rationale="Approved for blueprint export.")

    bp, res = bp_svc.export(actor="manoj")
    assert bp.sanitized is True
    assert bp.architecture_approval.decision == "approved"
    assert len(res.files_written) == 7
    assert store.load_project().status == "blueprint_approved"
    assert store.load_project().active_blueprint_id == bp.blueprint_id

    out_dir = Path(res.output_dir)
    # Verify canonical YAML & JSON blueprint round-trips
    bp_from_yaml = load_yaml((out_dir / "blueprint.yaml").read_text(encoding="utf-8"), SolutionBlueprint)
    bp_from_json = load_json((out_dir / "blueprint.json").read_text(encoding="utf-8"), SolutionBlueprint)
    assert bp_from_yaml.blueprint_id == bp_from_json.blueprint_id == bp.blueprint_id
    assert "flowchart LR" in (out_dir / "architecture.mmd").read_text(encoding="utf-8")
    assert "Solution Blueprint" in (out_dir / "blueprint.md").read_text(encoding="utf-8")

    # Verify SpecForge handoff bundle (ADR-006)
    handoff_dir = out_dir / "specforge-handoff"
    prd_text = (handoff_dir / "prd.md").read_text(encoding="utf-8")
    reqs_doc = yaml.safe_load((handoff_dir / "requirements.yaml").read_text(encoding="utf-8"))
    mods_doc = yaml.safe_load((handoff_dir / "modules.yaml").read_text(encoding="utf-8"))
    assert "Product Requirements Document" in prd_text
    assert reqs_doc["source"]["blueprint_id"] == bp.blueprint_id
    assert len(reqs_doc["evaluation_requirements"]) >= 6
    assert mods_doc["program"]["blueprint_id"] == bp.blueprint_id
    assert mods_doc["approvals"][0]["gate"] == "G4"
    assert len(mods_doc["modules"]) >= 4


def test_sanitizer_redacts_secrets_and_pii_across_all_exported_files(tmp_path: Path) -> None:
    leaked_openai = "sk-proj-1234567890abcdefghijklmnop"
    leaked_google = "AQ.Ab8RN6KKqxSEW0CEGYwIi18yP-pZG3oaUIszN"
    leaked_aws = "AKIAIOSFODNN7EXAMPLE"
    leaked_db = "postgresql://admin:SuperSecretPass99@db.internal:5432/hr"
    leaked_email = "alice.hr@example.com"
    leaked_ssn = "123-45-6789"

    cleaned, findings = sanitize_text(
        f"Keys: {leaked_openai} {leaked_google} {leaked_aws} {leaked_db} {leaked_email} {leaked_ssn}"
    )
    assert leaked_openai not in cleaned
    assert leaked_google not in cleaned
    assert leaked_aws not in cleaned
    assert "SuperSecretPass99" not in cleaned
    assert leaked_email not in cleaned
    assert leaked_ssn not in cleaned
    assert len(findings) == 6
    assert_no_secrets_present(cleaned)

    # Inject secrets directly into discovery objective & representative queries, then export blueprint
    store, _, _ = _bootstrap_recommended_project(
        tmp_path,
        overrides={
            "A1": f"Internal HR assistant using {leaked_db} owned by {leaked_email} key {leaked_openai}",
            "A3": [f"Check SSN {leaked_ssn} with token {leaked_google}"],
        },
    )
    approvals = ArchitectureApprovalService(store)
    approvals.submit_for_review("ADR-RAG-001", actor="manoj")
    approvals.approve("ADR-RAG-001", actor="manoj", rationale=f"Approved without {leaked_aws}")

    _, res = BlueprintService(store, tmp_path).export(actor="manoj")
    for fpath in res.files_written:
        content = Path(fpath).read_text(encoding="utf-8")
        assert_no_secrets_present(content, context=fpath)
        assert leaked_openai not in content
        assert leaked_google not in content
        assert leaked_aws not in content
        assert "SuperSecretPass99" not in content
        assert leaked_ssn not in content


def test_change_impact_analyzer_detects_breaking_changes_and_cli_e2e(tmp_path: Path) -> None:
    store, disc, _ = _bootstrap_recommended_project(tmp_path)

    # Run full CLI governance flow: review -> approve -> blueprint export
    r_rev = runner.invoke(app, ["decision", "review", "ADR-RAG-001", "-w", str(tmp_path), "--json"])
    assert r_rev.exit_code == 0, r_rev.stderr

    r_app = runner.invoke(
        app,
        [
            "decision",
            "approve",
            "ADR-RAG-001",
            "--actor",
            "manoj",
            "--rationale",
            "Approved via CLI E2E test",
            "-w",
            str(tmp_path),
            "--json",
        ],
    )
    assert r_app.exit_code == 0, r_app.stderr

    r_exp = runner.invoke(
        app,
        ["blueprint", "export", "--actor", "manoj", "-w", str(tmp_path), "--json"],
    )
    assert r_exp.exit_code == 0, r_exp.stderr
    exp_payload = json.loads(r_exp.stdout)
    assert exp_payload["blueprint"]["sanitized"] is True
    assert len(exp_payload["export"]["files_written"]) == 7

    # Reopen G1 and change a hard constraint (F4 residency) -> change-impact MUST flag breaking!
    disc.reopen_for_revision(actor="manoj", reason="Strict on-prem mandate")
    disc.record_answer("F4", "on_premises_only", actor="manoj")

    r_imp = runner.invoke(
        app,
        ["gate", "impact", "--from-version", "1", "-w", str(tmp_path), "--json"],
    )
    assert r_imp.exit_code == 0, r_imp.stderr
    imp_payload = json.loads(r_imp.stdout)
    assert imp_payload["overall_severity"] == "breaking_hard_constraint"
    assert imp_payload["requires_re_recommendation"] is True
    assert imp_payload["requires_re_approval"] is True
    assert len(imp_payload["invalidated_artifacts"]) == 3

    # Verify identical specs yield no_material_change
    v1 = store.load_use_case_snapshot(1)
    no_diff = analyze_spec_change(v1, v1)
    assert no_diff.overall_severity == "no_material_change"
    assert no_diff.requires_re_recommendation is False
