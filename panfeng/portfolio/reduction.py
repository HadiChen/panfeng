"""Which lots get cut when the book is over a limit (P1-2).

``allocate_budget`` decides who *gets* money; this decides who *gives it back*.
They are different questions and the second one is the one that causes damage
when it is answered carelessly: "the portfolio is over its cap" is not a reason
to sell a long-term position, and a system that cuts whatever it reaches first
will eventually sell the lot the thesis was about to satisfy a sector cap.

The order below is therefore fixed, not tuned:

1. **Trading lots first.**  They are the part that was meant to be movable.
2. **Among trading lots, the most correlated first.**  Cutting the most
   correlated lot reduces the most exposure per unit sold, which is what the
   correlation cap is actually about.
3. **Core lots are not cut automatically.**  A core lot is cut when the risk
   layer says its structure failed, not because a cap was exceeded.  If nothing
   else is available, this reports that a human has to decide - it does not
   pick a core lot to make the number work.

Nothing here executes anything.  It returns targets and reasons; whether to act
is the operator's call.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from .ledger import PortfolioSnapshot


ZERO = Decimal("0")

# Lower sorts first.  Core is deliberately last so it is only ever reached when
# nothing else is left - and even then it is reported, not silently sold.
_TRADING = "trading_position"
_CORE = "core_position"


@dataclass(frozen=True)
class ReductionTarget:
    """One lot the reduction order would cut, and why it came first."""

    symbol: str
    role: str
    strategy_id: str
    sellable_quantity: int
    correlation_id: str
    reason_code: str

    @property
    def is_core(self) -> bool:
        return self.role == _CORE

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "role": self.role,
            "strategy_id": self.strategy_id,
            "sellable_quantity": self.sellable_quantity,
            "correlation_id": self.correlation_id,
            "reason_code": self.reason_code,
        }


@dataclass(frozen=True)
class ReductionOrder:
    """The ordered plan, plus what it could not solve on its own."""

    targets: tuple[ReductionTarget, ...]
    needs_human_decision: bool
    reason_codes: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "targets": [target.to_dict() for target in self.targets],
            "needs_human_decision": self.needs_human_decision,
            "reason_codes": list(self.reason_codes),
        }


def plan_reductions(
    snapshot: PortfolioSnapshot,
    *,
    correlation_by_symbol: Mapping[str, str] | None = None,
    correlation_exposure: Mapping[str, Decimal] | None = None,
) -> ReductionOrder:
    """Order the lots to cut, most correlated movable lots first.

    Sizing the cut is the caller's job: this decides *what* to cut, because
    that is the part with a correct answer.  How much to cut depends on how far
    over the limit the book is, which the callers know and this does not.
    """
    correlation_by_symbol = correlation_by_symbol or {}
    correlation_exposure = correlation_exposure or {}

    movable: list[ReductionTarget] = []
    core: list[ReductionTarget] = []

    for position in snapshot.positions:
        sellable_lots = [
            lot for lot in position.lots if lot.is_sellable_at(position.snapshot_at)
        ]
        if not sellable_lots:
            # Locked or fully unsellable: nothing to cut today, whatever the
            # limit says.  Listing it would suggest a sale that cannot happen.
            continue
        quantity = sum(lot.quantity for lot in sellable_lots)
        if quantity <= 0:
            continue
        role = _CORE if any(lot.role == _CORE for lot in sellable_lots) else _TRADING
        strategy_id = sellable_lots[0].strategy_id
        correlation_id = correlation_by_symbol.get(position.symbol, position.symbol)
        target = ReductionTarget(
            symbol=position.symbol,
            role=role,
            strategy_id=strategy_id,
            sellable_quantity=quantity,
            correlation_id=correlation_id,
            reason_code=(
                "core_lot_requires_risk_evidence"
                if role == _CORE
                else "trading_lot_is_the_movable_part"
            ),
        )
        (core if role == _CORE else movable).append(target)

    def correlation_rank(target: ReductionTarget) -> tuple[Decimal, str, str]:
        # Most correlated first: the largest bucket is where a cap hurts most,
        # and selling there removes the most exposure per share.  Descending
        # via negation keeps the key a plain sort.
        exposure = correlation_exposure.get(target.correlation_id, ZERO)
        return (-exposure, target.symbol, target.strategy_id)

    movable.sort(key=correlation_rank)
    core.sort(key=lambda target: target.symbol)

    reason_codes: list[str] = []
    if movable:
        reason_codes.append("trading_lots_available")
    if core:
        reason_codes.append("core_lots_not_cut_automatically")

    return ReductionOrder(
        targets=tuple(movable) + tuple(core),
        # True only when there is nothing movable to cut but something is held:
        # the caller is over a limit and the only way down runs through a core
        # lot, which is a decision rather than a computation.
        needs_human_decision=not movable and bool(core),
        reason_codes=tuple(reason_codes),
    )


__all__ = [
    "ReductionOrder",
    "ReductionTarget",
    "plan_reductions",
]
