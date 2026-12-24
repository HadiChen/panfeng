from __future__ import annotations

from decimal import Decimal

from panfeng.portfolio.regime_gate import (
    REGIME_POSITION_CAP,
    apply_regime_cap,
    apply_regime_cap_to_candidate,
    regime_position_cap,
)


def test_caps_are_tightening_only():
    # trend 不放大（系数=1），range/weak 只收紧，绝不代表加仓许可
    assert REGIME_POSITION_CAP["trend"] == Decimal("1")
    assert REGIME_POSITION_CAP["range"] <= Decimal("0.5")
    assert REGIME_POSITION_CAP["weak"] == Decimal("0")
    for value in REGIME_POSITION_CAP.values():
        assert Decimal("0") <= value <= Decimal("1")


def test_missing_or_unknown_regime_fails_closed_to_zero():
    # 缺证据 / 未知档一律 0（不新增敞口），绝不默认 trend
    for bad in (None, "", "unavailable", "unknown", "RANGE", "sideways"):
        assert regime_position_cap(bad) == Decimal("0")


def test_apply_regime_cap_only_shrinks():
    assert apply_regime_cap(Decimal("100"), "trend") == Decimal("100")
    assert apply_regime_cap(Decimal("100"), "range") <= Decimal("50")
    assert apply_regime_cap(Decimal("100"), "weak") == Decimal("0")
    assert apply_regime_cap(Decimal("100"), None) == Decimal("0")


def test_apply_regime_cap_never_increases():
    for regime in ("trend", "range", "weak", None, "junk"):
        assert apply_regime_cap(Decimal("37"), regime) <= Decimal("37")


def test_zero_quantity_stays_zero():
    for regime in ("trend", "range", "weak", None):
        assert apply_regime_cap(Decimal("0"), regime) == Decimal("0")


def test_cap_is_decimal_exact():
    # 不用 float，避免仓位份额出现二进制浮点误差
    result = apply_regime_cap(Decimal("3"), "range")
    assert isinstance(result, Decimal)
    assert result == Decimal("3") * REGIME_POSITION_CAP["range"]


def test_apply_to_candidate_tightens_desired_quantity_only():
    """编排层接入：只收紧 desired_quantity，不产动作、不改其他字段。"""
    candidate = {
        "code": "600519.SH",
        "market_regime": "range",
        "desired_quantity": 1000,
        "classification": "confirmed_entry",
    }
    apply_regime_cap_to_candidate(candidate)
    assert candidate["desired_quantity"] == 500
    assert candidate["code"] == "600519.SH"
    assert candidate["classification"] == "confirmed_entry"
    assert "action_type" not in candidate
    assert candidate["regime_position_scale"] == "range_half"


def test_apply_to_candidate_weak_zeros_new_exposure():
    candidate = {"desired_quantity": 1000, "market_regime": "weak"}
    apply_regime_cap_to_candidate(candidate)
    assert candidate["desired_quantity"] == 0


def test_apply_to_candidate_missing_regime_fails_closed():
    candidate = {"desired_quantity": 1000}
    apply_regime_cap_to_candidate(candidate)
    assert candidate["desired_quantity"] == 0


def test_apply_to_candidate_never_touches_existing_position_actions():
    """减仓/平仓动作不受大盘闸影响——闸只约束新增敞口。"""
    candidate = {
        "desired_quantity": 1000,
        "market_regime": "weak",
        "position_role": "existing",
    }
    apply_regime_cap_to_candidate(candidate, new_exposure_only=True)
    assert candidate["desired_quantity"] == 1000  # 已有仓位的减仓不动
