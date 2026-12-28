"""Typed, validated, secret-safe runtime configuration for RAGForge AI."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from ragforge import WORKSPACE_DIR_NAME
from ragforge.errors import ConfigurationError

REDACTED = "***REDACTED***"

EnvironmentName = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
LLMProviderName = Literal["none", "openai", "google_gemini"]


class RAGForgeConfig(BaseSettings):
    """Environment-aware configuration loaded from `RAGFORGE_*` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="RAGFORGE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="forbid",
        frozen=True,
    )

    environment: EnvironmentName = "development"
    workspace_dir: Path = Path(WORKSPACE_DIR_NAME)
    log_level: LogLevel = "INFO"

    # LLM clarification adapter defaults to offline ("none") unless explicitly configured.
    llm_provider: LLMProviderName = "none"
    llm_model: str | None = None
    openai_api_key: SecretStr | None = None
    google_api_key: SecretStr | None = None
    google_vertexai: bool = False

    # LangSmith tracing is strictly opt-in (Section 17.10).
    langsmith_enabled: bool = False
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "ragforge-ai"

    # Local API server defaults to loopback-only (ADR-002).
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:3000",
            "http://localhost:3000",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
        ]
    )

    @field_validator("workspace_dir")
    @classmethod
    def _validate_workspace_dir(cls, value: Path) -> Path:
        if not str(value).strip():
            raise ValueError("workspace_dir cannot be empty")
        if ".." in value.parts:
            raise ValueError("workspace_dir must not contain parent traversal ('..') segments")
        return value

    @field_validator("api_host")
    @classmethod
    def _validate_api_host(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("api_host cannot be empty")
        return cleaned

    @model_validator(mode="after")
    def _validate_cross_field_constraints(self) -> RAGForgeConfig:
        if self.langsmith_enabled and (
            self.langsmith_api_key is None or not self.langsmith_api_key.get_secret_value().strip()
        ):
            raise ValueError(
                "RAGFORGE_LANGSMITH_API_KEY must be set when RAGFORGE_LANGSMITH_ENABLED is true"
            )
        return self

    def safe_summary(self) -> dict[str, Any]:
        """Return a JSON-safe configuration snapshot with all secret fields redacted."""
        return {
            "environment": self.environment,
            "workspace_dir": str(self.workspace_dir),
            "log_level": self.log_level,
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "openai_api_key": REDACTED if self.openai_api_key is not None else None,
            "google_api_key": REDACTED if self.google_api_key is not None else None,
            "google_vertexai": self.google_vertexai,
            "langsmith_enabled": self.langsmith_enabled,
            "langsmith_api_key": REDACTED if self.langsmith_api_key is not None else None,
            "langsmith_project": self.langsmith_project,
            "api_host": self.api_host,
            "api_port": self.api_port,
        }


def load_config(**overrides: Any) -> RAGForgeConfig:
    """Load and validate `RAGForgeConfig`, converting Pydantic errors to `ConfigurationError`."""
    try:
        return RAGForgeConfig(**overrides)
    except ValidationError as exc:
        raise ConfigurationError(
            f"Invalid RAGForge AI configuration: {exc}",
            details={"errors": exc.errors(include_input=False)},
        ) from exc
