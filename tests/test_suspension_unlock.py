"""停牌期间不得仅因市场交易日推进，就把锁定批次当作可卖。

TODO 第 300 行：标的停牌时不得仅因市场交易日推进而把锁定批次转为可卖。

``LotLedger._available_on`` 原先只看市场日历 —— 取晚于买入日的第一个交易日
—— 完全不看标的当天能不能交易。于是买入次日该标的若是停牌，批次照样被标成
"可卖"，而它根本卖不出去。

停牌数据按区间表达：``SuspensionWindow`` 覆盖 ``[start_date, end_date]``；
``end_date`` 为 None 表示「截至观测仍未复牌」，是开放区间。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.portfolio.suspension import SuspensionCalendar, SuspensionWindow


SYMBOL = "600000.SH"
OTHER = "000001.SZ"


def calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-14": ("close",),
            "2026-09-15": ("close",),
            "2026-09-16": ("close",),
            "2026-09-17": ("close",),
            "2026-09-18": ("close",),
        }
    )


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


def transaction(**overrides: Any) -> PortfolioTransaction:
    payload: dict[str, Any] = {
        "transaction_id": "tx-suspension-buy",
        "symbol": SYMBOL,
        "side": "buy",
        "quantity": 100,
        "price": Decimal("10"),
        "executed_at": at("2026-09-14T10:00:00+08:00"),
        "role": "trading_position",
        "strategy_id": "ma_pullback_confirm",
        "reconciliation_source": "broker_statement",
    }
    payload.update(overrides)
    return PortfolioTransaction(**payload)


def available_on(ledger: LotLedger, symbol: str = SYMBOL) -> date | None:
    snapshot = ledger.snapshot_at(at("2026-09-14T15:00:00+08:00"))
    position = snapshot.position(symbol)
    assert position is not None
    return position.lots[0].available_on


def window(symbol: str, start: str, end: str | None) -> SuspensionWindow:
    return SuspensionWindow(
        symbol=symbol,
        start_date=date.fromisoformat(start),
        end_date=date.fromisoformat(end) if end else None,
    )


def test_a_suspension_pushes_the_unlock_date_past_the_resumption():
    """买入次日停牌两天：解锁日必须是复牌后的第一个交易日，不是买入次日。"""
    ledger = LotLedger(
        starting_cash=Decimal("20000"),
        calendar=calendar(),
        suspensions=SuspensionCalendar(
            windows=(window(SYMBOL, "2026-09-15", "2026-09-16"),)
        ),
    )
    ledger.record(transaction())

    assert available_on(ledger) == date(2026, 9, 17)


def test_an_open_ended_suspension_never_unlocks():
    """没有复牌信息就宁可永不解锁 —— 猜一个复牌日就是把卖不出去说成可卖。"""
    ledger = LotLedger(
        starting_cash=Decimal("20000"),
        calendar=calendar(),
        suspensions=SuspensionCalendar(windows=(window(SYMBOL, "2026-09-15", None),)),
    )
    ledger.record(transaction())

    assert available_on(ledger) == date.max


def test_a_suspension_that_ends_before_the_buy_does_not_matter():
    """复牌早于买入日的窗口与本次解锁无关。"""
    ledger = LotLedger(
        starting_cash=Decimal("20000"),
        calendar=calendar(),
        suspensions=SuspensionCalendar(
            windows=(window(SYMBOL, "2026-09-01", "2026-09-10"),)
        ),
    )
    ledger.record(transaction())

    assert available_on(ledger) == date(2026, 9, 15)


def test_the_window_is_per_symbol():
    """别的标的停牌不能冻结本标的的解锁。"""
    ledger = LotLedger(
        starting_cash=Decimal("20000"),
        calendar=calendar(),
        suspensions=SuspensionCalendar(windows=(window(OTHER, "2026-09-15", None),)),
    )
    ledger.record(transaction())

    assert available_on(ledger) == date(2026, 9, 15)


def test_without_a_suspension_calendar_the_market_calendar_still_decides():
    """没有停牌信息时保持原行为：只按市场日历推进。"""
    ledger = LotLedger(starting_cash=Decimal("20000"), calendar=calendar())
    ledger.record(transaction())

    assert available_on(ledger) == date(2026, 9, 15)


def test_a_boundary_day_counts_as_suspended():
    """窗口两端都算停牌（闭区间），复牌当日才能交易。"""
    day = date(2026, 9, 15)
    single = SuspensionCalendar(windows=(window(SYMBOL, "2026-09-15", "2026-09-15"),))

    assert single.is_suspended(SYMBOL, day) is True
    assert single.is_suspended(SYMBOL, date(2026, 9, 14)) is False
    assert single.is_suspended(SYMBOL, date(2026, 9, 16)) is False
