"""Governance module: storage ports, audit events, gates, approvals, and change-impact analysis."""

from __future__ import annotations

from ragforge.governance.approvals import ArchitectureApprovalService, compute_decision_hash
from ragforge.governance.gates import (
    G1GateCheck,
    G1GateReport,
    compute_snapshot_hash,
    detect_contradictions,
    evaluate_g1_gate,
)
from ragforge.governance.impact import (
    ChangeImpactItem,
    ChangeImpactReport,
    ChangeSeverity,
    analyze_spec_change,
)
from ragforge.governance.store import AuditEvent, DiscoveryDraft, ProjectStore

__all__ = [
    "ArchitectureApprovalService",
    "AuditEvent",
    "ChangeImpactItem",
    "ChangeImpactReport",
    "ChangeSeverity",
    "DiscoveryDraft",
    "G1GateCheck",
    "G1GateReport",
    "ProjectStore",
    "analyze_spec_change",
    "compute_decision_hash",
    "compute_snapshot_hash",
    "detect_contradictions",
    "evaluate_g1_gate",
]
