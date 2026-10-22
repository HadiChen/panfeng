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
from decimal import Decimal

from panfeng.portfolio.t1 import NextDayScenarios, build_next_day_scenarios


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
