from __future__ import annotations

from datetime import date, datetime

import pytest

from panfeng.data.time_context import (
    TimeContext,
    TradingCalendar,
    filter_point_in_time_rows,
)


def _calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-02": ("preopen", "intraday", "close"),
            "2026-09-03": ("preopen", "intraday", "close"),
        }
    )


def test_time_context_requires_timezone_aware_inputs():
    with pytest.raises(ValueError, match="timezone-aware"):
        TimeContext(
            trade_date=date(2026, 9, 3),
            session="close",
            as_of=datetime(2026, 9, 3, 15, 1),
            checked_at=datetime(2026, 9, 3, 15, 5),
            calendar=_calendar(),
        )


def test_time_context_rejects_missing_trading_calendar_session():
    with pytest.raises(ValueError, match="missing trading calendar session"):
        TimeContext(
            trade_date=date(2026, 9, 3),
            session="intraday",
            as_of=datetime.fromisoformat("2026-09-03T10:30:00+08:00"),
            checked_at=datetime.fromisoformat("2026-09-03T10:35:00+08:00"),
            calendar=TradingCalendar(
                {"2026-09-02": ("close",), "2026-09-03": ("close",)}
            ),
        )


def test_point_in_time_filter_blocks_future_rows_and_same_day_lookahead():
    context = TimeContext(
        trade_date=date(2026, 9, 3),
        session="intraday",
        as_of=datetime.fromisoformat("2026-09-03T10:30:00+08:00"),
        checked_at=datetime.fromisoformat("2026-09-03T10:35:00+08:00"),
        calendar=_calendar(),
    )

    rows = [
        {
            "thscode": "002185.SZ",
            "data_date": "2026-09-02",
            "checked_at": datetime.fromisoformat("2026-09-03T10:20:00+08:00"),
        },
        {
            "thscode": "002185.SZ",
            "data_date": "2026-09-03",
            "checked_at": datetime.fromisoformat("2026-09-03T10:20:00+08:00"),
        },
        {
            "thscode": "002185.SZ",
            "data_date": "2026-09-02",
            "checked_at": datetime.fromisoformat("2026-09-03T10:45:00+08:00"),
        },
    ]

    filtered = filter_point_in_time_rows(rows, time_context=context)

    assert filtered == [rows[0]]


def test_close_session_allows_same_day_rows_after_close():
    context = TimeContext(
        trade_date=date(2026, 9, 3),
        session="close",
        as_of=datetime.fromisoformat("2026-09-03T15:05:00+08:00"),
        checked_at=datetime.fromisoformat("2026-09-03T15:08:00+08:00"),
        calendar=_calendar(),
    )

    rows = [
        {
            "thscode": "002185.SZ",
            "data_date": "2026-09-03",
            "checked_at": datetime.fromisoformat("2026-09-03T15:01:00+08:00"),
        }
    ]

    assert filter_point_in_time_rows(rows, time_context=context) == rows


def test_point_in_time_filter_uses_audit_cutoff_not_market_close_time():
    context = TimeContext(
        trade_date=date(2026, 9, 3),
        session="close",
        as_of=datetime.fromisoformat("2026-09-03T15:05:00+08:00"),
        checked_at=datetime.fromisoformat("2026-09-03T18:30:00+08:00"),
        calendar=_calendar(),
    )
    rows = [
        {
            "thscode": "002185.SZ",
            "data_date": "2026-09-03",
            "checked_at": datetime.fromisoformat("2026-09-03T18:00:00+08:00"),
        }
    ]

    assert filter_point_in_time_rows(rows, time_context=context) == rows


def test_intraday_expected_data_date_requires_a_previous_trading_day():
    context = TimeContext(
        trade_date=date(2026, 9, 3),
        session="intraday",
        as_of=datetime.fromisoformat("2026-09-03T10:30:00+08:00"),
        checked_at=datetime.fromisoformat("2026-09-03T10:35:00+08:00"),
        calendar=TradingCalendar({"2026-09-03": ("preopen", "intraday", "close")}),
    )

    with pytest.raises(ValueError, match="missing trading calendar session"):
        _ = context.expected_data_date
