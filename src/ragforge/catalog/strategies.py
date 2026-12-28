"""Data-driven 6-dimensional RAG strategy catalogue and composition compatibility validator (RF-007)."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

import yaml
from pydantic import Field

from ragforge.domain import RAGForgeModel, StrategyDimension, StrategyPattern
from ragforge.errors import SchemaValidationError


class CompositionCompatibilityReport(RAGForgeModel):
    """Deterministic compatibility verdict for a proposed multi-dimensional pattern composition."""

    compatible: bool
    selected_ids: list[str] = Field(default_factory=list)
    violations: list[str] = Field(default_factory=list)
    missing_prerequisites: list[str] = Field(default_factory=list)
    total_complexity: int = Field(default=0, ge=0)


class StrategyCatalog:
    """Versioned loader and compatibility checker over `StrategyPattern` records."""

    def __init__(self, version: str, strategies: list[StrategyPattern]) -> None:
        self.version = version
        self._strategies: list[StrategyPattern] = []
        self._by_id: dict[str, StrategyPattern] = {}

        for strategy in strategies:
            if strategy.strategy_id in self._by_id:
                raise SchemaValidationError(
                    f"Duplicate strategy_id '{strategy.strategy_id}' in strategy catalogue"
                )
            overlap = set(strategy.compatible_with) & set(strategy.incompatible_with)
            if overlap:
                raise SchemaValidationError(
                    f"Strategy '{strategy.strategy_id}' lists {sorted(overlap)} in both "
                    "compatible_with and incompatible_with"
                )
            self._strategies.append(strategy)
            self._by_id[strategy.strategy_id] = strategy

        # Validate referential integrity across all declared relations.
        for strategy in self._strategies:
            for field_name, refs in (
                ("compatible_with", strategy.compatible_with),
                ("incompatible_with", strategy.incompatible_with),
                ("requires", strategy.requires),
            ):
                unknown = [ref for ref in refs if ref not in self._by_id]
                if unknown:
                    raise SchemaValidationError(
                        f"Strategy '{strategy.strategy_id}' has unknown IDs in '{field_name}': {unknown}"
                    )

    @classmethod
    def from_yaml_text(cls, raw_yaml: str) -> StrategyCatalog:
        try:
            parsed = yaml.safe_load(raw_yaml)
        except yaml.YAMLError as exc:
            raise SchemaValidationError(f"Invalid strategy catalogue YAML: {exc}") from exc

        if not isinstance(parsed, dict) or not isinstance(parsed.get("strategies"), list):
            raise SchemaValidationError("Strategy catalogue YAML must contain a 'strategies' list")

        version = str(parsed.get("catalog_version", "1.0.0"))
        patterns = [StrategyPattern.model_validate(item) for item in parsed["strategies"]]
        return cls(version=version, strategies=patterns)

    @classmethod
    def from_file(cls, path: Path) -> StrategyCatalog:
        return cls.from_yaml_text(path.read_text(encoding="utf-8"))

    @classmethod
    def load_default(cls) -> StrategyCatalog:
        data_file = resources.files("ragforge.data").joinpath("strategies_v1.yaml")
        return cls.from_yaml_text(data_file.read_text(encoding="utf-8"))

    @property
    def all_strategies(self) -> list[StrategyPattern]:
        return list(self._strategies)

    def get(self, strategy_id: str) -> StrategyPattern:
        try:
            return self._by_id[strategy_id]
        except KeyError as exc:
            raise SchemaValidationError(
                f"Unknown strategy_id '{strategy_id}'",
                details={"known_strategy_ids": sorted(self._by_id)},
            ) from exc

    def by_dimension(self, dimension: StrategyDimension) -> list[StrategyPattern]:
        return [s for s in self._strategies if s.dimension == dimension]

    def check_composition(self, strategy_ids: list[str]) -> CompositionCompatibilityReport:
        """Deterministically verify symmetric incompatibilities and prerequisites for a pattern set."""
        patterns = [self.get(sid) for sid in strategy_ids]
        selected_set = set(strategy_ids)
        violations: list[str] = []
        missing_prereqs: list[str] = []

        for pattern in patterns:
            for req_id in pattern.requires:
                if req_id not in selected_set:
                    missing_prereqs.append(
                        f"'{pattern.strategy_id}' requires prerequisite '{req_id}'"
                    )
            for other in patterns:
                if other.strategy_id == pattern.strategy_id:
                    continue
                if other.strategy_id in pattern.incompatible_with:
                    pair = tuple(sorted((pattern.strategy_id, other.strategy_id)))
                    msg = f"Incompatible strategy pair: '{pair[0]}' <-> '{pair[1]}'"
                    if msg not in violations:
                        violations.append(msg)

        total_complexity = sum(p.complexity_level for p in patterns)
        return CompositionCompatibilityReport(
            compatible=not violations and not missing_prereqs,
            selected_ids=list(strategy_ids),
            violations=violations,
            missing_prerequisites=missing_prereqs,
            total_complexity=total_complexity,
        )
