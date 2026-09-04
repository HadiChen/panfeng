from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction


TZ = ZoneInfo("Asia/Shanghai")


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def buy(
    transaction_id: str,
    *,
    quantity: int,
    price: str,
    executed_at: datetime,
    role: str,
    strategy_id: str,
    reconciliation_source: str = "broker_import",
) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=transaction_id,
        symbol="600000.SH",
        side="buy",
        quantity=quantity,
        price=Decimal(price),
        executed_at=executed_at,
        role=role,
        strategy_id=strategy_id,
        reconciliation_source=reconciliation_source,
    )


def sell(
    transaction_id: str,
    *,
    quantity: int,
    price: str,
    executed_at: datetime,
    role: str = "trading",
    strategy_id: str = "de_risk",
    reconciliation_source: str = "broker_import",
) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=transaction_id,
        symbol="600000.SH",
        side="sell",
        quantity=quantity,
        price=Decimal(price),
        executed_at=executed_at,
        role=role,
        strategy_id=strategy_id,
        reconciliation_source=reconciliation_source,
    )


def test_lot_ledger_tracks_partial_opening_fills_and_idempotent_transaction_ids():
    ledger = LotLedger(starting_cash=Decimal("50000"))
    first_fill = buy(
        "tx-open-1",
        quantity=300,
        price="10",
        executed_at=ts(1, 10),
        role="core",
        strategy_id="trend_core",
    )
    second_fill = buy(
        "tx-open-2",
        quantity=200,
        price="10.5",
        executed_at=ts(1, 13),
        role="trading",
        strategy_id="ma5_pullback",
        reconciliation_source="manual_recon",
    )

    ledger.record(first_fill)
    ledger.record(second_fill)
    ledger.record(second_fill)

    snapshot = ledger.snapshot_at(ts(1, 15))
    position = snapshot.position("600000.SH")
    assert position is not None
    assert snapshot.cash_balance == Decimal("44900")
    assert len(snapshot.transactions) == 2
    assert position.total_quantity == 500
    assert position.sellable_quantity == 0
    assert position.locked_quantity == 500
    assert position.cost_basis == Decimal("10.2")
    assert position.core_quantity == 300
    assert position.trading_quantity == 200
    assert position.quantity_for_strategy("trend_core") == 300
    assert position.quantity_for_strategy("ma5_pullback") == 200
    assert [lot.reconciliation_source for lot in position.lots] == [
        "broker_import",
        "manual_recon",
    ]


def test_lot_ledger_uses_fifo_cost_basis_for_partial_sells():
    ledger = LotLedger(starting_cash=Decimal("50000"))
    ledger.record(
        buy(
            "tx-buy-1",
            quantity=300,
            price="10",
            executed_at=ts(1, 10),
            role="core",
            strategy_id="trend_core",
        )
    )
    ledger.record(
        buy(
            "tx-buy-2",
            quantity=200,
            price="12",
            executed_at=ts(2, 10),
            role="trading",
            strategy_id="swing_trade",
        )
    )
    ledger.record(
        sell(
            "tx-sell-1",
            quantity=200,
            price="13",
            executed_at=ts(3, 10),
        )
    )

    snapshot = ledger.snapshot_at(ts(3, 15))
    position = snapshot.position("600000.SH")
    assert position is not None
    assert snapshot.cash_balance == Decimal("47200")
    assert position.total_quantity == 300
    assert position.realized_cost_basis == Decimal("2000")
    assert [(lot.quantity, lot.cost_basis, lot.role) for lot in position.lots] == [
        (100, Decimal("10"), "core"),
        (200, Decimal("12"), "trading"),
    ]
    assert position.quantity_for_strategy("trend_core") == 100
    assert position.quantity_for_strategy("swing_trade") == 200


def test_lot_ledger_settles_today_buys_into_sellable_lots_on_next_day():
    ledger = LotLedger(starting_cash=Decimal("50000"))
    ledger.record(
        buy(
            "tx-old",
            quantity=500,
            price="10",
            executed_at=ts(1, 10),
            role="core",
            strategy_id="trend_core",
        )
    )
    ledger.record(
        buy(
            "tx-today",
            quantity=500,
            price="11",
            executed_at=ts(2, 10),
            role="trading",
            strategy_id="swing_trade",
        )
    )

    same_day = ledger.snapshot_at(ts(2, 15)).position("600000.SH")
    next_day = ledger.snapshot_at(ts(3, 9, 31)).position("600000.SH")

    assert same_day is not None
    assert next_day is not None
    assert same_day.sellable_quantity == 500
    assert same_day.locked_quantity == 500
    assert next_day.sellable_quantity == 1_000
    assert next_day.locked_quantity == 0


def test_lot_ledger_rejects_sells_that_require_locked_today_shares():
    ledger = LotLedger(starting_cash=Decimal("50000"))
    ledger.record(
        buy(
            "tx-old",
            quantity=500,
            price="10",
            executed_at=ts(1, 10),
            role="core",
            strategy_id="trend_core",
        )
    )
    ledger.record(
        buy(
            "tx-today",
            quantity=500,
            price="11",
            executed_at=ts(2, 10),
            role="trading",
            strategy_id="swing_trade",
        )
    )

    with pytest.raises(ValueError, match="sellable lots"):
        ledger.record(
            sell(
                "tx-oversell",
                quantity=600,
                price="11.2",
                executed_at=ts(2, 14, 30),
            )
        )


def test_lot_ledger_rejects_non_round_lot_transactions():
    ledger = LotLedger(starting_cash=Decimal("50000"))
    with pytest.raises(ValueError, match="invalid portfolio transaction"):
        ledger.record(
            buy(
                "tx-odd-lot",
                quantity=50,
                price="10",
                executed_at=ts(1, 10),
                role="trading",
                strategy_id="odd_lot",
            )
        )


def test_lot_ledger_applies_fifo_by_execution_time_for_out_of_order_imports():
    ledger = LotLedger(starting_cash=Decimal("50000"))
    ledger.record(
        buy(
            "tx-late-import",
            quantity=100,
            price="12",
            executed_at=ts(2, 10),
            role="trading",
            strategy_id="late",
        )
    )
    ledger.record(
        buy(
            "tx-early-import",
            quantity=100,
            price="10",
            executed_at=ts(1, 10),
            role="core",
            strategy_id="early",
        )
    )
    ledger.record(
        sell(
            "tx-sell",
            quantity=100,
            price="13",
            executed_at=ts(3, 10),
        )
    )

    position = ledger.snapshot_at(ts(3, 15)).position("600000.SH")
    assert position is not None
    assert position.realized_cost_basis == Decimal("1000")
    assert [(lot.quantity, lot.cost_basis) for lot in position.lots] == [
        (100, Decimal("12"))
    ]
