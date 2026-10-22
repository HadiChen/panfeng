"""停牌窗口的持久化语义。

复牌是单向的：窗口可以由后续观测**闭合**（``end_date`` 从 NULL 变成具体日期），
但绝不能被重新打开。一条回退成"仍停牌"的记录会悄悄把已经解锁的批次重新锁
上，而且没有任何迹象 —— 账本只会安静地少一批可卖数量。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from panfeng.storage.duckdb_store import DuckDBStore


SYMBOL = "600460.SH"


def store(tmp_path) -> DuckDBStore:
    database = DuckDBStore(tmp_path / "db.duckdb")
    database.initialize()
    return database


def at(hour: int) -> datetime:
    return datetime(2026, 9, 15, hour, tzinfo=timezone.utc)


def event(**overrides) -> dict[str, object]:
    payload: dict[str, object] = {
        "symbol": SYMBOL,
        "start_date": "2026-09-15",
        "end_date": None,
        "expected_resume_date": None,
        "duration_kind": "连续停牌",
        "reason": "刊登重要公告",
        "source": "akshare:stock_tfp_em",
        "observed_at": at(8),
    }
    payload.update(overrides)
    return payload


def test_windows_round_trip(tmp_path):
    database = store(tmp_path)

    assert database.upsert_suspension_events([event()]) == 1
    calendar = database.load_suspension_calendar()

    assert calendar.is_suspended(SYMBOL, date(2026, 9, 15)) is True
    assert calendar.is_suspended(SYMBOL, date(2026, 9, 30)) is True


def test_a_later_observation_closes_an_open_window(tmp_path):
    database = store(tmp_path)
    database.upsert_suspension_events([event()])

    database.upsert_suspension_events(
        [
            event(
                end_date="2026-09-18",
                expected_resume_date="2026-09-19",
                observed_at=at(9),
            )
        ]
    )
    calendar = database.load_suspension_calendar()

    assert calendar.is_suspended(SYMBOL, date(2026, 9, 18)) is True
    assert calendar.is_suspended(SYMBOL, date(2026, 9, 19)) is False


def test_a_closed_window_is_never_reopened(tmp_path):
    """后到的观测即使说"未复牌"，也不能把已闭合的窗口重新打开。"""
    database = store(tmp_path)
    database.upsert_suspension_events([event(end_date="2026-09-18")])

    database.upsert_suspension_events([event(end_date=None, observed_at=at(10))])
    calendar = database.load_suspension_calendar()

    assert calendar.is_suspended(SYMBOL, date(2026, 9, 19)) is False


def test_repeating_the_same_observation_is_idempotent(tmp_path):
    database = store(tmp_path)

    database.upsert_suspension_events([event(), event()])
    calendar = database.load_suspension_calendar()

    assert len(calendar.windows_for(SYMBOL)) == 1


def test_an_empty_batch_writes_nothing(tmp_path):
    database = store(tmp_path)

    assert database.upsert_suspension_events([]) == 0
    assert database.load_suspension_calendar().windows == ()


def test_a_window_that_ends_before_it_starts_is_rejected(tmp_path):
    database = store(tmp_path)

    with pytest.raises(ValueError, match="ends before it starts"):
        database.upsert_suspension_events([event(end_date="2026-09-01")])


def test_a_missing_symbol_is_rejected(tmp_path):
    database = store(tmp_path)
    incomplete = event()
    del incomplete["symbol"]

    with pytest.raises(ValueError):
        database.upsert_suspension_events([incomplete])


def test_a_naive_observation_time_is_rejected(tmp_path):
    database = store(tmp_path)

    with pytest.raises(ValueError):
        database.upsert_suspension_events([event(observed_at=datetime(2026, 9, 15, 8))])
