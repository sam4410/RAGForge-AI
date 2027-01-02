"""Contract tests for RF-012 (ADR-007): Embedded SpecForge v1.10.1+ CSEP kernel & RAG specs compiler."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from ragforge.blueprint import BlueprintService
from ragforge.cli.app import app
from ragforge.decision import DecisionService
from ragforge.discover.service import DiscoveryService
from ragforge.errors import ApprovalRequiredError
from ragforge.execution import ExecutionPlanningService, SpecForgeKernelAdapter
from ragforge.governance.approvals import ArchitectureApprovalService
from ragforge.infrastructure.file_store import FileProjectStore

REPO_ROOT = Path(__file__).resolve().parents[2]
runner = CliRunner()


def _create_exported_blueprint_workspace(tmp_path: Path) -> FileProjectStore:
    store = FileProjectStore(tmp_path)
    disc = DiscoveryService(store)
    disc.init_project(
        project_id="CSEP-01",
        name="Enterprise Multi-Source Policy RAG",
        owner="manoj",
    )
    answers: dict[str, object] = {
        "B1": ["pdf", "amazon_s3", "confluence", "jira"],
        "B2": ["text", "tables"],
        "B3": "scheduled_batch",
        "B_PDF_1": ["complex_tables", "page_coordinate_citations"],
        "B_JIRA_CONF_1": ["issue_to_page_links", "cross_source_identity_acl"],
        "A1": "Answer enterprise HR and engineering policy questions across S3 PDFs, Confluence, and Jira.",
        "A2": ["Employee", "Engineer"],
        "A3": ["What is our EU leave policy?", "How do I escalate ticket POL-101?"],
        "A5": "rag_needed",
        "C1": ["factual_lookup", "exact_identifier_lookup", "conversational_followups"],
        "D1": True,
        "D2": True,
        "D3": "Zero hallucinated citations; owned by AI Lead.",
        "E1": 2,
        "E2": 3,
        "E3": 3,
        "E4": 2,
        "E5": 2,
        "E6": 2,
        "E7": ["Incorrect policy quote"],
        "E8": False,
        "F1": True,
        "F2": True,
        "F3": False,
        "F4": "eu_only",
        "G1": 2800,
        "G2": 1500,
        "H1": "private_cloud",
        "H2": ["openai", "google_gemini"],
        "I1": 2500,
        "I2": "moderate_3_6_engineers",
    }
    for qid, val in answers.items():
        disc.record_answer(qid, val, actor="manoj")
    disc.assess_risk(actor="manoj", review_owner="infosec.lead")
    disc.approve_g1(actor="manoj", rationale="G1 approved for CSEP compilation.")

    _, adr = DecisionService(store).recommend(actor="manoj")
    approvals = ArchitectureApprovalService(store)
    approvals.submit_for_review(adr.decision_id, actor="manoj")
    approvals.approve(adr.decision_id, actor="manoj", rationale="G4 approved for CSEP compilation.")
    BlueprintService(store, tmp_path).export(actor="manoj")
    return store


def test_specforge_imports_are_isolated_strictly_to_adapter() -> None:
    """ADR-007 isolation guard: ONLY `specforge_adapter.py` may import `specforge`."""
    src_root = REPO_ROOT / "src" / "ragforge"
    allowed = (src_root / "execution" / "specforge_adapter.py").resolve()
    import_re = re.compile(r"^\s*(?:from|import)\s+specforge\b", re.M)

    violations: list[str] = []
    for py_file in src_root.rglob("*.py"):
        if py_file.resolve() == allowed:
            continue
        text = py_file.read_text(encoding="utf-8")
        if import_re.search(text):
            violations.append(str(py_file.relative_to(REPO_ROOT)))
    assert violations == [], f"Unauthorized specforge imports outside adapter: {violations}"


def test_specforge_kernel_version_meets_v1_10_1_floor(tmp_path: Path) -> None:
    adapter = SpecForgeKernelAdapter()
    info = adapter.kernel_info(tmp_path / ".ragforge" / "csep")
    assert info.available is True
    assert info.kernel_name == "specforge"
    parts = tuple(int(p) for p in info.kernel_version.split(".")[:3])
    assert parts >= (1, 10, 1), f"Expected specforge >= 1.10.1, got {info.kernel_version}"


def test_compile_plan_requires_exported_approved_blueprint(tmp_path: Path) -> None:
    store = FileProjectStore(tmp_path)
    disc = DiscoveryService(store)
    disc.init_project(project_id="UNREADY", name="Unready Project", owner="manoj")
    with pytest.raises(ApprovalRequiredError):
        ExecutionPlanningService(store, tmp_path).compile_plan(actor="manoj")


def test_compile_validate_dag_waves_streaming_connectors_and_approval_flow(tmp_path: Path) -> None:
    store = _create_exported_blueprint_workspace(tmp_path)
    svc = ExecutionPlanningService(store, tmp_path)

    compiled = svc.compile_plan(actor="manoj")
    assert compiled.kernel_name == "specforge"
    assert compiled.validation.passed is True, compiled.validation.blockers
    assert compiled.validation.blockers == []
    assert len(compiled.spec_ids) == 6
    assert compiled.plan.conflicts == []
    assert compiled.spec_ids[0] == "SPEC-CORE-001"
    assert compiled.spec_ids[-1] == "SPEC-EVAL-006"

    # Verify streaming multi-source connector instructions & parameterized rag_config.yaml
    rag_cfg = yaml.safe_load(Path(compiled.rag_config_path).read_text(encoding="utf-8"))
    assert rag_cfg["ingestion"]["streaming_lazy_load"] is True
    assert rag_cfg["ingestion"]["incremental_watermarking"] is True
    assert set(rag_cfg["ingestion"]["connectors"]) >= {"pdf", "amazon_s3", "confluence", "jira"}

    csep_ws = Path(compiled.csep_root)
    ing_spec = (csep_ws / "specifications/phase-01-ingestion/003-streaming-ingestion-connectors.md").read_text(
        encoding="utf-8"
    )
    assert ".lazy_load()" in ing_spec
    assert "amazon_s3" in ing_spec.lower()
    assert "confluence" in ing_spec.lower()

    # Before approval, no spec is ready
    assert svc.next_ready() is None

    # Approve all compiled specs -> SPEC-CORE-001 becomes ready, downstream specs remain blocked by DAG!
    transitions = svc.approve_specs(["all"], actor="manoj", note="Approved all compiled RAG specs.")
    assert any("SPEC-CORE-001" in t for t in transitions)
    assert svc.next_ready() == "SPEC-CORE-001"

    live_status = svc.status()
    status_by_id = {t.spec_id: t.status for t in live_status.tasks}
    assert status_by_id["SPEC-CORE-001"] == "ready"
    assert status_by_id["SPEC-SEC-002"] == "blocked"
    assert status_by_id["SPEC-EVAL-006"] == "blocked"


def test_cli_plan_compile_status_approve_and_next(tmp_path: Path) -> None:
    _create_exported_blueprint_workspace(tmp_path)

    r_comp = runner.invoke(app, ["plan", "compile", "--actor", "manoj", "-w", str(tmp_path), "--json"])
    assert r_comp.exit_code == 0, r_comp.stderr
    comp_data = json.loads(r_comp.stdout)
    assert comp_data["validation"]["passed"] is True
    assert len(comp_data["spec_ids"]) == 6

    r_stat = runner.invoke(app, ["plan", "status", "-w", str(tmp_path), "--json"])
    assert r_stat.exit_code == 0, r_stat.stderr
    assert json.loads(r_stat.stdout)["total_specs"] == 6

    r_app = runner.invoke(
        app, ["plan", "approve", "all", "--actor", "manoj", "-w", str(tmp_path), "--json"]
    )
    assert r_app.exit_code == 0, r_app.stderr

    r_nxt = runner.invoke(app, ["plan", "next", "-w", str(tmp_path), "--json"])
    assert r_nxt.exit_code == 0, r_nxt.stderr
    assert json.loads(r_nxt.stdout)["next_spec_id"] == "SPEC-CORE-001"
