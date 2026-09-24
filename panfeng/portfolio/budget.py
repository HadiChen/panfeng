from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from panfeng.contracts import ActionPlan, ActionType
from .ledger import Position


@dataclass(frozen=True)
class BudgetPolicy:
    symbol_cap: Decimal
    strategy_cap: Decimal
    sector_cap: Decimal
    correlation_cap: Decimal
    hard_risk_cash_reserve: Decimal = Decimal("0")
    # The portfolio-wide total-risk ceiling, decided *before* any per-symbol
    # question.  Unset means the level is recorded as unconstrained rather
    # than read as "unlimited": an absent ceiling must not silently become a
    # decision the operator never made.
    market_risk_cap: Decimal | None = None


@dataclass(frozen=True)
class BudgetContext:
    as_of: object
    available_cash: Decimal
    symbol_exposure: dict[str, Decimal] | None = None
    strategy_exposure: dict[str, Decimal] | None = None
    sector_exposure: dict[str, Decimal] | None = None
    correlation_exposure: dict[str, Decimal] | None = None


@dataclass(frozen=True)
class BudgetRequest:
    symbol: str
    action_plan: ActionPlan
    desired_quantity: int
    price: Decimal
    role: str
    strategy_id: str
    sector_id: str
    correlation_id: str
    has_fresh_setup: bool
    core_maintenance: bool = False
    position: Position | None = None
    # The buy leg of a planned T, already matched to the sellable base and the
    # available cash by the two-leg state machine.  ``None`` means no such plan
    # exists - which is exactly why a T without one is refused below: a T with
    # no legs is not a T, and budgeting it as if it were one would invent
    # liquidity the account does not have.
    t_buy_leg_quantity: int | None = None


@dataclass(frozen=True)
class BudgetDecision:
    status: str
    proposed_quantity: int
    binding_cap: str | None = None
    reason_codes: tuple[str, ...] = ()
    cash_delta: Decimal = Decimal("0")
    exposure_delta: Decimal = Decimal("0")
    # What every level of the ladder allowed, in ladder order.  Empty on the
    # decisions that are refused before the ladder runs (an action with no
    # budget leg, a blocked plan), where there was nothing to narrow.
    level_headrooms: tuple[tuple[str, Decimal | None], ...] = ()


# The portfolio order, fixed by docs/v2/portfolio-and-capital-allocation.md §四:
# total risk first, then sector, then strategy, then the single name.  A strong
# signal on one stock may not skip the constraint above it, so the order is a
# constant rather than a dict's insertion order - which is how it used to be
# expressed, and invisible to anyone auditing a decision.
#
# ``correlation`` is not named in the document's ladder, but §三 of the same
# document forbids configuring the same risk source twice at the portfolio
# level, which is a portfolio-level question.  It therefore sits directly under
# market risk, above the sector level.  ``correlation_id`` currently falls back
# to the symbol, so this cap behaves as a second single-name ceiling; when a
# real correlation source lands, it is already in the right place.
_BUDGET_LADDER = ("market_risk", "correlation", "sector", "strategy", "symbol")


def _ladder_headrooms(
    request: BudgetRequest, context: BudgetContext, policy: BudgetPolicy
) -> dict[str, Decimal | None]:
    """Headroom at every level, in the documented portfolio order.

    ``None`` means no ceiling is configured for that level.  It is carried
    through as ``None`` so a decision can say "this level was unset" instead of
    quietly treating it as infinite.
    """
    symbol_exposure = context.symbol_exposure or {}
    correlation_exposure = context.correlation_exposure or {}
    sector_exposure = context.sector_exposure or {}
    strategy_exposure = context.strategy_exposure or {}
    available = {
        "market_risk": (
            None
            if policy.market_risk_cap is None
            else policy.market_risk_cap - sum(symbol_exposure.values(), Decimal("0"))
        ),
        "correlation": policy.correlation_cap
        - correlation_exposure.get(request.correlation_id, Decimal("0")),
        "sector": policy.sector_cap
        - sector_exposure.get(request.sector_id, Decimal("0")),
        "strategy": policy.strategy_cap
        - strategy_exposure.get(request.strategy_id, Decimal("0")),
        "symbol": policy.symbol_cap - symbol_exposure.get(request.symbol, Decimal("0")),
    }
    return {name: available[name] for name in _BUDGET_LADDER}


def propose_budget(
    request: BudgetRequest, context: BudgetContext, policy: BudgetPolicy
) -> BudgetDecision:
    if not isinstance(request.action_plan, ActionPlan):
        raise ValueError("action_plan must be the canonical ActionPlan")
    if not request.action_plan.executable:
        return BudgetDecision("rejected", 0, reason_codes=("action_plan_blocked",))
    if (
        isinstance(request.desired_quantity, bool)
        or not isinstance(request.desired_quantity, int)
        or request.desired_quantity < 1
    ):
        raise ValueError("desired_quantity must be a positive integer")
    if request.price <= 0:
        raise ValueError("price must be positive")
    if context.available_cash < 0:
        raise ValueError("available_cash must be non-negative")
    if policy.hard_risk_cash_reserve < 0:
        raise ValueError("hard_risk_cash_reserve must be non-negative")
    action_type = request.action_plan.action_type
    if action_type in {
        ActionType.HOLD,
        ActionType.NO_ACTION,
        ActionType.TEMPORARY_EXIT_WATCH,
    }:
        return BudgetDecision("rejected", 0, reason_codes=("action_has_no_budget_leg",))
    if action_type in {ActionType.POSITIVE_T, ActionType.INVERSE_T}:
        # Both kinds of T reverse part of an existing position inside one
        # session: the buy leg draws cash and the same-size sell leg gives it
        # back, so the *net* exposure change over the day is zero and the real
        # question is whether the account can fund the buy leg before the sell
        # leg settles.  The two-leg state machine has already matched the legs
        # to the sellable base and the cash; the budget's job is to confirm the
        # funding, not to re-derive the plan.
        legs = request.t_buy_leg_quantity
        if isinstance(legs, bool) or not isinstance(legs, int) or legs < 1:
            return BudgetDecision(
                "rejected", 0, reason_codes=("t_action_execution_legs_required",)
            )
        leg_notional = request.price * legs
        available = context.available_cash - policy.hard_risk_cash_reserve
        if leg_notional > available:
            return BudgetDecision(
                "rejected",
                0,
                reason_codes=("t_action_insufficient_cash",),
            )
        return BudgetDecision(
            "proposed",
            legs,
            reason_codes=("t_legs_matched",),
            cash_delta=-leg_notional,
            # Net zero: the legs are the same size and the same session.  Bumping
            # the symbol exposure here would double-count a position the account
            # ends the day holding exactly as much of as it started with.
            exposure_delta=Decimal("0"),
        )
    if action_type in {ActionType.REDUCE, ActionType.EXIT}:
        sellable = request.action_plan.sellable_quantity
        if request.position is not None:
            if request.position.symbol != request.symbol:
                return BudgetDecision(
                    "rejected",
                    0,
                    reason_codes=("position_symbol_mismatch",),
                )
            live_sellable = request.position.sellable_quantity_for(
                role=request.role,
                strategy_id=request.strategy_id,
            )
            if sellable != live_sellable:
                return BudgetDecision(
                    "rejected",
                    0,
                    reason_codes=("sellable_quantity_mismatch",),
                )
            sellable = live_sellable
        proposed = min(request.desired_quantity, sellable)
        if proposed == 0:
            return BudgetDecision(
                "rejected",
                0,
                reason_codes=("insufficient_sellable_quantity",),
            )
        notional = request.price * proposed
        sell_reasons = (
            ("capped_by_sellable_quantity",)
            if proposed < request.desired_quantity
            else ()
        )
        return BudgetDecision(
            "proposed",
            proposed,
            "sellable_quantity" if sell_reasons else None,
            sell_reasons,
            cash_delta=notional,
            exposure_delta=-notional,
        )
    if (
        request.action_plan.action_type.value == "add"
        and request.position is not None
        and request.position.cost_basis > request.price
        and not request.has_fresh_setup
    ):
        return BudgetDecision("rejected", 0, reason_codes=("loss_without_fresh_setup",))
    available = context.available_cash - policy.hard_risk_cash_reserve
    cash_qty = max(0, int(available / request.price / 100) * 100)
    headrooms = _ladder_headrooms(request, context, policy)
    quantities = {
        name: max(0, int(value / request.price / 100) * 100)
        for name, value in headrooms.items()
        if value is not None
    }
    # Ties bind to the *higher* level: ``min`` over an ordered mapping picks the
    # first minimum, and the ladder is ordered portfolio-first.  When a symbol
    # cap and the sector cap would both allow the same amount, the sector is
    # what the report names - the portfolio constraint is the one that was
    # really in charge, per "先确定总风险，再决定单票仓位".
    binding, cap_qty = min(quantities.items(), key=lambda item: item[1])
    proposed = min(request.desired_quantity, cash_qty, cap_qty)
    buy_reasons: list[str] = []
    if cash_qty < request.desired_quantity:
        buy_reasons.append("available_cash_cap")
    if cap_qty < request.desired_quantity:
        buy_reasons.append(f"capped_by_{binding}_exposure")
    if proposed == 0:
        return BudgetDecision(
            "rejected",
            0,
            binding,
            tuple(dict.fromkeys(buy_reasons)),
            level_headrooms=tuple(headrooms.items()),
        )
    notional = request.price * proposed
    return BudgetDecision(
        "proposed",
        proposed,
        binding if cap_qty < request.desired_quantity else None,
        tuple(dict.fromkeys(buy_reasons)),
        cash_delta=-notional,
        exposure_delta=notional,
        level_headrooms=tuple(headrooms.items()),
    )


def allocate_budget(
    requests: tuple[BudgetRequest, ...], context: BudgetContext, policy: BudgetPolicy
) -> tuple[BudgetDecision, ...]:
    ordered = sorted(
        enumerate(requests),
        key=lambda item: (
            _budget_priority(item[1]),
            item[1].symbol,
            item[1].strategy_id,
            item[1].action_plan.action_plan_id or "",
        ),
    )
    remaining = context.available_cash
    symbol_exposure = dict(context.symbol_exposure or {})
    strategy_exposure = dict(context.strategy_exposure or {})
    sector_exposure = dict(context.sector_exposure or {})
    correlation_exposure = dict(context.correlation_exposure or {})
    decisions: list[BudgetDecision | None] = [None] * len(requests)
    for index, request in ordered:
        decision = propose_budget(
            request,
            BudgetContext(
                context.as_of,
                remaining,
                symbol_exposure,
                strategy_exposure,
                sector_exposure,
                correlation_exposure,
            ),
            policy,
        )
        decisions[index] = decision
        remaining += decision.cash_delta
        if decision.exposure_delta:
            exposure_delta = decision.exposure_delta
            symbol_exposure[request.symbol] = max(
                Decimal("0"),
                symbol_exposure.get(request.symbol, Decimal("0")) + exposure_delta,
            )
            strategy_exposure[request.strategy_id] = max(
                Decimal("0"),
                strategy_exposure.get(request.strategy_id, Decimal("0"))
                + exposure_delta,
            )
            sector_exposure[request.sector_id] = max(
                Decimal("0"),
                sector_exposure.get(request.sector_id, Decimal("0")) + exposure_delta,
            )
            correlation_exposure[request.correlation_id] = max(
                Decimal("0"),
                correlation_exposure.get(request.correlation_id, Decimal("0"))
                + exposure_delta,
            )
    return tuple(item for item in decisions if item is not None)


def _budget_priority(request: BudgetRequest) -> int:
    if request.action_plan.action_type in {ActionType.EXIT, ActionType.REDUCE}:
        return 0
    if request.core_maintenance:
        return 1
    if request.action_plan.classification.value == "confirmed_entry":
        return 2
    if request.action_plan.classification.value == "starter_only":
        return 3
    return 4
