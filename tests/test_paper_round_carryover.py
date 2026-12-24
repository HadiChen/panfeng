"""补扫撮合：当晚 paper_round 没跑成的 pending 委托，次日仍能按自己的时点成交。

实证背景（2026-12-18 / 12-21）：盘中轮已产出 ``execution_plan_pending`` 委托
且预算层已批（601225 proposed 450 股 / 601919 proposed 1100 股），但当晚
close automation 因心跳信封超限中断，paper_round 没跑；次日 round 只消费
"最新"报告，历史 pending 永久失效——模拟盘因此多空转了很多天。

补扫的时点纪律（不引入前视）：
* 历史日的 preopen/intraday pending 委托按**报告日收盘价**撮合——决策在
  报告日盘中生成、收盘成交，本来就"当时知道"；补跑用的是同一根已落盘的
  bar，价格不变，只是执行时点补上。
* 幂等由 ``already_filled``（账本 order_id）兜底：重复补扫拒绝而不是翻倍。
* 当日报告照旧只按当日口径撮合，一码归一码。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo


from panfeng.data.time_context import TradingCalendar
from panfeng.execution.round import run_paper_round
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.portfolio.profile import record_profile
from panfeng.storage.duckdb_store import DuckDBStore

BEIJING = ZoneInfo("Asia/Shanghai")
CENT = Decimal("0.01")
_CENT_QUANT = Decimal("0.01")
PAPER = "paper-account-001"
SYMBOL = "601225.SH"
HIST = "2026-10-15"  # the day whose intraday pending never got executed
PREV_DAY = "2026-10-19"
DAY = "2026-10-20"
HIST_CLOSE = Decimal("28.79")
HIST_OPEN = Decimal("28.30")


def _policy() -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal("20000"),
        strategy_cap=Decimal("40000"),
        sector_cap=Decimal("40000"),
        correlation_cap=Decimal("20000"),
        hard_risk_cash_reserve=Decimal("10000"),
        buy_fee_rate=Decimal("0.00026"),
        buy_fee_minimum=Decimal("5"),
        sell_fee_rate=Decimal("0.0005"),
        slippage_rate=Decimal("0.001"),
    )


def _calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            HIST: ("preopen", "intraday", "close"),
            PREV_DAY: ("preopen", "intraday", "close"),
            DAY: ("preopen", "intraday", "close"),
        }
    )


def _bootstrap(store: DuckDBStore) -> None:
    payload = {
        "account": {
            "account_id": PAPER,
            "starting_cash": "100000",
            "cash_available": "100000",
            "cash_reserved": "10000",
            "total_equity": "100000",
            "risk_budget": "2000",
            "used_risk_budget": "0",
            "snapshot_at": "2026-10-15T15:30:00+08:00",
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [],
    }
    PortfolioRepository(store).save(
        import_account_snapshot(payload, calendar=_calendar())
    )


def _insert_bars(
    store: DuckDBStore,
    *,
    trade_date: str,
    open_: str,
    close: str,
    ingested_at: str,
) -> None:
    store.connection.execute(
        """
        INSERT INTO daily_bars (thscode, trade_date, open, high, low, close,
                                volume, turnover, source, adjust, timestamp,
                                ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, 1, 1, 'hithink', 'forward', 0, ?)
        """,
        [
            SYMBOL,
            date.fromisoformat(trade_date),
            float(open_),
            float(close),
            float(close),
            float(close),
            datetime.fromisoformat(ingested_at),
        ],
    )


def _pending_plan(
    symbol: str = SYMBOL, *, size: int = 450, invalidation: float = 27.14
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "plan": {
            "action_type": "open",
            "order_side": "buy",
            "executable": False,
            "size": size,
            "entry_band": [28.813, 29.25],
            "invalidation": invalidation,
            "trigger_price": 29.0,
            "sellable_quantity": 0,
            "reason_codes": ["execution_plan_pending"],
        },
    }


def _budget(symbol: str, quantity: int) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "status": "proposed",
        "proposed_quantity": quantity,
        "reason_codes": [],
    }


def _candidate(symbol: str, report_id: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "candidate_id": f"{symbol}:{report_id}:demo",
        "role": "trading",
        "strategy_id": "range_pullback",
    }


def _report(report_id: str, *plans: dict[str, Any]) -> dict[str, Any]:
    symbols = [plan["symbol"] for plan in plans]
    return {
        "report_id": report_id,
        "execution_plans": list(plans),
        "strategy_candidates": [_candidate(symbol, report_id) for symbol in symbols],
        "account_constraints": {
            "budget_decisions": [_budget(symbol, 450) for symbol in symbols],
            "cash_available": "100000",
            "cash_reserved": "10000",
            "risk_budget": "2000",
            "positions": [],
        },
    }


def _load_profiles(store: DuckDBStore) -> dict[str, dict[str, str]]:
    """Same read the tool layer does (tools/paper_round._load_position_profiles)."""
    table = store.connection.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'position_profiles'"
    ).fetchone()
    if not (table and table[0] == 1):
        return {}
    rows = store.connection.execute(
        """SELECT symbol, thesis_id, planned_invalidation,
                  last_action, last_action_date
           FROM position_profiles WHERE account_id = ?""",
        [PAPER],
    ).fetchall()
    return {
        str(symbol): {
            "thesis_id": thesis_id,
            "planned_invalidation": invalidation,
            "last_action": last_action,
            "last_action_date": last_action_date,
        }
        for symbol, thesis_id, invalidation, last_action, last_action_date in rows
    }


def _run(store: DuckDBStore, *, carryover: list[Any] | None = None):
    return run_paper_round(
        store=store,
        calendar=_calendar(),
        trade_date=DAY,
        reports={},
        previous_close=None,
        policy=_policy(),
        max_positions=3,
        now=datetime(2026, 10, 20, 17, 45, tzinfo=BEIJING),
        position_profiles=_load_profiles(store),
        carryover=carryover or [],
    )


def test_carryover_pending_fills_at_its_own_close(tmp_path) -> None:
    """历史日 pending 补扫：按报告日收盘成交，而不是丢弃。"""

    with DuckDBStore(tmp_path / "db.duckdb") as store:  # type: ignore[arg-type]
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=HIST,
            open_=str(HIST_OPEN),
            close=str(HIST_CLOSE),
            ingested_at=f"{HIST}T15:36:00+08:00",
        )
        # Settlement marks held symbols at today's close; the round needs the
        # day's own bar for that (a real evening round always has it).
        _insert_bars(
            store,
            trade_date=DAY,
            open_="29.10",
            close="28.68",
            ingested_at=f"{DAY}T15:36:00+08:00",
        )
        carryover = [(HIST, "intraday", _report(f"{HIST}-intraday-x", _pending_plan()))]

        result = _run(store, carryover=carryover)

    assert len(result.order_batches) == 1
    batch = result.order_batches[0]
    assert batch.orders and batch.orders[0].trade_date == HIST
    fills = [fill for fb in result.fill_batches for fill in fb.fills]
    assert len(fills) == 1
    # BudgetPolicy caliber: the buy price carries the 0.1% slippage on top of
    # the bar's close -- 28.79 * 1.001, kept at full decimal precision.
    assert fills[0].price == HIST_CLOSE * Decimal("1.001")
    assert fills[0].trade_date == HIST
    assert result.reconciliation.counts["executed"] == 1
    assert result.reconciliation.counts["violations"] == 0


def test_carryover_replay_is_refused_not_doubled(tmp_path) -> None:
    """同一份 pending 报告补扫两次：第二次 already_filled，成交不翻倍。"""

    carryover = [(HIST, "intraday", _report(f"{HIST}-intraday-x", _pending_plan()))]
    with DuckDBStore(tmp_path / "db.duckdb") as store:  # type: ignore[arg-type]
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=HIST,
            open_=str(HIST_OPEN),
            close=str(HIST_CLOSE),
            ingested_at=f"{HIST}T15:36:00+08:00",
        )
        _insert_bars(
            store,
            trade_date=DAY,
            open_="29.10",
            close="28.68",
            ingested_at=f"{DAY}T15:36:00+08:00",
        )

        first = _run(store, carryover=carryover)
        # Between the two rounds the heartbeat chain would record the
        # position's profile (settlement refuses a held symbol with no stated
        # stop).  The second round is a replay: the fill is already absorbed,
        # the held position just gets marked and risk-checked.
        record_profile(
            store.connection,
            account_id=PAPER,
            symbol=SYMBOL,
            planned_invalidation="27.14",
            last_action="open",
            last_action_date=HIST,
        )
        second = _run(store, carryover=carryover)

    first_fills = [fill for fb in first.fill_batches for fill in fb.fills]
    second_fills = [fill for fb in second.fill_batches for fill in fb.fills]
    assert len(first_fills) == 1
    assert second_fills == []
    assert any(
        r.reason_code == "already_filled"
        for fb in second.fill_batches
        for r in fb.rejections
    )


def test_carryover_without_fillable_plan_produces_no_batch(tmp_path) -> None:
    """blocked（非 pending）的历史报告不进补扫批次——它不是可执行意图。"""

    blocked_plan = dict(_pending_plan())
    blocked_plan["plan"] = dict(
        blocked_plan["plan"], reason_codes=["acceleration_risk_suspected"]
    )
    with DuckDBStore(tmp_path / "db.duckdb") as store:  # type: ignore[arg-type]
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=HIST,
            open_=str(HIST_OPEN),
            close=str(HIST_CLOSE),
            ingested_at=f"{HIST}T15:36:00+08:00",
        )
        _insert_bars(
            store,
            trade_date=DAY,
            open_="29.10",
            close="28.68",
            ingested_at=f"{DAY}T15:36:00+08:00",
        )
        result = _run(
            store,
            carryover=[(HIST, "intraday", _report(f"{HIST}-intraday-x", blocked_plan))],
        )

    # The round layer projects what it is given: a blocked plan becomes a
    # recorded rejection, not an order.  (Filtering blocked reports out of
    # carryover collection is the tool layer's job.)
    assert result.order_batches
    assert all(not batch.orders for batch in result.order_batches)
    assert any(
        r.reason_code == "plan_not_executable"
        for batch in result.order_batches
        for r in batch.rejections
    )
    assert result.fill_batches == ()


def test_carryover_missing_bar_is_refused_not_invented(tmp_path) -> None:
    """历史日收盘 bar 缺失 → session_bar_missing，fail-closed 不猜价格。"""

    carryover = [(HIST, "intraday", _report(f"{HIST}-intraday-x", _pending_plan()))]
    with DuckDBStore(tmp_path / "db.duckdb") as store:  # type: ignore[arg-type]
        _bootstrap(store)
        result = _run(store, carryover=carryover)

    assert result.order_batches  # the plan was offered for execution
    assert result.fill_batches
    rejections = [r for fb in result.fill_batches for r in fb.rejections]
    assert any(r.reason_code == "session_bar_missing" for r in rejections)
    assert all(not fb.fills for fb in result.fill_batches)
