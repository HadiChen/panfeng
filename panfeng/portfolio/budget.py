from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from panfeng.contracts import ActionDirective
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
    action_plan: ActionDirective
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


def propose_budget(
    request: BudgetRequest, context: BudgetContext, policy: BudgetPolicy
) -> BudgetDecision:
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
    reasons = []
    if cash_qty < request.desired_quantity:
        reasons.append("available_cash_cap")
    if cap_qty < request.desired_quantity:
        reasons.append(f"capped_by_{binding}_exposure")
    if proposed == 0:
        return BudgetDecision("rejected", 0, binding, tuple(dict.fromkeys(reasons)))
    return BudgetDecision(
        "proposed",
        proposed,
        binding if cap_qty < request.desired_quantity else None,
        tuple(dict.fromkeys(reasons)),
    )


def allocate_budget(
    requests: tuple[BudgetRequest, ...], context: BudgetContext, policy: BudgetPolicy
) -> tuple[BudgetDecision, ...]:
    ordered = sorted(
        enumerate(requests),
        key=lambda item: (
            not item[1].core_maintenance,
            item[1].action_plan.classification.value,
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
        remaining -= request.price * decision.proposed_quantity
        if decision.proposed_quantity:
            exposure_delta = request.price * decision.proposed_quantity
            symbol_exposure[request.symbol] = (
                symbol_exposure.get(request.symbol, Decimal("0")) + exposure_delta
            )
            strategy_exposure[request.strategy_id] = (
                strategy_exposure.get(request.strategy_id, Decimal("0"))
                + exposure_delta
            )
            sector_exposure[request.sector_id] = (
                sector_exposure.get(request.sector_id, Decimal("0")) + exposure_delta
            )
            correlation_exposure[request.correlation_id] = (
                correlation_exposure.get(request.correlation_id, Decimal("0"))
                + exposure_delta
            )
    return tuple(item for item in decisions if item is not None)
