from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.ledger import PortfolioTransaction
from panfeng.storage.duckdb_store import DuckDBStore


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


def test_portfolio_restart_restores_account_transactions_and_lots(tmp_path):
    path = tmp_path / "portfolio.duckdb"
    imported = import_account_snapshot(account_payload(), calendar=calendar())

    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        before_digest = repository.digest(imported.account.account_id)

    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        restored = repository.load(
            imported.account.account_id,
            calendar=calendar(),
        )
        after_digest = repository.digest(imported.account.account_id)

    position = restored.portfolio.position("600000.SH")
    assert position is not None
    assert restored.account == imported.account
    assert restored.portfolio.cash_balance == imported.portfolio.cash_balance
    assert position.total_quantity == 1000
    assert position.sellable_quantity == 500
    assert position.locked_quantity == 500
    assert before_digest == after_digest


def test_portfolio_save_is_idempotent_for_identical_content(tmp_path):
    path = tmp_path / "portfolio.duckdb"
    imported = import_account_snapshot(account_payload(), calendar=calendar())

    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        first_digest = repository.digest(imported.account.account_id)
        first_counts = repository.row_counts(imported.account.account_id)
        repository.save(imported)

        assert repository.digest(imported.account.account_id) == first_digest
        assert repository.row_counts(imported.account.account_id) == first_counts


def test_position_lots_persist_explicit_sellability_dimension(tmp_path):
    path = tmp_path / "portfolio.duckdb"
    imported = import_account_snapshot(account_payload(), calendar=calendar())

    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        rows = store.connection.execute(
            """SELECT transaction_id, sellability
               FROM position_lots
               WHERE account_id = ?
               ORDER BY transaction_id""",
            [imported.account.account_id],
        ).fetchall()

    assert rows == [
        ("tx-core-old", "sellable_position"),
        ("tx-trading-today", "locked_today_buy"),
    ]


def test_portfolio_persistence_audits_same_id_with_different_content(tmp_path):
    path = tmp_path / "portfolio.duckdb"
    imported = import_account_snapshot(account_payload(), calendar=calendar())
    original = imported.portfolio.transactions[0]
    conflicting = PortfolioTransaction(
        transaction_id=original.transaction_id,
        symbol=original.symbol,
        side=original.side,
        quantity=original.quantity + 100,
        price=original.price,
        executed_at=original.executed_at,
        role=original.role,
        strategy_id=original.strategy_id,
        reconciliation_source=original.reconciliation_source,
        account_id=original.account_id,
        holding_horizon=original.holding_horizon,
        source_action_id=original.source_action_id,
    )

    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        with pytest.raises(ValueError, match="transaction_id conflict"):
            repository.append_transaction(conflicting)

        conflicts = repository.transaction_conflicts(original.transaction_id)
        assert len(conflicts) == 1
        assert conflicts[0]["transaction_id"] == original.transaction_id
        assert conflicts[0]["existing_digest"] != conflicts[0]["incoming_digest"]


def test_portfolio_conflict_does_not_mutate_persisted_transaction(tmp_path):
    path = tmp_path / "portfolio.duckdb"
    imported = import_account_snapshot(account_payload(), calendar=calendar())
    payload = deepcopy(account_payload())
    payload["transactions"][0]["quantity"] = 600
    payload["account"]["cash_available"] = "8500"
    conflicting_import = import_account_snapshot(payload, calendar=calendar())

    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        original_digest = repository.digest(imported.account.account_id)
        with pytest.raises(ValueError, match="transaction_id conflict"):
            repository.save(conflicting_import)

        restored = repository.load(imported.account.account_id, calendar=calendar())
        assert repository.digest(imported.account.account_id) == original_digest
        assert restored.portfolio.transactions[0].quantity == 500


def test_portfolio_persists_exact_lot_consumption(tmp_path):
    path = tmp_path / "portfolio.duckdb"
    payload = {
        "account": {
            "account_id": "research-account-sell",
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
                "transaction_id": "tx-trading-open",
                "symbol": "600000.SH",
                "side": "buy",
                "quantity": 300,
                "price": "10",
                "executed_at": "2026-09-14T10:00:00+08:00",
                "role": "trading",
                "strategy_id": "ma5_pullback",
                "reconciliation_source": "broker_import",
                "holding_horizon": "tactical_position",
                "source_action_id": "action:trading-open",
            },
            {
                "transaction_id": "tx-trading-reduce",
                "symbol": "600000.SH",
                "side": "sell",
                "quantity": 200,
                "price": "12",
                "executed_at": "2026-09-15T10:00:00+08:00",
                "role": "trading",
                "strategy_id": "ma5_pullback",
                "reconciliation_source": "broker_import",
                "holding_horizon": "tactical_position",
                "source_action_id": "action:trading-open",
            },
        ],
    }
    imported = import_account_snapshot(payload, calendar=calendar())

    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        counts = repository.row_counts(imported.account.account_id)

    assert counts["position_lots"] == 1
    assert counts["lot_consumptions"] == 1


def test_same_account_version_cannot_be_overwritten_with_different_content(tmp_path):
    path = tmp_path / "portfolio.duckdb"
    imported = import_account_snapshot(account_payload(), calendar=calendar())
    payload = deepcopy(account_payload())
    payload["account"]["cash_reserved"] = "2500"
    conflicting_account = import_account_snapshot(payload, calendar=calendar())

    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        original_digest = repository.digest(imported.account.account_id)

        with pytest.raises(ValueError, match="account snapshot version conflict"):
            repository.save(conflicting_account)

        assert repository.digest(imported.account.account_id) == original_digest


def test_legacy_portfolio_transaction_replay_backfills_digest_without_conflict(
    tmp_path,
):
    path = tmp_path / "portfolio.duckdb"
    connection = duckdb.connect(str(path))
    connection.execute(
        """CREATE TABLE portfolio_transactions (
            transaction_id VARCHAR PRIMARY KEY,
            symbol VARCHAR NOT NULL,
            side VARCHAR NOT NULL,
            quantity BIGINT NOT NULL,
            price DECIMAL(18, 6) NOT NULL,
            executed_at TIMESTAMP WITH TIME ZONE NOT NULL,
            role VARCHAR NOT NULL,
            strategy_id VARCHAR NOT NULL,
            reconciliation_source VARCHAR NOT NULL
        )"""
    )
    executed_at = datetime(2026, 9, 14, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    connection.execute(
        "INSERT INTO portfolio_transactions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            "tx-legacy",
            "600000.SH",
            "buy",
            100,
            Decimal("10"),
            executed_at,
            "trading",
            "ma5_pullback",
            "broker_import",
        ],
    )
    connection.close()

    transaction = PortfolioTransaction(
        transaction_id="tx-legacy",
        symbol="600000.SH",
        side="buy",
        quantity=100,
        price=Decimal("10"),
        executed_at=executed_at,
        role="trading",
        strategy_id="ma5_pullback",
        reconciliation_source="broker_import",
    )
    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        repository.append_transaction(transaction)
        row = store.connection.execute(
            "SELECT content_hash FROM portfolio_transactions WHERE transaction_id = ?",
            ["tx-legacy"],
        ).fetchone()

    assert row is not None
    assert isinstance(row[0], str)
    assert row[0].startswith("sha256:")


def test_new_account_version_cannot_omit_persisted_transaction_history(tmp_path):
    path = tmp_path / "portfolio.duckdb"
    imported = import_account_snapshot(account_payload(), calendar=calendar())
    incomplete_payload = {
        "account": {
            "account_id": imported.account.account_id,
            "starting_cash": "20000",
            "cash_available": "20000",
            "cash_reserved": "2000",
            "total_equity": "20000",
            "risk_budget": "4000",
            "used_risk_budget": "0",
            "snapshot_at": "2026-09-16T14:00:00+08:00",
            "version": 2,
            "reconciliation_status": "reconciled",
        },
        "transactions": [],
    }
    incomplete = import_account_snapshot(incomplete_payload, calendar=calendar())

    with DuckDBStore(path) as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        original_digest = repository.digest(imported.account.account_id)

        with pytest.raises(ValueError, match="transaction history is incomplete"):
            repository.save(incomplete)

        assert repository.digest(imported.account.account_id) == original_digest
