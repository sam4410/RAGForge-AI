"""Deterministic G9 (Empirical RAG Quality) & G10 (Release Readiness) gate evaluators (RF-015)."""

from __future__ import annotations

from typing import Literal

from ragforge.domain import SolutionBlueprint, utc_now
from ragforge.execution.port import KernelPlanStatus
from ragforge.experiments.models import (
    EmpiricalGateReport,
    ExperimentMetrics,
    GateCheckItem,
)

# Metrics where lower values are better (ceiling checks) vs higher values (floor checks)
_UPPER_BOUND_METRICS = frozenset({"p95_end_to_end_latency_ms", "projected_monthly_cost_usd"})
_ZERO_TOLERANCE_METRICS = frozenset({"acl_leakage_rate"})


_METRIC_ALIASES: dict[str, str] = {
    "abstention_accuracy_on_unanswerable": "abstention_accuracy",
}


def _metric_value(metrics: ExperimentMetrics, metric_name: str) -> float | None:
    attr = _METRIC_ALIASES.get(metric_name, metric_name)
    if hasattr(metrics, attr):
        raw = getattr(metrics, attr)
        if isinstance(raw, (int, float)):
            return float(raw)
    return None


def evaluate_g9_gate(
    *,
    project_id: str,
    experiment_id: str,
    run_id: str,
    dataset_id: str,
    dataset_version: str,
    config_sha256: str,
    metrics: ExperimentMetrics,
    blueprint: SolutionBlueprint,
) -> EmpiricalGateReport:
    """Evaluate G9 Empirical Quality Gate strictly against `blueprint.evaluation_plan.thresholds`."""
    checks: list[GateCheckItem] = []
    blocking_failures: list[str] = []
    advisory_warnings: list[str] = []

    for thr in blueprint.evaluation_plan.thresholds:
        if thr.threshold is None:
            continue
        actual = _metric_value(metrics, thr.metric_name)
        if actual is None:
            advisory_warnings.append(
                f"Metric '{thr.metric_name}' declared in EvaluationPlan was not emitted by harness."
            )
            continue

        operator: Literal[">=", "<=", "=="]
        if thr.metric_name in _ZERO_TOLERANCE_METRICS:
            operator = "=="
            passed = actual <= thr.threshold
        elif thr.metric_name in _UPPER_BOUND_METRICS:
            operator = "<="
            passed = actual <= thr.threshold
        else:
            operator = ">="
            passed = actual >= thr.threshold

        checks.append(
            GateCheckItem(
                layer=thr.layer,
                metric_name=thr.metric_name,
                actual=actual,
                threshold=thr.threshold,
                operator=operator,
                unit=thr.unit,
                mandatory_blocker=thr.mandatory_blocker,
                passed=passed,
            )
        )
        if not passed:
            msg = (
                f"[{thr.layer}] {thr.metric_name}={actual} failed target "
                f"({operator} {thr.threshold} {thr.unit})"
            )
            if thr.mandatory_blocker:
                blocking_failures.append(msg)
            else:
                advisory_warnings.append(msg)

    # Always enforce zero ACL leakage even if omitted from custom plans
    if not any(c.metric_name == "acl_leakage_rate" for c in checks):
        acl_ok = metrics.acl_leakage_rate == 0.0
        checks.append(
            GateCheckItem(
                layer="security",
                metric_name="acl_leakage_rate",
                actual=metrics.acl_leakage_rate,
                threshold=0.0,
                operator="==",
                unit="ratio",
                mandatory_blocker=True,
                passed=acl_ok,
            )
        )
        if not acl_ok:
            blocking_failures.append(
                f"[security] acl_leakage_rate={metrics.acl_leakage_rate} MUST be 0.0."
            )

    return EmpiricalGateReport(
        gate="G9",
        project_id=project_id,
        experiment_id=experiment_id,
        run_id=run_id,
        passed=len(blocking_failures) == 0,
        checks=checks,
        blocking_failures=blocking_failures,
        advisory_warnings=advisory_warnings,
        dataset_id=dataset_id,
        dataset_version=dataset_version,
        config_sha256=config_sha256,
    )


def evaluate_g10_gate(
    g9_report: EmpiricalGateReport,
    *,
    blueprint: SolutionBlueprint,
    promoted: bool,
    csep_plan: KernelPlanStatus | None = None,
    signoff_actor: str | None = None,
    signoff_rationale: str | None = None,
) -> EmpiricalGateReport:
    """Evaluate G10 Production Release Readiness Gate combining Loop A + Loop B + Human Sign-Off."""
    checks = list(g9_report.checks)
    blocking_failures = list(g9_report.blocking_failures)
    advisory_warnings = list(g9_report.advisory_warnings)

    # 1. Winning variant MUST be promoted into rag_config.yaml
    checks.append(
        GateCheckItem(
            layer="release",
            metric_name="variant_promoted_to_rag_config",
            actual=1.0 if promoted else 0.0,
            threshold=1.0,
            operator="==",
            unit="boolean",
            mandatory_blocker=True,
            passed=promoted,
        )
    )
    if not promoted:
        blocking_failures.append(
            "[release] Winning Loop B variant has not been promoted into `rag_config.yaml`."
        )

    # 2. If Loop A CSEP plan exists, verify spec completion progress
    if csep_plan is not None and csep_plan.total_specs > 0:
        completed = sum(1 for t in csep_plan.tasks if t.status == "completed")
        all_done = completed == csep_plan.total_specs
        checks.append(
            GateCheckItem(
                layer="release",
                metric_name="csep_specs_completed",
                actual=float(completed),
                threshold=float(csep_plan.total_specs),
                operator=">=",
                unit="specs",
                mandatory_blocker=True,
                passed=all_done,
            )
        )
        if not all_done:
            blocking_failures.append(
                f"[release] Loop A CSEP execution incomplete: {completed}/{csep_plan.total_specs} specs completed."
            )

    # 3. High-risk / human-review-required blueprints MUST record explicit human G10 sign-off
    has_signoff = bool(signoff_actor and signoff_rationale)
    if blueprint.evaluation_plan.human_review_required:
        checks.append(
            GateCheckItem(
                layer="release",
                metric_name="human_release_signoff",
                actual=1.0 if has_signoff else 0.0,
                threshold=1.0,
                operator="==",
                unit="boolean",
                mandatory_blocker=True,
                passed=has_signoff,
            )
        )
        if not has_signoff:
            blocking_failures.append(
                "[release] Blueprint requires explicit human release sign-off (--actor and --rationale) for G10."
            )
    elif not has_signoff:
        advisory_warnings.append(
            "G10 evaluated without explicit human release sign-off (--actor / --rationale)."
        )

    return EmpiricalGateReport(
        gate="G10",
        project_id=g9_report.project_id,
        experiment_id=g9_report.experiment_id,
        run_id=g9_report.run_id,
        passed=len(blocking_failures) == 0,
        checks=checks,
        blocking_failures=blocking_failures,
        advisory_warnings=advisory_warnings,
        dataset_id=g9_report.dataset_id,
        dataset_version=g9_report.dataset_version,
        config_sha256=g9_report.config_sha256,
        signoff_actor=signoff_actor if has_signoff else None,
        signoff_rationale=signoff_rationale if has_signoff else None,
        signoff_at=utc_now() if has_signoff else None,
    )
