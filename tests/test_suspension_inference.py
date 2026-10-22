"""从行情缺口推断停牌 —— 以及它必须停在的地方。

数据源只给得到当前和近期的停牌，历史停牌（已复牌的）一条都没有。所以要从
本地行情缺口补：市场在交易、而这只股票没有 bar，那它多半停牌了。

但"没有 bar"也可能是**根本没去抓**。所以推断必须只发生在标的**自己被跟踪的
那段时间内** —— 否则一只三年前才加进来的股票，会被判成停牌三年。这正是这组
测试最要紧的一条。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from panfeng.portfolio.suspension import (
    SOURCE_INFERRED,
    SOURCE_REPORTED,
    SuspensionCalendar,
    SuspensionWindow,
)
from panfeng.storage.duckdb_store import (
    DuckDBStore,
    infer_suspension_windows,
    load_suspension_calendar,
)


# 市场交易日：两个周末把 09-14/15 和 09-18 之后的段隔开，
# 用来证明缺口分组按的是交易日序号，不是日历连续。
MARKET_DAYS = (
    "2026-09-14",
    "2026-09-15",
    "2026-09-16",
    "2026-09-17",
    "2026-09-18",
)


def database(tmp_path: Path, *, bars: dict[str, tuple[str, ...]]) -> DuckDBStore:
    """A store whose daily_bars are exactly the sessions listed per symbol."""
    store = DuckDBStore(tmp_path / "panfeng.duckdb")
    store.initialize()
    for symbol, days in bars.items():
        for trade_date in days:
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    symbol,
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
    return store


def event(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "symbol": "600000.SH",
        "start_date": "2026-09-16",
        "end_date": "2026-09-16",
        "duration_kind": "连续停牌",
        "reason": "刊登重要公告",
        "source": "akshare:stock_tfp_em",
        "observed_at": "2026-09-16T00:30:00+00:00",
    }
    payload.update(overrides)
    return payload


def test_a_gap_inside_the_tracked_span_becomes_a_window(tmp_path: Path):
    """600000 在 09-14~09-18 都被跟踪，却缺了 09-15 和 09-16 —— 判为停牌。"""
    store = database(
        tmp_path,
        bars={
            "600000.SH": ("2026-09-14", "2026-09-17", "2026-09-18"),
            "600183.SH": MARKET_DAYS,
        },
    )

    windows = infer_suspension_windows(store.connection)

    assert len(windows) == 1
    assert windows[0].symbol == "600000.SH"
    assert windows[0].start_date == date(2026, 9, 15)
    assert windows[0].end_date == date(2026, 9, 16)
    assert windows[0].source_kind == SOURCE_INFERRED
    assert windows[0].is_inferred is True


def test_gaps_outside_the_tracked_span_are_ignored(tmp_path: Path):
    """这条最关键：600183 的 bar 从 09-16 才开始，不能判它 09-14/15 停牌。

    真实库里 300499 / 600489 / 301018 就是这种情况：bar 只有 2025-08-11 起的
    一段。若按市场日历全期推断，它们会被判成停牌 873 天。
    """
    store = database(
        tmp_path,
        bars={
            "600000.SH": MARKET_DAYS,
            "600183.SH": ("2026-09-16", "2026-09-17", "2026-09-18"),
        },
    )

    assert infer_suspension_windows(store.connection) == ()


def test_consecutive_gaps_collapse_into_one_window(tmp_path: Path):
    store = database(
        tmp_path,
        bars={
            "600000.SH": ("2026-09-14", "2026-09-18"),
            "600183.SH": MARKET_DAYS,
        },
    )

    windows = infer_suspension_windows(store.connection)

    assert len(windows) == 1
    assert windows[0].start_date == date(2026, 9, 15)
    assert windows[0].end_date == date(2026, 9, 17)


def test_two_separate_gaps_stay_two_windows(tmp_path: Path):
    store = database(
        tmp_path,
        bars={
            "600000.SH": ("2026-09-14", "2026-09-16", "2026-09-18"),
            "600183.SH": MARKET_DAYS,
        },
    )

    windows = infer_suspension_windows(store.connection)

    assert [(w.start_date, w.end_date) for w in windows] == [
        (date(2026, 9, 15), date(2026, 9, 15)),
        (date(2026, 9, 17), date(2026, 9, 17)),
    ]


def test_a_reported_window_wins_over_an_inferred_one(tmp_path: Path):
    """同一天既有数据源记录又有推断时，只留数据源那条。"""
    store = database(
        tmp_path,
        bars={
            "600000.SH": ("2026-09-14", "2026-09-17", "2026-09-18"),
            "600183.SH": MARKET_DAYS,
        },
    )
    store.upsert_suspension_events(
        [event(start_date="2026-09-15", end_date="2026-09-16")]
    )

    calendar = load_suspension_calendar(store.connection)
    starts = [(w.symbol, w.start_date, w.source_kind) for w in calendar.windows]

    assert starts == [("600000.SH", date(2026, 9, 15), SOURCE_REPORTED)]


def test_inference_can_be_switched_off(tmp_path: Path):
    store = database(
        tmp_path,
        bars={
            "600000.SH": ("2026-09-14", "2026-09-17", "2026-09-18"),
            "600183.SH": MARKET_DAYS,
        },
    )

    assert (
        load_suspension_calendar(store.connection, infer_from_bars=False).windows == ()
    )


def test_inferred_windows_keep_the_symbol_locked(tmp_path: Path):
    """推断出来的窗口一样能挡住解锁 —— 这才是做推断的目的。"""
    store = database(
        tmp_path,
        bars={
            "600000.SH": ("2026-09-14", "2026-09-17", "2026-09-18"),
            "600183.SH": MARKET_DAYS,
        },
    )
    calendar = load_suspension_calendar(store.connection)

    assert calendar.is_suspended("600000.SH", date(2026, 9, 16)) is True
    assert calendar.is_suspended("600000.SH", date(2026, 9, 17)) is False
    assert calendar.is_suspended("600183.SH", date(2026, 9, 16)) is False


def test_the_source_kind_is_rejected_when_unknown():
    import pytest

    with pytest.raises(ValueError, match="source_kind"):
        SuspensionWindow(
            symbol="600000.SH",
            start_date=date(2026, 9, 15),
            source_kind="guessed",
        )


def test_a_reported_window_is_not_marked_inferred():
    window = SuspensionWindow(symbol="600000.SH", start_date=date(2026, 9, 15))

    assert window.source_kind == SOURCE_REPORTED
    assert window.is_inferred is False
    assert SuspensionCalendar(windows=(window,)).windows == (window,)
