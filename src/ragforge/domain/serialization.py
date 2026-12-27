"""YAML/JSON serialization, schema version checks, migration hooks, and JSON Schema export."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ragforge.domain.catalog import ProviderCapability, StrategyPattern
from ragforge.domain.common import (
    SCHEMA_VERSION,
    SUPPORTED_SCHEMA_MAJOR,
    EvidenceRecord,
    RAGForgeModel,
    VersionedArtifact,
    parse_schema_major,
)
from ragforge.domain.decision import (
    ArchitectureCandidate,
    ArchitectureDecision,
    DecisionTrace,
    EvaluationPlan,
    Project,
    SolutionBlueprint,
)
from ragforge.domain.discovery import (
    DataReadinessEvidence,
    DataSource,
    DiscoveryQuestion,
    Requirement,
    RiskAssessment,
    UseCaseSpecification,
)
from ragforge.domain.states import Approval
from ragforge.errors import SchemaValidationError

MigrationFunc = Callable[[dict[str, Any]], dict[str, Any]]

CANONICAL_MODELS: dict[str, type[RAGForgeModel]] = {
    "project": Project,
    "discovery_question": DiscoveryQuestion,
    "requirement": Requirement,
    "use_case_specification": UseCaseSpecification,
    "data_source": DataSource,
    "data_readiness_evidence": DataReadinessEvidence,
    "risk_assessment": RiskAssessment,
    "evidence_record": EvidenceRecord,
    "strategy_pattern": StrategyPattern,
    "architecture_candidate": ArchitectureCandidate,
    "decision_trace": DecisionTrace,
    "architecture_decision": ArchitectureDecision,
    "provider_capability": ProviderCapability,
    "solution_blueprint": SolutionBlueprint,
    "approval": Approval,
    "evaluation_plan": EvaluationPlan,
}

# Registered explicit migrations keyed by (model_name, from_schema_version).
# Example: upgrades pre-1.0 draft payloads safely without mutating stored originals.
SCHEMA_MIGRATIONS: dict[tuple[str, str], MigrationFunc] = {}


def _migrate_v0_9_to_v1_0(payload: dict[str, Any]) -> dict[str, Any]:
    """Upgrade legacy 0.9.0 artifact payloads to canonical 1.0.0 schema."""
    migrated = dict(payload)
    migrated["schema_version"] = SCHEMA_VERSION
    return migrated


for _name, _cls in CANONICAL_MODELS.items():
    if issubclass(_cls, VersionedArtifact):
        SCHEMA_MIGRATIONS[(_name, "0.9.0")] = _migrate_v0_9_to_v1_0


def migrate_payload(model_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Apply registered migrations for a versioned payload and reject unsupported versions."""
    if model_name not in CANONICAL_MODELS:
        raise SchemaValidationError(
            f"Unknown canonical schema '{model_name}'",
            details={"known_schemas": sorted(CANONICAL_MODELS)},
        )

    model_cls = CANONICAL_MODELS[model_name]
    if not issubclass(model_cls, VersionedArtifact):
        return dict(payload)

    current = dict(payload)
    raw_version = current.get("schema_version")
    if raw_version is None:
        raise SchemaValidationError(
            f"Missing required 'schema_version' field for '{model_name}'",
            details={"model": model_name, "expected_version": SCHEMA_VERSION},
        )
    if not isinstance(raw_version, str):
        raise SchemaValidationError(
            f"Invalid non-string 'schema_version' for '{model_name}'",
            details={"model": model_name},
        )

    # Apply chained migrations if registered.
    visited: set[str] = set()
    version = raw_version
    while (model_name, version) in SCHEMA_MIGRATIONS:
        if version in visited:
            raise SchemaValidationError(
                f"Detected cyclic schema migration for '{model_name}' at version '{version}'"
            )
        visited.add(version)
        current = SCHEMA_MIGRATIONS[(model_name, version)](current)
        next_version = current.get("schema_version")
        if not isinstance(next_version, str):
            raise SchemaValidationError(
                f"Migration for '{model_name}' from '{version}' produced invalid schema_version"
            )
        version = next_version

    try:
        major = parse_schema_major(version)
    except ValueError as exc:
        raise SchemaValidationError(str(exc), details={"model": model_name}) from exc

    if major != SUPPORTED_SCHEMA_MAJOR:
        raise SchemaValidationError(
            f"Unsupported schema_version '{version}' for '{model_name}'; "
            f"supported major version is {SUPPORTED_SCHEMA_MAJOR}.x.x",
            details={
                "model": model_name,
                "found_version": version,
                "supported_major": SUPPORTED_SCHEMA_MAJOR,
            },
        )
    return current


def validate_payload[TModel: RAGForgeModel](
    model_cls: type[TModel], payload: dict[str, Any]
) -> TModel:
    """Validate a Python dict into a canonical model, applying migrations if registered."""
    model_name = next((k for k, v in CANONICAL_MODELS.items() if v is model_cls), None)
    data = migrate_payload(model_name, payload) if model_name is not None else payload
    try:
        return model_cls.model_validate(data)
    except ValidationError as exc:
        raise SchemaValidationError(
            f"Validation failed for {model_cls.__name__}: {exc}",
            details={"model": model_cls.__name__, "errors": exc.errors(include_input=False)},
        ) from exc


def dump_json(model: RAGForgeModel, *, indent: int | None = 2) -> str:
    """Serialize a canonical model to deterministic JSON."""
    return model.model_dump_json(indent=indent)


def load_json[TModel: RAGForgeModel](raw: str, model_cls: type[TModel]) -> TModel:
    """Parse JSON and validate into `model_cls` with actionable errors."""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SchemaValidationError(
            f"Invalid JSON for {model_cls.__name__}: {exc}",
            details={"model": model_cls.__name__},
        ) from exc
    if not isinstance(parsed, dict):
        raise SchemaValidationError(
            f"Expected JSON object for {model_cls.__name__}, got {type(parsed).__name__}"
        )
    return validate_payload(model_cls, parsed)


def dump_yaml(model: RAGForgeModel) -> str:
    """Serialize a canonical model to Git-friendly YAML using JSON-mode primitives."""
    data = model.model_dump(mode="json")
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def load_yaml[TModel: RAGForgeModel](raw: str, model_cls: type[TModel]) -> TModel:
    """Parse YAML safely and validate into `model_cls` with actionable errors."""
    try:
        parsed = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise SchemaValidationError(
            f"Invalid YAML for {model_cls.__name__}: {exc}",
            details={"model": model_cls.__name__},
        ) from exc
    if not isinstance(parsed, dict):
        raise SchemaValidationError(
            f"Expected YAML mapping for {model_cls.__name__}, got {type(parsed).__name__}"
        )
    return validate_payload(model_cls, parsed)


def export_json_schemas(output_dir: Path) -> list[Path]:
    """Export JSON Schema (draft 2020-12) files for every canonical model."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, model_cls in sorted(CANONICAL_MODELS.items()):
        schema = model_cls.model_json_schema()
        schema["$id"] = f"https://ragforge.ai/schemas/{SCHEMA_VERSION}/{name}.schema.json"
        target = output_dir / f"{name}.schema.json"
        target.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written.append(target)
    return written
