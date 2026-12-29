"""RF-011 Canonical Enterprise Benchmarks (3 end-to-end reference scenarios)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ragforge.blueprint import BlueprintService, assert_no_secrets_present
from ragforge.decision import DecisionService
from ragforge.discover.clarification import DeterministicFakeClarificationAdapter
from ragforge.discover.service import DiscoveryService
from ragforge.domain import SolutionBlueprint, load_yaml
from ragforge.errors import GateViolationError
from ragforge.governance.approvals import ArchitectureApprovalService
from ragforge.infrastructure.file_store import FileProjectStore


def _record_ordered(disc: DiscoveryService, answers: dict[str, object], actor: str) -> None:
    priority = ["B1", "B2", "B3", "E1", "E8", "F3"]
    ordered = [k for k in priority if k in answers] + [k for k in answers if k not in priority]
    for qid in ordered:
        disc.record_answer(qid, answers[qid], actor=actor)


@pytest.mark.benchmark
def test_benchmark_1_enterprise_policy_assistant(tmp_path: Path) -> None:
    """Benchmark 1: Enterprise Policy Assistant (PDF + Confluence + Jira, EU residency, ACLs, R2)."""
    store = FileProjectStore(tmp_path)
    disc = DiscoveryService(store)
    disc.init_project(
        project_id="BENCH-POLICY-01",
        name="Enterprise Policy Assistant",
        owner="hr.lead",
        description="Internal HR & compliance policy assistant across handbooks, Confluence, and Jira.",
    )

    # Brief-first intake + confirm
    brief_res = disc.ingest_brief(
        "We need an internal assistant to answer employee HR policy questions across PDF handbooks, "
        "Confluence, and Jira with strict EU data residency.",
        adapter=DeterministicFakeClarificationAdapter(),
        actor="hr.lead",
    )
    assert len(brief_res.accepted_proposals) >= 3
    for prop in brief_res.accepted_proposals:
        disc.confirm_assumed_answer(prop.question_id, actor="hr.lead")

    # Resolve brief open questions
    draft = store.load_discovery_draft()
    assert draft is not None
    for oq in draft.specification.unresolved_questions:
        if oq.status == "open":
            disc.resolve_open_question(
                oq.question_id, answer="Answered in discovery sections F and H.", answered_by="hr.lead"
            )

    _record_ordered(
        disc,
        {
            "A2": ["Employee", "HR Business Partner", "Legal Reviewer"],
            "A3": [
                "What is our EU parental leave policy for Germany?",
                "How do I escalate an expense exception ticket POL-402?",
            ],
            "A5": "rag_needed",
            "B1": ["pdf", "confluence", "jira"],
            "B2": ["text", "tables"],
            "B3": "scheduled_batch",
            "B_PDF_1": ["complex_tables", "page_coordinate_citations"],
            "B_JIRA_CONF_1": ["issue_to_page_links", "cross_source_identity_acl"],
            "C1": ["factual_lookup", "exact_identifier_lookup", "conversational_followups"],
            "D1": True,
            "D2": True,
            "D3": "Zero fabricated policy citations; evaluated by HR Ops Lead.",
            "E1": 2,
            "E2": 3,
            "E3": 3,
            "E4": 3,
            "E5": 2,
            "E6": 2,
            "E7": ["Incorrect leave or benefits interpretation"],
            "E8": False,
            "F1": True,
            "F2": True,
            "F3": True,
            "F_REG_1": ["audit_logging_required", "trace_pii_redaction_required", "regional_llm_endpoint_required"],
            "F4": "eu_only",
            "G1": 2800,
            "G2": 1500,
            "H1": "private_cloud",
            "H2": ["openai", "google_gemini"],
            "I1": 2500,
            "I2": "moderate_3_6_engineers",
        },
        actor="hr.lead",
    )

    risk = disc.assess_risk(actor="hr.lead", review_owner="infosec.lead")
    assert risk.effective_tier == "R2"
    g1 = disc.evaluate_g1()
    assert g1.passed is True, g1.blocking_reasons
    disc.approve_g1(actor="hr.lead", rationale="Enterprise Policy baseline signed off.")

    trace, adr = DecisionService(store).recommend(actor="hr.lead")
    assert trace.non_rag_recommended is False
    assert trace.confidence == "medium"  # Data-Reality cap without observed profiling
    assert trace.recommended_candidate_id in ("CAND-ENTERPRISE-HYBRID", "CAND-FEDERATED-CRAG")
    assert any("PDF" in s for s in trace.validation_spikes)
    assert any("ACL" in s for s in trace.validation_spikes)

    approvals = ArchitectureApprovalService(store)
    approvals.submit_for_review(adr.decision_id, actor="hr.lead")
    approvals.approve(
        adr.decision_id, actor="hr.lead", rationale="Balanced Hybrid+Rerank fits EU policy workload."
    )

    bp, export_res = BlueprintService(store, tmp_path).export(actor="hr.lead")
    assert len(export_res.files_written) == 7
    assert bp.sanitized is True
    for fpath in export_res.files_written:
        assert_no_secrets_present(Path(fpath).read_text(encoding="utf-8"), context=fpath)

    # Verify SpecForge handoff artifacts parse cleanly
    mods = yaml.safe_load((Path(export_res.output_dir) / "specforge-handoff" / "modules.yaml").read_text(encoding="utf-8"))
    assert mods["program"]["project_id"] == "BENCH-POLICY-01"
    assert mods["approvals"][0]["gate"] == "G4"


@pytest.mark.benchmark
def test_benchmark_2_healthcare_research_intelligence(tmp_path: Path) -> None:
    """Benchmark 2: Healthcare Research Intelligence (R4 Critical, scanned PDFs + multi-hop, on-prem)."""
    store = FileProjectStore(tmp_path)
    disc = DiscoveryService(store)
    disc.init_project(
        project_id="BENCH-HEALTH-02",
        name="Healthcare Research Intelligence",
        owner="clinical.director",
        description="Clinical literature & trial evidence synthesis with strict on-prem privacy and expert sign-off.",
    )

    _record_ordered(
        disc,
        {
            "A1": "Synthesize peer-reviewed oncology literature and trial protocols for clinical researchers.",
            "A2": ["Clinical Researcher", "Medical Safety Officer"],
            "A3": [
                "Which Phase III trials link biomarker BRCA1 mutations with adverse cardiac events?",
                "Compare dosing exclusion criteria across Protocol-A and Protocol-B.",
            ],
            "A5": "rag_needed",
            "B1": ["pdf", "scans", "postgresql"],
            "B2": ["text", "scanned_pdf", "tables", "structured_records"],
            "B3": "scheduled_batch",
            "B_PDF_1": ["ocr_required", "complex_tables", "page_coordinate_citations"],
            "B_SQL_1": ["exact_record_lookup", "read_only_db_role_required"],
            "C1": ["multi_hop_entity_reasoning", "multi_document_synthesis", "comparison"],
            "D1": True,
            "D2": True,
            "D3": "Mandatory verifiable DOI/page citation and zero autonomous clinical advice.",
            "E1": 5,
            "E2": 4,
            "E3": 4,
            "E4": 5,
            "E5": 5,
            "E6": 3,
            "E7": ["Misinterpreted contraindication or drug-interaction evidence"],
            "E8": True,
            "E_CONSEQ_1": "research_only_with_expert_review",
            "F1": True,
            "F2": True,
            "F3": True,
            "F_REG_1": ["audit_logging_required", "trace_pii_redaction_required", "prompt_injection_testing_mandatory"],
            "F4": "on_premises_only",
            "G1": 5000,
            "G2": 400,
            "H1": "on_premises",
            "H2": ["ollama_self_hosted"],
            "I1": 4500,
            "I2": "dedicated_platform_team",
        },
        actor="clinical.director",
    )

    risk = disc.assess_risk(actor="clinical.director", review_owner="ciso.and.medical.board")
    assert risk.effective_tier == "R4"

    # Self-downgrade from R4 MUST be rejected
    with pytest.raises(GateViolationError):
        disc.override_risk(
            to_tier="R2",
            actor="clinical.director",
            approved_by="clinical.director",
            rationale="Trying to self-downgrade",
        )

    assert disc.evaluate_g1().passed is True
    disc.approve_g1(actor="clinical.director", rationale="R4 discovery verified by clinical board.")

    trace, adr = DecisionService(store).recommend(actor="clinical.director")
    # Every viable RAG candidate MUST respect on-prem ollama + langfuse + document_intelligence_rag
    for cand in trace.viable_candidates:
        if not cand.is_non_rag:
            assert cand.provider_recommendations["llm"] == "ollama"
            assert cand.provider_recommendations["observability"] == "langfuse"
            assert "document_intelligence_rag" in cand.patterns_by_dimension.get("knowledge_modality", [])

    approvals = ArchitectureApprovalService(store)
    approvals.submit_for_review(adr.decision_id, actor="clinical.director")

    # R4 approval WITHOUT independent reviewer sign-off MUST fail
    with pytest.raises(GateViolationError, match="reviewer sign-off"):
        approvals.approve(adr.decision_id, actor="clinical.director", rationale="Solo approval")

    approvals.approve(
        adr.decision_id,
        actor="clinical.director",
        rationale="Approved for on-prem research pilot with mandatory human expert sign-off.",
        reviewer_signoffs=["ciso.reviewer", "medical.safety.officer"],
    )

    bp, export_res = BlueprintService(store, tmp_path).export(actor="clinical.director")
    assert bp.evaluation_plan.human_review_required is True
    assert any(t.metric_name == "faithfulness_groundedness" and t.threshold == 0.95 for t in bp.evaluation_plan.thresholds)
    assert len(export_res.files_written) == 7


@pytest.mark.benchmark
def test_benchmark_3_technical_documentation_intelligence(tmp_path: Path) -> None:
    """Benchmark 3: Technical Documentation Intelligence (GitHub code + Confluence, lean team, tight SLA/budget)."""
    store = FileProjectStore(tmp_path)
    disc = DiscoveryService(store)
    disc.init_project(
        project_id="BENCH-TECHDOC-03",
        name="Technical Documentation Intelligence",
        owner="staff.eng",
        description="Developer assistant across GitHub repositories, RFCs, and API reference docs.",
    )

    _record_ordered(
        disc,
        {
            "A1": "Help engineers query internal SDK APIs, error codes, and architecture RFCs rapidly.",
            "A2": ["Backend Engineer", "SRE"],
            "A3": [
                "How does retry backoff work in payment-sdk ErrorCode ERR_429_RATE?",
                "Where is the idempotency key validated in checkout-service?",
            ],
            "A5": "rag_needed",
            "B1": ["github", "confluence"],
            "B2": ["text", "code"],
            "B3": "incremental",
            "B_CODE_1": ["symbol_aware_chunking", "branch_and_version_awareness", "repo_permission_enforcement"],
            "C1": ["factual_lookup", "exact_identifier_lookup", "conversational_followups"],
            "D1": True,
            "D2": True,
            "D3": "Citations must link to exact file path & commit SHA.",
            "E1": 2,
            "E2": 2,
            "E3": 2,
            "E4": 2,
            "E5": 1,
            "E6": 2,
            "E7": ["Outdated SDK usage snippet causing CI failure"],
            "E8": False,
            "F1": True,
            "F2": False,
            "F3": False,
            "F4": "us_only",
            "G1": 1600,
            "G2": 1200,
            "H1": "cloud_managed",
            "H2": ["openai", "google_gemini"],
            "I1": 650,
            "I2": "lean_1_2_engineers",
        },
        actor="staff.eng",
    )

    risk = disc.assess_risk(actor="staff.eng")
    assert risk.effective_tier in ("R1", "R2")
    assert disc.evaluate_g1().passed is True
    disc.approve_g1(actor="staff.eng", rationale="Tech docs baseline approved.")

    trace, adr = DecisionService(store).recommend(actor="staff.eng")
    winner = adr.selected_candidate
    assert "code_rag" in winner.patterns_by_dimension.get("knowledge_modality", [])
    assert winner.candidate_id in ("CAND-ENTERPRISE-HYBRID", "CAND-BASELINE-VECTOR")

    approvals = ArchitectureApprovalService(store)
    approvals.submit_for_review(adr.decision_id, actor="staff.eng")
    approvals.approve(adr.decision_id, actor="staff.eng", rationale="Lean, fast code-aware RAG approved.")

    bp, export_res = BlueprintService(store, tmp_path).export(actor="staff.eng")
    loaded = load_yaml((Path(export_res.output_dir) / "blueprint.yaml").read_text(encoding="utf-8"), SolutionBlueprint)
    assert loaded.blueprint_id == bp.blueprint_id
    assert "flowchart LR" in loaded.mermaid_diagram
