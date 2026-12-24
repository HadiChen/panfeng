"""候选定仓：按每股风险，而不是按上限。

``desired_quantity`` 是"想要多少股"，得由风险决定。拿 ``symbol_cap`` 去算等于
每次都顶格要，预算层就只剩走形式了。

两条刻意不定的情况：没有失效位、没有风险预算。两者都意味着"没有每股风险可以
除"，此时宁可不定，让下游照旧拒绝 —— 也不能凭空造一个数字。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from panfeng.automation.v2_pipeline import _size_candidate


def _candidate(
    price: float = 10.0, invalidation: float | None = 9.0
) -> dict[str, object]:
    payload: dict[str, object] = {"current_price": price}
    if invalidation is not None:
        payload["invalidation_price"] = invalidation
    return payload


def test_a_candidate_is_sized_by_per_share_risk():
    """每股风险 1 元、风险预算 1000 → 1000 股。"""
    candidate = _candidate()
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("50000")
    )

    assert candidate["desired_quantity"] == 1000


def test_the_lot_is_rounded_to_a_round_lot():
    """每股风险 0.7 元、预算 1000 → 1428 股 → 取整到 1400 股（止损距离 7%≤10%）。"""
    candidate = _candidate(price=10.0, invalidation=9.3)
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("50000")
    )

    assert candidate["desired_quantity"] == 1400


def test_a_further_invalidation_means_a_smaller_lot():
    """失效位越远，每股风险越大，仓位越小 —— 这正是按风险定仓的意义。"""
    near = _candidate(price=10.0, invalidation=9.2)
    far = _candidate(price=10.0, invalidation=9.0)
    for item in (near, far):
        _size_candidate(
            item, risk_budget=Decimal("1000"), available_cash=Decimal("50000")
        )

    assert near["desired_quantity"] == 1200
    assert far["desired_quantity"] == 1000


def test_stop_distance_beyond_ten_percent_rejects_sizing():
    """2026-12-25 止损上限：结构止损距离超过成本 10% 的候选不定仓、直接拒绝。"""
    candidate = _candidate(price=10.0, invalidation=8.8)
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("50000")
    )

    assert "desired_quantity" not in candidate
    assert candidate["stop_distance_rejected"] is True
    assert candidate["stop_distance_ratio"] == pytest.approx(0.12)
    assert candidate["risk_sizing_rejection"] == "stop_distance_exceeds_limit"


def test_cash_caps_the_size():
    """风险允许 1000 股（10000 元），但只有 5000 现金 → 500 股。"""
    candidate = _candidate()
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("5000")
    )

    assert candidate["desired_quantity"] == 500


def test_no_invalidation_price_means_nothing_is_sized():
    candidate = _candidate(invalidation=None)
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("50000")
    )

    assert "desired_quantity" not in candidate


def test_no_risk_budget_means_nothing_is_sized():
    candidate = _candidate()
    _size_candidate(candidate, risk_budget=None, available_cash=Decimal("50000"))

    assert "desired_quantity" not in candidate


def test_a_zero_risk_budget_means_nothing_is_sized():
    candidate = _candidate()
    _size_candidate(
        candidate, risk_budget=Decimal("0"), available_cash=Decimal("50000")
    )

    assert "desired_quantity" not in candidate


def test_less_than_one_round_lot_is_not_sized():
    """风险预算 10 → 10 股，不足一手就不写，免得下游拿去成交。"""
    candidate = _candidate()
    _size_candidate(
        candidate, risk_budget=Decimal("10"), available_cash=Decimal("50000")
    )

    assert "desired_quantity" not in candidate


def test_a_missing_price_means_nothing_is_sized():
    candidate: dict[str, object] = {"invalidation_price": 9.0}
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("50000")
    )

    assert "desired_quantity" not in candidate
