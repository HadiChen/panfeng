"""Fees are part of the cash contract.

Real broker statements settle gross of nothing: every fill carries commission,
stamp duty and transfer fees.  Before this batch the ledger dropped them on the
floor, so a real statement could never reconcile.  These tests pin the fee
semantics end to end.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import import_account_snapshot
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction


def calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-14": ("close",),
            "2026-09-15": ("preopen", "intraday", "close"),
            "2026-09-16": ("preopen", "intraday", "close"),
        }
    )


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


def transaction(**overrides: Any) -> PortfolioTransaction:
    payload: dict[str, Any] = {
        "transaction_id": "tx-fee-buy",
        "symbol": "600000.SH",
        "side": "buy",
        "quantity": 100,
        "price": Decimal("10"),
        "executed_at": at("2026-09-14T10:00:00+08:00"),
        "role": "core",
        "strategy_id": "trend_core",
        "reconciliation_source": "broker_statement",
        "holding_horizon": "cycle_position",
        "fee": Decimal("5"),
    }
    payload.update(overrides)
    return PortfolioTransaction(**payload)


def raw_transaction(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "transaction_id": "tx-fee-buy",
        "symbol": "600000.SH",
        "side": "buy",
        "quantity": 500,
        "price": "10",
        "executed_at": "2026-09-14T10:00:00+08:00",
        "role": "core",
        "strategy_id": "trend_core",
        "reconciliation_source": "broker_statement",
        "holding_horizon": "cycle_position",
        "fee": "5",
    }
    payload.update(overrides)
    return payload


def snapshot_payload(
    transactions: list[dict[str, Any]],
    *,
    starting_cash: str,
    cash_available: str,
) -> dict[str, Any]:
    return {
        "account": {
            "account_id": "broker-account-001",
            "starting_cash": starting_cash,
            "cash_available": cash_available,
            "cash_reserved": "0",
            "total_equity": "20000",
            "risk_budget": "4000",
            "used_risk_budget": "0",
            "snapshot_at": "2026-09-15T15:00:00+08:00",
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": transactions,
    }


def test_ledger_cash_includes_buy_fee():
    ledger = LotLedger(starting_cash=Decimal("20000"), calendar=calendar())
    ledger.record(transaction(quantity=100, price=Decimal("10"), fee=Decimal("5")))

    snapshot = ledger.snapshot_at(at("2026-09-15T15:00:00+08:00"))

    assert snapshot.cash_balance == Decimal("18995")


def test_ledger_cash_nets_sell_fee_out_of_proceeds():
    ledger = LotLedger(starting_cash=Decimal("20000"), calendar=calendar())
    ledger.record(transaction(quantity=100, price=Decimal("10"), fee=Decimal("0")))
    ledger.record(
        transaction(
            transaction_id="tx-fee-sell",
            side="sell",
            quantity=100,
            price=Decimal("12"),
            executed_at=at("2026-09-15T10:00:00+08:00"),
            fee=Decimal("6"),
        )
    )

    snapshot = ledger.snapshot_at(at("2026-09-15T15:00:00+08:00"))

    assert snapshot.cash_balance == Decimal("20194")


def test_import_reconciles_a_real_statement_shape_with_fees():
    result = import_account_snapshot(
        snapshot_payload(
            [
                raw_transaction(),
                raw_transaction(
                    transaction_id="tx-fee-buy-today",
                    role="trading",
                    quantity=500,
                    price="11",
                    executed_at="2026-09-15T10:00:00+08:00",
                    holding_horizon="tactical_position",
                    fee="5.5",
                ),
            ],
            starting_cash="20000",
            cash_available="9489.5",
        ),
        calendar=calendar(),
    )

    assert result.portfolio.cash_balance == Decimal("9489.5")
    position = result.portfolio.position("600000.SH")
    assert position is not None
    assert position.total_quantity == 1000
    assert position.sellable_quantity == 500
    assert position.locked_quantity == 500


def test_reconciliation_rejects_a_gross_cash_figure_when_fees_exist():
    with pytest.raises(ValueError, match="cash reconciliation mismatch"):
        import_account_snapshot(
            snapshot_payload(
                [
                    raw_transaction(),
                    raw_transaction(
                        transaction_id="tx-fee-buy-today",
                        role="trading",
                        quantity=500,
                        price="11",
                        executed_at="2026-09-15T10:00:00+08:00",
                        holding_horizon="tactical_position",
                        fee="5.5",
                    ),
                ],
                starting_cash="20000",
                cash_available="9500",
            ),
            calendar=calendar(),
        )


def test_buy_is_rejected_when_the_fee_pushes_past_available_cash():
    ledger = LotLedger(starting_cash=Decimal("1000"), calendar=calendar())

    with pytest.raises(ValueError, match="insufficient cash for buy transaction"):
        ledger.record(transaction(quantity=100, price=Decimal("10"), fee=Decimal("1")))


def test_duplicate_transaction_id_with_a_different_fee_is_a_conflict():
    with pytest.raises(ValueError, match="transaction_id conflict"):
        import_account_snapshot(
            snapshot_payload(
                [
                    raw_transaction(),
                    raw_transaction(fee="6"),
                ],
                starting_cash="20000",
                cash_available="15000",
            ),
            calendar=calendar(),
        )


def test_negative_fee_is_rejected():
    with pytest.raises(ValueError, match="fee must be non-negative"):
        import_account_snapshot(
            snapshot_payload(
                [raw_transaction(fee="-1")],
                starting_cash="20000",
                cash_available="15000",
            ),
            calendar=calendar(),
        )


def test_missing_fee_defaults_to_zero():
    entry = raw_transaction()
    del entry["fee"]

    result = import_account_snapshot(
        snapshot_payload(
            [entry],
            starting_cash="20000",
            cash_available="15000",
        ),
        calendar=calendar(),
    )

    assert result.portfolio.cash_balance == Decimal("15000")
    assert result.portfolio.transactions[0].fee == Decimal("0")


def test_lot_cost_basis_stays_gross_of_fees():
    result = import_account_snapshot(
        snapshot_payload(
            [raw_transaction()],
            starting_cash="20000",
            cash_available="14995",
        ),
        calendar=calendar(),
    )

    position = result.portfolio.position("600000.SH")
    assert position is not None
    assert position.cost_basis == Decimal("10")
