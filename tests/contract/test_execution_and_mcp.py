"""Contract & end-to-end tests for RF-013: Coding Agent Adapters, Stdio MCP Server & Unified CSEP Guard Hook."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner

from ragforge.blueprint import BlueprintService
from ragforge.cli.app import app
from ragforge.decision import DecisionService
from ragforge.discover.service import DiscoveryService
from ragforge.errors import GateViolationError
from ragforge.execution import ExecutionPlanningService, ExecutionRunnerService
from ragforge.governance.approvals import ArchitectureApprovalService
from ragforge.infrastructure.file_store import FileProjectStore
from ragforge.mcp import (
    FORBIDDEN_MCP_ACTIONS,
    REGISTERED_MCP_TOOLS,
    RagForgeMCPService,
    create_mcp_server,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SHARED_HOOK = REPO_ROOT / "plugins" / "shared" / "hooks" / "ragforge_guard.py"
CLAUDE_PLUGIN = REPO_ROOT / "plugins" / "claude-code"
ANTIGRAVITY_PLUGIN = REPO_ROOT / "plugins" / "antigravity"


def _git(repo: Path, *args: str) -> None:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr or proc.stdout}"


def _prepare_git_compiled_workspace(tmp_path: Path) -> tuple[FileProjectStore, Path]:
    """Initialize a real Git repo, complete G1 -> G4 -> Blueprint -> CSEP compile, and commit baseline."""
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.name", "RAGForge Test")
    _git(tmp_path, "config", "user.email", "test@ragforge.local")

    store = FileProjectStore(tmp_path)
    disc = DiscoveryService(store)
    disc.init_project(
        project_id="RF-EXEC-01",
        name="Enterprise Corpus Assistant",
        owner="manoj",
    )
    answers: dict[str, object] = {
        "B1": ["pdf", "amazon_s3", "confluence", "jira"],
        "B2": ["text", "tables"],
        "B3": "scheduled_batch",
        "B_PDF_1": ["complex_tables", "page_coordinate_citations"],
        "B_JIRA_CONF_1": ["issue_to_page_links", "cross_source_identity_acl"],
        "A1": "Answer enterprise engineering and compliance queries with grounded citations.",
        "A2": ["Employee", "Engineer"],
        "A3": ["How do I rotate KMS keys?", "What is the incident SLA?"],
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
    disc.approve_g1(actor="manoj", rationale="Approved for RF-013 tests")
    _, decision = DecisionService(store).recommend(actor="manoj")
    approvals = ArchitectureApprovalService(store)
    approvals.submit_for_review(decision.decision_id, actor="manoj")
    approvals.approve(decision.decision_id, actor="lead_architect", rationale="Approved for RF-013 tests")
    BlueprintService(store, tmp_path).export(actor="manoj")
    ExecutionPlanningService(store, tmp_path).compile_plan(actor="manoj")

    # Commit compiled governance & CSEP specs so Git tree starts clean for SpecForge prechecks
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "chore: baseline compiled RAGForge CSEP plan")
    return store, tmp_path


def _run_hook(payload: dict[str, object]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SHARED_HOOK), "--host", "claude-code"],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )


def test_unapproved_spec_refused_and_claude_code_dry_run_succeeds(tmp_path: Path) -> None:
    store, ws = _prepare_git_compiled_workspace(tmp_path)
    runner = ExecutionRunnerService(store, ws)
    planner = ExecutionPlanningService(store, ws)

    # 1. Attempting execution before human spec approval MUST be refused
    try:
        runner.execute("SPEC-CORE-001", agent="claude-code", actor="manoj", dry_run=True)
        raise AssertionError("Expected GateViolationError for unapproved spec")
    except GateViolationError as exc:
        assert "unapproved" in exc.message.lower()

    # 2. Approve SPEC-CORE-001 and commit audit update so git baseline starts clean
    planner.approve_specs(["SPEC-CORE-001"], actor="manoj")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-m", "chore: approve SPEC-CORE-001")

    # 3. Claude Code dry-run verifies all 8 prechecks, builds SHA-256 contract & argv preview, releases lock
    res = runner.execute("SPEC-CORE-001", agent="claude-code", actor="manoj", dry_run=True)
    assert res.status == "prepared_dry_run"
    assert res.adapter == "claude-code"
    assert res.contract_sha256.startswith("sha256:") and len(res.contract_sha256) == 71
    assert Path(res.context_path).exists()
    assert "RAGForge AI Addendum" in Path(res.context_path).read_text(encoding="utf-8")
    assert res.command_preview and "claude" in res.command_preview[0].lower()
    assert "langchain-v1-core-and-models" in res.recommended_skills
    assert runner.active_scope() is None


def test_antigravity_lifecycle_guard_hook_validation_and_l6_review(tmp_path: Path) -> None:
    store, ws = _prepare_git_compiled_workspace(tmp_path)
    planner = ExecutionPlanningService(store, ws)
    runner = ExecutionRunnerService(store, ws)
    mcp_svc = RagForgeMCPService(ws)

    planner.approve_specs(["all"], actor="manoj")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-m", "chore: approve all compiled specs")

    # 1. Start Antigravity execution -> creates handoff inside .ragforge/csep/.specforge/, NEVER <ws>/.specforge/
    exec_res = runner.execute("SPEC-CORE-001", agent="antigravity", actor="manoj")
    assert exec_res.status == "awaiting_validation"
    assert exec_res.run_state == "in-progress"
    assert exec_res.handoff_path is not None
    handoff_file = Path(exec_res.handoff_path)
    assert handoff_file.exists()
    assert not (ws / ".specforge").exists()

    handoff_json = json.loads(handoff_file.read_text(encoding="utf-8"))
    assert handoff_json["spec_id"] == "SPEC-CORE-001"
    assert handoff_json["next_command"] == "ragforge verify"
    assert "ragforge_validate_spec" in handoff_json["mcp_tools"]

    scope = runner.active_scope()
    assert scope is not None
    assert scope.spec_id == "SPEC-CORE-001"
    assert "src/rag_app/config.py" in scope.allowed_create

    # 2. PreToolUse Rule 4 live enforcement against active CSEP ExecutionContract
    allowed_write = _run_hook(
        {
            "cwd": str(ws),
            "tool_input": {
                "file_path": str(ws / "src" / "rag_app" / "config.py"),
                "content": "from pydantic import BaseModel\n",
            },
        }
    )
    assert allowed_write.returncode == 0, allowed_write.stderr

    out_of_scope_write = _run_hook(
        {
            "cwd": str(ws),
            "tool_input": {
                "file_path": str(ws / "src" / "rag_app" / "unrelated_secret_module.py"),
                "content": "x = 1\n",
            },
        }
    )
    assert out_of_scope_write.returncode == 2
    assert "outside the active contract scope" in out_of_scope_write.stderr

    csep_state_tamper = _run_hook(
        {
            "cwd": str(ws),
            "tool_input": {
                "file_path": str(ws / ".ragforge" / "csep" / ".specforge" / "execution" / "current-execution.json"),
                "content": "{}",
            },
        }
    )
    assert csep_state_tamper.returncode == 2
    assert "immutable" in csep_state_tamper.stderr.lower()

    # 3. Implement allowed files for SPEC-CORE-001 & submit MCP implementation report
    for rel in scope.allowed_create:
        target = ws / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".yaml"):
            target.write_text("schema_version: 1\n", encoding="utf-8", newline="\n")
        elif rel.startswith("tests/"):
            target.write_text(
                '"""Core config smoke test for RF-013 contract verification."""\n\n\n'
                "def test_core_config_smoke() -> None:\n"
                "    assert True\n",
                encoding="utf-8",
                newline="\n",
            )
        else:
            target.write_text('"""Generated stub for RF-013 contract verification."""\n', encoding="utf-8", newline="\n")

    report = mcp_svc.submit_implementation_report(
        summary="Implemented SPEC-CORE-001 config and ports strictly within active CSEP boundaries.",
        verified=["Created declared config, ports, and rag_config.yaml files"],
        by="antigravity-agent",
    )
    assert report["spec_id"] == "SPEC-CORE-001"

    # 4. Run independent L4/L5 verification via MCP service (never auto-completes without L6 human review!)
    val = mcp_svc.validate_spec()
    assert val["spec_id"] == "SPEC-CORE-001"
    assert val["scope_passed"] is True
    assert val["scope_violations"] == []
    assert val["verdict"] == "needs_review"
    assert val["new_status"] == "review-pending"
    assert Path(val["evidence_path"]).exists()
    assert Path(val["report_path"]).exists()
    assert runner.active_scope() is None

    # 5. Record L6 human acceptance -> marks SPEC-CORE-001 completed and auto-unlocks Wave 1 spec!
    reviewed = runner.review("SPEC-CORE-001", approve=True, reviewer="manoj", notes="Verified scope and config.")
    assert reviewed.new_status == "completed"
    assert any(item.startswith("SPEC-SEC-002") for item in reviewed.auto_unlocked)


def test_mcp_server_registry_enforces_human_authority_boundary(tmp_path: Path) -> None:
    _, ws = _prepare_git_compiled_workspace(tmp_path)
    server = create_mcp_server(workspace=ws)

    # Verify MCPServer registered tools cleanly & ZERO human-approval tools exist
    tool_names = set(server._tool_manager._tools.keys())
    for expected in REGISTERED_MCP_TOOLS:
        assert expected in tool_names, f"Missing MCP tool: {expected}"
    for forbidden in FORBIDDEN_MCP_ACTIONS:
        assert forbidden not in tool_names
        assert f"ragforge_{forbidden}" not in tool_names

    # Verify service methods return well-typed dicts
    svc = RagForgeMCPService(ws)
    status = svc.get_status()
    assert status["csep_compiled"] is True
    assert status["project"]["project_id"] == "RF-EXEC-01"

    nxt = svc.plan_next()
    assert "waves" in nxt and len(nxt["waves"]) >= 3

    ctx = svc.get_spec_context("SPEC-CORE-001")
    assert "SPEC-CORE-001" in ctx["context_markdown"]
    assert ctx["rag_config_yaml"] is not None
    assert "langchain-v1-core-and-models" in ctx["recommended_skills"]

    skills = svc.list_langchain_skills()
    assert len(skills["skills"]) == 5


def test_cli_execute_cancel_and_plugin_mcp_wiring(tmp_path: Path) -> None:
    store, ws = _prepare_git_compiled_workspace(tmp_path)
    ExecutionPlanningService(store, ws).approve_specs(["SPEC-CORE-001"], actor="manoj")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-m", "chore: approve SPEC-CORE-001 for CLI test")

    cli = CliRunner()
    dry = cli.invoke(
        app,
        ["execute", "SPEC-CORE-001", "--agent", "assisted", "--actor", "manoj", "--dry-run", "-w", str(ws), "--json"],
    )
    assert dry.exit_code == 0, dry.output
    payload = json.loads(dry.output)
    assert payload["status"] == "prepared_dry_run"

    # Start assisted session then cancel cleanly via CLI
    start = cli.invoke(
        app,
        ["execute", "SPEC-CORE-001", "--agent", "assisted", "--actor", "manoj", "-w", str(ws), "--json"],
    )
    assert start.exit_code == 0, start.output
    assert json.loads(start.output)["status"] == "awaiting_validation"

    cancel = cli.invoke(app, ["cancel", "--actor", "manoj", "--reason", "Testing CLI cancel", "-w", str(ws), "--json"])
    assert cancel.exit_code == 0, cancel.output
    assert "Cancelled" in json.loads(cancel.output)["message"]

    # Verify CLI --help for mcp, verify, review
    for cmd in ("mcp", "verify", "review"):
        res = cli.invoke(app, [cmd, "--help"])
        assert res.exit_code == 0, res.output

    # Verify rebuilt plugins carry MCP server wiring pointing to `ragforge mcp`
    cc_mcp = json.loads((CLAUDE_PLUGIN / ".mcp.json").read_text(encoding="utf-8"))
    assert cc_mcp["mcpServers"]["ragforge-ai"]["command"] == "ragforge"
    assert cc_mcp["mcpServers"]["ragforge-ai"]["args"][0] == "mcp"

    ag_mcp = json.loads((ANTIGRAVITY_PLUGIN / "mcp_config.json").read_text(encoding="utf-8"))
    assert ag_mcp["mcpServers"]["ragforge-ai"]["command"] == "ragforge"
    assert ag_mcp["mcpServers"]["ragforge-ai"]["args"][0] == "mcp"
