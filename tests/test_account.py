from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import import_account_snapshot


def calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-14": ("close",),
            "2026-09-15": ("preopen", "intraday", "close"),
            "2026-09-16": ("preopen", "intraday", "close"),
        }
    )


def account_payload() -> dict[str, Any]:
    return {
        "account": {
            "account_id": "research-account-001",
            "starting_cash": "20000",
            "cash_available": "9500",
            "cash_reserved": "2000",
            "total_equity": "20000",
            "risk_budget": "4000",
            "used_risk_budget": "1200",
            "snapshot_at": "2026-09-15T14:00:00+08:00",
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [
            {
                "transaction_id": "tx-core-old",
                "symbol": "600000.SH",
                "side": "buy",
                "quantity": 500,
                "price": "10",
                "executed_at": "2026-09-14T10:00:00+08:00",
                "role": "core",
                "strategy_id": "trend_core",
                "reconciliation_source": "broker_import",
                "holding_horizon": "cycle_position",
                "source_action_id": "action:core-open",
            },
            {
                "transaction_id": "tx-trading-today",
                "symbol": "600000.SH",
                "side": "buy",
                "quantity": 500,
                "price": "11",
                "executed_at": "2026-09-15T10:00:00+08:00",
                "role": "trading",
                "strategy_id": "ma5_pullback",
                "reconciliation_source": "broker_import",
                "holding_horizon": "tactical_position",
                "source_action_id": "action:trading-open",
            },
        ],
    }


def test_import_account_snapshot_reconciles_cash_and_t1_lots():
    imported = import_account_snapshot(account_payload(), calendar=calendar())

    position = imported.portfolio.position("600000.SH")
    assert position is not None
    assert imported.account.account_id == "research-account-001"
    assert imported.account.cash_available == Decimal("9500")
    assert imported.account.cash_reserved == Decimal("2000")
    assert imported.portfolio.cash_balance == imported.account.cash_available
    assert position.total_quantity == 1000
    assert position.sellable_quantity == 500
    assert position.locked_quantity == 500
    assert position.core_quantity == 500
    assert position.trading_quantity == 500
    assert [lot.role for lot in position.lots] == [
        "core_position",
        "trading_position",
    ]


def test_import_account_snapshot_rejects_cash_reconciliation_mismatch():
    payload = account_payload()
    account = dict(payload["account"])
    account["cash_available"] = "9600"
    payload["account"] = account

    with pytest.raises(ValueError, match="cash reconciliation mismatch"):
        import_account_snapshot(payload, calendar=calendar())


def test_import_account_snapshot_rejects_cash_position_as_stock_lot_role():
    payload = account_payload()
    transactions = [dict(item) for item in payload["transactions"]]
    transactions[0]["role"] = "cash_position"
    payload["transactions"] = transactions

    with pytest.raises(ValueError, match="cash_position"):
        import_account_snapshot(payload, calendar=calendar())


def test_import_account_snapshot_keeps_used_risk_above_cap_as_fact():
    """在险额是按市价重述的事实，可以超过帽；帽只约束新开仓（不再做字段级拒绝）。

    旧契约把 used_risk_budget 当“已批准额度”与 risk_budget 硬比较；市值上涨
    会自然抬高在险额（mark - stop），结算会因此整批失败。新口径把上限留给
    预算/下单层，账户快照如实保留事实值。
    """
    payload = account_payload()
    account = dict(payload["account"])
    account["used_risk_budget"] = "5000"
    payload["account"] = account

    imported = import_account_snapshot(payload, calendar=calendar())

    assert imported.account.used_risk_budget == Decimal("5000")


def test_import_account_snapshot_replays_unsorted_transactions_chronologically():
    payload = {
        "account": {
            "account_id": "research-account-unsorted",
            "starting_cash": "20000",
            "cash_available": "19400",
            "cash_reserved": "1000",
            "total_equity": "20600",
            "risk_budget": "4000",
            "used_risk_budget": "500",
            "snapshot_at": "2026-09-15T14:00:00+08:00",
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [
            {
                "transaction_id": "tx-sell",
                "symbol": "600000.SH",
                "side": "sell",
                "quantity": 200,
                "price": "12",
                "executed_at": "2026-09-15T10:00:00+08:00",
                "role": "trading",
                "strategy_id": "ma5_pullback",
                "reconciliation_source": "broker_import",
                "holding_horizon": "tactical_position",
                "source_action_id": "action:open",
            },
            {
                "transaction_id": "tx-buy",
                "symbol": "600000.SH",
                "side": "buy",
                "quantity": 300,
                "price": "10",
                "executed_at": "2026-09-14T10:00:00+08:00",
                "role": "trading",
                "strategy_id": "ma5_pullback",
                "reconciliation_source": "broker_import",
                "holding_horizon": "tactical_position",
                "source_action_id": "action:open",
            },
        ],
    }

    imported = import_account_snapshot(payload, calendar=calendar())

    position = imported.portfolio.position("600000.SH")
    assert position is not None
    assert position.total_quantity == 100
    assert imported.portfolio.cash_balance == Decimal("19400")
