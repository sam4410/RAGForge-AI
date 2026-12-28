"""Deterministic change-impact analyzer comparing discovery specification versions (RF-010A)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from ragforge.domain import (
    ArchitectureDecision,
    RAGForgeModel,
    SolutionBlueprint,
    UseCaseSpecification,
)

ChangeSeverity = Literal[
    "breaking_hard_constraint",
    "risk_tier_changed",
    "scope_or_modality_changed",
    "soft_requirement_changed",
    "no_material_change",
]


class ChangeImpactItem(RAGForgeModel):
    """Single detected requirement, risk, or scope change between two specification versions."""

    field: str = Field(min_length=1)
    change_type: Literal["added", "removed", "modified"]
    severity: ChangeSeverity
    old_value: str
    new_value: str
    impact_summary: str = Field(min_length=1)


class ChangeImpactReport(RAGForgeModel):
    """Structured change-impact report identifying stale downstream artifacts and required actions."""

    project_id: str = Field(min_length=1)
    baseline_version: int = Field(ge=1)
    target_version: int = Field(ge=1)
    overall_severity: ChangeSeverity
    requires_re_recommendation: bool
    requires_re_approval: bool
    changes: list[ChangeImpactItem] = Field(default_factory=list)
    invalidated_artifacts: list[str] = Field(default_factory=list)
    required_actions: list[str] = Field(default_factory=list)


_SEVERITY_RANK: dict[ChangeSeverity, int] = {
    "no_material_change": 0,
    "soft_requirement_changed": 1,
    "scope_or_modality_changed": 2,
    "risk_tier_changed": 3,
    "breaking_hard_constraint": 4,
}


def analyze_spec_change(
    baseline_spec: UseCaseSpecification,
    target_spec: UseCaseSpecification,
    *,
    active_decision: ArchitectureDecision | None = None,
    active_blueprint: SolutionBlueprint | None = None,
) -> ChangeImpactReport:
    """Deterministically compute requirement/risk/scope deltas and downstream invalidation impact."""
    changes: list[ChangeImpactItem] = []

    # 1. Compare requirements by requirement_id / field_name
    old_reqs = {r.field_name: r for r in baseline_spec.requirements}
    new_reqs = {r.field_name: r for r in target_spec.requirements}

    for field_name in sorted(set(old_reqs) | set(new_reqs)):
        old_r = old_reqs.get(field_name)
        new_r = new_reqs.get(field_name)
        if old_r is None and new_r is not None:
            sev: ChangeSeverity = (
                "breaking_hard_constraint" if new_r.hard_constraint else "soft_requirement_changed"
            )
            changes.append(
                ChangeImpactItem(
                    field=f"requirements.{field_name}",
                    change_type="added",
                    severity=sev,
                    old_value="<absent>",
                    new_value=repr(new_r.value),
                    impact_summary=(
                        f"New {'hard constraint' if new_r.hard_constraint else 'requirement'} "
                        f"'{field_name}' added."
                    ),
                )
            )
        elif old_r is not None and new_r is None:
            sev = "breaking_hard_constraint" if old_r.hard_constraint else "soft_requirement_changed"
            changes.append(
                ChangeImpactItem(
                    field=f"requirements.{field_name}",
                    change_type="removed",
                    severity=sev,
                    old_value=repr(old_r.value),
                    new_value="<absent>",
                    impact_summary=(
                        f"{'Hard constraint' if old_r.hard_constraint else 'Requirement'} "
                        f"'{field_name}' removed."
                    ),
                )
            )
        elif old_r is not None and new_r is not None and (
            old_r.value != new_r.value or old_r.hard_constraint != new_r.hard_constraint
        ):
            is_hard = old_r.hard_constraint or new_r.hard_constraint
            sev = "breaking_hard_constraint" if is_hard else "soft_requirement_changed"
            changes.append(
                ChangeImpactItem(
                    field=f"requirements.{field_name}",
                    change_type="modified",
                    severity=sev,
                    old_value=repr(old_r.value),
                    new_value=repr(new_r.value),
                    impact_summary=(
                        f"{'Hard constraint' if is_hard else 'Soft requirement'} "
                        f"'{field_name}' changed from {old_r.value!r} to {new_r.value!r}."
                    ),
                )
            )

    # 2. Compare effective risk tier
    old_tier = baseline_spec.risk_assessment.effective_tier if baseline_spec.risk_assessment else None
    new_tier = target_spec.risk_assessment.effective_tier if target_spec.risk_assessment else None
    if old_tier != new_tier:
        changes.append(
            ChangeImpactItem(
                field="risk_assessment.effective_tier",
                change_type="modified",
                severity="risk_tier_changed",
                old_value=str(old_tier),
                new_value=str(new_tier),
                impact_summary=(
                    f"Effective risk tier shifted from {old_tier} to {new_tier}; "
                    "mandatory safeguards, reviewer sign-offs, and retrieval controls must be re-evaluated."
                ),
            )
        )

    # 3. Compare modalities, query taxonomy, and non-RAG decision
    if sorted(baseline_spec.modalities) != sorted(target_spec.modalities):
        changes.append(
            ChangeImpactItem(
                field="modalities",
                change_type="modified",
                severity="scope_or_modality_changed",
                old_value=str(sorted(baseline_spec.modalities)),
                new_value=str(sorted(target_spec.modalities)),
                impact_summary="Declared modalities changed; document-processing/multimodal patterns may shift.",
            )
        )
    if sorted(baseline_spec.query_taxonomy) != sorted(target_spec.query_taxonomy):
        changes.append(
            ChangeImpactItem(
                field="query_taxonomy",
                change_type="modified",
                severity="scope_or_modality_changed",
                old_value=str(sorted(baseline_spec.query_taxonomy)),
                new_value=str(sorted(target_spec.query_taxonomy)),
                impact_summary="Query taxonomy changed; candidate suitability and scoring weights may shift.",
            )
        )
    if baseline_spec.non_rag_alternatives.rag_justified != target_spec.non_rag_alternatives.rag_justified:
        changes.append(
            ChangeImpactItem(
                field="non_rag_alternatives.rag_justified",
                change_type="modified",
                severity="breaking_hard_constraint",
                old_value=str(baseline_spec.non_rag_alternatives.rag_justified),
                new_value=str(target_spec.non_rag_alternatives.rag_justified),
                impact_summary="RAG vs non-RAG justification flipped; entire architecture class must be re-evaluated.",
            )
        )

    overall: ChangeSeverity = "no_material_change"
    for item in changes:
        if _SEVERITY_RANK[item.severity] > _SEVERITY_RANK[overall]:
            overall = item.severity

    requires_re_rec = _SEVERITY_RANK[overall] >= _SEVERITY_RANK["scope_or_modality_changed"]
    requires_re_app = _SEVERITY_RANK[overall] >= _SEVERITY_RANK["risk_tier_changed"]

    invalidated: list[str] = []
    actions: list[str] = []
    if requires_re_rec:
        if active_decision is not None:
            invalidated.append(
                f"ArchitectureDecision:{active_decision.decision_id}-v{active_decision.artifact_version}"
            )
            invalidated.append(f"DecisionTrace:{active_decision.trace_id}")
        if active_blueprint is not None:
            invalidated.append(f"SolutionBlueprint:{active_blueprint.blueprint_id}")
        actions.append("Re-run `ragforge decision recommend` against the updated approved G1 snapshot.")
    if requires_re_app:
        actions.append("Re-submit and re-approve G4 ArchitectureDecision with required reviewer sign-offs.")
        if active_blueprint is not None:
            actions.append("Re-export a fresh sanitized `SolutionBlueprint` and SpecForge handoff bundle.")
    elif not changes:
        actions.append("No material changes detected; existing downstream artifacts remain valid.")
    else:
        actions.append(
            "Only soft requirements changed; optionally re-run `ragforge decision recommend` to check score sensitivity."
        )

    return ChangeImpactReport(
        project_id=baseline_spec.project_id,
        baseline_version=baseline_spec.specification_version,
        target_version=target_spec.specification_version,
        overall_severity=overall,
        requires_re_recommendation=requires_re_rec,
        requires_re_approval=requires_re_app,
        changes=changes,
        invalidated_artifacts=invalidated,
        required_actions=actions,
    )
