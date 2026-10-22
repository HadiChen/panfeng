"""The one computation protocol every extended indicator must report through.

P2-1 asks for a single indicator protocol.  The reason it exists is auditability:
a bare number cannot tell you *how* it was produced, so it cannot be compared
against another run, another source, or another adjustment mode.  Every producer
therefore returns an :class:`IndicatorResult` carrying the algorithm identity,
the parameters, the window, a digest of the exact input slice, the adjustment
mode, the data date, the calculation time, a status and a confidence.

Two rules are enforced here rather than left to each producer:

- ``unknown`` results must carry a reason and must not carry values.  An unknown
  indicator with a number attached is worse than no indicator at all, because
  downstream code will treat the number as real.
- A warm-up shortfall is ``unknown``, never a forward-filled or synthetic value.
  Manufacturing warm-up values invents facts the market never printed.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Mapping


class IndicatorStatus(StrEnum):
    OK = "ok"
    UNKNOWN = "unknown"


def _required_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


@dataclass(frozen=True)
class IndicatorResult:
    name: str
    status: IndicatorStatus
    algorithm: str
    algorithm_version: str
    parameters: Mapping[str, Any]
    window: int
    input_digest: str
    adjustment_mode: str
    data_date: str
    calculated_at: datetime
    confidence: float
    values: Mapping[str, Any]
    error: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _required_text(self.name, "name"))
        object.__setattr__(
            self, "algorithm", _required_text(self.algorithm, "algorithm")
        )
        object.__setattr__(
            self,
            "algorithm_version",
            _required_text(self.algorithm_version, "algorithm_version"),
        )
        object.__setattr__(
            self,
            "adjustment_mode",
            _required_text(self.adjustment_mode, "adjustment_mode"),
        )
        object.__setattr__(
            self, "data_date", _required_text(self.data_date, "data_date")
        )
        object.__setattr__(
            self, "input_digest", _required_text(self.input_digest, "input_digest")
        )
        if not isinstance(self.status, IndicatorStatus):
            raise ValueError("status must be an IndicatorStatus")
        if (
            isinstance(self.window, bool)
            or not isinstance(self.window, int)
            or self.window <= 0
        ):
            raise ValueError("window must be a positive integer")
        if not isinstance(self.calculated_at, datetime):
            raise ValueError("calculated_at must be a datetime")
        if (
            isinstance(self.confidence, bool)
            or not isinstance(self.confidence, (int, float))
            or not 0.0 <= float(self.confidence) <= 1.0
        ):
            raise ValueError("confidence must be a number between 0 and 1")
        if not isinstance(self.parameters, Mapping):
            raise ValueError("parameters must be a mapping")
        if not isinstance(self.values, Mapping):
            raise ValueError("values must be a mapping")

        if self.status is IndicatorStatus.UNKNOWN:
            if self.values:
                raise ValueError("unknown results must not carry values")
            _required_text(self.error or "", "error")
        elif self.error is not None:
            raise ValueError("ok results must not carry an error")

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "status": self.status.value,
            "algorithm": self.algorithm,
            "algorithm_version": self.algorithm_version,
            "parameters": dict(self.parameters),
            "window": self.window,
            "input_digest": self.input_digest,
            "adjustment_mode": self.adjustment_mode,
            "data_date": self.data_date,
            "calculated_at": self.calculated_at.isoformat(),
            "confidence": self.confidence,
            "values": dict(self.values),
            "error": self.error,
        }


def slice_digest(values: list[float]) -> str:
    """Digest the exact slice a producer consumed, so two runs can be compared."""

    return hashlib.sha256(
        ",".join(f"{float(value):.6f}" for value in values).encode("utf-8")
    ).hexdigest()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def confidence_from_depth(available_points: int, required_points: int) -> float:
    """Scale confidence by how much history actually fed the result.

    A producer that only just clears its warm-up is not as trustworthy as one
    with a long window behind it, and saying so beats a constant 1.0.
    """

    if required_points <= 0:
        return 0.0
    return round(min(1.0, available_points / required_points), 6)


def unknown_result(
    *,
    name: str,
    algorithm: str,
    algorithm_version: str,
    parameters: Mapping[str, Any],
    window: int,
    input_digest: str,
    adjustment_mode: str,
    data_date: str,
    confidence: float,
    error: str,
) -> IndicatorResult:
    return IndicatorResult(
        name=name,
        status=IndicatorStatus.UNKNOWN,
        algorithm=algorithm,
        algorithm_version=algorithm_version,
        parameters=parameters,
        window=window,
        input_digest=input_digest,
        adjustment_mode=adjustment_mode,
        data_date=data_date,
        calculated_at=now_utc(),
        confidence=confidence,
        values={},
        error=error,
    )
