"""6-dimensional RAG strategy taxonomy and verified provider capability models (Sec 4, 6, A.1/A.2)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field, field_validator

from ragforge.domain.common import RAGForgeModel

StrategyDimension = Literal[
    "retrieval_architecture",
    "query_transformation",
    "retrieval_enhancement",
    "orchestration",
    "knowledge_modality",
    "reasoning_pattern",
]

VerificationStatus = Literal[
    "verified",
    "needs_version_validation",
    "unverified",
    "deprecated",
]

ProviderCategory = Literal[
    "llm",
    "embedding",
    "reranker",
    "vector_database",
    "lexical_search",
    "graph_database",
    "document_processing",
    "backend",
    "relational_storage",
    "observability",
    "deployment",
]

DeploymentModel = Literal[
    "cloud_managed",
    "private_cloud",
    "self_hosted",
    "on_premises",
    "hybrid",
]


class StrategyPattern(RAGForgeModel):
    """Data-driven composable RAG strategy pattern (Sec 4.6, Appendix A.1)."""

    strategy_id: str = Field(min_length=1, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1)
    dimension: StrategyDimension
    description: str = Field(min_length=1)
    capabilities: list[str] = Field(default_factory=list)
    when_to_use: list[str] = Field(default_factory=list)
    when_not_to_use: list[str] = Field(default_factory=list)
    compatible_with: list[str] = Field(default_factory=list)
    incompatible_with: list[str] = Field(default_factory=list)
    requires: list[str] = Field(default_factory=list)
    complexity_level: int = Field(default=1, ge=1, le=5)
    benefits: list[str] = Field(default_factory=list)
    costs: list[str] = Field(default_factory=list)
    required_metrics: list[str] = Field(default_factory=list)
    lifecycle_status: Literal["active", "experimental", "deprecated"] = "active"
    catalog_version: str = Field(default="1.0.0", min_length=1)


class ProviderCapability(RAGForgeModel):
    """Source-attributed technology provider registry entry (Sec 6.2–6.4, Appendix A.2)."""

    provider_id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1)
    category: ProviderCategory
    capabilities: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    framework_integration: str | None = None
    package_name: str | None = None
    supported_versions: str | None = None
    python_compatibility: str | None = None
    deployment_models: list[DeploymentModel] = Field(default_factory=list)
    supports_metadata_filtering: bool | None = None
    supports_hybrid_search: bool | None = None
    supports_tenant_isolation: bool | None = None
    supports_acl_filtering: bool | None = None
    official_docs_url: str = Field(min_length=1)
    verification_status: VerificationStatus = "needs_version_validation"
    last_verified: date | None = None
    operational_implemented: bool = False

    @field_validator("official_docs_url")
    @classmethod
    def _validate_docs_url(cls, value: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise ValueError("official_docs_url must be a valid http(s) URL")
        return value
