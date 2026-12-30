"""2026-11-05 口径修正：超延展（climax/no_chase）= 小仓试错，不再一票否决。

老大拍板，推翻 PT-1 的"禁追"一刀切：模拟盘的意义就是用小成本攒试错样本，
全拦掉等于永远 0 成交。新口径：

- v2 链：评估层全过（signal）、仅超延展（distance_ma20>=8 或 rsi14>=80 →
  compute_risk_levels 的 no_chase）的行，降级为追高试错仓（chase probe）：
  starter 1/3 风险 + 名义上限（10% 跌停打满 = 一个 risk_budget）+
  失效位收紧到 MA5×0.99（复用 levels.py 既有 0.99 下乘数口径）+
  进场带 (MA5, close]。其余 gate（VWAP/板块同步/市场风向/早窗证据）原样生效。
- 报告层：climax/超延展从 reject 升为 watch_only（chase_probe_allowed 留痕）；
  pre_launch 从 watch_only 升为 tomorrow_confirm 小仓候选。

红线不动：评估 reject（price_extended_no_chase / veto / 条件失败）不试探错；
缺证据仍是 watch，不许把"没证据"当成"超延展已通过"。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast

from panfeng.automation.v2_pipeline import (
    _size_candidate,
    build_v2_candidates_from_signal_input,
)


def _candidates(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """生产函数返回 dict[str, object]；测试内收窄，避免断言被判 object。"""

    return cast(list[dict[str, Any]], build_v2_candidates_from_signal_input(payload))


def _row(**overrides):
    """可产出 reversal_starter signal 的行（源自 test_v2_setup_integration）。"""
    row = {
        "code": "000603.SZ",
        "name": "sample",
        "trade_date": "2026-09-10",
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.2,
        "ma20_slope_pct_5d": 0.0,
        "ma60_slope_pct_5d": -0.1,
        "ma_convergence_score": 2.0,
        "prior_high_20": 103.0,
        "volume_ratio_5": 1.1,
        "market_regime": "range",
        "sector_stage": "pre_launch",
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "invalidation_price": 90.0,
        "high_20": 101.0,
        "low_20": 88.0,
        "structure_provenance": ["fact:000603.SZ:2026-09-10"],
    }
    row.update(overrides)
    return row


def _overextended_row(**overrides):
    # close 100 / ma20 92 → distance 8.7% ≥ 8 → compute_risk_levels no_chase
    return _row(ma20=92.0, distance_ma20_pct=8.695652173913043, **overrides)


def test_overextended_signal_row_downgrades_to_chase_probe_starter():
    (candidate,) = _candidates({"rows": [_overextended_row()]})

    assert candidate["classification"] == "starter_only"
    assert "chase_probe_starter" in candidate["reason_codes"]
    # 失效位收紧到 MA5×0.99，不再用行内远失效位
    assert candidate["invalidation_price"] == 98.01  # 99.0 * 0.99
    assert candidate["invalidation"] == 98.01
    # 进场带 = (MA5, close]：现价可买，执行层 worst case 就是现价
    assert candidate["entry_band"] == {"low": 99.0, "high": 100.0}
    # band 纪律被显式替换为有界风险：不再带 chase_forbidden 否决
    assert candidate["no_chase"] is False
    assert candidate["chase_probe"] is True
    assert candidate["position_scale"] == "chase_probe_third"
    # 超延展事实本身必须留痕，不许消失
    assert candidate["chase_forbidden_above"] is not None


def test_probe_t1_overnight_plan_carries_tight_invalidation():
    (candidate,) = _candidates({"rows": [_overextended_row()]})

    plan = candidate["t1_overnight_plan"]
    assert plan is not None
    assert plan["rule"] == "exit_on_invalidation_breach"
    assert plan["invalidation_price"] == 98.01
    assert plan["scope"] == "starter_only"


def test_probe_does_not_rescue_a_failed_evaluation():
    # 板块退潮 → starter veto → watch。超延展不许把 reject/watch 救回来。
    (candidate,) = _candidates({"rows": [_overextended_row(sector_stage="retreat")]})

    assert candidate["classification"] == "watch_only"
    assert "chase_probe_starter" not in candidate["reason_codes"]
    assert "chase_probe" not in candidate
    assert candidate["no_chase"] is True


def test_probe_does_not_apply_when_early_window_lacks_trigger():
    # 早窗 + close 未站上 trigger：证据不足，保持 watch_only（fail-closed）。
    row = _overextended_row(
        market_regime="trend",
        structure_trigger_price=101.0,
        probe_window_end="09:45",
    )
    (candidate,) = _candidates({"rows": [row], "mode": "intraday"})

    assert candidate["classification"] == "watch_only"
    assert "chase_probe_starter" not in candidate["reason_codes"]
    assert "chase_probe" not in candidate


def test_row_without_overextension_is_untouched():
    # 未超延展的普通 signal 行不进探针分支，行为与口径修正前一致。
    (candidate,) = _candidates({"rows": [_row()]})

    assert "chase_probe_starter" not in candidate["reason_codes"]
    assert "chase_probe" not in candidate
    assert candidate["no_chase"] is False
    assert candidate["invalidation_price"] == 90.0


def test_probe_sizing_is_capped_by_notional_limit():
    """名义上限：risk_budget×10 名义 → 10% 跌停打满恰好亏一个 risk_budget。"""
    candidate = {
        "current_price": 10.0,
        "invalidation_price": 9.9,
        "classification": "starter_only",
        "chase_probe": True,
    }
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("50000")
    )

    # 按风险：1000/3/0.1 = 3333 股；按名义上限：1000×10/10 = 1000 股
    assert candidate["desired_quantity"] == 1000


def test_non_probe_starter_keeps_risk_only_sizing():
    """对照：同参数的非探针 starter 不受名义上限约束（P0-6 原口径）。"""
    candidate = {
        "current_price": 10.0,
        "invalidation_price": 9.9,
        "classification": "starter_only",
    }
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("50000")
    )

    assert candidate["desired_quantity"] == 3300


def test_pure_price_extension_is_rescued_by_probe():
    """11-05 口径：超延展不再一票否决。

    真实行情里超延展最常表现为 close > trigger*1.03，评估层会打
    ``price_extended_no_chase`` 并判 reject/watch；这类「仅超延展」的行
    必须仍能进 chase probe，否则口径在真实数据上永远不可达。
    """
    # close 100 > 95 * 1.03 = 97.85 → price_extended_no_chase
    row = _overextended_row(structure_trigger_price=95.0)
    (candidate,) = _candidates({"rows": [row], "mode": "close"})

    assert candidate["chase_probe"] is True
    assert candidate["classification"] == "starter_only"
    assert candidate["candidate_classification"] == "today_actionable"
    assert candidate["invalidation_price"] == 98.01
    assert candidate["entry_band"] == {"low": 99.0, "high": 100.0}
    assert candidate["position_scale"] == "chase_probe_third"


def test_probe_does_not_rescue_veto_or_condition_failures():
    """红线：veto / 条件失败 / 缺证据一律不救，只放行纯超延展。"""
    row = _overextended_row(
        structure_trigger_price=95.0,
        sector_stage="retreat",
    )
    (candidate,) = _candidates({"rows": [row], "mode": "close"})

    assert "chase_probe" not in candidate
    assert candidate["classification"] == "watch_only"
    assert candidate["candidate_classification"] == "watch_only"


def test_probe_below_one_lot_is_not_sized():
    """名义上限压到不足一手 → 不定仓，宁缺毋滥。"""
    candidate = {
        "current_price": 100.0,
        "invalidation_price": 99.9,
        "classification": "starter_only",
        "chase_probe": True,
    }
    _size_candidate(
        candidate, risk_budget=Decimal("50"), available_cash=Decimal("50000")
    )

    assert "desired_quantity" not in candidate


def test_stock_overextension_keeps_probe_while_sector_climax_vetoes():
    for stage in ("pre_launch", "right_side_confirmed"):
        (candidate,) = _candidates(
            {"rows": [_overextended_row(sector_stage=stage)], "mode": "close"}
        )
        assert candidate["chase_probe"] is True
        assert candidate["classification"] == "starter_only"
        assert "chase_probe_starter" in candidate["reason_codes"]

    (blocked,) = _candidates(
        {
            "rows": [_overextended_row(sector_stage="acceleration_climax")],
            "mode": "close",
        }
    )
    assert "chase_probe" not in blocked
    assert blocked["classification"] == "watch_only"
    assert "veto:sector_overheated" in blocked["reason_codes"]
