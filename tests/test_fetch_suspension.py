"""抓取脚本的解析层：交易所映射和窗口字段。

最容易出错的是代码映射。``normalize_thscode`` 在拿不到后缀时会按数字前缀猜，
而北交所的 ``8xxxxx`` 会被猜成深圳 —— 那就凭空造出了一个不存在的 ticker。
所以映射只认「所属市场」字段，认不出来的一律跳过并计数。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from tools.fetch_suspension import resolve_thscode, suspension_events


OBSERVED_AT = datetime(2026, 9, 20, 8, tzinfo=timezone.utc)


def row(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "代码": "600000",
        "名称": "浦发银行",
        "停牌时间": "2026-09-15",
        "停牌截止时间": pd.NaT,
        "停牌期限": "连续停牌",
        "停牌原因": "刊登重要公告",
        "所属市场": "上交所主板",
        "预计复牌时间": pd.NaT,
    }
    payload.update(overrides)
    return payload


def frame(*rows: dict[str, object]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def test_shanghai_and_shenzhen_codes_resolve():
    assert resolve_thscode("600000", "上交所主板") == "600000.SH"
    assert resolve_thscode("300585", "深交所创业板") == "300585.SZ"
    assert resolve_thscode("000016", "深交所主板") == "000016.SZ"


def test_beijing_codes_are_skipped_rather_than_guessed():
    """830799 是北交所；按数字前缀猜会得到 830799.SZ，一个不存在的 ticker。"""
    assert resolve_thscode("830799", "北交所") is None
    assert resolve_thscode("430047", "北交所") is None


def test_unusable_codes_are_skipped():
    assert resolve_thscode("", "上交所主板") is None
    assert resolve_thscode("60000", "上交所主板") is None
    assert resolve_thscode("600000", "") is None


def test_a_window_keeps_its_explicit_start_and_end():
    events, skipped = suspension_events(
        frame(row(停牌时间="2026-09-15", 停牌截止时间="2026-09-18")),
        observed_at=OBSERVED_AT,
    )

    assert skipped == 0
    assert len(events) == 1
    event = events[0]
    assert event["symbol"] == "600000.SH"
    assert event["start_date"] == "2026-09-15"
    assert event["end_date"] == "2026-09-18"
    assert event["duration_kind"] == "连续停牌"
    assert event["observed_at"] == OBSERVED_AT


def test_a_missing_end_date_means_an_open_window():
    events, _ = suspension_events(
        frame(row(停牌截止时间=pd.NaT)), observed_at=OBSERVED_AT
    )

    assert events[0]["end_date"] is None


def test_an_expected_resume_date_is_recorded_but_not_a_boundary():
    events, _ = suspension_events(
        frame(row(停牌截止时间=pd.NaT, 预计复牌时间="2026-09-21")),
        observed_at=OBSERVED_AT,
    )

    assert events[0]["expected_resume_date"] == "2026-09-21"
    assert events[0]["end_date"] is None


def test_skipped_rows_are_counted_not_silently_dropped():
    events, skipped = suspension_events(
        frame(row(), row(代码="830799", 所属市场="北交所"), row(停牌时间=None)),
        observed_at=OBSERVED_AT,
    )

    assert len(events) == 1
    assert skipped == 2
