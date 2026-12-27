"""Deterministic contradiction detector and G1-01..G1-08 completeness gate (RF-005 / DISC-001G)."""

from __future__ import annotations

import hashlib
from typing import Any

from pydantic import Field

from ragforge.discover.questionnaire import AnswerRecord, QuestionnaireEngine
from ragforge.domain import (
    ContradictionRecord,
    RAGForgeModel,
    UseCaseSpecification,
    UseCaseState,
    dump_json,
)

_MANDATORY_HARD_CONSTRAINT_QIDS = ("F1", "F2", "F3", "F4", "H1", "H2")
_EXTERNAL_CLOUD_ONLY_PROVIDERS = frozenset({"openai", "google_gemini", "anthropic"})


class G1GateCheck(RAGForgeModel):
    """Single deterministic check result for criteria G1-01 through G1-08 (Sec 3.2.7)."""

    check_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    passed: bool
    severity: str = "blocking"
    details: str = Field(min_length=1)


class G1GateReport(RAGForgeModel):
    """Complete machine-checkable and human-reviewable G1 gate evaluation report."""

    passed: bool
    recommended_use_case_state: UseCaseState
    checks: list[G1GateCheck] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    detected_contradictions: list[ContradictionRecord] = Field(default_factory=list)
    completeness_pct_informational: float = Field(ge=0.0, le=100.0)


def _confirmed_value(answers: dict[str, AnswerRecord], qid: str) -> Any:
    rec = answers.get(qid)
    if rec is None or rec.status not in ("confirmed", "assumed"):
        return None
    return rec.value


def detect_contradictions(
    answers: dict[str, AnswerRecord],
    spec: UseCaseSpecification,
) -> list[ContradictionRecord]:
    """Detect material requirement contradictions while preserving already-resolved records."""
    existing_by_id = {c.contradiction_id: c for c in spec.contradictions}
    detected: list[ContradictionRecord] = []

    def _add_or_preserve(candidate: ContradictionRecord) -> None:
        existing = existing_by_id.get(candidate.contradiction_id)
        if existing is not None and existing.resolved:
            detected.append(existing)
        else:
            detected.append(candidate)

    # 1. Sub-800ms P95 latency vs multi-hop / multi-document synthesis
    latency = _confirmed_value(answers, "G1")
    query_tax = _confirmed_value(answers, "C1")
    if (
        isinstance(latency, (int, float))
        and float(latency) < 800.0
        and isinstance(query_tax, list)
        and (
            "multi_hop_entity_reasoning" in query_tax
            or "multi_document_synthesis" in query_tax
        )
    ):
        _add_or_preserve(
            ContradictionRecord(
                contradiction_id="CONTRA-LATENCY-MULTIHOP",
                fields=["G1.p95_latency_ms", "C1.query_taxonomy"],
                description=(
                    f"Target P95 latency ({latency}ms) conflicts with multi-hop/multi-document "
                    "synthesis requirements; relax latency SLA or narrow query scope."
                ),
                severity="blocking",
            )
        )

    # 2. On-premises-only deployment/residency vs external cloud-only LLM providers
    topology = _confirmed_value(answers, "H1")
    residency = _confirmed_value(answers, "F4")
    providers = _confirmed_value(answers, "H2")
    if (
        (topology == "on_premises" or residency == "on_premises_only")
        and isinstance(providers, list)
        and providers
        and "ollama_self_hosted" not in providers
        and set(providers).issubset(_EXTERNAL_CLOUD_ONLY_PROVIDERS)
    ):
        _add_or_preserve(
            ContradictionRecord(
                contradiction_id="CONTRA-ONPREM-CLOUD-PROVIDER",
                fields=["H1.deployment_topology", "F4.data_residency", "H2.permitted_providers"],
                description=(
                    "On-premises deployment/residency conflicts with permitted providers "
                    f"({providers}) that require external cloud APIs."
                ),
                severity="blocking",
            )
        )

    # 3. High-consequence / severity >= 4 with zero human oversight (E6 == 5)
    conseq_flag = _confirmed_value(answers, "E8")
    severity = _confirmed_value(answers, "E1")
    lack_oversight = _confirmed_value(answers, "E6")
    oversight_policy = _confirmed_value(answers, "E_CONSEQ_1")
    if (
        (conseq_flag is True or (isinstance(severity, int) and severity >= 4))
        and lack_oversight == 5
        and oversight_policy != "prohibited_autonomous_advice"
    ):
        _add_or_preserve(
            ContradictionRecord(
                contradiction_id="CONTRA-CONSEQ-NO-OVERSIGHT",
                fields=["E1.risk_severity", "E6.risk_lack_of_human_oversight", "E8.consequential"],
                description=(
                    "High-consequence use case cannot operate with zero human oversight (E6=5) "
                    "without explicit prohibition of autonomous advice and reviewer sign-off."
                ),
                severity="blocking",
            )
        )

    # 4. Unrealistic budget ceiling (< $100/mo) for high query volume (>= 50k queries/day)
    budget = _confirmed_value(answers, "I1")
    qpd = _confirmed_value(answers, "G2")
    if (
        isinstance(budget, (int, float))
        and float(budget) < 100.0
        and isinstance(qpd, (int, float))
        and float(qpd) >= 50000.0
    ):
        _add_or_preserve(
            ContradictionRecord(
                contradiction_id="CONTRA-BUDGET-VOLUME",
                fields=["I1.monthly_budget_usd", "G2.queries_per_day"],
                description=(
                    f"Monthly budget (${budget:.0f}) conflicts with {int(qpd):,} queries/day "
                    "operating scale."
                ),
                severity="blocking",
            )
        )

    # 5. High/Critical risk + PII/PHI data with retrieval-time ACL disabled
    regulated = _confirmed_value(answers, "F3")
    acl_enabled = _confirmed_value(answers, "F1")
    if (
        spec.risk_assessment is not None
        and spec.risk_assessment.effective_tier in ("R3", "R4")
        and regulated is True
        and acl_enabled is False
    ):
        _add_or_preserve(
            ContradictionRecord(
                contradiction_id="CONTRA-HIGHRISK-NO-ACL",
                fields=["risk_assessment.effective_tier", "F3.regulated_or_pii_data", "F1.acl"],
                description=(
                    f"Risk tier {spec.risk_assessment.effective_tier} with regulated/PII data "
                    "conflicts with disabled retrieval-time ACL enforcement (F1=false)."
                ),
                severity="blocking",
            )
        )

    # Preserve any custom/manual contradictions already attached to the spec.
    detected_ids = {c.contradiction_id for c in detected}
    for existing in spec.contradictions:
        if existing.contradiction_id not in detected_ids:
            detected.append(existing)

    return detected


def evaluate_g1_gate(
    answers: dict[str, AnswerRecord],
    spec: UseCaseSpecification,
    questionnaire: QuestionnaireEngine,
) -> G1GateReport:
    """Evaluate all eight mandatory G1 Discovery exit criteria (`G1-01` through `G1-08`)."""
    progress = questionnaire.compute_progress(answers)
    visible_ids = {q.question_id for q in questionnaire.visible_questions(answers)}
    contradictions = detect_contradictions(answers, spec)

    checks: list[G1GateCheck] = []
    warnings: list[str] = []

    # G1-01: Business objective, users, and representative query examples (or recorded exception)
    has_objective = bool(spec.business_objective.strip())
    has_personas = len(spec.personas) > 0
    a3_rec = answers.get("A3")
    has_queries = len(spec.representative_queries) > 0
    has_query_exception = (
        a3_rec is not None
        and a3_rec.status == "unknown"
        and any("query" in item.lower() or "a3" in item.lower() for item in spec.assumptions)
    )
    g1_01_ok = has_objective and has_personas and (has_queries or has_query_exception)
    g1_01_missing = [
        label
        for label, ok in (
            ("business_objective (A1)", has_objective),
            ("personas (A2)", has_personas),
            ("representative_queries (A3 or recorded exception)", has_queries or has_query_exception),
        )
        if not ok
    ]
    checks.append(
        G1GateCheck(
            check_id="G1-01",
            title="Business objective, personas, and representative queries",
            passed=g1_01_ok,
            details="Satisfied." if g1_01_ok else f"Missing: {', '.join(g1_01_missing)}.",
        )
    )

    # G1-02: Source categories, modalities, access boundaries, and update needs identified/marked
    g1_02_missing = [qid for qid in ("B1", "B2", "B3", "F1") if qid not in answers]
    g1_02_ok = len(g1_02_missing) == 0
    checks.append(
        G1GateCheck(
            check_id="G1-02",
            title="Source categories, modalities, freshness, and access boundaries",
            passed=g1_02_ok,
            details="Satisfied." if g1_02_ok else f"Unanswered source/access fields: {g1_02_missing}.",
        )
    )

    # G1-03: Failure consequences, risk assessment, and oversight reviewed
    risk = spec.risk_assessment
    has_conseq = len(spec.failure_consequences) > 0
    conseq_q_ok = "E_CONSEQ_1" not in visible_ids or (
        "E_CONSEQ_1" in answers and answers["E_CONSEQ_1"].status in ("confirmed", "assumed")
    )
    reviewer_ok = risk is not None and (
        risk.effective_tier in ("R1", "R2") or bool(risk.review_owner and risk.review_owner.strip())
    )
    g1_03_ok = risk is not None and has_conseq and conseq_q_ok and reviewer_ok
    g1_03_issues: list[str] = []
    if risk is None:
        g1_03_issues.append("RiskAssessment not computed")
    if not has_conseq:
        g1_03_issues.append("failure_consequences (E7) missing")
    if not conseq_q_ok:
        g1_03_issues.append("consequential oversight policy (E_CONSEQ_1) unanswered")
    if risk is not None and not reviewer_ok:
        g1_03_issues.append(f"review_owner required for risk tier {risk.effective_tier}")
    checks.append(
        G1GateCheck(
            check_id="G1-03",
            title="Failure consequences, risk tier, and oversight review",
            passed=g1_03_ok,
            details="Satisfied." if g1_03_ok else "; ".join(g1_03_issues) + ".",
        )
    )

    # G1-04: Quality expectations defined (unknown thresholds allowed only as explicit eval-design)
    g1_04_missing = [qid for qid in ("D1", "D2", "D3") if qid not in answers]
    g1_04_ok = len(g1_04_missing) == 0
    if any(qt.status == "unknown" for qt in spec.quality_targets):
        warnings.append(
            "One or more QualityTarget thresholds are marked 'unknown' and logged as evaluation-design work."
        )
    checks.append(
        G1GateCheck(
            check_id="G1-04",
            title="Answer quality, citations, and abstention expectations",
            passed=g1_04_ok,
            details="Satisfied." if g1_04_ok else f"Unanswered quality fields: {g1_04_missing}.",
        )
    )

    # G1-05: Security, privacy, residency, and deployment hard constraints MUST be resolved (never unknown!)
    hard_qids = list(_MANDATORY_HARD_CONSTRAINT_QIDS)
    if "F_REG_1" in visible_ids:
        hard_qids.append("F_REG_1")
    unresolved_hard = [
        qid
        for qid in hard_qids
        if qid not in answers or answers[qid].status not in ("confirmed", "assumed")
    ]
    g1_05_ok = len(unresolved_hard) == 0
    checks.append(
        G1GateCheck(
            check_id="G1-05",
            title="Mandatory security, residency, and deployment hard constraints",
            passed=g1_05_ok,
            details=(
                "All mandatory hard constraints confirmed."
                if g1_05_ok
                else f"Unresolved mandatory hard constraints block approval: {unresolved_hard}."
            ),
        )
    )

    # G1-06: Non-RAG alternatives assessed and RAG appropriateness justified or rejected
    a5_rec = answers.get("A5")
    g1_06_ok = (
        a5_rec is not None
        and a5_rec.status in ("confirmed", "assumed")
        and spec.non_rag_alternatives.rag_justified is not None
    )
    checks.append(
        G1GateCheck(
            check_id="G1-06",
            title="Non-RAG alternatives evaluated and RAG appropriateness decided",
            passed=g1_06_ok,
            details=(
                f"Satisfied (rag_justified={spec.non_rag_alternatives.rag_justified})."
                if g1_06_ok
                else "Answer A5 must decide whether RAG is justified vs non-RAG alternatives."
            ),
        )
    )

    # G1-07: Zero unresolved blocking contradictions and zero open G1-blocking questions
    unresolved_contradictions = [
        c.contradiction_id
        for c in contradictions
        if c.severity == "blocking" and not c.resolved
    ]
    open_g1_questions = [
        q.question_id
        for q in spec.unresolved_questions
        if q.blocking_gate == "G1" and q.status == "open"
    ]
    g1_07_ok = not unresolved_contradictions and not open_g1_questions
    g1_07_issues: list[str] = []
    if unresolved_contradictions:
        g1_07_issues.append(f"unresolved blocking contradictions: {unresolved_contradictions}")
    if open_g1_questions:
        g1_07_issues.append(f"open G1-blocking questions: {open_g1_questions}")
    checks.append(
        G1GateCheck(
            check_id="G1-07",
            title="Contradictions and G1-blocking open questions resolved",
            passed=g1_07_ok,
            details="Satisfied." if g1_07_ok else "; ".join(g1_07_issues) + ".",
        )
    )

    # G1-08: Optional profiling evidence consent & limitations check (ADR-005 aware)
    dr = spec.data_readiness
    if dr is None or dr.sample_size == 0:
        g1_08_ok = True
        g1_08_detail = (
            "No sample profiling executed (deferred per ADR-005); Day-1 validation spikes required."
        )
        warnings.append(
            "No observed sample data profiling recorded; DecisionTrace confidence will be capped at 'medium'."
        )
    else:
        g1_08_ok = dr.consent_granted and bool(dr.limitations)
        g1_08_detail = (
            f"Observed profiling verified (sample_size={dr.sample_size}, consent={dr.consent_actor})."
            if g1_08_ok
            else "Sample profiling evidence requires explicit consent and documented sample limitations."
        )
    checks.append(
        G1GateCheck(
            check_id="G1-08",
            title="Optional sample profiling consent and limitations",
            passed=g1_08_ok,
            details=g1_08_detail,
        )
    )

    blocking_reasons = [f"{c.check_id}: {c.details}" for c in checks if not c.passed]
    passed = len(blocking_reasons) == 0

    if passed:
        recommended_state: UseCaseState = "ready_for_review"
    elif unresolved_contradictions or not g1_05_ok:
        recommended_state = "blocked"
    else:
        recommended_state = "clarification_required"

    return G1GateReport(
        passed=passed,
        recommended_use_case_state=recommended_state,
        checks=checks,
        blocking_reasons=blocking_reasons,
        warnings=warnings,
        detected_contradictions=contradictions,
        completeness_pct_informational=progress.completeness_pct,
    )


def compute_snapshot_hash(spec: UseCaseSpecification) -> str:
    """Compute a deterministic SHA-256 hash of a `UseCaseSpecification` payload."""
    canonical_json = dump_json(spec, indent=None)
    digest = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"
