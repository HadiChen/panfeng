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


@dataclass(frozen=True)
class BudgetDecision:
    status: str
    proposed_quantity: int
    binding_cap: str | None = None
    reason_codes: tuple[str, ...] = ()
    cash_delta: Decimal = Decimal("0")
    exposure_delta: Decimal = Decimal("0")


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
        return BudgetDecision(
            "rejected", 0, reason_codes=("t_action_execution_legs_required",)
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
    caps = {
        "symbol": policy.symbol_cap
        - (context.symbol_exposure or {}).get(request.symbol, Decimal("0")),
        "strategy": policy.strategy_cap
        - (context.strategy_exposure or {}).get(request.strategy_id, Decimal("0")),
        "sector": policy.sector_cap
        - (context.sector_exposure or {}).get(request.sector_id, Decimal("0")),
        "correlation": policy.correlation_cap
        - (context.correlation_exposure or {}).get(
            request.correlation_id, Decimal("0")
        ),
    }
    quantities = {
        name: max(0, int(value / request.price / 100) * 100)
        for name, value in caps.items()
    }
    binding, cap_qty = min(quantities.items(), key=lambda item: item[1])
    proposed = min(request.desired_quantity, cash_qty, cap_qty)
    buy_reasons: list[str] = []
    if cash_qty < request.desired_quantity:
        buy_reasons.append("available_cash_cap")
    if cap_qty < request.desired_quantity:
        buy_reasons.append(f"capped_by_{binding}_exposure")
    if proposed == 0:
        return BudgetDecision("rejected", 0, binding, tuple(dict.fromkeys(buy_reasons)))
    notional = request.price * proposed
    return BudgetDecision(
        "proposed",
        proposed,
        binding if cap_qty < request.desired_quantity else None,
        tuple(dict.fromkeys(buy_reasons)),
        cash_delta=-notional,
        exposure_delta=notional,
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
