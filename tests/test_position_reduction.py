"""P1-2: the order lots are cut in when the book is over a limit.

"The portfolio is over its cap" is not a reason to sell a long-term position.
A system that cuts whatever it reaches first will eventually sell the lot the
thesis was about in order to satisfy a sector cap, so the order is fixed:

- trading lots first (they are the part meant to be movable),
- among them the most correlated first (most exposure removed per share),
- core lots never cut automatically.

The tests below pin each of those, including the negative ones - a locked lot
must not appear as a target, and a core-only book must say a human is needed
rather than quietly choosing a core lot.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.portfolio.reduction import plan_reductions


TZ = timezone.utc


def ts(day: int, hour: int = 10) -> datetime:
    return datetime(2026, 9, day, hour, tzinfo=TZ)


def calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-21": ("close",),
            "2026-09-22": ("preopen", "intraday", "close"),
        }
    )


def buy(
    tx_id: str,
    *,
    symbol: str,
    day: int = 21,
    quantity: int = 300,
    price: str = "10",
    role: str = "trading",
    strategy_id: str = "swing_trade",
) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=tx_id,
        symbol=symbol,
        side="buy",
        quantity=quantity,
        price=Decimal(price),
        executed_at=ts(day),
        role=role,
        strategy_id=strategy_id,
        reconciliation_source="broker_import",
        account_id="paper-account-001",
        holding_horizon="swing_position",
        source_action_id=None,
        fee=Decimal("0"),
    )


def snapshot(*transactions: PortfolioTransaction):
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    for item in transactions:
        ledger.record(item)
    return ledger.snapshot_at(ts(22, 15))


SYMBOL_A = "600183.SH"
SYMBOL_B = "601899.SH"
SYMBOL_C = "000426.SZ"


# --------------------------------------------------------------------------- #
# Trading before core
# --------------------------------------------------------------------------- #


def test_trading_lots_come_before_core_lots() -> None:
    plan = plan_reductions(
        snapshot(
            buy("tx-core", symbol=SYMBOL_A, role="core", strategy_id="trend_core"),
            buy("tx-trading", symbol=SYMBOL_B),
        )
    )

    roles = [target.role for target in plan.targets]
    assert roles == ["trading_position", "core_position"]


def test_a_core_only_book_asks_for_a_human_decision() -> None:
    """Nothing movable to cut: the system says so instead of picking a core lot."""
    plan = plan_reductions(
        snapshot(buy("tx-core", symbol=SYMBOL_A, role="core", strategy_id="trend_core"))
    )

    assert plan.needs_human_decision is True
    assert "core_lots_not_cut_automatically" in plan.reason_codes
    target = plan.targets[0]
    assert target.role == "core_position"
    assert target.reason_code == "core_lot_requires_risk_evidence"


def test_a_book_with_something_movable_does_not_need_a_human() -> None:
    plan = plan_reductions(snapshot(buy("tx-trading", symbol=SYMBOL_B)))

    assert plan.needs_human_decision is False
    assert "trading_lots_available" in plan.reason_codes


def test_a_mixed_book_does_not_need_a_human() -> None:
    """Core lots are present but movable ones exist, so nothing is blocked."""
    plan = plan_reductions(
        snapshot(
            buy("tx-core", symbol=SYMBOL_A, role="core", strategy_id="trend_core"),
            buy("tx-trading", symbol=SYMBOL_B),
        )
    )

    assert plan.needs_human_decision is False


# --------------------------------------------------------------------------- #
# Correlation decides the order among movable lots
# --------------------------------------------------------------------------- #


def test_the_most_correlated_trading_lot_is_cut_first() -> None:
    """The biggest bucket is where a cap hurts most."""
    plan = plan_reductions(
        snapshot(
            buy("tx-a", symbol=SYMBOL_A),
            buy("tx-b", symbol=SYMBOL_B),
            buy("tx-c", symbol=SYMBOL_C),
        ),
        correlation_by_symbol={
            SYMBOL_A: "metals",
            SYMBOL_B: "chips",
            SYMBOL_C: "liquid_cooling",
        },
        correlation_exposure={
            "metals": Decimal("1000"),
            "chips": Decimal("9000"),
            "liquid_cooling": Decimal("5000"),
        },
    )

    assert [target.symbol for target in plan.targets] == [
        SYMBOL_B,  # chips, 9000
        SYMBOL_C,  # liquid_cooling, 5000
        SYMBOL_A,  # metals, 1000
    ]


def test_a_symbol_without_a_correlation_group_uses_itself() -> None:
    """No group means the symbol is its own bucket - not that it is uncorrelated."""
    plan = plan_reductions(snapshot(buy("tx-a", symbol=SYMBOL_A)))

    assert plan.targets[0].correlation_id == SYMBOL_A


def test_correlation_order_is_deterministic_for_equal_exposure() -> None:
    """Ties break on symbol, so two runs do not cut different lots."""
    groups = {SYMBOL_A: "same", SYMBOL_B: "same"}
    exposure = {"same": Decimal("1000")}
    first = plan_reductions(
        snapshot(buy("tx-a", symbol=SYMBOL_A), buy("tx-b", symbol=SYMBOL_B)),
        correlation_by_symbol=groups,
        correlation_exposure=exposure,
    )
    second = plan_reductions(
        snapshot(buy("tx-a", symbol=SYMBOL_A), buy("tx-b", symbol=SYMBOL_B)),
        correlation_by_symbol=groups,
        correlation_exposure=exposure,
    )

    assert [t.symbol for t in first.targets] == [t.symbol for t in second.targets]


# --------------------------------------------------------------------------- #
# Only sellable lots are targets
# --------------------------------------------------------------------------- #


def test_a_lot_bought_today_is_not_a_target() -> None:
    """T+1: a lot that cannot be sold must not appear as something to sell."""
    plan = plan_reductions(snapshot(buy("tx-today", symbol=SYMBOL_A, day=22)))

    assert plan.targets == ()
    # Nothing movable and nothing held-sellable: there is no decision to make
    # either, because there is nothing to cut at all.
    assert plan.needs_human_decision is False


def test_only_the_sellable_quantity_is_offered() -> None:
    """Yesterday's lot is sellable; today's is not, even in the same symbol."""
    plan = plan_reductions(
        snapshot(
            buy("tx-old", symbol=SYMBOL_A, day=21, quantity=300),
            buy("tx-today", symbol=SYMBOL_A, day=22, quantity=200),
        )
    )

    assert len(plan.targets) == 1
    assert plan.targets[0].sellable_quantity == 300


def test_a_fully_locked_book_reports_no_targets() -> None:
    plan = plan_reductions(
        snapshot(
            buy("tx-core-today", symbol=SYMBOL_A, day=22, role="core"),
            buy("tx-trading-today", symbol=SYMBOL_B, day=22),
        )
    )

    assert plan.targets == ()
    assert plan.needs_human_decision is False


# --------------------------------------------------------------------------- #
# Serialisation
# --------------------------------------------------------------------------- #


def test_the_plan_serialises_with_its_reasons() -> None:
    plan = plan_reductions(
        snapshot(
            buy("tx-core", symbol=SYMBOL_A, role="core", strategy_id="trend_core"),
            buy("tx-trading", symbol=SYMBOL_B),
        )
    )
    payload = plan.to_dict()

    assert payload["needs_human_decision"] is False
    targets = payload["targets"]
    assert isinstance(targets, list)
    assert len(targets) == 2
    first = targets[0]
    assert isinstance(first, dict)
    assert first["reason_code"] == "trading_lot_is_the_movable_part"
    assert payload["reason_codes"]


def test_the_same_book_produces_the_same_plan() -> None:
    def build():
        return plan_reductions(
            snapshot(buy("tx-a", symbol=SYMBOL_A), buy("tx-b", symbol=SYMBOL_B))
        )

    assert build().to_dict() == build().to_dict()


def test_strategy_identity_travels_with_the_target() -> None:
    """A cut has to know which strategy's exposure it is reducing."""
    plan = plan_reductions(
        snapshot(buy("tx-a", symbol=SYMBOL_A, strategy_id="ma5_pullback"))
    )

    assert plan.targets[0].strategy_id == "ma5_pullback"


@pytest.mark.parametrize("role", ["core_position", "trading_position"])
def test_every_target_carries_a_reason(role: str) -> None:
    plan = plan_reductions(
        snapshot(buy("tx-a", symbol=SYMBOL_A, role=role, strategy_id="s"))
    )

    for target in plan.targets:
        assert target.reason_code
