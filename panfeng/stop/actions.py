"""State -> position action arbitration (design §9/§10/§13/§14).

States are facts; actions additionally weigh the holding role, lot-level
sellable/locked quantities and T+1.  This module turns one
``position_stop_state`` plus a :class:`HoldingContext` into one ruling **per
role** — the same symbol may simultaneously read "机动仓: exit_available,
核心仓: hold_manage" (§9.3), and a bare "卖出" without a role is a bug.

Hard rules encoded here:

- Exit-class actions always carry the six fields of §9.1:
  ``requested/executable/blocked_quantity`` + ``blocked_reason`` +
  ``residual_risk`` + ``execution_window``.  An exit blocked by limit-down or
  a T+1-locked lot keeps ``exited = False`` — the system reports blockage,
  never claims a fill (§9.2).
- Locked-today lots are never written as "immediate stop": they produce
  next-day scenarios via :func:`panfeng.portfolio.t1.build_next_day_scenarios`
  (§10.3).
- T mutex (§10): in ``suspected_breakdown`` positive-T ("摊低成本") is
  forbidden; a ``confirmed_breakdown`` exit is risk exit with no buyback
  commitment, not a reverse-T.
- ``data_insufficient`` blocks adds and T and emits no guessed prices (§14).
- Disaster + ledger conflict: the executable quantity is the honest string
  ``"unknown"`` — never a guessed number (§9.2 冲突三分支).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any

from panfeng.portfolio.t1 import NextDayScenarios, build_next_day_scenarios

LOT_SIZE = 100


@dataclass(frozen=True)
class DynamicReduceSizing:
    """Dynamic reduce quantity derived from breach depth and residual risk cap."""

    quantity: int
    sellable_quantity: int
    breach_depth: Decimal
    depth_quantity: int
    risk_cap_quantity: int
    risk_cap_triggered: bool
    single_lot_exit: bool
    structural_stop: Decimal
    disaster_stop: Decimal
    current_price: Decimal
    risk_budget: Decimal | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": "dynamic_breach_depth",
            "quantity": self.quantity,
            "sellable_quantity": self.sellable_quantity,
            "breach_depth": float(round(self.breach_depth, 6)),
            "depth_quantity": self.depth_quantity,
            "risk_cap_quantity": self.risk_cap_quantity,
            "risk_cap_triggered": self.risk_cap_triggered,
            "single_lot_exit": self.single_lot_exit,
            "structural_stop": float(self.structural_stop),
            "disaster_stop": float(self.disaster_stop),
            "current_price": float(self.current_price),
            "risk_budget": (
                None if self.risk_budget is None else float(self.risk_budget)
            ),
        }


def compute_dynamic_reduce_quantity(
    *,
    sellable_quantity: int,
    current_price: Decimal,
    structural_stop: Decimal,
    disaster_stop: Decimal,
    risk_budget: Decimal | None = None,
    lot_size: int = LOT_SIZE,
) -> DynamicReduceSizing:
    """Compute a whole-lot dynamic reduce size in ``[lot_size, sellable]``.

    - Breach depth scales linearly from ``structural_stop`` (0) to
      ``disaster_stop`` (1) — automatically adapting to ATR-derived stop width.
    - Residual risk guardrail raises the cut if remaining exposure down to
      ``disaster_stop`` would still breach ``risk_budget``.
    - A single sellable lot (e.g. 100 shares) clears in full so A-share lot
      rounding never turns a reduce ruling into a zero-share no-op.
    """
    if lot_size <= 0:
        raise ValueError("lot_size must be positive")
    if current_price <= 0:
        raise ValueError(f"current_price must be positive: {current_price!r}")
    if structural_stop <= disaster_stop or disaster_stop <= 0:
        raise ValueError(
            "stop geometry must satisfy structural_stop > disaster_stop > 0: "
            f"{structural_stop!r} / {disaster_stop!r}"
        )

    span = structural_stop - disaster_stop
    raw_depth = (structural_stop - current_price) / span
    breach_depth = min(max(raw_depth, Decimal("0")), Decimal("1"))
    sellable_lots = max(0, sellable_quantity) // lot_size
    if sellable_lots == 0:
        return DynamicReduceSizing(
            quantity=0,
            sellable_quantity=max(0, sellable_quantity),
            breach_depth=breach_depth,
            depth_quantity=0,
            risk_cap_quantity=0,
            risk_cap_triggered=False,
            single_lot_exit=False,
            structural_stop=structural_stop,
            disaster_stop=disaster_stop,
            current_price=current_price,
            risk_budget=risk_budget,
        )

    if sellable_lots == 1:
        return DynamicReduceSizing(
            quantity=lot_size,
            sellable_quantity=sellable_quantity,
            breach_depth=breach_depth,
            depth_quantity=lot_size,
            risk_cap_quantity=0,
            risk_cap_triggered=False,
            single_lot_exit=True,
            structural_stop=structural_stop,
            disaster_stop=disaster_stop,
            current_price=current_price,
            risk_budget=risk_budget,
        )

    depth_lots = int(
        (Decimal(sellable_lots) * breach_depth).to_integral_value(
            rounding=ROUND_CEILING
        )
    )
    depth_lots = max(1, min(sellable_lots, depth_lots))

    risk_cut_lots = 0
    if risk_budget is not None and risk_budget > 0:
        per_share_risk = max(current_price - disaster_stop, Decimal("0"))
        if per_share_risk > 0:
            max_keep_lots = int(
                (risk_budget / (per_share_risk * Decimal(lot_size))).to_integral_value(
                    rounding=ROUND_FLOOR
                )
            )
            risk_cut_lots = max(0, sellable_lots - max_keep_lots)
        else:
            risk_cut_lots = sellable_lots

    capped_risk_cut_lots = min(sellable_lots, risk_cut_lots)
    final_lots = max(depth_lots, capped_risk_cut_lots)
    return DynamicReduceSizing(
        quantity=final_lots * lot_size,
        sellable_quantity=sellable_quantity,
        breach_depth=breach_depth,
        depth_quantity=depth_lots * lot_size,
        risk_cap_quantity=capped_risk_cut_lots * lot_size,
        risk_cap_triggered=final_lots > depth_lots,
        single_lot_exit=False,
        structural_stop=structural_stop,
        disaster_stop=disaster_stop,
        current_price=current_price,
        risk_budget=risk_budget,
    )


@dataclass(frozen=True)
class RoleHolding:
    """Lot-derived facts for one role under one stop policy."""

    role: str  # canonical: core_position | trading_position
    stop_policy_id: str
    holding_horizon: str
    sellable_quantity: int
    locked_quantity: int
    structural_stop: Decimal
    disaster_stop: Decimal


@dataclass(frozen=True)
class HoldingContext:
    symbol: str
    roles: tuple[RoleHolding, ...]


@dataclass(frozen=True)
class PositionRuling:
    """One role's action ruling (design §9.1 field list)."""

    role: str
    stop_policy_id: str
    position_action: str
    sellable_quantity: int
    requested_exit_quantity: int | None
    executable_quantity: int | str  # int, or "unknown" on ledger conflict (§9.2)
    blocked_quantity: int | None
    blocked_reason: str | None
    residual_risk: str | None
    execution_window: str | None
    next_day_scenarios: NextDayScenarios | None
    add_allowed: bool
    t_allowed: bool
    positive_t_allowed: bool
    reverse_t_allowed: bool
    buyback_commitment: bool
    exited: bool
    ledger_conflict: bool


_ACTION_BY_STATE = {
    "normal": "hold_manage",
    "warning": "hold_manage",
    "suspected_breakdown": "prepare_reduce_trading",
    "false_break_reclaimed": "hold_manage",
    "confirmed_breakdown": "exit_available",
    "disaster_stop": "exit_available",
    "data_insufficient": "blocked_no_action",
}

_EXIT_STATES = {"confirmed_breakdown", "disaster_stop"}


def _next_day_scenarios(role: RoleHolding) -> NextDayScenarios:
    """锁定仓次日三情景（§10.3），复用 t1 的既有推导。"""
    band = (role.disaster_stop, role.structural_stop)
    return build_next_day_scenarios(
        entry_band=band,
        pressure=role.structural_stop,
        invalidation=role.disaster_stop,
        becomes_sellable="T+1：次一交易日开盘起该批次可卖",
    )


def decide_position_actions(
    *,
    state: str,
    holding: HoldingContext,
    now: datetime,
    state_by_role: dict[str, str] | None = None,
    market_blocked_reason: str | None = None,
    ledger_conflict: bool = False,
    current_price: Decimal | None = None,
    risk_budget: Decimal | None = None,
) -> list[PositionRuling]:
    """Map a stop state onto one ruling per holding role (§9.2/§9.3).

    ``state_by_role`` lets the caller carry the fact that one symbol's roles
    can sit in different stop states (their structural stops differ); the
    single ``state`` is the fallback for roles not overridden.
    """
    rulings: list[PositionRuling] = []
    for role in holding.roles:
        role_state = (state_by_role or {}).get(role.role, state)
        action = _ACTION_BY_STATE[role_state]
        is_exit = role_state in _EXIT_STATES

        add_allowed = role_state == "normal"
        t_allowed = role_state in ("normal",)
        positive_t_allowed = t_allowed
        reverse_t_allowed = t_allowed
        buyback_commitment = False

        requested: int | None = None
        executable: int | str | None = None
        blocked: int | None = None
        blocked_reason: str | None = None
        residual: str | None = None
        window: str | None = None
        scenarios: NextDayScenarios | None = None
        exited = False

        if is_exit:
            requested = role.sellable_quantity
            if ledger_conflict:
                # §9.2：行情可信但账本冲突 → executable=unknown，不猜数量。
                executable = "unknown"
                blocked = None
                blocked_reason = "ledger_conflict"
            elif market_blocked_reason is not None:
                # 跌停/停牌无成交：状态保持、持续报告 blocked_quantity（§9.2）。
                executable = 0
                blocked = role.sellable_quantity
                blocked_reason = market_blocked_reason
            else:
                executable = role.sellable_quantity
                blocked = 0
                blocked_reason = None
                exited = executable == requested
            residual = (
                f"{role.role} 未退出部分继续暴露在 {role.disaster_stop} 灾难线之下"
            )
            window = (
                "continuous_auction"
                if role_state == "confirmed_breakdown"
                else "immediate"
            )
            if role.locked_quantity > 0:
                scenarios = _next_day_scenarios(role)
                blocked = (blocked or 0) + role.locked_quantity
                blocked_reason = blocked_reason or "locked_today_buy"
                exited = False
        elif role_state == "suspected_breakdown" and role.role == "trading_position":
            if ledger_conflict:
                executable = "unknown"
                blocked = None
                blocked_reason = "ledger_conflict"
            elif market_blocked_reason is not None:
                executable = 0
                blocked = role.sellable_quantity
                blocked_reason = market_blocked_reason
            elif current_price is not None and current_price > 0:
                sizing = compute_dynamic_reduce_quantity(
                    sellable_quantity=role.sellable_quantity,
                    current_price=current_price,
                    structural_stop=role.structural_stop,
                    disaster_stop=role.disaster_stop,
                    risk_budget=risk_budget,
                )
                requested = sizing.quantity
                executable = sizing.quantity
                blocked = 0
                blocked_reason = None
                residual = (
                    f"{role.role} 疑似破位动态减仓 {sizing.quantity} 股"
                    f"（破位深度 {sizing.breach_depth:.2%}）"
                )
                window = "continuous_auction"
            if role.locked_quantity > 0:
                scenarios = _next_day_scenarios(role)
                blocked = (blocked or 0) + role.locked_quantity
                blocked_reason = blocked_reason or "locked_today_buy"

        rulings.append(
            PositionRuling(
                role=role.role,
                stop_policy_id=role.stop_policy_id,
                position_action=action,
                sellable_quantity=role.sellable_quantity,
                requested_exit_quantity=requested,
                executable_quantity=executable if executable is not None else 0,
                blocked_quantity=blocked,
                blocked_reason=blocked_reason,
                residual_risk=residual,
                execution_window=window,
                next_day_scenarios=scenarios,
                add_allowed=add_allowed,
                t_allowed=t_allowed,
                positive_t_allowed=positive_t_allowed,
                reverse_t_allowed=reverse_t_allowed,
                buyback_commitment=buyback_commitment,
                exited=exited,
                ledger_conflict=ledger_conflict,
            )
        )
    return rulings
