"""Pure execution-plan projection from action plans and portfolio snapshots."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math
from typing import Any

from panfeng.contracts import EvidenceStatus
from panfeng.portfolio.ledger import PortfolioSnapshot


_ALLOWED_INTRADAY_EVIDENCE_STATUSES = frozenset(
    status.value for status in EvidenceStatus if status is not EvidenceStatus.UNKNOWN
)
_ALLOWED_NEXT_DAY_PLANS = frozenset({"high_open", "flat_open", "low_open"})


@dataclass(frozen=True)
class ExecutionPlan:
    action_type: str
    trigger_price: float | None
    entry_band: tuple[float, float] | None
    no_chase: bool
    pressure: float | None
    invalidation: float | None
    size: int
    sellable_quantity: int
    locked_quantity: int
    intraday_evidence_status: str
    next_day_plan: str
    executable: bool
    reason_codes: tuple[str, ...]
    research_only: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_type": self.action_type,
            "trigger_price": self.trigger_price,
            "entry_band": None if self.entry_band is None else list(self.entry_band),
            "no_chase": self.no_chase,
            "pressure": self.pressure,
            "invalidation": self.invalidation,
            "size": self.size,
            "sellable_quantity": self.sellable_quantity,
            "locked_quantity": self.locked_quantity,
            "intraday_evidence_status": self.intraday_evidence_status,
            "next_day_plan": self.next_day_plan,
            "executable": self.executable,
            "reason_codes": list(self.reason_codes),
            "research_only": True,
        }


def project_execution_plan(
    action_plan: object,
    portfolio_snapshot: PortfolioSnapshot | None = None,
    *,
    size: int,
    sellable_quantity: int | None = None,
    locked_quantity: int | None = None,
    intraday_evidence_status: str,
    next_day_plan: str,
) -> ExecutionPlan:
    action = _text(
        _value(action_plan, "action", _value(action_plan, "action_type", "no_action")),
        field="action_type",
    )
    entry_band = _entry_band(_value(action_plan, "entry_band", None))
    no_chase = _bool(_value(action_plan, "no_chase", False), field="no_chase")
    pressure = _number_or_none(_value(action_plan, "pressure", None), field="pressure")
    invalidation = _number_or_none(
        _value(action_plan, "invalidation", None), field="invalidation"
    )
    action_executable = _bool(
        _value(action_plan, "executable", False), field="executable"
    )
    action_reason_codes = _reason_codes(_value(action_plan, "reason_codes", ()))
    if action in {"open", "add"} and (pressure is None or invalidation is None):
        action_reason_codes = _unique_codes(
            (*action_reason_codes, "required_action_levels_missing")
        )

    if next_day_plan not in _ALLOWED_NEXT_DAY_PLANS:
        raise ValueError("next_day_plan must be one of high_open, flat_open, low_open")
    if intraday_evidence_status not in _ALLOWED_INTRADAY_EVIDENCE_STATUSES:
        raise ValueError("intraday_evidence_status must be a known evidence status")
    if isinstance(size, bool) or not isinstance(size, int):
        raise ValueError("size must be an integer")
    if size < 0:
        raise ValueError("size must be non-negative")

    resolved_sellable, resolved_locked = _portfolio_quantities(
        portfolio_snapshot,
        sellable_quantity=sellable_quantity,
        locked_quantity=locked_quantity,
    )

    reasons: list[str] = []
    if not action_executable:
        reasons.extend(action_reason_codes or ("action_plan_blocked",))
    elif action in {"open", "add"} and (pressure is None or invalidation is None):
        reasons.append("required_action_levels_missing")
    if intraday_evidence_status != "available":
        reasons.append("intraday_evidence_blocked")
    if size == 0:
        reasons.append("non_positive_size")
    if entry_band is not None and entry_band[0] >= entry_band[1]:
        reasons.append("invalid_entry_band")

    executable = (
        action_executable
        and intraday_evidence_status == "available"
        and size > 0
        and entry_band is not None
        and entry_band[0] < entry_band[1]
        and not (
            action in {"open", "add"} and (pressure is None or invalidation is None)
        )
    )

    return ExecutionPlan(
        action_type=action,
        trigger_price=None if entry_band is None else entry_band[0],
        entry_band=entry_band,
        no_chase=no_chase,
        pressure=pressure,
        invalidation=invalidation,
        size=size,
        sellable_quantity=resolved_sellable,
        locked_quantity=resolved_locked,
        intraday_evidence_status=intraday_evidence_status,
        next_day_plan=next_day_plan,
        executable=executable,
        reason_codes=_unique_codes(reasons),
    )


def _portfolio_quantities(
    portfolio_snapshot: PortfolioSnapshot | None,
    *,
    sellable_quantity: int | None,
    locked_quantity: int | None,
) -> tuple[int, int]:
    if portfolio_snapshot is None:
        if sellable_quantity is None and locked_quantity is None:
            return 0, 0
        if sellable_quantity is None or locked_quantity is None:
            raise ValueError(
                "sellable_quantity and locked_quantity must both be provided when portfolio_snapshot is omitted"
            )
        return _non_negative_int(
            sellable_quantity, field="sellable_quantity"
        ), _non_negative_int(locked_quantity, field="locked_quantity")
    if not isinstance(portfolio_snapshot, PortfolioSnapshot):
        raise ValueError("portfolio_snapshot must be a PortfolioSnapshot")
    if sellable_quantity is not None or locked_quantity is not None:
        if sellable_quantity is None or locked_quantity is None:
            raise ValueError(
                "sellable_quantity and locked_quantity must both be provided together"
            )
        return _non_negative_int(
            sellable_quantity, field="sellable_quantity"
        ), _non_negative_int(locked_quantity, field="locked_quantity")
    if len(portfolio_snapshot.positions) == 0:
        return 0, 0
    if len(portfolio_snapshot.positions) > 1:
        raise ValueError(
            "portfolio_snapshot must contain one position when quantities are omitted"
        )
    position = portfolio_snapshot.positions[0]
    return position.sellable_quantity, position.locked_quantity


def _entry_band(value: object) -> tuple[float, float] | None:
    if value is None:
        return None
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError("entry_band must contain two numbers")
    low = _number(value[0], field="entry_band[0]")
    high = _number(value[1], field="entry_band[1]")
    return (low, high)


def _reason_codes(value: object) -> tuple[str, ...]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return _unique_codes([_text(item, field="reason_codes") for item in value])
    if value is None:
        return ()
    return (_text(value, field="reason_codes"),)


def _value(value: object, key: str, default: object) -> object:
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


def _text(value: object, *, field: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError(f"{field} must be a non-empty string")


def _bool(value: object, *, field: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError(f"{field} must be boolean")


def _number(value: object, *, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field} must be finite")
    return result


def _number_or_none(value: object, *, field: str) -> float | None:
    if value is None:
        return None
    return _number(value, field=field)


def _non_negative_int(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _unique_codes(values: object) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    if isinstance(values, (str, bytes)):
        iterable: Sequence[object] = (values,)
    elif isinstance(values, Sequence):
        iterable = values
    else:
        iterable = tuple(values)  # type: ignore[arg-type]
    for value in iterable:
        code = _text(value, field="reason_codes")
        if code not in seen:
            seen.add(code)
            ordered.append(code)
    return tuple(ordered)
