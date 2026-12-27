"""Typed domain and application exception hierarchy for RAGForge AI."""

from __future__ import annotations

from typing import Any


class RAGForgeError(Exception):
    """Base error for all RAGForge AI domain, validation, and governance failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "RAGFORGE_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.details: dict[str, Any] = details or {}


class ConfigurationError(RAGForgeError):
    """Raised when typed runtime configuration is invalid or incomplete."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="CONFIGURATION_ERROR", details=details)


class SchemaValidationError(RAGForgeError):
    """Raised when a structured artifact fails Pydantic or JSON Schema validation."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="SCHEMA_VALIDATION_ERROR", details=details)


class GateViolationError(RAGForgeError):
    """Raised when a lifecycle quality gate cannot be satisfied."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="GATE_VIOLATION", details=details)


class StateTransitionError(RAGForgeError):
    """Raised when an illegal lifecycle state transition is attempted."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="ILLEGAL_STATE_TRANSITION", details=details)


class ApprovalRequiredError(RAGForgeError):
    """Raised when an operation requires explicit human owner approval first."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="APPROVAL_REQUIRED", details=details)


class ConcurrencyConflictError(RAGForgeError):
    """Raised when an optimistic-locking revision_etag check fails on write."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="CONCURRENCY_CONFLICT", details=details)


class ImmutableArtifactError(RAGForgeError):
    """Raised when attempting to overwrite an immutable approved snapshot."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="IMMUTABLE_ARTIFACT", details=details)
