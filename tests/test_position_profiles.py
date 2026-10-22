"""P1-1 验收（TODO.md:303）：持仓档案四字段——研究论点、计划失效位、最后动作和日期。

持仓数量/成本/可卖/锁定/角色在批次账本里早已持久化；缺的是每个标的的
**档案**：这个仓位为什么持有（研究论点）、什么价/条件算计划失效（计划
失效位）、最近对它做了什么（最后动作和日期）。没有这些，"为什么还拿着"
只能靠记忆回答。

本文件钉住档案的持久化语义；报告侧暴露由 ``test_holdings_report.py`` 的
档案字段用例负责。
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.ledger import PortfolioTransaction
from panfeng.portfolio.profile import (
    PositionProfile,
    read_profile,
    record_profile,
    sync_last_action,
)
from panfeng.storage.duckdb_store import DuckDBStore

TZ = timezone.utc
ACCOUNT = "paper-account-001"
SYMBOL = "600000.SH"
STAMP = datetime(2026, 10, 14, 7, 30, tzinfo=TZ)


# ---- 读写与缺席 ------------------------------------------------------------


def test_profile_round_trip(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_profile(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            thesis_id="thesis-2026-09",
            planned_invalidation="跌破 12.40 或板块确认退潮",
            last_action="buy",
            last_action_date="2026-09-18",
            updated_at=STAMP,
        )
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        assert profile.thesis_id == "thesis-2026-09"
        assert profile.planned_invalidation == "跌破 12.40 或板块确认退潮"
        assert profile.last_action == "buy"
        assert profile.last_action_date == "2026-09-18"
        assert profile.updated_at == STAMP


def test_no_profile_is_none_not_a_default(tmp_path) -> None:
    # 没有档案就是没有：不许默认出一个"无论点"的论点。
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        assert read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL) is None


def test_profile_fields_are_all_optional(tmp_path) -> None:
    # 只记最后动作也合法：论点没绑就不能假装绑了。
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_profile(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            last_action="sell",
            last_action_date="2026-10-14",
            updated_at=STAMP,
        )
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        assert profile.thesis_id is None
        assert profile.planned_invalidation is None
        assert profile.last_action == "sell"


# ---- upsert 语义 -----------------------------------------------------------


def test_record_profile_updates_in_place_and_keeps_unspecified_fields(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_profile(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            thesis_id="thesis-a",
            planned_invalidation="失效位 A",
            last_action="buy",
            last_action_date="2026-09-18",
            updated_at=STAMP,
        )
        # 只更新失效位：论点与最后动作不被抹掉。
        record_profile(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            planned_invalidation="失效位 B",
            updated_at=datetime(2026, 10, 1, 7, 30, tzinfo=TZ),
        )
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        assert profile.thesis_id == "thesis-a"
        assert profile.planned_invalidation == "失效位 B"
        assert profile.last_action == "buy"
        assert profile.last_action_date == "2026-09-18"


def test_profiles_are_per_account_and_symbol(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_profile(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            thesis_id="thesis-a",
            updated_at=STAMP,
        )
        record_profile(
            store.connection,
            account_id="paper-account-002",
            symbol=SYMBOL,
            thesis_id="thesis-b",
            updated_at=STAMP,
        )
        first = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        second = read_profile(
            store.connection, account_id="paper-account-002", symbol=SYMBOL
        )
        assert first is not None and second is not None
        assert first.thesis_id == "thesis-a"
        assert second.thesis_id == "thesis-b"


# ---- 最后动作同步（账本交易的派生记录） -------------------------------------


def test_sync_last_action_records_side_and_date(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        sync_last_action(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            side="buy",
            trade_date="2026-09-18",
            updated_at=STAMP,
        )
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        assert profile.last_action == "buy"
        assert profile.last_action_date == "2026-09-18"


def test_sync_last_action_ignores_older_dates(tmp_path) -> None:
    # 迟到/乱序的交易不得把最后动作改回过去：日期必须单调不减。
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        sync_last_action(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            side="sell",
            trade_date="2026-10-14",
            updated_at=STAMP,
        )
        sync_last_action(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            side="buy",
            trade_date="2026-10-10",
            updated_at=STAMP,
        )
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        assert profile.last_action == "sell"
        assert profile.last_action_date == "2026-10-14"


def test_sync_last_action_same_date_overwrites(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        sync_last_action(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            side="buy",
            trade_date="2026-10-14",
            updated_at=STAMP,
        )
        sync_last_action(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            side="sell",
            trade_date="2026-10-14",
            updated_at=STAMP,
        )
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        assert profile.last_action == "sell"


def test_sync_last_action_preserves_thesis_and_invalidation(tmp_path) -> None:
    # 同步最后动作只碰最后动作两字段，论点与失效位是 judgement，不派生。
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_profile(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            thesis_id="thesis-a",
            planned_invalidation="失效位 A",
            updated_at=STAMP,
        )
        sync_last_action(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            side="buy",
            trade_date="2026-10-14",
            updated_at=STAMP,
        )
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        assert profile.thesis_id == "thesis-a"
        assert profile.planned_invalidation == "失效位 A"
        assert profile.last_action == "buy"


# ---- fail-closed：输入校验 --------------------------------------------------


def test_invalid_last_action_date_is_rejected(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        with pytest.raises(ValueError):
            record_profile(
                store.connection,
                account_id=ACCOUNT,
                symbol=SYMBOL,
                last_action="buy",
                last_action_date="18/09/2026",
                updated_at=STAMP,
            )


def test_naive_updated_at_is_rejected(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        with pytest.raises(ValueError):
            record_profile(
                store.connection,
                account_id=ACCOUNT,
                symbol=SYMBOL,
                last_action="buy",
                updated_at=datetime(2026, 10, 14, 7, 30),
            )


def test_empty_identity_is_rejected(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        with pytest.raises(ValueError):
            record_profile(
                store.connection,
                account_id="",
                symbol=SYMBOL,
                updated_at=STAMP,
            )
        with pytest.raises(ValueError):
            record_profile(
                store.connection,
                account_id=ACCOUNT,
                symbol="  ",
                updated_at=STAMP,
            )


def test_profile_to_dict_shape() -> None:
    profile = PositionProfile(
        account_id=ACCOUNT,
        symbol=SYMBOL,
        thesis_id="thesis-a",
        planned_invalidation="失效位 A",
        last_action="buy",
        last_action_date="2026-09-18",
        updated_at=STAMP,
    )
    payload = profile.to_dict()
    assert payload["thesis_id"] == "thesis-a"
    assert payload["last_action"] == "buy"
    assert payload["last_action_date"] == "2026-09-18"
    assert payload["updated_at"] == STAMP.isoformat()
    empty = PositionProfile(
        account_id=ACCOUNT, symbol=SYMBOL, updated_at=STAMP
    ).to_dict()
    assert empty["thesis_id"] is None
    assert empty["planned_invalidation"] is None
    assert empty["last_action"] is None
    assert empty["last_action_date"] is None


# ---- 接线：账本交易派生最后动作 ---------------------------------------------


def _account_payload() -> dict[str, Any]:
    return {
        "account": {
            "account_id": ACCOUNT,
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
                "symbol": SYMBOL,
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
                "symbol": SYMBOL,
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


def _calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-14": ("close",),
            "2026-09-15": ("preopen", "intraday", "close"),
            "2026-09-16": ("preopen", "intraday", "close"),
        }
    )


def test_repository_save_initializes_last_action_from_history(tmp_path) -> None:
    from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot

    imported = import_account_snapshot(_account_payload(), calendar=_calendar())
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        PortfolioRepository(store).save(imported)
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        # 最后一笔（09-15 buy）成为最后动作；论点/失效位不派生，保持缺席。
        assert profile.last_action == "buy"
        assert profile.last_action_date == "2026-09-15"
        assert profile.thesis_id is None
        assert profile.planned_invalidation is None


def test_repository_append_transaction_syncs_last_action(tmp_path) -> None:
    from datetime import timedelta

    from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot

    imported = import_account_snapshot(_account_payload(), calendar=_calendar())
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        # 下一交易日卖出一笔：最后动作翻转为 sell，日期推进。
        sell = PortfolioTransaction(
            transaction_id="tx-sell-0916",
            symbol=SYMBOL,
            side="sell",
            quantity=300,
            price=Decimal("12"),
            executed_at=datetime(2026, 9, 16, 10, tzinfo=TZ) + timedelta(0),
            role="trading",
            strategy_id="ma5_pullback",
            reconciliation_source="broker_import",
            account_id=ACCOUNT,
            holding_horizon="tactical_position",
            source_action_id="action:trading-close",
            fee=Decimal("0"),
        )
        repository.append_transaction(sell)
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        assert profile.last_action == "sell"
        assert profile.last_action_date == "2026-09-16"


def test_repository_sync_preserves_explicit_judgement_fields(tmp_path) -> None:
    from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot

    imported = import_account_snapshot(_account_payload(), calendar=_calendar())
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        repository = PortfolioRepository(store)
        repository.save(imported)
        record_profile(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            thesis_id="thesis-core",
            planned_invalidation="跌破 9.80",
            updated_at=STAMP,
        )
        # 再导入同一账户（幂等重建）：论点与失效位是 judgement，不被交易派生覆写。
        repository.save(imported)
        profile = read_profile(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert profile is not None
        assert profile.thesis_id == "thesis-core"
        assert profile.planned_invalidation == "跌破 9.80"
        assert profile.last_action == "buy"
        assert profile.last_action_date == "2026-09-15"


# ---- 接线：holdings 报告暴露档案 --------------------------------------------


def _ledger_snapshot():
    from panfeng.portfolio.ledger import LotLedger

    ledger = LotLedger(starting_cash=Decimal("100000"))
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-1",
            symbol=SYMBOL,
            side="buy",
            quantity=300,
            price=Decimal("10"),
            executed_at=datetime(2026, 9, 21, 10, tzinfo=TZ),
            role="trading",
            strategy_id="swing_trade",
            reconciliation_source="broker_import",
            account_id=ACCOUNT,
            holding_horizon="swing_position",
            fee=Decimal("0"),
        )
    )
    return ledger.snapshot_at(datetime(2026, 9, 22, 10, tzinfo=TZ))


def test_holding_view_carries_profile_fields() -> None:
    from panfeng.reports.positions import build_holding_view

    view = build_holding_view(
        _ledger_snapshot(),
        symbol=SYMBOL,
        profile={
            "thesis_id": "thesis-a",
            "planned_invalidation": "跌破 9.80",
            "last_action": "buy",
            "last_action_date": "2026-09-21",
        },
    )
    payload = view.to_dict()
    assert payload["thesis_id"] == "thesis-a"
    assert payload["planned_invalidation"] == "跌破 9.80"
    assert payload["last_action"] == "buy"
    assert payload["last_action_date"] == "2026-09-21"


def test_holding_view_without_profile_leaves_fields_absent() -> None:
    from panfeng.reports.positions import build_holding_view

    payload = build_holding_view(_ledger_snapshot(), symbol=SYMBOL).to_dict()
    assert payload["thesis_id"] is None
    assert payload["planned_invalidation"] is None
    assert payload["last_action"] is None
    assert payload["last_action_date"] is None


def test_holding_view_profile_non_string_values_are_dropped() -> None:
    # 档案里出现非字符串（坏行）不当真值：缺席比错值安全。
    from panfeng.reports.positions import build_holding_view

    payload = build_holding_view(
        _ledger_snapshot(),
        symbol=SYMBOL,
        profile={"thesis_id": 123, "last_action": True},
    ).to_dict()
    assert payload["thesis_id"] is None
    assert payload["last_action"] is None


# ---- 接线：heartbeat 读取档案 ------------------------------------------------


def test_heartbeat_load_position_profiles(tmp_path) -> None:
    from panfeng.automation.heartbeat import _load_position_profiles

    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_profile(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            thesis_id="thesis-a",
            planned_invalidation="跌破 9.80",
            last_action="buy",
            last_action_date="2026-09-21",
            updated_at=STAMP,
        )
    profiles = _load_position_profiles(tmp_path / "db.duckdb", account_id=ACCOUNT)
    assert profiles[SYMBOL] == {
        "thesis_id": "thesis-a",
        "planned_invalidation": "跌破 9.80",
        "last_action": "buy",
        "last_action_date": "2026-09-21",
    }


def test_heartbeat_load_position_profiles_missing_table(tmp_path) -> None:
    # 老库（无 016 迁移）缺表：无档案不是错误。
    import duckdb

    from panfeng.automation.heartbeat import _load_position_profiles

    path = tmp_path / "old.duckdb"
    connection = duckdb.connect(str(path))
    connection.execute("CREATE TABLE holding_accounts (account_id VARCHAR PRIMARY KEY)")
    connection.execute(
        "CREATE TABLE portfolio_transactions (transaction_id VARCHAR PRIMARY KEY)"
    )
    connection.close()
    assert _load_position_profiles(path, account_id=ACCOUNT) == {}
