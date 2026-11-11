"""批次：结构阶段量化判据落地（TODO 183 / 184 / 188）。

判据口径（2026-10-10 推荐）：
- base_building：围绕 MA20 的震荡带放宽到 1.5%，并要求"不再持续新低"
  （close > low_20，low_20 是含当日的 20 日收盘滚动最低）；
- compression_turn：MA60 下行斜率必须放缓（有前日快照时严格上升，无历史时
  走与 setup 求值器同口径的 -0.25 静态下限）；黏合度超严格上限 3.0 后只允许
  放宽到 4.5 且必须量能萎缩；
- breakdown：决策失效位即时触发不变；密集区下沿失守且前日收盘同在其下
  （无法站回）构成第二层级；单日插针不算，MA20/MA60 失守留给 downtrend。
- trend_pullback（2026-11-11 补）：MA60 仍上行的多头趋势内回踩，
  要求 ma5 > ma20 > ma60、ma20 < close <= ma5、三条斜率全 up。
"""

from panfeng.contracts import StructureStage
from panfeng.regime.structure import classify_structure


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
        "low_20": 94.0,
        "invalidation_price": 90.0,
    }
    row.update(overrides)
    return row


# --------------------------------------------------------------------------- #
# TODO 183: base_building
# --------------------------------------------------------------------------- #


def test_base_building_requires_no_new_twenty_day_closing_low():
    base = classify_structure(_row())
    assert base.stage is StructureStage.BASE_BUILDING

    # 今日收盘就是 20 日收盘新低（close == low_20）：不再持续新低不成立。
    fresh_low = classify_structure(_row(close=94.0, low_20=94.0))
    assert fresh_low.stage is not StructureStage.BASE_BUILDING

    # 缺 low_20 fail-closed：没有证据不得声称 base。
    no_evidence = classify_structure(_row(low_20=None))
    assert no_evidence.stage is not StructureStage.BASE_BUILDING


def test_base_building_band_widened_to_one_point_five_percent():
    # close 距 MA20 -1.2%：旧 1% 带拒收，1.5% 带接受（且不创新低）。
    slightly_below = classify_structure(
        _row(close=93.86, low_20=92.0, ma5=94.5, ma5_slope_pct_5d=-0.05)
    )
    assert slightly_below.stage is StructureStage.BASE_BUILDING

    # -3% 已超出带宽：MA20 flat 下也不满足 downtrend → unknown。
    far_below = classify_structure(
        _row(close=92.0, low_20=90.0, ma5=94.5, ma5_slope_pct_5d=-0.05)
    )
    assert far_below.stage is not StructureStage.BASE_BUILDING


# --------------------------------------------------------------------------- #
# TODO 184: compression_turn
# --------------------------------------------------------------------------- #


def _compression_row(**overrides):
    row = _row(
        close=99.0,
        ma5=99.0,
        ma20=99.2,
        ma60=100.5,
        ma5_slope_pct_5d=0.18,
        ma20_slope_pct_5d=0.01,
        ma60_slope_pct_5d=-0.20,
        ma_convergence_score=1.5,
    )
    row.update(overrides)
    return row


def test_compression_requires_ma60_slope_deceleration_against_previous_day():
    decelerating = classify_structure(_compression_row(ma60_slope_pct_5d_prev=-0.30))
    assert decelerating.stage is StructureStage.COMPRESSION_TURN

    # 斜率与前日持平（-0.20 == -0.20）：没有放缓，不判黏合转折。
    steady = classify_structure(_compression_row(ma60_slope_pct_5d_prev=-0.20))
    assert steady.stage is not StructureStage.COMPRESSION_TURN

    # 斜率仍在恶化：下跌中继不是见底黏合。
    worsening = classify_structure(_compression_row(ma60_slope_pct_5d_prev=-0.15))
    assert worsening.stage is not StructureStage.COMPRESSION_TURN


def test_compression_ma60_deceleration_fallback_floor_without_history():
    # 无前日快照：-0.20 高于 -0.25 静态下限（与 setup 求值器同口径）→ 通过。
    moderate = classify_structure(_compression_row())
    assert moderate.stage is StructureStage.COMPRESSION_TURN

    # 无前日快照且斜率深负：自由落体的 MA60 不判黏合转折。
    free_fall = classify_structure(
        _compression_row(ma60_slope_pct_5d=-0.30, ma_convergence_score=1.5)
    )
    assert free_fall.stage is not StructureStage.COMPRESSION_TURN

    # MA60 已走平：天然视为已放缓，无需序列。
    flattened = classify_structure(_compression_row(ma60_slope_pct_5d=-0.05))
    assert flattened.stage is StructureStage.COMPRESSION_TURN


def test_compression_widened_convergence_tier_requires_volume_shrink():
    # 黏合 4.0 超出严格上限 3.0：缩量（0.8 < 1.0）时放宽带接受。
    shrunk = classify_structure(
        _compression_row(
            ma_convergence_score=4.0,
            ma60_slope_pct_5d_prev=-0.30,
            volume_5_vs_prev5_ratio=0.8,
        )
    )
    assert shrunk.stage is StructureStage.COMPRESSION_TURN

    # 同样 4.0 但量能扩张：宽黏合是下跌中继，不判转折。
    expanding = classify_structure(
        _compression_row(
            ma_convergence_score=4.0,
            ma60_slope_pct_5d_prev=-0.30,
            volume_5_vs_prev5_ratio=1.2,
        )
    )
    assert expanding.stage is not StructureStage.COMPRESSION_TURN

    # 缩量证据缺失 fail-closed：只允许严格层。
    no_evidence = classify_structure(
        _compression_row(ma_convergence_score=4.0, ma60_slope_pct_5d_prev=-0.30)
    )
    assert no_evidence.stage is not StructureStage.COMPRESSION_TURN

    # 超出放宽带上限（5.0 > 4.5）：缩量也不行。
    too_wide = classify_structure(
        _compression_row(
            ma_convergence_score=5.0,
            ma60_slope_pct_5d_prev=-0.30,
            volume_5_vs_prev5_ratio=0.8,
        )
    )
    assert too_wide.stage is not StructureStage.COMPRESSION_TURN


# --------------------------------------------------------------------------- #
# TODO 188: breakdown 平台层级
# --------------------------------------------------------------------------- #


def _downtrend_row(**overrides):
    row = _row(
        close=90.0,
        ma5=92.0,
        ma20=95.0,
        ma60=100.0,
        ma5_slope_pct_5d=-0.40,
        ma20_slope_pct_5d=-0.30,
        ma60_slope_pct_5d=-0.15,
        invalidation_price=85.0,
    )
    row.update(overrides)
    return row


def test_breakdown_platform_tier_requires_persistent_breach():
    # 密集区下沿失守且前日收盘同在其下：无法站回 → breakdown，优先于 downtrend。
    persistent = classify_structure(
        _downtrend_row(chip_dense_zone_low=91.0, previous_close=90.5)
    )
    assert persistent.stage is StructureStage.BREAKDOWN
    assert persistent.winning_rule == "hard_breakdown"

    # 仅当日插针跌破（前日仍在区上）：不判 breakdown，仍是 downtrend。
    one_day_knife = classify_structure(
        _downtrend_row(chip_dense_zone_low=91.0, previous_close=91.5)
    )
    assert one_day_knife.stage is StructureStage.DOWNTREND

    # 无筹码证据 fail-closed：不凭空触发平台层级。
    no_chip = classify_structure(_downtrend_row())
    assert no_chip.stage is StructureStage.DOWNTREND


def test_breakdown_invalidation_tier_unchanged():
    decision = classify_structure(_row(close=95.0, invalidation_price=96.0))
    assert decision.stage is StructureStage.BREAKDOWN


# --------------------------------------------------------------------------- #
# 行投影：判据输入真正到达分类器
# --------------------------------------------------------------------------- #


def test_extended_fields_flatten_previous_macd_histogram():
    import pandas as pd

    from panfeng.automation.signal_input import _extended_indicator_fields

    rows = []
    price = 10.0
    for index in range(40):
        price = price + (0.2 if index % 3 else -0.15)
        rows.append(
            {
                "trade_date": pd.Timestamp("2026-08-01") + pd.Timedelta(days=index),
                "high": price + 0.2,
                "low": price - 0.1,
                "close": price,
                "volume": 1_000_000 + index,
            }
        )
    fields = _extended_indicator_fields(
        pd.DataFrame(rows),
        code="600000.SH",
        data_date="2026-09-23",
        adjust="forward",
        source="hithink",
    )
    assert "macd_histogram_prev" in fields
    assert isinstance(fields["macd_histogram_prev"], float)


# --------------------------------------------------------------------------- #
# 2026-11-11: trend_pullback（右侧规则互斥补洞）
# --------------------------------------------------------------------------- #


def test_trend_pullback_requires_rising_ma60_and_ma20_support():
    """MA60 仍上行 + 守住 MA20 才叫趋势内回踩，其余各归原主。"""
    common = {
        "close": 103.0,
        "ma5": 105.0,
        "ma20": 100.0,
        "ma60": 95.0,
        "ma5_slope_pct_5d": 0.80,
        "ma20_slope_pct_5d": 0.45,
        "invalidation_price": 90.0,
    }

    # MA60 斜率 up（阈值 >= +0.10）：回踩到 MA5 下方、守住 MA20。
    rising = classify_structure(_row(ma60_slope_pct_5d=0.20, **common))
    assert rising.stage is StructureStage.TREND_PULLBACK

    # MA60 走平（|slope| < 0.10）：属于 trend_reclaim 定义域，不被抢走。
    flat = classify_structure(_row(ma60_slope_pct_5d=0.00, **common))
    assert flat.stage is StructureStage.TREND_RECLAIM

    # 连 MA20 都失守的深回踩不收，仍 fail-closed unknown。
    deep = classify_structure(_row(ma60_slope_pct_5d=0.20, **{**common, "close": 98.0}))
    assert deep.stage is StructureStage.UNKNOWN
