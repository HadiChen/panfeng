"""批次：结构阈值注册表（TODO 183/184 参数化基座）。

``STRUCTURE_THRESHOLDS`` 复用 ``SLOPE_THRESHOLDS`` 的按 key 注册模式：
分类器的数字口径集中注册，``classify_structure(thresholds=...)`` 可显式覆盖，
注册表本身不被调用方修改。批次1钉"默认值与硬编码逐字节一致"，批次2起默认
口径切换为推荐口径（base 带 1.5%）——本测试钉住新默认值的边界行为，
保证后续再改默认值仍是显式行为变化而不是漂移。
"""

from panfeng.contracts import StructureStage
from panfeng.regime.structure import classify_structure
from panfeng.regime.structure_thresholds import STRUCTURE_THRESHOLDS


def _row(**overrides):
    row = {
        "trade_date": "2026-09-03",
        "close": 95.5,
        "ma5": 95.0,
        "ma20": 95.0,
        "ma60": 101.0,
        "ma5_slope_pct_5d": -0.02,
        "ma20_slope_pct_5d": 0.00,
        "ma60_slope_pct_5d": -0.18,
        "ma_convergence_score": 6.0,
        "low_20": 93.0,
        "invalidation_price": 90.0,
    }
    row.update(overrides)
    return row


def test_registry_defaults_match_the_current_recommended_calibers():
    assert STRUCTURE_THRESHOLDS["base_building_ma20_band_pct"] == 0.015
    assert STRUCTURE_THRESHOLDS["compression_convergence_max"] == 3.0
    assert STRUCTURE_THRESHOLDS["compression_ma5_ma20_gap_pct"] == 0.01
    assert STRUCTURE_THRESHOLDS["compression_ma20_ma60_gap_pct"] == 0.03
    assert STRUCTURE_THRESHOLDS["compression_convergence_widened"] == 4.5
    assert STRUCTURE_THRESHOLDS["ma60_slope_fallback_floor"] == -0.25

    # close 距 MA20 -1.2%，落在 1.5% 带内且不创新低 → base。
    inside_band = _row(close=93.86, low_20=92.0, ma5=94.5, ma5_slope_pct_5d=-0.05)
    assert classify_structure(inside_band).stage is StructureStage.BASE_BUILDING

    # -3% 超出 1.5% 带；MA20 flat 之下也不满足 downtrend（要求 MA20 下行）
    # → fail-closed unknown。
    outside_band = _row(close=92.0, low_20=90.0, ma5=94.5, ma5_slope_pct_5d=-0.05)
    assert classify_structure(outside_band).stage is StructureStage.UNKNOWN


def test_threshold_overrides_change_classification_without_touching_registry():
    """显式覆盖只影响当次调用，注册表默认值不被修改。"""

    below_default_band = _row(close=92.0, low_20=90.0, ma5=94.5, ma5_slope_pct_5d=-0.05)
    assert classify_structure(below_default_band).stage is StructureStage.UNKNOWN
    widened = classify_structure(
        below_default_band,
        thresholds={"base_building_ma20_band_pct": 0.05},
    )
    assert widened.stage is StructureStage.BASE_BUILDING

    # 注册表默认值保持原样，可重复调用。
    assert STRUCTURE_THRESHOLDS["base_building_ma20_band_pct"] == 0.015
    assert (
        classify_structure(
            _row(close=92.0, low_20=90.0, ma5=94.5, ma5_slope_pct_5d=-0.05)
        ).stage
        is StructureStage.UNKNOWN
    )


def test_partial_override_keeps_other_calibers_at_defaults():
    """部分覆盖：未覆盖的 key 继续走注册表默认值。"""

    assert STRUCTURE_THRESHOLDS["compression_convergence_max"] == 3.0
    # convergence 2.5 在默认 3.0 与收紧到 2.0 的边界两侧。
    compressed = _row(
        close=99.0,
        ma5=99.0,
        ma20=99.2,
        ma60=100.5,
        ma5_slope_pct_5d=0.18,
        ma20_slope_pct_5d=0.01,
        ma60_slope_pct_5d=-0.08,
        ma_convergence_score=2.5,
    )
    assert classify_structure(compressed).stage is StructureStage.COMPRESSION_TURN
    tightened = classify_structure(
        compressed,
        thresholds={"compression_convergence_max": 2.0},
    )
    assert tightened.stage is not StructureStage.COMPRESSION_TURN
