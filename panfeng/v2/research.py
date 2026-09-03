"""Research-only versioned v2 contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from panfeng.v2.contracts import (
    CANONICAL_OBJECT_TYPES,
    DecisionStatus,
    SourceGate,
    _coerce_date,
    _coerce_enum,
    _coerce_float,
    _coerce_timestamp,
    _string_tuple,
    _text,
    _timestamp_text,
)


def _version(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("version must be a positive integer")
    return value


@dataclass(frozen=True)
class ResearchThesis:
    thesis_id: str
    version: int
    title: str
    scope: str
    horizon: str
    assumptions: tuple[str, ...]
    invalidation_conditions: tuple[str, ...]
    status: DecisionStatus
    created_at: datetime
    evidence_refs: tuple[str, ...]
    research_only: bool = True
    object_type: str = field(
        default=CANONICAL_OBJECT_TYPES["research_thesis"], init=False
    )

    def __post_init__(self) -> None:
        object.__setattr__(self, "thesis_id", _text(self.thesis_id, "thesis_id"))
        object.__setattr__(self, "version", _version(self.version))
        object.__setattr__(self, "title", _text(self.title, "title"))
        object.__setattr__(self, "scope", _text(self.scope, "scope"))
        object.__setattr__(self, "horizon", _text(self.horizon, "horizon"))
        object.__setattr__(
            self,
            "assumptions",
            _string_tuple(self.assumptions, field_name="assumptions"),
        )
        object.__setattr__(
            self,
            "invalidation_conditions",
            _string_tuple(
                self.invalidation_conditions,
                field_name="invalidation_conditions",
            ),
        )
        object.__setattr__(
            self, "status", _coerce_enum(self.status, DecisionStatus, "status")
        )
        object.__setattr__(
            self, "created_at", _coerce_timestamp(self.created_at, "created_at")
        )
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(self.evidence_refs, field_name="evidence_refs"),
        )
        if self.research_only is not True:
            raise ValueError("research_only must remain true")

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_type": self.object_type,
            "thesis_id": self.thesis_id,
            "version": self.version,
            "title": self.title,
            "scope": self.scope,
            "horizon": self.horizon,
            "assumptions": list(self.assumptions),
            "invalidation_conditions": list(self.invalidation_conditions),
            "status": self.status.value,
            "created_at": _timestamp_text(self.created_at),
            "evidence_refs": list(self.evidence_refs),
            "research_only": True,
        }


@dataclass(frozen=True)
class SectorView:
    view_id: str
    thesis_id: str
    sector_id: str
    version: int
    trade_date: str
    market_regime: str
    sector_stage: str
    relative_strength: float | None
    breadth_evidence: tuple[str, ...]
    core_symbols: tuple[str, ...]
    source_gate: SourceGate
    evidence_refs: tuple[str, ...]
    status: DecisionStatus
    as_of: datetime
    generated_at: datetime
    research_only: bool = True
    object_type: str = field(default=CANONICAL_OBJECT_TYPES["sector_view"], init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "view_id", _text(self.view_id, "view_id"))
        object.__setattr__(self, "thesis_id", _text(self.thesis_id, "thesis_id"))
        object.__setattr__(self, "sector_id", _text(self.sector_id, "sector_id"))
        object.__setattr__(self, "version", _version(self.version))
        object.__setattr__(
            self, "trade_date", _coerce_date(self.trade_date, "trade_date")
        )
        object.__setattr__(
            self, "market_regime", _text(self.market_regime, "market_regime")
        )
        object.__setattr__(
            self, "sector_stage", _text(self.sector_stage, "sector_stage")
        )
        if self.relative_strength is not None:
            object.__setattr__(
                self,
                "relative_strength",
                _coerce_float(self.relative_strength, field_name="relative_strength"),
            )
        object.__setattr__(
            self,
            "breadth_evidence",
            _string_tuple(
                self.breadth_evidence,
                field_name="breadth_evidence",
                allow_empty=True,
            ),
        )
        object.__setattr__(
            self,
            "core_symbols",
            _string_tuple(self.core_symbols, field_name="core_symbols"),
        )
        if not isinstance(self.source_gate, SourceGate):
            raise ValueError("source_gate must be a SourceGate")
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(self.evidence_refs, field_name="evidence_refs"),
        )
        object.__setattr__(
            self, "status", _coerce_enum(self.status, DecisionStatus, "status")
        )
        as_of = _coerce_timestamp(self.as_of, "as_of")
        generated_at = _coerce_timestamp(self.generated_at, "generated_at")
        if generated_at < as_of:
            raise ValueError("generated_at cannot be earlier than as_of")
        object.__setattr__(self, "as_of", as_of)
        object.__setattr__(self, "generated_at", generated_at)
        if self.research_only is not True:
            raise ValueError("research_only must remain true")

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "object_type": self.object_type,
            "view_id": self.view_id,
            "thesis_id": self.thesis_id,
            "sector_id": self.sector_id,
            "version": self.version,
            "trade_date": self.trade_date,
            "market_regime": self.market_regime,
            "sector_stage": self.sector_stage,
            "breadth_evidence": list(self.breadth_evidence),
            "core_symbols": list(self.core_symbols),
            "source_gate": self.source_gate.to_dict(),
            "evidence_refs": list(self.evidence_refs),
            "status": self.status.value,
            "as_of": _timestamp_text(self.as_of),
            "generated_at": _timestamp_text(self.generated_at),
            "research_only": True,
        }
        if self.relative_strength is not None:
            payload["relative_strength"] = self.relative_strength
        return payload


__all__ = ["ResearchThesis", "SectorView"]
