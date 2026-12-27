"""Tests for RF-004: 9-section adaptive questionnaire, conditional branches, FileStore, and CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ragforge.cli.app import app
from ragforge.discover.questionnaire import (
    AnswerRecord,
    QuestionnaireEngine,
    evaluate_visibility_predicate,
)
from ragforge.discover.service import DiscoveryService
from ragforge.domain import DataSource, ProvenanceRecord, UseCaseSpecification
from ragforge.errors import (
    ConcurrencyConflictError,
    ImmutableArtifactError,
    SchemaValidationError,
)
from ragforge.infrastructure.file_store import FileProjectStore

runner = CliRunner()


def _ans(qid: str, value: object, status: str = "confirmed") -> AnswerRecord:
    return AnswerRecord(
        question_id=qid,
        value=value,
        status=status,  # type: ignore[arg-type]
        provenance=ProvenanceRecord(
            category="user_declared",
            source=f"test:{qid}",
            confidence="high",
        ),
    )


def test_default_questionnaire_covers_all_nine_sections() -> None:
    engine = QuestionnaireEngine.load_default()
    sections = {q.section for q in engine.all_questions}
    assert sections == {"A", "B", "C", "D", "E", "F", "G", "H", "I"}

    # Progressive disclosure: core_only is a strict subset of visible baseline questions
    baseline_all = engine.visible_questions({})
    baseline_core = engine.visible_questions({}, core_only=True)
    assert 0 < len(baseline_core) < len(baseline_all)

    # Conditional questions stay hidden until triggered
    baseline_ids = {q.question_id for q in baseline_all}
    for conditional_id in (
        "B_PDF_1",
        "B_JIRA_CONF_1",
        "B_SQL_1",
        "B_CODE_1",
        "B_MULTI_1",
        "E_CONSEQ_1",
        "F_REG_1",
    ):
        assert conditional_id not in baseline_ids


def test_all_seven_conditional_question_branches() -> None:
    engine = QuestionnaireEngine.load_default()

    # 1. PDF / scans -> B_PDF_1
    pdf_ids = {q.question_id for q in engine.visible_questions({"B1": _ans("B1", ["pdf"])})}
    assert "B_PDF_1" in pdf_ids
    assert "B_SQL_1" not in pdf_ids

    # 2. Jira + Confluence (requires BOTH) -> B_JIRA_CONF_1
    jira_only = {q.question_id for q in engine.visible_questions({"B1": _ans("B1", ["jira"])})}
    assert "B_JIRA_CONF_1" not in jira_only
    jira_conf = {
        q.question_id
        for q in engine.visible_questions({"B1": _ans("B1", ["jira", "confluence"])})
    }
    assert "B_JIRA_CONF_1" in jira_conf

    # 3. SQL / NoSQL -> B_SQL_1
    sql_ids = {q.question_id for q in engine.visible_questions({"B1": _ans("B1", ["postgresql"])})}
    assert "B_SQL_1" in sql_ids

    # 4. Healthcare / consequential (E8=True OR E1 >= 4) -> E_CONSEQ_1
    e8_ids = {q.question_id for q in engine.visible_questions({"E8": _ans("E8", True)})}
    assert "E_CONSEQ_1" in e8_ids
    e1_high_ids = {q.question_id for q in engine.visible_questions({"E1": _ans("E1", 4)})}
    assert "E_CONSEQ_1" in e1_high_ids
    e1_low_ids = {q.question_id for q in engine.visible_questions({"E1": _ans("E1", 2)})}
    assert "E_CONSEQ_1" not in e1_low_ids

    # 5. Code repositories -> B_CODE_1
    code_ids = {q.question_id for q in engine.visible_questions({"B1": _ans("B1", ["github"])})}
    assert "B_CODE_1" in code_ids

    # 6. Multimodal (images/audio/video OR B2 charts) -> B_MULTI_1
    multi_ids = {q.question_id for q in engine.visible_questions({"B2": _ans("B2", ["charts"])})}
    assert "B_MULTI_1" in multi_ids

    # 7. High freshness OR regulated data -> F_REG_1
    rt_ids = {q.question_id for q in engine.visible_questions({"B3": _ans("B3", "real_time")})}
    assert "F_REG_1" in rt_ids
    pii_ids = {q.question_id for q in engine.visible_questions({"F3": _ans("F3", True)})}
    assert "F_REG_1" in pii_ids


def test_unknown_and_not_applicable_handling_and_validation() -> None:
    engine = QuestionnaireEngine.load_default()

    # Unknown permitted on G1 (latency), forbidden on A1 (business objective)
    assert engine.validate_answer("G1", None, status="unknown") is None
    with pytest.raises(SchemaValidationError, match="does not permit status='unknown'"):
        engine.validate_answer("A1", None, status="unknown")

    # Not-applicable permitted on I1 (budget), forbidden on F1 (ACL)
    assert engine.validate_answer("I1", None, status="not_applicable") is None
    with pytest.raises(SchemaValidationError, match="does not permit status='not_applicable'"):
        engine.validate_answer("F1", None, status="not_applicable")

    # Unknown answer never triggers conditional branch
    assert not evaluate_visibility_predicate(
        "F3 equals true", {"F3": _ans("F3", True, status="unknown")}
    )

    # Scale 1..5 rejects out-of-range or boolean
    assert engine.validate_answer("E1", 5) == 5
    with pytest.raises(SchemaValidationError):
        engine.validate_answer("E1", 6)
    with pytest.raises(SchemaValidationError):
        engine.validate_answer("E1", True)

    # Invalid multi_select item rejected
    with pytest.raises(SchemaValidationError, match="allowed_values"):
        engine.validate_answer("B1", ["pdf", "invalid_source"])


def test_save_resume_concurrency_immutability_and_audit_log(tmp_path: Path) -> None:
    store = FileProjectStore(tmp_path)
    service = DiscoveryService(store)

    project = service.init_project(
        project_id="PROJ-HR-001",
        name="Enterprise HR Policy Assistant",
        owner="manoj.sharma",
        engagement_mode="greenfield",
    )
    assert project.revision_etag == "rev-1"
    assert project.status == "discovery_in_progress"

    # Record answers unlocking PDF and Jira+Confluence branches
    res1 = service.record_answer(
        "A1",
        "Answer employee HR policy questions with verifiable citations.",
        actor="manoj.sharma",
        expected_etag=project.revision_etag,
    )
    assert res1.revision_etag == "rev-2"

    res2 = service.record_answer(
        "B1",
        ["pdf", "jira", "confluence"],
        actor="manoj.sharma",
        expected_etag=res1.revision_etag,
    )
    assert "B_PDF_1" in res2.newly_unlocked_question_ids
    assert "B_JIRA_CONF_1" in res2.newly_unlocked_question_ids

    # Stale ETag write raises ConcurrencyConflictError
    with pytest.raises(ConcurrencyConflictError):
        service.record_answer(
            "D1",
            True,
            actor="other.user",
            expected_etag="rev-1",
        )

    # Add structured data source and assign section owner
    spec = service.add_data_source(
        DataSource(
            source_id="SRC-HR-PDF",
            name="Global HR Handbooks",
            category="pdf",
            modalities=["text", "tables"],
            acl_enforced=True,
            residency="EU",
        ),
        actor="manoj.sharma",
    )
    assert len(spec.source_inventory) == 1
    owners = service.assign_section_owner("F", "infosec.lead", actor="manoj.sharma")
    assert owners["F"] == "infosec.lead"

    # Resume from a brand-new DiscoveryService instance (simulating new session)
    resumed = DiscoveryService(FileProjectStore(tmp_path)).resume_summary()
    assert resumed.project_id == "PROJ-HR-001"
    assert resumed.confirmed_question_ids == ["A1", "B1"]
    assert "A1" not in {q.question_id for q in resumed.next_visible_questions}
    assert resumed.section_owners == {"F": "infosec.lead"}
    assert "never satisfies gate G1" in resumed.progress.note

    # Immutable snapshot refuses overwrite
    snap_spec = UseCaseSpecification(
        project_id="PROJ-HR-001",
        specification_id="UCS-PROJ-HR-001",
        specification_version=1,
        owner="manoj.sharma",
    )
    store.save_use_case_snapshot(snap_spec)
    assert store.list_use_case_snapshots() == [1]
    assert store.load_use_case_snapshot(1).specification_id == "UCS-PROJ-HR-001"
    with pytest.raises(ImmutableArtifactError):
        store.save_use_case_snapshot(snap_spec)

    # Audit log records chronological append-only events
    events = store.read_audit_events()
    actions = [e.action for e in events]
    assert actions == [
        "project_initialized",
        "answer_recorded",
        "answer_recorded",
        "data_source_recorded",
        "section_owner_assigned",
    ]


def test_cli_init_and_discover_workflow(tmp_path: Path) -> None:
    r_init = runner.invoke(
        app,
        [
            "init",
            "--project-id",
            "PROJ-CLI-01",
            "--name",
            "CLI Test RAG",
            "--owner",
            "manoj",
            "--workspace",
            str(tmp_path),
            "--json",
        ],
    )
    assert r_init.exit_code == 0
    assert json.loads(r_init.stdout)["project_id"] == "PROJ-CLI-01"

    r_ans = runner.invoke(
        app,
        [
            "discover",
            "answer",
            "B1",
            "--value-json",
            '["pdf", "github"]',
            "--actor",
            "manoj",
            "--workspace",
            str(tmp_path),
            "--json",
        ],
    )
    assert r_ans.exit_code == 0
    ans_payload = json.loads(r_ans.stdout)
    assert "B_PDF_1" in ans_payload["newly_unlocked_question_ids"]
    assert "B_CODE_1" in ans_payload["newly_unlocked_question_ids"]

    r_q = runner.invoke(
        app,
        [
            "discover",
            "questions",
            "--section",
            "B",
            "--unanswered-only",
            "--workspace",
            str(tmp_path),
            "--json",
        ],
    )
    assert r_q.exit_code == 0
    q_ids = {q["question_id"] for q in json.loads(r_q.stdout)}
    assert "B1" not in q_ids
    assert "B_PDF_1" in q_ids
    assert "B_CODE_1" in q_ids

    r_resume = runner.invoke(
        app,
        ["discover", "resume", "--workspace", str(tmp_path), "--json"],
    )
    assert r_resume.exit_code == 0
    resume_payload = json.loads(r_resume.stdout)
    assert resume_payload["confirmed_question_ids"] == ["B1"]
