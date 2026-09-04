"""Versioned, explicit strategy registry for research-only candidates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class FieldRequirement:
    name: str
    role: str = "required"

    def __post_init__(self) -> None:
        if not self.name.strip() or self.role not in {"required", "supporting", "veto"}:
            raise ValueError("invalid field requirement")


@dataclass(frozen=True)
class OutputContract:
    fields: tuple[str, ...]
    research_only: bool = True

    def __post_init__(self) -> None:
        if not self.fields or any(not field.strip() for field in self.fields):
            raise ValueError("output contract requires fields")
        if self.research_only is not True:
            raise ValueError("strategy outputs must remain research-only")


@dataclass(frozen=True)
class StrategyDefinition:
    strategy_id: str
    strategy_version: str
    family: str
    applicable_market_regimes: tuple[str, ...]
    input_requirements: tuple[FieldRequirement, ...]
    output_contract: OutputContract
    status: str = "enabled"
    evidence_basis: str = "candidate"

    def __post_init__(self) -> None:
        if not self.strategy_id.strip() or not self.strategy_version.strip():
            raise ValueError("strategy id and version are required")
        if not self.family.strip() or not self.applicable_market_regimes:
            raise ValueError("strategy family and regimes are required")
        if self.status not in {"enabled", "paused"}:
            raise ValueError("strategy status must be enabled or paused")


class StrategyRegistry:
    def __init__(self, definitions: tuple[StrategyDefinition, ...] = ()) -> None:
        self._definitions: dict[tuple[str, str], StrategyDefinition] = {}
        for definition in definitions:
            self.register(definition)

    def register(self, definition: StrategyDefinition) -> None:
        key = (definition.strategy_id, definition.strategy_version)
        if key in self._definitions:
            raise ValueError(f"duplicate strategy: {key[0]}@{key[1]}")
        self._definitions[key] = definition

    def get(self, strategy_id: str, strategy_version: str) -> StrategyDefinition:
        try:
            return self._definitions[(strategy_id, strategy_version)]
        except KeyError as exc:
            raise KeyError(
                f"unknown strategy: {strategy_id}@{strategy_version}"
            ) from exc

    def all(self) -> tuple[StrategyDefinition, ...]:
        return tuple(self._definitions.values())

    def enabled(self) -> tuple[StrategyDefinition, ...]:
        return tuple(item for item in self.all() if item.status == "enabled")

    def as_mapping(self) -> Mapping[tuple[str, str], StrategyDefinition]:
        return dict(self._definitions)
