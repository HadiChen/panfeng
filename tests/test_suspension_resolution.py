"""停牌窗口接进生产解析链的端到端证明。

领域层和存储层各自的测试只说明零件是对的。真正要回答的是：库里存了停牌记录
之后，``resolve_portfolio`` 算出来的可卖数量会不会**真的**少掉。这条链上任何
一环没接上，停牌功能都等于不存在 —— 而且不会有任何报错，只是可卖数量悄悄多
了 500 股。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.portfolio.resolution import PortfolioBinding, resolve_portfolio
from panfeng.storage.duckdb_store import DuckDBStore


SHANGHAI = ZoneInfo("Asia/Shanghai")
ACCOUNT_ID = "broker-account-001"
SYMBOL = "600000.SH"
BAR_DATES = ("2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17")
SNAPSHOT_AT = "2026-09-15T15:00:00+08:00"


def account_payload() -> dict[str, Any]:
    """一笔 09-15 买入的持仓 —— 没有停牌时应当在 09-16 解锁。"""

    return {
        "account": {
            "account_id": ACCOUNT_ID,
            "starting_cash": "20000",
            "cash_available": "15000",
            "cash_reserved": "0",
            "total_equity": "20000",
            "risk_budget": "4000",
            "used_risk_budget": "0",
            "snapshot_at": SNAPSHOT_AT,
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [
            {
                "transaction_id": "deal-0001",
                "symbol": SYMBOL,
                "side": "buy",
                "quantity": 500,
                "price": "10",
                "executed_at": "2026-09-15T10:00:00+08:00",
                "role": "trading",
                "strategy_id": "ma_pullback_confirm",
                "reconciliation_source": "broker_statement",
                "holding_horizon": "swing_position",
                "fee": "0",
            }
        ],
    }


def policy() -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal("30000"),
        strategy_cap=Decimal("60000"),
        sector_cap=Decimal("80000"),
        correlation_cap=Decimal("30000"),
        hard_risk_cash_reserve=Decimal("1000"),
    )


def binding() -> PortfolioBinding:
    return PortfolioBinding(
        account_id=ACCOUNT_ID,
        budget_policy=policy(),
        sector_by_symbol={SYMBOL: "885530.TI"},
    )


def persisted_project(
    tmp_path: Path, *, suspensions: tuple[dict[str, Any], ...] = ()
) -> Path:
    database = tmp_path / "panfeng.duckdb"
    with DuckDBStore(database) as store:
        for trade_date in BAR_DATES:
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    SYMBOL,
                    trade_date,
                    10.0,
                    10.0,
                    10.0,
                    10.0,
                    100,
                    1000.0,
                    "hithink",
                    "none",
                ],
            )
        calendar = TradingCalendar(
            {trade_date: ("preopen", "intraday", "close") for trade_date in BAR_DATES}
        )
        PortfolioRepository(store).save(
            import_account_snapshot(account_payload(), calendar=calendar)
        )
        if suspensions:
            store.upsert_suspension_events(suspensions)
    return database


def window(start: str, end: str | None) -> dict[str, Any]:
    return {
        "symbol": SYMBOL,
        "start_date": start,
        "end_date": end,
        "duration_kind": "连续停牌",
        "reason": "刊登重要公告",
        "source": "akshare:stock_tfp_em",
        "observed_at": datetime(2026, 9, 15, 8, tzinfo=timezone.utc),
    }


def resolve(database: Path, *, trade_date: date, as_of: datetime) -> Any:
    with DuckDBStore(database, read_only=True) as store:
        return resolve_portfolio(
            connection=store.connection,
            binding=binding(),
            trade_date=trade_date,
            as_of=as_of,
        )


def position(resolution: Any) -> Any:
    return next(item for item in resolution.snapshot.positions if item.symbol == SYMBOL)


def test_a_lot_unlocks_on_the_next_session_when_nothing_is_suspended(tmp_path: Path):
    """对照：库里的停牌表为空时，09-15 的买入在 09-16 可卖。"""
    resolution = resolve(
        persisted_project(tmp_path),
        trade_date=date(2026, 9, 16),
        as_of=datetime(2026, 9, 16, 15, 0, tzinfo=SHANGHAI),
    )

    assert position(resolution).sellable_quantity == 500


def test_an_open_suspension_keeps_the_lot_locked(tmp_path: Path):
    """库里写着"09-16 起停牌、尚未复牌"时，同一笔持仓必须仍然锁着。"""
    resolution = resolve(
        persisted_project(tmp_path, suspensions=(window("2026-09-16", None),)),
        trade_date=date(2026, 9, 16),
        as_of=datetime(2026, 9, 16, 15, 0, tzinfo=SHANGHAI),
    )

    lot = position(resolution)
    assert lot.sellable_quantity == 0
    assert lot.locked_quantity == 500


def test_a_closed_suspension_unlocks_after_the_resumption(tmp_path: Path):
    """停牌只持续到 09-16 时，09-17 应当解锁。"""
    resolution = resolve(
        persisted_project(tmp_path, suspensions=(window("2026-09-16", "2026-09-16"),)),
        trade_date=date(2026, 9, 17),
        as_of=datetime(2026, 9, 17, 15, 0, tzinfo=SHANGHAI),
    )

    assert position(resolution).sellable_quantity == 500


def test_a_suspension_on_another_symbol_leaves_this_one_alone(tmp_path: Path):
    """别的标的停牌，不能冻结本标的的解锁。"""
    other = window("2026-09-16", None)
    other["symbol"] = "600183.SH"

    resolution = resolve(
        persisted_project(tmp_path, suspensions=(other,)),
        trade_date=date(2026, 9, 16),
        as_of=datetime(2026, 9, 16, 15, 0, tzinfo=SHANGHAI),
    )

    assert position(resolution).sellable_quantity == 500
