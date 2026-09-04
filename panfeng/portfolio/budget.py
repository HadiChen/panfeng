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
    decisions: list[BudgetDecision | None] = [None] * len(requests)
    for index, request in ordered:
        decision = propose_budget(
            request,
            BudgetContext(
                context.as_of,
                remaining,
                context.symbol_exposure,
                context.strategy_exposure,
                context.sector_exposure,
                context.correlation_exposure,
            ),
            policy,
        )
        decisions[index] = decision
        remaining -= request.price * decision.proposed_quantity
    return tuple(item for item in decisions if item is not None)
