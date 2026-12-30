"""恢复 v1 range_pullback 能力：震荡市回踩 MA5 的可测入场形态。

判据严格照搬 v1 `panfeng/strategies/rules.py` 的历史分支：
  market == "range" and low <= ma5 * 1.015 and ma5 <= close <= ma5 * 1.03
缺失任一字段 -> unknown（fail-closed），不猜测、不放宽。
本文件先用红灯钉死行为，再实现绿灯。
"""

from __future__ import annotations

import pytest

from panfeng.contracts import SetupType
from panfeng.strategies.setup_evaluator import (
    SETUP_SPECS,
    evaluate_setup,
    route_setup,
    structures_for_setup,
)


BASE = {
    "market_regime": "range",
    "sector_stage": "right_side_confirmed",
    "close": 26.88,
    "ma5": 26.64,
    "low": 26.52,
    "trigger_price": 26.88,
    "invalidation_price": 25.8,
    "evidence_refs": ["fact:test"],
}


def test_range_pullback_setup_type_exists():
    """红灯1：契约枚举必须纳入 range_pullback。"""
    assert SetupType.RANGE_PULLBACK.value == "range_pullback"


def test_range_pullback_routed_on_v1_price_rule():
    """红灯2：震荡市满足 v1 价格判据时，任意 stage 都覆盖路由到新 setup。"""
    hit = dict(BASE)
    row = route_setup("unknown", hit)
    assert row is SetupType.RANGE_PULLBACK
    # 即便 stage 判成别的形态，只要 v1 判据成立就覆盖
    assert route_setup("trend_extension", dict(BASE)) is SetupType.RANGE_PULLBACK


@pytest.mark.parametrize(
    "bad",
    [
        {"market_regime": "trend"},  # 非震荡市不走该出口
        {"market_regime": "weak"},  # 弱势市不走该出口
        {"close": 26.64 * 1.04},  # 收盘远离 MA5（>1.03）防延展
        {"low": 26.64 * 1.02},  # 最低价深破 MA5 容忍带（>1.015）
    ],
)
def test_range_pullback_not_routed_outside_v1_rule(bad):
    """红灯3：v1 判据之外不得路由，防止变相放宽。"""
    row = {**BASE, **bad}
    assert route_setup("unknown", row) is not SetupType.RANGE_PULLBACK


@pytest.mark.parametrize("missing", ["close", "ma5", "low"])
def test_range_pullback_missing_field_fail_closed(missing):
    """红灯4：缺任一必需字段 -> 不路由（fail-closed 不猜）。"""
    row = dict(BASE)
    row[missing] = None
    assert route_setup("unknown", row) is not SetupType.RANGE_PULLBACK


def test_range_pullback_signal_when_v1_rule_holds():
    """红灯5：判据成立且无 veto -> signal，可给出可执行入场。"""
    result = evaluate_setup(
        SetupType.RANGE_PULLBACK,
        dict(BASE),
        t1_context={"sellable_quantity": 0},
    )
    assert result.status == "signal", result.reason_codes
    assert result.has_signal


def test_range_pullback_no_market_tailwind_required():
    """红灯6：新 setup 不得要求只认 trend 的 market_tailwind（否则等于没恢复）。"""
    spec = SETUP_SPECS[SetupType.RANGE_PULLBACK]
    assert "market_tailwind" not in spec.required


def test_range_pullback_structures_declared():
    """红灯7：registry 的 applicability 覆盖所有能产出该 setup 的 stage。"""
    stages = structures_for_setup(SetupType.RANGE_PULLBACK)
    # 市场级覆盖不挑 stage，声明为全部已知 stage（unknown 是 fallback 非显式键）。
    assert "trend_extension" in stages
    assert "base_building" in stages
    assert "breakdown" in stages


def test_range_pullback_keeps_sector_retreat_veto():
    """板块退潮 veto 必须保留：恢复的是能力，不是降风控。"""
    row = {**BASE, "sector_stage": "retreat"}
    result = evaluate_setup(
        SetupType.RANGE_PULLBACK, row, t1_context={"sellable_quantity": 0}
    )
    assert result.status == "reject"
    assert "veto:sector_retreat" in result.reason_codes


def test_range_pullback_signal_when_sector_not_retreat():
    """板块处于合法放行阶段且判据成立时，必须能出 signal（能力真恢复）。"""
    for stage in ("right_side_confirmed", "repair_watch"):
        row = {**BASE, "sector_stage": stage}
        result = evaluate_setup(
            SetupType.RANGE_PULLBACK, row, t1_context={"sellable_quantity": 0}
        )
        assert result.status == "signal", (stage, result.reason_codes)


def test_range_pullback_rejects_pre_launch_and_fails_closed_when_missing():
    pre_launch = evaluate_setup(
        SetupType.RANGE_PULLBACK,
        {**BASE, "sector_stage": "pre_launch"},
        t1_context={"sellable_quantity": 0},
    )
    assert pre_launch.status == "reject"
    assert "condition_failed:sector_ready_for_range_pullback" in pre_launch.reason_codes

    for bad in ("unavailable", "unknown"):
        res = evaluate_setup(
            SetupType.RANGE_PULLBACK,
            {**BASE, "sector_stage": bad},
            t1_context={"sellable_quantity": 0},
        )
        assert res.status == "watch", bad
        assert "condition_unknown:sector_ready_for_range_pullback" in res.reason_codes

    omitted = {k: v for k, v in BASE.items() if k != "sector_stage"}
    missing = evaluate_setup(
        SetupType.RANGE_PULLBACK, omitted, t1_context={"sellable_quantity": 0}
    )
    assert missing.status == "watch"
    assert "condition_unknown:sector_ready_for_range_pullback" in missing.reason_codes


def test_range_pullback_vetoes_sector_overheated():
    row = {**BASE, "sector_stage": "acceleration_climax"}
    result = evaluate_setup(
        SetupType.RANGE_PULLBACK, row, t1_context={"sellable_quantity": 0}
    )
    assert result.status == "reject"
    assert "veto:sector_overheated" in result.reason_codes
