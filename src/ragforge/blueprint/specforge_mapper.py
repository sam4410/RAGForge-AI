"""SpecForge-aligned handoff bundle mapper (`prd.md`, `requirements.yaml`, `modules.yaml`) per ADR-006 (RF-010A)."""

from __future__ import annotations

from typing import Any

import yaml

from ragforge.blueprint.sanitizer import assert_no_secrets_present, sanitize_text, sanitize_value
from ragforge.domain import (
    ArchitectureDecision,
    DecisionTrace,
    RAGForgeModel,
    SolutionBlueprint,
    UseCaseSpecification,
)


class SpecForgeHandoffBundle(RAGForgeModel):
    """Sanitized SpecForge-compatible handoff bundle generated from approved RAGForge artifacts."""

    prd_markdown: str
    requirements_yaml: str
    modules_yaml: str


def build_specforge_handoff_bundle(
    spec: UseCaseSpecification,
    trace: DecisionTrace,
    decision: ArchitectureDecision,
    blueprint: SolutionBlueprint,
) -> SpecForgeHandoffBundle:
    """Deterministically map approved RAGForge artifacts into SpecForge `prd.md`, `requirements.yaml`, `modules.yaml`."""
    tier = spec.risk_assessment.effective_tier if spec.risk_assessment else "R2"
    cand = decision.selected_candidate
    est = cand.cost_latency_estimate

    # 1. Synthesize sanitized prd.md
    prd_lines: list[str] = [
        f"# Product Requirements Document — {spec.project_id}",
        "",
        f"> Generated deterministically by **RAGForge AI** from approved Discovery Snapshot `v{spec.specification_version}`, "
        f"Architecture Decision `{decision.decision_id}` (`v{decision.artifact_version}`), and Blueprint `{blueprint.blueprint_id}`.",
        "",
        "## 1. Business Objective",
        "",
        spec.business_objective,
        "",
        "## 2. Target Personas",
        "",
        *[f"- {p}" for p in (spec.personas or ["Enterprise User"])],
        "",
        "## 3. Approved Architecture Selection",
        "",
        f"- **Selected Archetype:** `{cand.candidate_id}` — {cand.name}",
        f"- **Orchestration Framework:** `{cand.orchestration_framework}`",
        f"- **Risk Tier:** `{tier}`",
        f"- **Decision Rationale:** {decision.rationale}",
    ]
    if est is not None:
        prd_lines.extend(
            [
                f"- **Planning P95 Latency Range:** {est.p95_latency_ms.low:.0f}–{est.p95_latency_ms.high:.0f} ms (expected {est.p95_latency_ms.expected:.0f} ms)",
                f"- **Planning Monthly Cost Range:** ${est.monthly_cost_usd.low:.0f}–${est.monthly_cost_usd.high:.0f}/month (expected ${est.monthly_cost_usd.expected:.0f}/month)",
            ]
        )

    prd_lines.extend(
        [
            "",
            "## 4. Representative Queries & Query Taxonomy",
            "",
            f"- **Taxonomy:** {', '.join(spec.query_taxonomy) or 'factual_qa'}",
            *[f"- Example query: \"{q}\"" for q in spec.representative_queries],
            "",
            "## 5. Mandatory Security & Governance Controls",
            "",
            *[f"- {c}" for c in blueprint.security_controls],
            "",
            "## 6. Day-1 Validation Spikes & Evaluation Gates",
            "",
            *[f"- {s}" for s in blueprint.validation_spikes],
            *[
                f"- Eval `{t.layer}.{t.metric_name}` target: `{t.threshold} {t.unit}` (blocker={t.mandatory_blocker})"
                for t in blueprint.evaluation_plan.thresholds
            ],
        ]
    )
    prd_md, _ = sanitize_text("\n".join(prd_lines) + "\n")
    assert_no_secrets_present(prd_md, context="specforge-handoff/prd.md")

    # 2. Synthesize sanitized requirements.yaml (FR / NFR / SEC / EVAL)
    fr_items: list[dict[str, Any]] = []
    nfr_items: list[dict[str, Any]] = []
    sec_items: list[dict[str, Any]] = []

    fr_idx = 1
    nfr_idx = 1
    sec_idx = 1
    for req in spec.requirements:
        if req.status not in ("confirmed", "assumed"):
            continue
        clean_val, _ = sanitize_value(req.value)
        if req.section in ("F", "E"):
            sec_items.append(
                {
                    "id": f"SEC-{sec_idx:03d}",
                    "source_requirement_id": req.requirement_id,
                    "field": req.field_name,
                    "hard_constraint": req.hard_constraint,
                    "statement": f"Enforce {req.field_name} = {clean_val!r}.",
                }
            )
            sec_idx += 1
        elif req.section in ("G", "H", "I"):
            nfr_items.append(
                {
                    "id": f"NFR-{nfr_idx:03d}",
                    "source_requirement_id": req.requirement_id,
                    "field": req.field_name,
                    "hard_constraint": req.hard_constraint,
                    "statement": f"Satisfy {req.field_name} = {clean_val!r}.",
                }
            )
            nfr_idx += 1
        else:
            fr_items.append(
                {
                    "id": f"FR-{fr_idx:03d}",
                    "source_requirement_id": req.requirement_id,
                    "field": req.field_name,
                    "hard_constraint": req.hard_constraint,
                    "statement": f"Support {req.field_name} = {clean_val!r}.",
                }
            )
            fr_idx += 1

    eval_items: list[dict[str, Any]] = [
        {
            "id": f"EVAL-{idx:03d}",
            "layer": t.layer,
            "metric": t.metric_name,
            "target": t.threshold,
            "unit": t.unit,
            "mandatory_blocker": t.mandatory_blocker,
        }
        for idx, t in enumerate(blueprint.evaluation_plan.thresholds, start=1)
    ]

    requirements_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "source": {
            "tool": "RAGForge AI",
            "project_id": spec.project_id,
            "use_case_snapshot_version": spec.specification_version,
            "decision_id": decision.decision_id,
            "decision_version": decision.artifact_version,
            "blueprint_id": blueprint.blueprint_id,
            "risk_tier": tier,
        },
        "functional_requirements": fr_items,
        "non_functional_requirements": nfr_items,
        "security_requirements": sec_items,
        "evaluation_requirements": eval_items,
    }
    clean_req_doc, _ = sanitize_value(requirements_doc)
    requirements_yaml = yaml.safe_dump(clean_req_doc, sort_keys=False, allow_unicode=True)
    assert_no_secrets_present(requirements_yaml, context="specforge-handoff/requirements.yaml")

    # 3. Synthesize sanitized modules.yaml (SpecForge ProgramStructure aligned)
    modules_list: list[dict[str, Any]] = []
    for idx, comp in enumerate(blueprint.components, start=1):
        mod_id = f"MOD-{idx:02d}-{comp.layer.upper()}"
        depends_on: list[str] = []
        if comp.component_id == "COMP-RETRIEVER" and any(
            c.component_id == "COMP-INGEST" for c in blueprint.components
        ):
            depends_on.append("MOD-01-INGESTION")
        if comp.component_id == "COMP-ORCHESTRATION":
            depends_on = [m["module_id"] for m in modules_list if m["layer"] in ("retrieval", "enhancement")]

        modules_list.append(
            {
                "module_id": mod_id,
                "component_ref": comp.component_id,
                "name": comp.name,
                "layer": comp.layer,
                "provider": comp.selected_provider_id,
                "depends_on": depends_on,
                "features": [
                    {
                        "feature_id": f"FEAT-{idx:02d}-01",
                        "title": comp.name,
                        "responsibility": comp.responsibility,
                        "interfaces": list(comp.interfaces),
                    }
                ],
            }
        )

    modules_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "program": {
            "project_id": spec.project_id,
            "blueprint_id": blueprint.blueprint_id,
            "selected_candidate_id": cand.candidate_id,
            "orchestration_framework": cand.orchestration_framework,
            "objectives": [spec.business_objective],
            "personas": list(spec.personas) or ["Enterprise User"],
        },
        "approvals": [
            {
                "gate": "G4",
                "approval_id": blueprint.architecture_approval.approval_id,
                "actor": blueprint.architecture_approval.actor,
                "decision": blueprint.architecture_approval.decision,
                "snapshot_hash": blueprint.architecture_approval.snapshot_hash,
            }
        ],
        "modules": modules_list,
        "day1_validation_spikes": list(blueprint.validation_spikes),
    }
    clean_mod_doc, _ = sanitize_value(modules_doc)
    modules_yaml = yaml.safe_dump(clean_mod_doc, sort_keys=False, allow_unicode=True)
    assert_no_secrets_present(modules_yaml, context="specforge-handoff/modules.yaml")

    return SpecForgeHandoffBundle(
        prd_markdown=prd_md,
        requirements_yaml=requirements_yaml,
        modules_yaml=modules_yaml,
    )
