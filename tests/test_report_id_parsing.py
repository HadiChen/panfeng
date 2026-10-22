from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from panfeng.reports.artifacts import (
    REPORT_SESSIONS,
    REPORT_SESSION_ORDER,
    make_report_id,
    parse_report_id,
)

NOW = datetime(2026, 9, 14, 9, 50, 36, 399958, tzinfo=timezone.utc)


def test_parse_report_id_round_trips_make_report_id():
    report_id = make_report_id(date(2026, 9, 14), "close", NOW)

    identity = parse_report_id(report_id)

    assert identity is not None
    assert identity.trade_date == date(2026, 9, 14)
    assert identity.session == "close"
    assert identity.generated_at == NOW
    assert identity.generated_at.tzinfo is not None


def test_parse_report_id_returns_none_for_non_canonical_names():
    """手工验证目录、遗留命名都不能被解析成规范身份，因此不参与先后判定。"""
    for value in (
        "2026-09-14-intraday-batch4-validation-v4",
        "decision-2026-09-04-close",
        "2026-09-14-close",
        "",
        None,
        20260914,
    ):
        assert parse_report_id(value) is None


def test_parse_report_id_returns_none_for_impossible_calendar_date():
    """正则只校验数字位数，日历上不存在的日期必须被拒绝而不是猜。"""
    assert parse_report_id("2026-02-31-close-20260231T000000000000Z") is None


def test_session_order_covers_every_session():
    """新增时段时必须同时给出顺序，否则 `latest` 的并列裁决会缺项。"""
    assert set(REPORT_SESSION_ORDER) == REPORT_SESSIONS
    assert sorted(REPORT_SESSION_ORDER.values()) == list(range(len(REPORT_SESSIONS)))


@pytest.mark.parametrize("session", sorted(REPORT_SESSIONS))
def test_parse_report_id_accepts_every_session(session):
    report_id = make_report_id(date(2026, 9, 14), session, NOW)

    identity = parse_report_id(report_id)

    assert identity is not None
    assert identity.session == session
