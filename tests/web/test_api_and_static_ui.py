"""Tests for RF-010B: FastAPI REST API, CORS/loopback guardrails, workflow endpoints, and static Next.js UI."""

from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from ragforge.api import create_app
from ragforge.cli.app import app as cli_app
from ragforge.config import load_config

runner = CliRunner()


def test_health_cors_and_bundled_static_nextjs_ui(tmp_path: Path) -> None:
    app = create_app(tmp_path, config=load_config())
    client = TestClient(app)

    # Health check redacts secrets & confirms bundled static Next.js export
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["initialized"] is False
    assert body["static_ui_bundled"] is True
    assert body["config"]["api_host"] == "127.0.0.1"

    # Bundled Next.js static export serves cleanly at /
    root_res = client.get("/")
    assert root_res.status_code == 200
    assert "RAGForge AI" in root_res.text

    # CORS allows localhost:3000 dev origin and does NOT allow untrusted external origins
    cors_ok = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://127.0.0.1:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert cors_ok.headers.get("access-control-allow-origin") == "http://127.0.0.1:3000"

    cors_bad = client.options(
        "/api/v1/health",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert cors_bad.headers.get("access-control-allow-origin") is None


def test_full_api_workflow_discovery_gates_recommend_g4_and_blueprint_export(tmp_path: Path) -> None:
    app = create_app(tmp_path, config=load_config())
    client = TestClient(app)

    # 1. Initialize workspace
    r_init = client.post(
        "/api/v1/projects/init",
        json={
            "project_id": "WEB-01",
            "name": "Web Form Policy Assistant",
            "owner": "manoj",
            "description": "API end-to-end test",
            "engagement_mode": "greenfield",
        },
    )
    assert r_init.status_code == 200
    assert r_init.json()["project_id"] == "WEB-01"

    # 2. Brief-first offline ingestion tags answers 'assumed'
    r_brief = client.post(
        "/api/v1/discover/brief",
        json={
            "brief_text": "We need an internal assistant to answer employee HR policy questions across PDF handbooks and Confluence with strict EU data residency.",
            "actor": "manoj",
            "use_offline_fake": True,
        },
    )
    assert r_brief.status_code == 200
    assert len(r_brief.json()["accepted_proposals"]) >= 2

    # Confirm an assumed answer
    r_conf = client.post(
        "/api/v1/discover/confirm",
        json={"question_id": "A1", "actor": "manoj"},
    )
    assert r_conf.status_code == 200

    # 3. Record remaining discovery answers (including conditional B_PDF_1)
    answers: list[tuple[str, object]] = [
        ("B1", ["pdf", "confluence"]),
        ("B2", ["text", "tables"]),
        ("B3", "scheduled_batch"),
        ("B_PDF_1", ["complex_tables", "page_coordinate_citations"]),
        ("A2", ["Employee", "HR Partner"]),
        ("A3", ["What is our EU leave policy?", "How do I claim expenses?"]),
        ("A5", "rag_needed"),
        ("C1", ["factual_lookup", "exact_identifier_lookup"]),
        ("D1", True),
        ("D2", True),
        ("D3", "Zero hallucinated citations; owned by AI Lead."),
        ("E1", 2),
        ("E2", 3),
        ("E3", 3),
        ("E4", 2),
        ("E5", 2),
        ("E6", 2),
        ("E7", ["Wrong leave guidance"]),
        ("E8", False),
        ("F1", True),
        ("F2", True),
        ("F3", False),
        ("F4", "eu_only"),
        ("G1", 2600),
        ("G2", 1000),
        ("H1", "private_cloud"),
        ("H2", ["openai", "google_gemini"]),
        ("I1", 2500),
        ("I2", "moderate_3_6_engineers"),
    ]
    for qid, val in answers:
        r = client.post(
            "/api/v1/discover/answers",
            json={"question_id": qid, "value": val, "status": "confirmed", "actor": "manoj"},
        )
        assert r.status_code == 200, f"{qid} failed: {r.text}"

    # 4. Unapproved official recommend returns HTTP 409; provisional returns HTTP 200
    r_blocked = client.post(
        "/api/v1/decision/recommend",
        json={"actor": "manoj", "provisional": False},
    )
    assert r_blocked.status_code == 409
    assert r_blocked.json()["error"]["code"] == "APPROVAL_REQUIRED"

    r_prov = client.post(
        "/api/v1/decision/recommend",
        json={"actor": "manoj", "provisional": True},
    )
    assert r_prov.status_code == 200
    assert r_prov.json()["decision_trace"]["is_provisional_triage"] is True

    # 5. Resolve any open G1 follow-up questions emitted during brief ingestion, then assess risk + G1
    ov_pre = client.get("/api/v1/project").json()
    for oq in ov_pre["open_questions"]:
        if oq["status"] == "open":
            r_oq = client.post(
                f"/api/v1/gate/open-questions/{oq['question_id']}/resolve",
                json={"answer": "Confirmed in questionnaire fields F1 and H1.", "answered_by": "manoj"},
            )
            assert r_oq.status_code == 200

    r_risk = client.post(
        "/api/v1/risk/assess",
        json={"actor": "manoj", "review_owner": "infosec.lead"},
    )
    assert r_risk.status_code == 200
    assert r_risk.json()["effective_tier"] in ("R1", "R2")

    r_g1 = client.get("/api/v1/gate/g1")
    assert r_g1.status_code == 200
    assert r_g1.json()["passed"] is True

    r_g1_app = client.post(
        "/api/v1/gate/g1/approve",
        json={"actor": "manoj", "rationale": "G1 approved via FastAPI test"},
    )
    assert r_g1_app.status_code == 200

    # 6. Official Recommendation -> Unapproved Blueprint blocked (409) -> G4 Review & Approve -> Export
    r_rec = client.post(
        "/api/v1/decision/recommend",
        json={"actor": "manoj", "provisional": False},
    )
    assert r_rec.status_code == 200
    dec_id = r_rec.json()["architecture_decision"]["decision_id"]
    assert dec_id == "ADR-RAG-001"

    r_bp_blocked = client.post("/api/v1/blueprint/export", json={"actor": "manoj"})
    assert r_bp_blocked.status_code == 409
    assert r_bp_blocked.json()["error"]["code"] == "APPROVAL_REQUIRED"

    r_rev = client.post(
        f"/api/v1/decision/{dec_id}/review",
        json={"actor": "manoj", "note": "Ready for G4"},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["state"] == "under_review"

    r_app = client.post(
        f"/api/v1/decision/{dec_id}/approve",
        json={
            "actor": "manoj",
            "rationale": "Approved G4 via FastAPI test",
            "reviewer_signoffs": [],
            "conditions": [],
        },
    )
    assert r_app.status_code == 200
    assert r_app.json()["state"] == "approved"

    r_exp = client.post("/api/v1/blueprint/export", json={"actor": "manoj"})
    assert r_exp.status_code == 200
    exp_body = r_exp.json()
    assert exp_body["blueprint"]["sanitized"] is True
    assert len(exp_body["export"]["files_written"]) == 7
    assert "flowchart LR" in exp_body["blueprint"]["mermaid_diagram"]

    # Overview reflects completed blueprint
    ov = client.get("/api/v1/project").json()
    assert ov["project"]["status"] == "blueprint_approved"
    assert ov["active_blueprint"]["blueprint_id"] == exp_body["blueprint"]["blueprint_id"]


def test_cli_ui_refuses_non_loopback_host_without_flag(tmp_path: Path) -> None:
    res = runner.invoke(
        cli_app,
        ["ui", "-w", str(tmp_path), "--host", "0.0.0.0", "--no-open"],
    )
    assert res.exit_code == 1
    assert "--allow-network" in res.stderr


def _git(repo: Path, *args: str) -> None:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr or proc.stdout}"


def test_phase2_csep_execution_control_plane_api_lifecycle(tmp_path: Path) -> None:
    """RF-014: Full Phase 2 CSEP Execution Control Plane REST API lifecycle."""
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.name", "RAGForge UI Test")
    _git(tmp_path, "config", "user.email", "ui-test@ragforge.local")

    # Complete MVP 1 flow to produce an approved exported blueprint
    test_full_api_workflow_discovery_gates_recommend_g4_and_blueprint_export(tmp_path)

    client = TestClient(create_app(tmp_path, config=load_config()))

    # 1. Before compiling, execution/status cleanly reports compiled=False & kernel_available=True
    r_pre = client.get("/api/v1/execution/status")
    assert r_pre.status_code == 200
    pre = r_pre.json()
    assert pre["compiled"] is False
    assert pre["kernel_available"] is True
    assert pre["kernel"]["kernel_name"] == "specforge"

    # 2. Compile blueprint into embedded SpecForge CSEP DAG
    r_comp = client.post("/api/v1/execution/compile", json={"actor": "manoj", "force": False})
    assert r_comp.status_code == 200, r_comp.text
    comp = r_comp.json()
    assert len(comp["spec_ids"]) == 6
    assert comp["plan"]["conflicts"] == []

    # 3. Approve all compiled specs via human-owner endpoint
    r_app = client.post(
        "/api/v1/execution/approve",
        json={"spec_ids": ["all"], "actor": "manoj", "note": "Approved from Web UI test"},
    )
    assert r_app.status_code == 200, r_app.text
    assert r_app.json()["plan"]["next_spec_id"] == "SPEC-CORE-001"

    # Commit compiled governance baseline so Git tree starts clean for SpecForge prechecks
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "chore: baseline compiled CSEP plan for RF-014 API test")

    # 4. Inspect focused SpecContextPack + recommended Dec 2026 LangChain v1.x skills
    r_ctx = client.get("/api/v1/execution/specs/SPEC-CORE-001/context")
    assert r_ctx.status_code == 200, r_ctx.text
    ctx = r_ctx.json()
    assert "SPEC-CORE-001" in ctx["context_markdown"]
    assert ctx["rag_config_yaml"] is not None
    assert "langchain-v1-core-and-models" in ctx["recommended_skills"]

    # 5. Execute SPEC-CORE-001 via Antigravity adapter -> locks ExecutionContract
    r_exec = client.post(
        "/api/v1/execution/execute",
        json={
            "spec_id": "SPEC-CORE-001",
            "agent": "antigravity",
            "actor": "manoj",
            "dry_run": False,
        },
    )
    assert r_exec.status_code == 200, r_exec.text
    exec_body = r_exec.json()
    assert exec_body["status"] == "awaiting_validation"

    r_active = client.get("/api/v1/execution/status")
    assert r_active.status_code == 200
    active_scope = r_active.json()["active_scope"]
    assert active_scope is not None
    assert active_scope["spec_id"] == "SPEC-CORE-001"

    # 6. Create declared files for SPEC-CORE-001, then run independent L4/L5 verify
    for rel in active_scope["allowed_create"]:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".yaml"):
            target.write_text("schema_version: 1\n", encoding="utf-8", newline="\n")
        elif rel.startswith("tests/"):
            target.write_text(
                '"""Smoke test for RF-014 Web API execution verification."""\n\n\n'
                "def test_web_exec_smoke() -> None:\n"
                "    assert True\n",
                encoding="utf-8",
                newline="\n",
            )
        else:
            target.write_text('"""RF-014 stub module."""\n', encoding="utf-8", newline="\n")

    r_val = client.post("/api/v1/execution/verify", json={"actor": "manoj"})
    assert r_val.status_code == 200, r_val.text
    val = r_val.json()
    assert val["scope_passed"] is True
    assert val["verdict"] == "needs_review"
    assert val["new_status"] == "review-pending"

    # 7. Record L6 human acceptance -> completes SPEC-CORE-001 and unlocks SPEC-SEC-002
    r_rev = client.post(
        "/api/v1/execution/specs/SPEC-CORE-001/review",
        json={"approve": True, "reviewer": "manoj", "notes": "Verified via RF-014 Web Control Plane"},
    )
    assert r_rev.status_code == 200, r_rev.text
    rev = r_rev.json()
    assert rev["new_status"] == "completed"
    assert any(item.startswith("SPEC-SEC-002") for item in rev["auto_unlocked"])
