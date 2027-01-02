"""Tests for RF-015: Loop B Empirical RAG Lab, Golden Datasets, Sweeps, Promotion, G9/G10 Gates, CLI, MCP & API."""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from ragforge.api import create_app
from ragforge.blueprint import BlueprintService
from ragforge.cli.app import app as cli_app
from ragforge.config import load_config
from ragforge.decision import DecisionService
from ragforge.discover.service import DiscoveryService
from ragforge.errors import ApprovalRequiredError, GateViolationError
from ragforge.experiments import ExperimentService, RAGConfigVariant
from ragforge.governance.approvals import ArchitectureApprovalService
from ragforge.infrastructure.file_store import FileProjectStore
from ragforge.mcp import RagForgeMCPService

runner = CliRunner()


def _setup_blueprint_workspace(tmp_path: Path, *, high_risk: bool = False) -> FileProjectStore:
    store = FileProjectStore(tmp_path)
    disc = DiscoveryService(store)
    disc.init_project(
        project_id="EXP-LAB-01",
        name="Enterprise Policy Loop B Test",
        owner="manoj",
    )
    answers: dict[str, object] = {
        "B1": ["pdf", "confluence"],
        "B2": ["text", "tables"],
        "B3": "scheduled_batch",
        "B_PDF_1": ["complex_tables", "page_coordinate_citations"],
        "A1": "Answer enterprise HR and security runbook questions with strict citations.",
        "A2": ["Employee", "Engineer"],
        "A3": ["What is our EU leave policy POL-101?", "How often do KMS keys rotate in SEC-204?"],
        "A5": "rag_needed",
        "C1": ["factual_lookup", "exact_identifier_lookup"],
        "D1": True,
        "D2": True,
        "D3": "Zero hallucinated citations; owned by AI Lead.",
        "E1": 4 if high_risk else 2,
        "E2": 4 if high_risk else 3,
        "E3": 4 if high_risk else 3,
        "E4": 4 if high_risk else 2,
        "E5": 3 if high_risk else 2,
        "E6": 4 if high_risk else 2,
        "E7": ["Wrong policy quote"],
        "E8": False,
        "F1": True,
        "F2": True,
        "F3": False,
        "F4": "eu_only",
        "G1": 3000,
        "G2": 1500,
        "H1": "private_cloud",
        "H2": ["openai", "google_gemini"],
        "I1": 2500,
        "I2": "moderate_3_6_engineers",
    }
    for qid, val in answers.items():
        disc.record_answer(qid, val, actor="manoj")
    if high_risk:
        disc.record_answer(
            "E_CONSEQ_1",
            "individual_decision_support_mandatory_human_signoff",
            actor="manoj",
        )
    disc.assess_risk(actor="manoj", review_owner="infosec.lead")
    disc.approve_g1(actor="manoj", rationale="G1 approved for Loop B testing.")

    _, adr = DecisionService(store).recommend(actor="manoj")
    approvals = ArchitectureApprovalService(store)
    approvals.submit_for_review(adr.decision_id, actor="manoj")
    signoffs = ["security_reviewer", "domain_expert_reviewer"] if high_risk else []
    approvals.approve(
        adr.decision_id,
        actor="manoj",
        rationale="G4 approved for Loop B testing.",
        reviewer_signoffs=signoffs,
    )
    BlueprintService(store, tmp_path).export(actor="manoj")
    return store


def test_loop_b_requires_approved_blueprint_and_runs_deterministic_sweep_and_promotion(
    tmp_path: Path,
) -> None:
    # 1. Unexported workspace cannot run Loop B sweeps
    empty_store = FileProjectStore(tmp_path / "empty")
    DiscoveryService(empty_store).init_project(project_id="E0", name="Empty", owner="manoj")
    empty_svc = ExperimentService(empty_store, tmp_path / "empty")
    empty_svc.seed_starter_dataset(actor="manoj")
    try:
        empty_svc.run_sweep(dataset_id="GDS-001", actor="manoj")
        raise AssertionError("Expected ApprovalRequiredError without exported blueprint")
    except ApprovalRequiredError:
        pass

    # 2. Approved blueprint workspace runs full Loop B sweep, selects winner, and promotes to rag_config.yaml
    ws = tmp_path / "ready"
    store = _setup_blueprint_workspace(ws)
    svc = ExperimentService(store, ws)

    ds = svc.seed_starter_dataset(actor="manoj")
    assert ds.sha256.startswith("sha256:")
    assert len(ds.documents) == 4
    assert len(ds.cases) == 5

    exp = svc.run_sweep(dataset_id=ds.dataset_id, actor="manoj")
    assert exp.experiment_id == "EXP-001"
    assert len(exp.runs) == 3
    assert exp.recommended_winner_run_id is not None

    winner = next(r for r in exp.runs if r.run_id == exp.recommended_winner_run_id)
    assert winner.g9_report.passed is True
    assert winner.metrics.acl_leakage_rate == 0.0
    assert winner.metrics.recall_at_10 >= 0.85
    assert winner.metrics.faithfulness_groundedness >= 0.90

    # Promote winning variant -> writes versioned .ragforge/csep/rag_config.yaml
    updated, cfg_path = svc.promote_variant(exp.experiment_id, winner.run_id, actor="manoj")
    assert updated.promoted_run_id == winner.run_id
    cfg_data = yaml.safe_load(Path(cfg_path).read_text(encoding="utf-8"))
    assert cfg_data["promoted_from"]["run_id"] == winner.run_id
    assert cfg_data["chunking"]["chunk_size"] == winner.variant.chunk_size
    assert cfg_data["retrieval"]["mode"] == winner.variant.retrieval_mode
    assert cfg_data["retrieval"]["acl_pre_filter_required"] is True

    # G9 & G10 gates pass on promoted winner (no incomplete CSEP specs compiled yet)
    g9 = svc.check_gate("G9", experiment_id=exp.experiment_id, run_id=winner.run_id)
    assert g9.passed is True
    g10 = svc.check_gate(
        "G10",
        experiment_id=exp.experiment_id,
        run_id=winner.run_id,
        signoff_actor="manoj",
        signoff_rationale="Verified Loop B winner for release.",
    )
    assert g10.passed is True
    assert g10.signoff_actor == "manoj"


def test_acl_leakage_fails_g9_blocks_promotion_and_returns_cli_exit_code_2(
    tmp_path: Path,
) -> None:
    store = _setup_blueprint_workspace(tmp_path)
    svc = ExperimentService(store, tmp_path)
    svc.seed_starter_dataset(actor="manoj")

    unsafe_variant = RAGConfigVariant(
        variant_id="VAR-UNSAFE-NO-ACL",
        label="Unsafe Variant (ACL pre-filter disabled)",
        chunk_size=900,
        chunk_overlap=140,
        retrieval_mode="hybrid_rrf",
        top_k=10,
        reranker_enabled=True,
        reranker_top_n=5,
        prompt_version="v2",
        acl_pre_filter_enabled=False,
    )
    exp = svc.run_sweep(dataset_id="GDS-001", variants=[unsafe_variant], actor="manoj")
    run = exp.runs[0]
    assert run.metrics.acl_leakage_rate > 0.0
    assert run.g9_report.passed is False
    assert any("acl_leakage_rate" in f for f in run.g9_report.blocking_failures)
    assert exp.recommended_winner_run_id is None

    # Promotion MUST be blocked by G9 failure
    try:
        svc.promote_variant(exp.experiment_id, run.run_id, actor="manoj")
        raise AssertionError("Expected GateViolationError promoting G9-failing variant")
    except GateViolationError as exc:
        assert "G9" in exc.message

    # Binary CI / SpecForge bridge: `ragforge eval check --gate G9` exits with code 2 on FAIL
    fail_res = runner.invoke(
        cli_app,
        ["eval", "check", "--gate", "G9", "-w", str(tmp_path), "--json"],
    )
    assert fail_res.exit_code == 2
    assert json.loads(fail_res.output)["passed"] is False


def test_high_risk_g10_requires_explicit_human_signoff_and_promotion(tmp_path: Path) -> None:
    store = _setup_blueprint_workspace(tmp_path, high_risk=True)
    svc = ExperimentService(store, tmp_path)
    svc.seed_starter_dataset(actor="manoj")
    exp = svc.run_sweep(dataset_id="GDS-001", actor="manoj")
    assert exp.recommended_winner_run_id is not None

    # 1. Before promotion and human sign-off, G10 MUST fail
    g10_unpromoted = svc.check_gate("G10", experiment_id=exp.experiment_id)
    assert g10_unpromoted.passed is False
    assert any("promoted" in f.lower() for f in g10_unpromoted.blocking_failures)
    assert any("sign-off" in f.lower() for f in g10_unpromoted.blocking_failures)

    # 2. After promotion but without human sign-off, high-risk G10 STILL fails
    svc.promote_variant(exp.experiment_id, exp.recommended_winner_run_id, actor="manoj")
    g10_no_signoff = svc.check_gate("G10", experiment_id=exp.experiment_id)
    assert g10_no_signoff.passed is False
    assert any("sign-off" in f.lower() for f in g10_no_signoff.blocking_failures)

    # 3. With promotion + explicit human sign-off, G10 passes!
    g10_ok = svc.check_gate(
        "G10",
        experiment_id=exp.experiment_id,
        signoff_actor="chief_risk_officer",
        signoff_rationale="Reviewed golden dataset traces, ACL=0.0, and faithfulness>=0.95.",
    )
    assert g10_ok.passed is True


def test_cli_api_and_mcp_loop_b_workflow_end_to_end(tmp_path: Path) -> None:
    _setup_blueprint_workspace(tmp_path)

    # 1. CLI seed -> sweep -> promote -> eval check (exit 0)
    r_seed = runner.invoke(
        cli_app,
        ["experiment", "seed-dataset", "--actor", "manoj", "-w", str(tmp_path), "--json"],
    )
    assert r_seed.exit_code == 0, r_seed.output

    r_sweep = runner.invoke(
        cli_app,
        ["experiment", "sweep", "--dataset-id", "GDS-001", "--actor", "manoj", "-w", str(tmp_path), "--json"],
    )
    assert r_sweep.exit_code == 0, r_sweep.output
    exp_json = json.loads(r_sweep.output)
    winner_id = exp_json["recommended_winner_run_id"]
    assert winner_id is not None

    r_prom = runner.invoke(
        cli_app,
        ["experiment", "promote", exp_json["experiment_id"], winner_id, "--actor", "manoj", "-w", str(tmp_path), "--json"],
    )
    assert r_prom.exit_code == 0, r_prom.output

    r_g9 = runner.invoke(
        cli_app,
        ["eval", "check", "--gate", "G9", "-w", str(tmp_path), "--json"],
    )
    assert r_g9.exit_code == 0, r_g9.output
    assert json.loads(r_g9.output)["passed"] is True

    # 2. FastAPI Loop B REST endpoints
    client = TestClient(create_app(tmp_path, config=load_config()))
    ov = client.get("/api/v1/experiments/overview")
    assert ov.status_code == 200
    ov_body = ov.json()
    assert len(ov_body["datasets"]) == 1
    assert len(ov_body["experiments"]) == 1
    assert ov_body["rag_config_yaml"] is not None

    api_eval = client.post(
        "/api/v1/eval/check",
        json={
            "gate": "G10",
            "experiment_id": exp_json["experiment_id"],
            "signoff_actor": "manoj",
            "signoff_rationale": "Verified via Web Experiment Lab API",
        },
    )
    assert api_eval.status_code == 200
    assert api_eval.json()["passed"] is True

    # 3. MCP read-only Loop B tools
    mcp_svc = RagForgeMCPService(tmp_path)
    mcp_exps = mcp_svc.list_experiments()
    assert len(mcp_exps["experiments"]) == 1
    mcp_g9 = mcp_svc.eval_check(gate="G9")
    assert mcp_g9["passed"] is True
