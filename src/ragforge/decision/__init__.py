"""Decision module: deterministic constraint normalization, non-RAG checks, and candidate composition."""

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

__all__ = [
    "RULESET_VERSION",
    "CandidateGenerationResult",
    "CandidateGenerator",
    "ConstraintEngine",
    "NormalizedRequirements",
    "estimate_floor_latency_ms",
    "estimate_floor_monthly_usd",
    "evaluate_non_rag_suitability",
    "match_providers_for_candidate",
]
