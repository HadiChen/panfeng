"""Pure execution-plan projection from action plans and portfolio snapshots."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
import math
from typing import Any

from panfeng.contracts import (
    BUY_DIRECTION_ACTIONS,
    ActionPlan,
    ActionType,
    EvidenceStatus,
    SELL_DIRECTION_ACTIONS,
)
from panfeng.portfolio.ledger import PortfolioSnapshot
from panfeng.portfolio.t1 import NextDayScenarios, TActionPlan


_ALLOWED_INTRADAY_EVIDENCE_STATUSES = frozenset(
    status.value for status in EvidenceStatus if status is not EvidenceStatus.UNKNOWN
)
_ALLOWED_NEXT_DAY_PLANS = frozenset({"high_open", "flat_open", "low_open"})

# Batch 43 (TODO:425): the three plan fields whose source this batch pins.
# - position_ratio: denominator = total equity (cost basis, disclosed), never
#   a silently invented market-value basis.
# - strategy_conditions: the strategy's own condition names from SETUP_SPECS
#   (names only -- thresholds live in the evaluator, not copied here).
# - execution_constraints: the candidate-level ExecutionRisk payload, carried
#   report-only; this module never resizes on it (see execution_constraints.py
#   module docstring for why resizing is a caller policy question).
_STRATEGY_CONDITION_KEYS = ("required", "supporting", "veto")

# Which way an order would go, derived from the action.  Kept explicit rather
# than left for every reader of the report to re-derive: a T action contains a
# buy leg even though its classification sounds like managing a holding, and
# ``temporary_exit_watch`` is a sell-side posture that no longer places an
# order itself.
# P0-2: direction subsets now come from contracts (was a literal copy).
_BUY_ACTIONS = BUY_DIRECTION_ACTIONS
_SELL_ACTIONS = SELL_DIRECTION_ACTIONS


def _order_side(action: str) -> str:
    if action in _BUY_ACTIONS:
        return "buy"
    if action in _SELL_ACTIONS:
        return "sell"
    return "none"


# --- Limit order pricing (plan v2 §3.1) -----------------------------------
# Every leg gets a deterministic order price from data the plan already
# carries.  Style values:
#   * ``limit``  - a day-valid limit order; the paper round matches it only on
#     the previous-close batch by bar touch (broker.match_orders).
#   * ``market`` - an already-triggered stop clearance; keeps the legacy
#     benchmark fill (open/close ± slippage).  There is no resting stop order
#     in this system, so giving it a limit price would invent one.
#   * ``None``   - legacy/unsupported leg (G3 T legs, observation lands);
#     the order layer falls back to the legacy benchmark fill.
_ORDER_TICK = Decimal("0.01")


def _tick(value: float, rounding: str) -> Decimal:
    return Decimal(str(value)).quantize(_ORDER_TICK, rounding=rounding)


def _limit_order_terms(
    action: str,
    action_source: str | None,
    current_price: float | None,
    entry_band: tuple[float, float] | None,
    pressure: float | None,
) -> tuple[float | None, str | None]:
    """Deterministic ``(order_price, order_style)`` for one plan leg.

    - ``position_stop_exit`` / ``position_stop_reduce``: the stop ruling has
      already fired; the plan clears at the next benchmark (``market``).
    - ``open`` / ``add``: buy limit clamped to the tick-safe band —
      ``ceil_tick(band_low) <= round_tick(current_price) <= floor_tick(band_high)``.
      A missing current price or an empty tick range returns ``limit`` with
      ``order_price=None`` so the order layer refuses it (fail-closed).
    - ``profit_reduce``: sell limit at ``pressure``; falls back to the current
      price when the trigger had no pressure level (top_structure path).
    - everything else (T legs, observation-only lands): ``(None, None)``.
    """
    if action_source in {"position_stop_exit", "position_stop_reduce"}:
        return None, "market"
    if action in {"open", "add"}:
        if current_price is None or entry_band is None:
            return None, "limit"
        low = _tick(entry_band[0], ROUND_CEILING)
        high = _tick(entry_band[1], ROUND_FLOOR)
        if low > high:
            return None, "limit"
        price = _tick(current_price, ROUND_HALF_UP)
        if price < low:
            price = low
        elif price > high:
            price = high
        return float(price), "limit"
    if action_source == "profit_reduce":
        anchor = pressure if pressure is not None else current_price
        if anchor is None:
            return None, "limit"
        return float(_tick(anchor, ROUND_HALF_UP)), "limit"
    return None, None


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
    next_day_scenarios: NextDayScenarios | None = None
    t_action: TActionPlan | None = None
    research_only: bool = True
    position_ratio: dict[str, Any] | None = None
    strategy_conditions: dict[str, tuple[str, ...]] | None = None
    execution_constraints: Mapping[str, Any] | None = None
    action_source: str | None = None
    action_source_detail: Mapping[str, Any] | None = None
    current_price: float | None = None
    order_price: float | None = None
    order_style: str | None = None
    order_validity: str | None = None

    @property
    def order_side(self) -> str:
        return _order_side(self.action_type)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "action_type": self.action_type,
            "order_side": self.order_side,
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
            "next_day_scenarios": (
                None
                if self.next_day_scenarios is None
                else [item.kind for item in self.next_day_scenarios.as_tuple()]
            ),
            "t_action": None if self.t_action is None else self.t_action.kind,
            "position_ratio": self.position_ratio,
            "strategy_conditions": (
                None
                if self.strategy_conditions is None
                else {
                    key: list(values)
                    for key, values in self.strategy_conditions.items()
                }
            ),
            "execution_constraints": (
                None
                if self.execution_constraints is None
                else dict(self.execution_constraints)
            ),
            "executable": self.executable,
            "reason_codes": list(self.reason_codes),
            "research_only": True,
        }
        if self.action_source is not None:
            payload["action_source"] = self.action_source
        if self.action_source_detail is not None:
            payload["action_source_detail"] = dict(self.action_source_detail)
        if self.current_price is not None:
            payload["current_price"] = self.current_price
        if self.order_price is not None:
            payload["order_price"] = self.order_price
        if self.order_style is not None:
            payload["order_style"] = self.order_style
        if self.order_validity is not None:
            payload["order_validity"] = self.order_validity
        return payload


def project_execution_plan(
    action_plan: ActionPlan,
    portfolio_snapshot: PortfolioSnapshot | None = None,
    *,
    size: int,
    sellable_quantity: int | None = None,
    locked_quantity: int | None = None,
    intraday_evidence_status: str,
    next_day_plan: str,
    next_day_scenarios: NextDayScenarios | None = None,
    t_action: TActionPlan | None = None,
    strategy_conditions: Mapping[str, Sequence[str]] | None = None,
    execution_constraints: Mapping[str, Any] | None = None,
    action_source: str | None = None,
    action_source_detail: Mapping[str, Any] | None = None,
) -> ExecutionPlan:
    if not isinstance(action_plan, ActionPlan):
        raise ValueError("action_plan must be the canonical ActionPlan")
    action = action_plan.action_type.value
    entry_band = action_plan.entry_band
    no_chase = action_plan.no_chase
    pressure = action_plan.pressure
    invalidation = action_plan.invalidation
    action_executable = action_plan.executable
    action_reason_codes = action_plan.reason_codes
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

    # Batch 43 (TODO:425): validate and normalise the three residual fields
    # before any gating decision reads them.  All validation is fail-closed.
    conditions = _strategy_conditions(strategy_conditions)
    constraints = _execution_constraints(execution_constraints)
    ratio = _position_ratio(
        action_plan,
        portfolio_snapshot,
        action=action,
        size=size,
    )

    reasons: list[str] = []
    if not action_executable:
        reasons.extend(action_reason_codes or ("action_plan_blocked",))
    elif action in {"open", "add"} and (pressure is None or invalidation is None):
        reasons.append("required_action_levels_missing")
    if action in {"open", "add"} and conditions is None:
        # The strategy's own condition set is the semantics of the order; an
        # open/add without it would leave the plan to be improvised.
        reasons.append("strategy_conditions_missing")
    if size > 0 and ratio is None:
        reasons.append("position_ratio_unavailable")
    if intraday_evidence_status != "available":
        reasons.append("intraday_evidence_blocked")
    if size == 0:
        reasons.append("non_positive_size")
    if entry_band is not None and entry_band[0] > entry_band[1]:
        reasons.append("invalid_entry_band")
    sell_action = action_plan.action_type in {ActionType.REDUCE, ActionType.EXIT}
    if sell_action and size > resolved_sellable:
        reasons.append("insufficient_sellable_quantity")

    buy_action = action_plan.action_type in {ActionType.OPEN, ActionType.ADD}
    # Both kinds of T contain a buy leg, so they owe a next-day plan too: a new
    # or locked lot without all three scenarios leaves the next session to be
    # improvised, which is exactly what the scenarios exist to prevent.
    t_action_type = action_plan.action_type in {
        ActionType.POSITIVE_T,
        ActionType.INVERSE_T,
    }
    needs_next_day = buy_action or t_action_type
    if needs_next_day and next_day_scenarios is None:
        reasons.append("next_day_scenarios_missing")
    executable = (
        action_executable
        and intraday_evidence_status == "available"
        and size > 0
        and (not buy_action or entry_band is not None)
        and (entry_band is None or entry_band[0] <= entry_band[1])
        and (not sell_action or size <= resolved_sellable)
        and not (buy_action and (pressure is None or invalidation is None))
        and not (needs_next_day and next_day_scenarios is None)
        and not (action in {"open", "add"} and conditions is None)
    )

    order_price, order_style = _limit_order_terms(
        action,
        action_source,
        action_plan.current_price,
        entry_band,
        pressure,
    )

    return ExecutionPlan(
        action_type=action,
        trigger_price=(
            action_plan.current_price if entry_band is None else entry_band[0]
        ),
        entry_band=entry_band,
        no_chase=no_chase,
        pressure=pressure,
        invalidation=invalidation,
        size=size,
        sellable_quantity=resolved_sellable,
        locked_quantity=resolved_locked,
        intraday_evidence_status=intraday_evidence_status,
        next_day_plan=next_day_plan,
        next_day_scenarios=next_day_scenarios,
        t_action=t_action,
        executable=executable,
        reason_codes=_unique_codes(reasons),
        position_ratio=ratio,
        strategy_conditions=conditions,
        execution_constraints=constraints,
        action_source=action_source,
        action_source_detail=action_source_detail,
        current_price=action_plan.current_price,
        order_price=order_price,
        order_style=order_style,
        order_validity="day" if order_style is not None else None,
    )


def _position_ratio(
    action_plan: ActionPlan,
    portfolio_snapshot: PortfolioSnapshot | None,
    *,
    action: str,
    size: int,
) -> dict[str, Any] | None:
    """Planned notional over total equity, cost basis disclosed; None when any
    component is missing.  A size-0 plan has no position to ratio."""
    del action  # reference price comes from the plan's own price fields
    if size <= 0:
        return None
    entry_band = action_plan.entry_band
    reference: float | None
    if entry_band is not None:
        reference = (entry_band[0] + entry_band[1]) / 2.0
    else:
        reference = action_plan.current_price
    if (
        reference is None
        or isinstance(reference, bool)
        or not math.isfinite(float(reference))
        or float(reference) <= 0
    ):
        return None
    if portfolio_snapshot is None:
        return None
    equity = portfolio_snapshot.cash_balance + sum(
        lot.cost for position in portfolio_snapshot.positions for lot in position.lots
    )
    if equity <= 0:
        return None
    notional = Decimal(size) * Decimal(str(reference))
    ratio = notional / equity
    return {
        "equity_basis": "cost_basis",
        "equity": float(equity),
        "planned_notional": float(notional),
        "ratio": float(ratio),
    }


def _strategy_conditions(
    value: Mapping[str, Sequence[str]] | None,
) -> dict[str, tuple[str, ...]] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("strategy_conditions must be a mapping")
    unknown = set(value) - set(_STRATEGY_CONDITION_KEYS)
    if unknown:
        raise ValueError(f"strategy_conditions has unsupported keys: {sorted(unknown)}")
    normalized: dict[str, tuple[str, ...]] = {}
    for key in _STRATEGY_CONDITION_KEYS:
        raw = value.get(key, ())
        if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
            raise ValueError(
                f"strategy_conditions[{key}] must be a sequence of strings"
            )
        normalized[key] = tuple(
            _text(item, field=f"strategy_conditions[{key}]") for item in raw
        )
    return normalized


def _execution_constraints(
    value: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("execution_constraints must be a mapping")
    return dict(value)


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
