"""Decision module: deterministic constraints, candidate composition, cost/latency, scoring, and ADR service."""

from __future__ import annotations

from ragforge.decision.candidates import (
    CandidateGenerationResult,
    CandidateGenerator,
    evaluate_non_rag_suitability,
    match_providers_for_candidate,
)
from ragforge.decision.constraints import (
    RULESET_VERSION,
    ConstraintEngine,
    NormalizedRequirements,
    estimate_floor_latency_ms,
    estimate_floor_monthly_usd,
)
from ragforge.decision.economics import DEFAULT_ASSUMED_QPD, estimate_cost_latency
from ragforge.decision.scoring import DEFAULT_WEIGHTS, ScoringEngine, ScoringWeights
from ragforge.decision.service import DecisionService

__all__ = [
    "DEFAULT_ASSUMED_QPD",
    "DEFAULT_WEIGHTS",
    "RULESET_VERSION",
    "CandidateGenerationResult",
    "CandidateGenerator",
    "ConstraintEngine",
    "DecisionService",
    "NormalizedRequirements",
    "ScoringEngine",
    "ScoringWeights",
    "estimate_cost_latency",
    "estimate_floor_latency_ms",
    "estimate_floor_monthly_usd",
    "evaluate_non_rag_suitability",
    "match_providers_for_candidate",
]
