"""Opt-in, secret- and PII-redacted LangSmith observability adapter (Sec 17.10, RF-011)."""

from __future__ import annotations

import os
from typing import Any, Protocol

from ragforge.blueprint.sanitizer import sanitize_value
from ragforge.config import RAGForgeConfig
from ragforge.errors import ConfigurationError


class ObservabilityPort(Protocol):
    """Provider-neutral tracing boundary defaulting strictly to offline no-op."""

    @property
    def enabled(self) -> bool:
        """Return True when external observability tracing is actively enabled."""
        ...

    @property
    def provider(self) -> str:
        """Return active provider name ('noop' or 'langsmith')."""
        ...

    def record_event(
        self,
        name: str,
        *,
        inputs: dict[str, Any],
        outputs: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Sanitize and record a trace event; returns the sanitized payload."""
        ...


class NoOpObservabilityAdapter:
    """Offline default adapter that redacts payloads locally and performs zero network I/O."""

    @property
    def enabled(self) -> bool:
        return False

    @property
    def provider(self) -> str:
        return "noop"

    def record_event(
        self,
        name: str,
        *,
        inputs: dict[str, Any],
        outputs: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_in, _ = sanitize_value(inputs)
        clean_out, _ = sanitize_value(outputs or {})
        clean_meta, _ = sanitize_value(metadata or {})
        return {
            "provider": self.provider,
            "name": name,
            "inputs": clean_in,
            "outputs": clean_out,
            "metadata": clean_meta,
            "transmitted": False,
        }


class LangSmithObservabilityAdapter:
    """Opt-in LangSmith adapter using Dec 2026 `LANGSMITH_TRACING=true` with mandatory redaction."""

    def __init__(self, *, api_key: str, project_name: str, client: Any | None = None) -> None:
        if not api_key.strip():
            raise ConfigurationError("LangSmithObservabilityAdapter requires a non-empty API key.")
        self._api_key = api_key
        self.project_name = project_name
        self._client = client

    @property
    def enabled(self) -> bool:
        return True

    @property
    def provider(self) -> str:
        return "langsmith"

    def environment_contract(self) -> dict[str, str]:
        """Return modern Dec 2026 LangSmith env vars (never legacy LANGCHAIN_TRACING_V2)."""
        return {
            "LANGSMITH_TRACING": "true",
            "LANGSMITH_PROJECT": self.project_name,
        }

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from langsmith import Client
        except ImportError as exc:
            raise ConfigurationError(
                "Opt-in LangSmith tracing requires the `langsmith` package (install via `uv sync --extra llm`)."
            ) from exc
        os.environ.setdefault("LANGSMITH_TRACING", "true")
        os.environ.setdefault("LANGSMITH_PROJECT", self.project_name)
        self._client = Client(api_key=self._api_key)
        return self._client

    def record_event(
        self,
        name: str,
        *,
        inputs: dict[str, Any],
        outputs: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # Mandatory fail-closed redaction BEFORE any payload touches the LangSmith client.
        clean_in, in_findings = sanitize_value(inputs)
        clean_out, out_findings = sanitize_value(outputs or {})
        clean_meta, meta_findings = sanitize_value(metadata or {})

        client = self._get_client()
        client.create_run(
            name=name,
            run_type="chain",
            project_name=self.project_name,
            inputs=clean_in,
            outputs=clean_out,
            extra={"metadata": clean_meta},
        )
        return {
            "provider": self.provider,
            "project": self.project_name,
            "name": name,
            "inputs": clean_in,
            "outputs": clean_out,
            "metadata": clean_meta,
            "redacted_categories": sorted(set([*in_findings, *out_findings, *meta_findings])),
            "transmitted": True,
        }


def build_observability_adapter(
    config: RAGForgeConfig, *, client: Any | None = None
) -> ObservabilityPort:
    """Return `NoOpObservabilityAdapter` unless `config.langsmith_enabled` is explicitly True."""
    if not config.langsmith_enabled:
        return NoOpObservabilityAdapter()
    if config.langsmith_api_key is None or not config.langsmith_api_key.get_secret_value().strip():
        raise ConfigurationError(
            "RAGFORGE_LANGSMITH_API_KEY is required when RAGFORGE_LANGSMITH_ENABLED=true."
        )
    return LangSmithObservabilityAdapter(
        api_key=config.langsmith_api_key.get_secret_value(),
        project_name=config.langsmith_project,
        client=client,
    )
