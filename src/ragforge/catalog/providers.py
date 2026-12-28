"""Versioned technology provider capability registry and compatibility filter (RF-007)."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

import yaml
from pydantic import Field

from ragforge.domain import (
    DeploymentModel,
    ProviderCapability,
    ProviderCategory,
    RAGForgeModel,
)
from ragforge.errors import SchemaValidationError


class ProviderExclusion(RAGForgeModel):
    """Explicit reason why a registered provider failed a compatibility requirement."""

    provider_id: str
    reason: str


class ProviderFilterResult(RAGForgeModel):
    """Structured result separating compatible providers from explicitly excluded ones."""

    category: ProviderCategory
    compatible: list[ProviderCapability] = Field(default_factory=list)
    excluded: list[ProviderExclusion] = Field(default_factory=list)


class ProviderVerificationNotice(RAGForgeModel):
    """Honesty notice surfacing unverified or non-operational registry entries (Sec 17.2)."""

    provider_id: str
    verification_status: str
    operational_implemented: bool
    note: str


class ProviderRegistry:
    """Versioned, source-attributed technology provider registry."""

    def __init__(
        self,
        version: str,
        providers: list[ProviderCapability],
        handbook_baseline: str = "",
    ) -> None:
        self.version = version
        self.handbook_baseline = handbook_baseline
        self._providers: list[ProviderCapability] = []
        self._by_id: dict[str, ProviderCapability] = {}

        for provider in providers:
            if provider.provider_id in self._by_id:
                raise SchemaValidationError(
                    f"Duplicate provider_id '{provider.provider_id}' in provider registry"
                )
            if provider.verification_status == "verified" and (
                provider.last_verified is None or not provider.supported_versions
            ):
                raise SchemaValidationError(
                    f"Provider '{provider.provider_id}' marked 'verified' must specify both "
                    "last_verified and supported_versions."
                )
            self._providers.append(provider)
            self._by_id[provider.provider_id] = provider

    @classmethod
    def from_yaml_text(cls, raw_yaml: str) -> ProviderRegistry:
        try:
            parsed = yaml.safe_load(raw_yaml)
        except yaml.YAMLError as exc:
            raise SchemaValidationError(f"Invalid provider registry YAML: {exc}") from exc

        if not isinstance(parsed, dict) or not isinstance(parsed.get("providers"), list):
            raise SchemaValidationError("Provider registry YAML must contain a 'providers' list")

        version = str(parsed.get("registry_version", "1.0.0"))
        baseline = str(parsed.get("handbook_baseline", ""))
        providers = [ProviderCapability.model_validate(item) for item in parsed["providers"]]
        return cls(version=version, providers=providers, handbook_baseline=baseline)

    @classmethod
    def from_file(cls, path: Path) -> ProviderRegistry:
        return cls.from_yaml_text(path.read_text(encoding="utf-8"))

    @classmethod
    def load_default(cls) -> ProviderRegistry:
        data_file = resources.files("ragforge.data").joinpath("providers_v1.yaml")
        return cls.from_yaml_text(data_file.read_text(encoding="utf-8"))

    @property
    def all_providers(self) -> list[ProviderCapability]:
        return list(self._providers)

    def get(self, provider_id: str) -> ProviderCapability:
        try:
            return self._by_id[provider_id]
        except KeyError as exc:
            raise SchemaValidationError(
                f"Unknown provider_id '{provider_id}'",
                details={"known_provider_ids": sorted(self._by_id)},
            ) from exc

    def by_category(self, category: ProviderCategory) -> list[ProviderCapability]:
        return [p for p in self._providers if p.category == category]

    def filter_compatible(
        self,
        *,
        category: ProviderCategory,
        deployment_model: DeploymentModel | None = None,
        requires_hybrid_search: bool = False,
        requires_acl_filtering: bool = False,
        requires_tenant_isolation: bool = False,
        verified_only: bool = False,
    ) -> ProviderFilterResult:
        """Filter providers deterministically and record explicit reasons for every exclusion."""
        compatible: list[ProviderCapability] = []
        excluded: list[ProviderExclusion] = []

        for provider in self.by_category(category):
            reasons: list[str] = []
            if deployment_model is not None and deployment_model not in provider.deployment_models:
                reasons.append(
                    f"does not support deployment_model='{deployment_model}' "
                    f"(supports {provider.deployment_models})"
                )
            if requires_hybrid_search and provider.supports_hybrid_search is not True:
                reasons.append("does not support native hybrid search")
            if requires_acl_filtering and provider.supports_acl_filtering is not True:
                reasons.append("does not confirm retrieval-time ACL filtering")
            if requires_tenant_isolation and provider.supports_tenant_isolation is not True:
                reasons.append("does not confirm tenant isolation")
            if verified_only and provider.verification_status != "verified":
                reasons.append(f"verification_status='{provider.verification_status}' (not verified)")

            if reasons:
                excluded.append(
                    ProviderExclusion(provider_id=provider.provider_id, reason="; ".join(reasons))
                )
            else:
                compatible.append(provider)

        return ProviderFilterResult(
            category=category,
            compatible=compatible,
            excluded=excluded,
        )

    def verification_notices(self, provider_ids: list[str]) -> list[ProviderVerificationNotice]:
        """Flag unverified or non-operational providers explicitly before recommendation/codegen."""
        notices: list[ProviderVerificationNotice] = []
        for pid in provider_ids:
            p = self.get(pid)
            if p.verification_status != "verified" or not p.operational_implemented:
                parts: list[str] = []
                if p.verification_status != "verified":
                    parts.append(
                        f"API/version status is '{p.verification_status}' — verify against "
                        f"{p.official_docs_url} before code generation."
                    )
                if not p.operational_implemented:
                    parts.append(
                        "Registered for architecture intelligence only; runtime adapter not yet implemented."
                    )
                notices.append(
                    ProviderVerificationNotice(
                        provider_id=p.provider_id,
                        verification_status=p.verification_status,
                        operational_implemented=p.operational_implemented,
                        note=" ".join(parts),
                    )
                )
        return notices
