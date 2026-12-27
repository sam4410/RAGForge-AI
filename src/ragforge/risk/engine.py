"""Deterministic consequence-based risk rubric and mandatory-constraint engine (RF-005 / DISC-001D)."""

from __future__ import annotations

from ragforge.discover.questionnaire import AnswerRecord
from ragforge.domain import (
    ProvenanceRecord,
    Requirement,
    RiskAssessment,
    RiskDimensionScores,
    RiskOverride,
    RiskTier,
    utc_now,
)
from ragforge.errors import GateViolationError, SchemaValidationError

TIER_ORDER: dict[RiskTier, int] = {"R1": 1, "R2": 2, "R3": 3, "R4": 4}

_DIMENSION_WEIGHTS: dict[str, float] = {
    "severity": 0.25,
    "irreversibility": 0.20,
    "data_sensitivity": 0.20,
    "likelihood_of_reliance": 0.15,
    "lack_of_human_oversight": 0.10,
    "population_affected": 0.10,
}


def compute_weighted_consequence_score(dimensions: RiskDimensionScores) -> float:
    """Compute a normalized 1.0–5.0 consequence score strictly from the 6 rubric dimensions."""
    total = (
        dimensions.severity * _DIMENSION_WEIGHTS["severity"]
        + dimensions.irreversibility * _DIMENSION_WEIGHTS["irreversibility"]
        + dimensions.data_sensitivity * _DIMENSION_WEIGHTS["data_sensitivity"]
        + dimensions.likelihood_of_reliance * _DIMENSION_WEIGHTS["likelihood_of_reliance"]
        + dimensions.lack_of_human_oversight * _DIMENSION_WEIGHTS["lack_of_human_oversight"]
        + dimensions.population_affected * _DIMENSION_WEIGHTS["population_affected"]
    )
    return round(total, 2)


def compute_provisional_tier(dimensions: RiskDimensionScores) -> tuple[RiskTier, str]:
    """Deterministically classify R1–R4 from consequences alone (never from domain label)."""
    weighted = compute_weighted_consequence_score(dimensions)

    if (
        dimensions.severity == 5
        or (dimensions.severity >= 4 and dimensions.irreversibility >= 4)
        or (
            dimensions.severity >= 4
            and dimensions.lack_of_human_oversight >= 4
            and dimensions.likelihood_of_reliance >= 4
        )
        or weighted >= 4.2
    ):
        return (
            "R4",
            f"Provisional R4 (Critical): severity={dimensions.severity}, "
            f"irreversibility={dimensions.irreversibility}, "
            f"lack_of_human_oversight={dimensions.lack_of_human_oversight}, "
            f"weighted_score={weighted:.2f}/5.0.",
        )

    if (
        dimensions.severity >= 4
        or dimensions.data_sensitivity == 5
        or dimensions.irreversibility >= 4
        or weighted >= 3.2
    ):
        return (
            "R3",
            f"Provisional R3 (High): severity={dimensions.severity}, "
            f"data_sensitivity={dimensions.data_sensitivity}, "
            f"irreversibility={dimensions.irreversibility}, "
            f"weighted_score={weighted:.2f}/5.0.",
        )

    if dimensions.severity >= 2 or dimensions.data_sensitivity >= 3 or weighted >= 2.0:
        return (
            "R2",
            f"Provisional R2 (Moderate): severity={dimensions.severity}, "
            f"data_sensitivity={dimensions.data_sensitivity}, "
            f"weighted_score={weighted:.2f}/5.0.",
        )

    return (
        "R1",
        f"Provisional R1 (Low): all consequence dimensions low "
        f"(weighted_score={weighted:.2f}/5.0).",
    )


def mandatory_safeguards_for_tier(tier: RiskTier) -> list[str]:
    """Return non-negotiable architectural and operational safeguards for a given risk tier."""
    r1 = [
        "source_provenance",
        "safe_abstention_baseline",
    ]
    r2 = r1 + [
        "mandatory_citations",
        "retrieval_time_acl_when_protected",
        "prompt_injection_baseline_tests",
    ]
    r3 = r2 + [
        "mandatory_retrieval_time_acl",
        "tenant_isolation_verification",
        "audit_logging",
        "trace_pii_redaction",
        "strict_regression_gate",
    ]
    r4 = r3 + [
        "mandatory_human_review_for_consequential_decisions",
        "evidence_versioning_and_expiry",
        "prohibited_autonomous_advice_guardrail",
        "domain_expert_eval_signoff",
        "deployment_residency_lock",
    ]
    mapping: dict[RiskTier, list[str]] = {"R1": r1, "R2": r2, "R3": r3, "R4": r4}
    return list(mapping[tier])


def required_reviewers_for_tier(tier: RiskTier) -> list[str]:
    """Return mandatory review roles required before approval can proceed."""
    if tier == "R4":
        return ["product_owner", "security_reviewer", "domain_expert_reviewer"]
    if tier == "R3":
        return ["product_owner", "security_reviewer"]
    return ["product_owner"]


class RiskEngine:
    """Deterministic risk evaluation, override governance, and hard-constraint emission."""

    def extract_dimensions_from_answers(
        self, answers: dict[str, AnswerRecord]
    ) -> RiskDimensionScores:
        """Build `RiskDimensionScores` from confirmed/assumed E1–E6 questionnaire answers."""
        required_map = {
            "E1": "severity",
            "E2": "likelihood_of_reliance",
            "E3": "population_affected",
            "E4": "data_sensitivity",
            "E5": "irreversibility",
            "E6": "lack_of_human_oversight",
        }
        missing: list[str] = []
        values: dict[str, int] = {}
        for qid, field_name in required_map.items():
            rec = answers.get(qid)
            if (
                rec is None
                or rec.status not in ("confirmed", "assumed")
                or not isinstance(rec.value, int)
                or isinstance(rec.value, bool)
            ):
                missing.append(qid)
            else:
                values[field_name] = rec.value

        if missing:
            raise SchemaValidationError(
                f"Cannot compute risk assessment; missing confirmed 1–5 ratings for: {missing}",
                details={"missing_risk_questions": missing},
            )

        return RiskDimensionScores(
            severity=values["severity"],
            likelihood_of_reliance=values["likelihood_of_reliance"],
            population_affected=values["population_affected"],
            data_sensitivity=values["data_sensitivity"],
            irreversibility=values["irreversibility"],
            lack_of_human_oversight=values["lack_of_human_oversight"],
        )

    def assess(
        self,
        *,
        project_id: str,
        dimensions: RiskDimensionScores,
        concrete_harms: list[str] | None = None,
        prohibited_uses: list[str] | None = None,
        mitigations: list[str] | None = None,
        review_owner: str | None = None,
        assessment_id: str | None = None,
    ) -> RiskAssessment:
        """Compute a provisional `RiskAssessment` from consequence dimensions alone."""
        tier, rationale = compute_provisional_tier(dimensions)
        now = utc_now()
        return RiskAssessment(
            assessment_id=assessment_id or f"RISK-{project_id}",
            project_id=project_id,
            dimensions=dimensions,
            computed_tier=tier,
            effective_tier=tier,
            rationale=rationale,
            concrete_harms=list(concrete_harms or []),
            prohibited_uses=list(prohibited_uses or []),
            mandatory_safeguards=mandatory_safeguards_for_tier(tier),
            required_reviewers=required_reviewers_for_tier(tier),
            mitigations=list(mitigations or []),
            review_owner=review_owner,
            overrides=[],
            created_at=now,
            updated_at=now,
        )

    def apply_override(
        self,
        assessment: RiskAssessment,
        *,
        to_tier: RiskTier,
        actor: str,
        approved_by: str,
        rationale: str,
    ) -> RiskAssessment:
        """Apply an auditable risk-tier override without mutating computed_tier or prior history."""
        cleaned_actor = actor.strip()
        cleaned_approver = approved_by.strip()
        cleaned_rationale = rationale.strip()
        if not cleaned_actor or not cleaned_approver or not cleaned_rationale:
            raise SchemaValidationError(
                "Risk override requires non-empty actor, approved_by, and rationale."
            )

        is_downgrade = TIER_ORDER[to_tier] < TIER_ORDER[assessment.effective_tier]
        if (
            is_downgrade
            and assessment.effective_tier in ("R3", "R4")
            and cleaned_actor.lower() == cleaned_approver.lower()
        ):
            raise GateViolationError(
                f"Downgrading risk tier from {assessment.effective_tier} to {to_tier} requires "
                "independent reviewer sign-off (approved_by must differ from actor).",
                details={
                    "from_tier": assessment.effective_tier,
                    "to_tier": to_tier,
                    "actor": cleaned_actor,
                },
            )

        now = utc_now()
        override = RiskOverride(
            from_tier=assessment.effective_tier,
            to_tier=to_tier,
            actor=cleaned_actor,
            approved_by=cleaned_approver,
            timestamp=now,
            rationale=cleaned_rationale,
        )
        return assessment.model_copy(
            update={
                "effective_tier": to_tier,
                "mandatory_safeguards": mandatory_safeguards_for_tier(to_tier),
                "required_reviewers": required_reviewers_for_tier(to_tier),
                "overrides": [*assessment.overrides, override],
                "artifact_version": assessment.artifact_version + 1,
                "updated_at": now,
            }
        )

    def derive_hard_constraints(self, assessment: RiskAssessment) -> list[Requirement]:
        """Translate approved risk safeguards into non-overridable hard constraints."""
        now = utc_now()
        provenance = ProvenanceRecord(
            category="system_observed",
            source=f"risk_engine:{assessment.assessment_id}:tier={assessment.effective_tier}",
            confidence="high",
            recorded_at=now,
            reviewer=assessment.review_owner,
        )
        constraints: list[Requirement] = []
        for idx, safeguard in enumerate(assessment.mandatory_safeguards, start=1):
            constraints.append(
                Requirement(
                    requirement_id=f"REQ-RISK-{assessment.effective_tier}-{idx:02d}",
                    section="F",
                    field_name=safeguard,
                    field_type="boolean",
                    value=True,
                    provenance=provenance,
                    confidence="high",
                    status="confirmed",
                    mandatory=True,
                    hard_constraint=True,
                    last_updated=now,
                )
            )
        return constraints
