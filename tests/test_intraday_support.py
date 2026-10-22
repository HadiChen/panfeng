"""P0-5 验收（TODO.md:191）：日内支撑分层。

设计文档（docs/v2/slope-regime-classifier.md 第六节）：日内支撑不是单点，
而是一层层支撑带；确认型支撑至少需要两类证据，其中价格停止失速是核心。
TODO 的工程口径：按 VWAP、窗口 VWAP、MA5/MA20、平台/前高、成交密集区五层
分层，三态 confirmed / testing / broken，confirmed 必须由价格停止失速
及成交量/VWAP 等不同证据确认。

本文件钉住模块层语义；生产链接线（signal_input 投影 + v2 候选工件）由
``tests/test_intraday_support_wiring.py`` 负责。
"""

from __future__ import annotations

import pytest

from panfeng.regime.intraday_support import assess_intraday_support

# 一套"止跌且站回 VWAP"的完整证据：15/30m 不再创新低 + 站回 VWAP。
_DECELERATED = {"new_low_15m": False, "new_low_30m": False}
_VOLUME_OK = {"volume_ratio_5": 0.8}


def _base(**overrides):
    features = {
        "price": 106.0,
        "vwap": 104.0,
        "window_vwap": 105.0,
        "ma5": 103.0,
        "ma20": 100.0,
        "platform_prior_high": 103.0,
        "dense_zone_low": 101.0,
        "last_above_vwap": True,
        **_DECELERATED,
        **_VOLUME_OK,
    }
    features.update(overrides)
    return features


def _assessment(**overrides) -> dict:
    return assess_intraday_support(**_base(**overrides)).to_dict()


def _level(assessment: dict, name: str) -> dict:
    for level in assessment["levels"]:
        if level["name"] == name:
            return level
    raise AssertionError(f"level {name} not in {assessment['levels']}")


# ---- 五层分层：参考位与距离 ----------------------------------------------


def test_all_five_layers_present_with_references_and_distance() -> None:
    assessment = _assessment()
    names = [level["name"] for level in assessment["levels"]]
    assert names == [
        "vwap",
        "window_vwap",
        "ma5_ma20",
        "platform_prior_high",
        "dense_zone",
    ]
    vwap_level = _level(assessment, "vwap")
    assert vwap_level["reference"] == 104.0
    # (106 - 104) / 104 * 100
    assert vwap_level["distance_pct"] == pytest.approx(1.923076, abs=1e-4)


def test_ma5_ma20_layer_uses_nearer_line() -> None:
    # 现价 103.2 贴近 MA5（103.0，距 0.2%）而远离 MA20（100.0，距 3.2%）：
    # 当前发挥作用的支撑是 MA5。
    assessment = _assessment(price=103.2, platform_prior_high=110.0)
    level = _level(assessment, "ma5_ma20")
    assert level["reference"] == 103.0
    assert level["reference_line"] == "ma5"
    # 现价贴近 MA20 时参考位切到 MA20。
    near_ma20 = _assessment(price=100.4, platform_prior_high=110.0)
    level20 = _level(near_ma20, "ma5_ma20")
    assert level20["reference"] == 100.0
    assert level20["reference_line"] == "ma20"


def test_layers_absent_when_reference_missing() -> None:
    # 缺参考位的层缺席，不伪造：没有窗口 VWAP 就没有窗口 VWAP 层。
    assessment = _assessment(window_vwap=None, ma5=None, ma20=None, dense_zone_low=None)
    names = [level["name"] for level in assessment["levels"]]
    assert names == ["vwap", "platform_prior_high"]


# ---- 三态与多证据确认 -----------------------------------------------------


def test_confirmed_requires_deceleration_and_vwap_or_volume_evidence() -> None:
    # 止跌 + 站回 VWAP + 缩量：两族证据齐备 → confirmed。
    assessment = _assessment()
    assert _level(assessment, "vwap")["state"] == "confirmed"


def test_still_making_new_lows_is_testing_not_confirmed() -> None:
    # 价在支撑上方但 30 分钟仍创新低：没有止跌确认，只是看起来像支撑。
    assessment = _assessment(new_low_30m=True)
    assert _level(assessment, "vwap")["state"] == "testing"
    reasons = _level(assessment, "vwap")["reason_codes"]
    assert "deceleration_unconfirmed" in reasons


def test_confirmed_via_volume_evidence_alone_without_vwap_reclaim() -> None:
    # 止跌 + 缩量回踩，但未站回 VWAP：成交量族独立佐证仍可确认。
    assessment = _assessment(last_above_vwap=False, volume_ratio_5=0.7)
    assert _level(assessment, "vwap")["state"] == "confirmed"
    reasons = _level(assessment, "vwap")["reason_codes"]
    assert "volume_shrinking" in reasons


def test_no_deceleration_even_with_volume_stays_testing() -> None:
    # 只有缩量没有止跌：单族证据不足以确认（"至少两类"）。
    assessment = _assessment(new_low_15m=True, volume_ratio_5=0.6)
    assert _level(assessment, "vwap")["state"] == "testing"


def test_broken_when_price_falls_below_reference_beyond_band() -> None:
    # VWAP 104，跌破超过 0.5% 容差 → broken（止跌证据也救不回来）。
    assessment = _assessment(price=103.0)
    level = _level(assessment, "vwap")
    assert level["state"] == "broken"
    assert "price_below_reference" in level["reason_codes"]


def test_price_within_band_of_reference_is_testing_then_confirmed() -> None:
    # 回踩进容差带（-0.3%）：未确认时 testing，止跌+佐证后 confirmed。
    testing = _assessment(price=103.6, new_low_15m=True, last_above_vwap=False)
    assert _level(testing, "vwap")["state"] == "testing"
    confirmed = _assessment(price=103.6)
    assert _level(confirmed, "vwap")["state"] == "confirmed"


# ---- fail-closed：缺证据不伪装 --------------------------------------------


def test_missing_new_low_evidence_cannot_confirm() -> None:
    # 缺 15/30m 创新低证据：无法证明"停止失速"，层最多 testing。
    features = _base()
    del features["new_low_15m"]
    del features["new_low_30m"]
    assessment = assess_intraday_support(**features).to_dict()
    level = _level(assessment, "vwap")
    assert level["state"] == "testing"
    assert "deceleration_evidence_missing" in level["reason_codes"]


def test_missing_vwap_and_volume_evidence_cannot_confirm() -> None:
    # 止跌但缺 VWAP/成交量两族佐证：单族（止跌）不足以确认。
    features = _base()
    del features["last_above_vwap"]
    del features["volume_ratio_5"]
    assessment = assess_intraday_support(**features).to_dict()
    level = _level(assessment, "vwap")
    assert level["state"] == "testing"
    assert "vwap_evidence_missing" in level["reason_codes"]
    assert "volume_evidence_missing" in level["reason_codes"]


def test_missing_price_marks_assessment_unknown() -> None:
    assessment = _assessment(price=None)
    assert assessment["status"] == "unknown"
    assert assessment["levels"] == []


def test_no_layers_at_all_marks_assessment_unknown() -> None:
    assessment = _assessment(
        vwap=None,
        window_vwap=None,
        ma5=None,
        ma20=None,
        platform_prior_high=None,
        dense_zone_low=None,
    )
    assert assessment["status"] == "unknown"


def test_unknown_string_inputs_are_missing_not_truthy() -> None:
    # 工件里 "unknown" 字符串与 None 同义：不得当成 False/真值。
    assessment = _assessment(
        vwap="unknown",
        window_vwap="unknown",
        ma5="unknown",
        ma20="unknown",
        platform_prior_high="unknown",
        dense_zone_low="unknown",
        new_low_15m="unknown",
        new_low_30m="unknown",
        last_above_vwap="unknown",
        volume_ratio_5="unknown",
    )
    assert assessment["status"] == "unknown"
    assert assessment["levels"] == []


def test_bool_inputs_are_not_numbers() -> None:
    # price=True（bool 是 int 子类）不得被当成 1.0 参与距离计算。
    assessment = _assessment(price=True)
    assert assessment["status"] == "unknown"


def test_assessment_carries_price_and_evidence_families() -> None:
    assessment = _assessment()
    assert assessment["price"] == 106.0
    assert assessment["evidence_families"] == ["deceleration", "vwap", "volume"]


def test_deceleration_alone_is_not_an_evidence_family_for_confirmation() -> None:
    # 止跌成立但两族佐证全缺：证据族只记 deceleration，层仍 testing。
    features = _base()
    del features["last_above_vwap"]
    del features["volume_ratio_5"]
    assessment = assess_intraday_support(**features).to_dict()
    assert assessment["evidence_families"] == ["deceleration"]
