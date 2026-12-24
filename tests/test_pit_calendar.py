from __future__ import annotations

from datetime import date

import pytest

from panfeng.factors.pit_calendar import (
    PIT_SOURCE,
    disclosure_date,
    is_restated_visible,
    parse_report_period,
)


def test_parse_report_period():
    assert parse_report_period("2023-4") == (2023, 4)
    assert parse_report_period("2024-2") == (2024, 2)
    with pytest.raises(ValueError):
        parse_report_period("2023")
    with pytest.raises(ValueError):
        parse_report_period("2023-5")


def test_disclosure_date_annual():
    # 年报最晚 4-30 次年
    assert disclosure_date("2023-4") == date(2024, 4, 30)


def test_disclosure_date_q1():
    assert disclosure_date("2024-1") == date(2024, 4, 30)


def test_disclosure_date_interim():
    assert disclosure_date("2024-2") == date(2024, 8, 31)


def test_disclosure_date_q3():
    assert disclosure_date("2024-3") == date(2024, 10, 31)


def test_visible_only_on_or_after_legal_disclosure():
    # 披露日前不可见，披露日当天可见（保守无前视）
    assert is_restated_visible("2023-4", date(2024, 4, 29)) is False
    assert is_restated_visible("2023-4", date(2024, 4, 30)) is True
    assert is_restated_visible("2023-4", date(2025, 1, 1)) is True


def test_future_period_never_visible_early():
    assert is_restated_visible("2025-2", date(2025, 6, 1)) is False
    assert is_restated_visible("2025-2", date(2025, 9, 1)) is True


def test_pit_source_marker():
    assert PIT_SOURCE == "hithink_pit_restated"
    assert PIT_SOURCE != "hithink"
