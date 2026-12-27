"""Shared domain primitives, provenance, evidence categories, and versioned base models."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1.0.0"
SUPPORTED_SCHEMA_MAJOR = 1

EvidenceCategory = Literal[
    "user_declared",
    "system_observed",
    "assumption_inferred",
]
RequirementStatus = Literal[
    "confirmed",
    "assumed",
    "unknown",
    "not_applicable",
]
ConfidenceLevel = Literal["high", "medium", "low", "unknown"]


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(tz=UTC)


def parse_schema_major(version: str) -> int:
    """Parse and validate a semver `MAJOR.MINOR.PATCH` string and return MAJOR."""
    parts = version.strip().split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError(f"Invalid semantic schema_version '{version}'; expected MAJOR.MINOR.PATCH")
    return int(parts[0])


class RAGForgeModel(BaseModel):
    """Strict base model for all RAGForge AI structured domain entities."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class VersionedArtifact(RAGForgeModel):
    """Base contract for persisted versioned artifacts with schema compatibility checks."""

    schema_version: str = Field(default=SCHEMA_VERSION)
    artifact_version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("schema_version")
    @classmethod
    def _validate_schema_version(cls, value: str) -> str:
        major = parse_schema_major(value)
        if major != SUPPORTED_SCHEMA_MAJOR:
            raise ValueError(
                f"Unsupported schema_version '{value}'; supported major version is "
                f"{SUPPORTED_SCHEMA_MAJOR}.x.x"
            )
        return value


class ProvenanceRecord(RAGForgeModel):
    """Tracks origin, evidence category, confidence, and review attribution for any fact."""

    category: EvidenceCategory
    source: str = Field(min_length=1)
    confidence: ConfidenceLevel = "medium"
    recorded_at: datetime = Field(default_factory=utc_now)
    reviewer: str | None = None
    prompting_answer_ref: str | None = None
    notes: str | None = None


class EvidenceRecord(RAGForgeModel):
    """Discrete attributed evidence item kept distinct from assumptions and declarations."""

    evidence_id: str = Field(min_length=1)
    category: EvidenceCategory
    summary: str = Field(min_length=1)
    source_ref: str = Field(min_length=1)
    confidence: ConfidenceLevel = "medium"
    recorded_at: datetime = Field(default_factory=utc_now)
    reviewer: str | None = None
    sample_size: int | None = Field(default=None, ge=0)
    limitations: list[str] = Field(default_factory=list)
