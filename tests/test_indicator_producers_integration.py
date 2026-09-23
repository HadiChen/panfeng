"""Batch 9 red light: extended indicators must be real producers, not DTO shapes.

This pins P2-1 (one indicator computation protocol) and the momentum half of
P2-2 (MACD as a real producer).  What it locks down:

- A producer must report **how** a number was produced: algorithm, algorithm
  version, parameters, window, input slice digest, adjustment mode, data date,
  calculation time, status and confidence.  A bare float cannot be audited, and
  an audited number is the whole point of the P2 evidence chain.
- Warm-up shortfall and missing inputs must surface as ``unknown`` rather than a
  synthetic value.  Forward-filling a warm-up window manufactures facts.
- The MACD histogram uses the A-share convention ``2 * (DIF - DEA)``, the one
  the desktop clients this project reconciles against display.

The closing series below is a real frozen slice (002371.SZ, 2026-07-01 →
2026-09-22, 60 sessions), not a synthetic fixture.
"""

from __future__ import annotations

import hashlib

import pandas as pd
import pytest

from panfeng.indicators.momentum import macd, macd_divergence
from panfeng.indicators.protocol import IndicatorResult, IndicatorStatus
from panfeng.indicators.top_structure import top_structure
from panfeng.indicators.volatility import bollinger
from panfeng.indicators.volume import vwap


CLOSES: list[float] = [
    934.598,
    841.058,
    816,
    803.6,
    806.39,
    802.32,
    878.43,
    801,
    764.3,
    774.2,
    742.66,
    702.76,
    677,
    676.91,
    744.6,
    764,
    740,
    757,
    770,
    715,
    706.39,
    668.07,
    687,
    641.3,
    687,
    734.2,
    742.5,
    751.99,
    760,
    746.1,
    760,
    738.6,
    738.66,
    765.97,
    777,
    712.95,
    712.55,
    714.43,
    707.9,
    700.4,
    700.7,
    718,
    697.51,
    699.79,
    667.7,
    667,
    655.84,
    638.17,
    660.65,
    647.87,
    646.4,
    638.64,
    634,
    626,
    638.16,
    662.89,
    665.5,
    686.51,
    676.61,
    672.92,
]

# 同一标的（002371.SZ）更近的 40 个交易日 OHLCV，供布林/VWAP 使用。
HIGHS: list[float] = [
    727.36,
    711.73,
    728,
    689.55,
    698,
    745.1,
    764.68,
    762.43,
    778,
    767.74,
    767.99,
    773.4,
    746.6,
    766.32,
    785.9,
    757,
    739.15,
    725.68,
    725.8,
    707.5,
    717.88,
    720,
    724.51,
    699.79,
    698,
    671.53,
    672.99,
    666.98,
    667.86,
    664.13,
    655.6,
    647.5,
    636.83,
    633.01,
    654,
    673.33,
    677.7,
    694.4,
    691,
    690,
]
LOWS: list[float] = [
    664.02,
    643.5,
    686.35,
    636.45,
    632.01,
    679,
    709,
    736.92,
    744.66,
    742.55,
    746.95,
    738,
    728,
    732.23,
    757.25,
    708.11,
    704.25,
    709,
    695.87,
    676.66,
    669.01,
    693.7,
    697,
    672.18,
    664.44,
    650.2,
    649.01,
    633.27,
    652.02,
    643.9,
    641.99,
    635.87,
    613.84,
    620.01,
    622.5,
    635.01,
    656,
    665.29,
    670,
    671,
]
CLOSES_40: list[float] = [
    706.39,
    668.07,
    687,
    641.3,
    687,
    734.2,
    742.5,
    751.99,
    760,
    746.1,
    760,
    738.6,
    738.66,
    765.97,
    777,
    712.95,
    712.55,
    714.43,
    707.9,
    700.4,
    700.7,
    718,
    697.51,
    699.79,
    667.7,
    667,
    655.84,
    638.17,
    660.65,
    647.87,
    646.4,
    638.64,
    634,
    626,
    638.16,
    662.89,
    665.5,
    686.51,
    676.61,
    672.92,
]
VOLUMES: list[float] = [
    15794280,
    16329609,
    13874349,
    13141166,
    14500593,
    13771887,
    10759015,
    8535999,
    8728585,
    6720916,
    6496235,
    8214196,
    6721005,
    7845188,
    8166634,
    10891933,
    7937310,
    5798436,
    7778740,
    7521665,
    9796253,
    6155403,
    5646311,
    6729010,
    7544845,
    5902998,
    5564076,
    6765877,
    8058141,
    5810758,
    3801465,
    3894258,
    6618130,
    4281145,
    6691526,
    9836425,
    7363781,
    9737477,
    5922398,
    4756304,
]

DATA_DATE = "2026-09-22"
ADJUSTMENT = "hfq"


def _ema(values: list[float], period: int) -> list[float]:
    """Independent EMA reference implementation, used to cross-check the producer."""

    alpha = 2.0 / (period + 1.0)
    out: list[float] = []
    previous: float | None = None
    for value in values:
        previous = value if previous is None else alpha * value + (1 - alpha) * previous
        out.append(previous)
    return out


def _reference_macd(values: list[float], fast: int, slow: int, signal: int):
    ema_fast = _ema(values, fast)
    ema_slow = _ema(values, slow)
    dif = [f - s for f, s in zip(ema_fast, ema_slow)]
    dea = _ema(dif, signal)
    histogram = [2.0 * (d - e) for d, e in zip(dif, dea)]
    return dif[-1], dea[-1], histogram[-1]


def test_macd_reports_full_provenance() -> None:
    result = macd(
        pd.Series(CLOSES, dtype=float),
        fast=12,
        slow=26,
        signal=9,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert isinstance(result, IndicatorResult)
    assert result.name == "macd"
    assert result.status is IndicatorStatus.OK
    assert result.algorithm
    assert result.algorithm_version
    assert result.parameters == {"fast": 12, "slow": 26, "signal": 9}
    assert result.window == 26
    assert result.adjustment_mode == ADJUSTMENT
    assert result.data_date == DATA_DATE
    assert result.calculated_at is not None
    assert 0.0 < result.confidence <= 1.0
    assert result.error is None

    # The input digest must be a stable function of the slice actually used.
    assert (
        result.input_digest
        == hashlib.sha256(
            ",".join(f"{value:.6f}" for value in CLOSES).encode("utf-8")
        ).hexdigest()
    )


def test_macd_matches_independent_reference() -> None:
    result = macd(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    expected_dif, expected_dea, expected_histogram = _reference_macd(CLOSES, 12, 26, 9)
    assert result.values["dif"] == pytest.approx(expected_dif, abs=1e-9)
    assert result.values["dea"] == pytest.approx(expected_dea, abs=1e-9)
    # A-share convention: the histogram is 2 * (DIF - DEA), not DIF - DEA.
    assert result.values["histogram"] == pytest.approx(expected_histogram, abs=1e-9)


def test_macd_reports_axis_cross_and_histogram_state() -> None:
    result = macd(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.values["above_zero_axis"] in {True, False}
    assert result.values["above_zero_axis"] == (result.values["dif"] > 0)
    assert result.values["cross"] in {"golden", "dead", "none"}
    assert result.values["histogram_state"] in {"expanding", "shrinking"}
    assert result.values["histogram_state"] == (
        "expanding"
        if abs(result.values["histogram"]) > abs(result.values["previous_histogram"])
        else "shrinking"
    )


def test_macd_is_unknown_when_warm_up_is_short() -> None:
    result = macd(
        pd.Series(CLOSES[:20], dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.values == {}
    assert result.error


def test_macd_is_unknown_when_inputs_are_missing() -> None:
    series = pd.Series(CLOSES, dtype=float)
    series.iloc[10:15] = float("nan")

    result = macd(series, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT)

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.error


def test_macd_is_idempotent_and_digest_stable() -> None:
    first = macd(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )
    second = macd(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert first.values == second.values
    assert first.input_digest == second.input_digest
    assert first.algorithm_version == second.algorithm_version


def test_macd_rejects_unusable_parameters() -> None:
    series = pd.Series(CLOSES, dtype=float)
    with pytest.raises(ValueError, match="fast"):
        macd(series, fast=0, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT)
    with pytest.raises(ValueError, match="slow"):
        macd(series, slow=0, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT)
    with pytest.raises(ValueError, match="signal"):
        macd(series, signal=0, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT)
    with pytest.raises(ValueError, match="adjustment_mode"):
        macd(series, data_date=DATA_DATE, adjustment_mode="")


def test_bollinger_reports_full_provenance_and_reference_values() -> None:
    result = bollinger(
        pd.Series(CLOSES_40, dtype=float),
        window=20,
        num_std=2.0,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.name == "bollinger"
    assert result.status is IndicatorStatus.OK
    assert result.algorithm_version
    assert result.window == 20
    assert result.adjustment_mode == ADJUSTMENT

    window_slice = CLOSES_40[-20:]
    middle = sum(window_slice) / len(window_slice)
    variance = sum((value - middle) ** 2 for value in window_slice) / len(window_slice)
    std = variance**0.5

    assert result.values["middle"] == pytest.approx(middle, abs=1e-9)
    assert result.values["upper"] == pytest.approx(middle + 2.0 * std, abs=1e-9)
    assert result.values["lower"] == pytest.approx(middle - 2.0 * std, abs=1e-9)
    assert result.values["bandwidth"] == pytest.approx((4.0 * std) / middle, abs=1e-9)
    assert result.values["percent_b"] == pytest.approx(
        (CLOSES_40[-1] - (middle - 2.0 * std)) / (4.0 * std), abs=1e-9
    )


def test_bollinger_is_unknown_when_warm_up_is_short() -> None:
    result = bollinger(
        pd.Series(CLOSES_40[:10], dtype=float),
        window=20,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.values == {}
    assert result.error


def test_vwap_reports_full_provenance_and_reference_value() -> None:
    result = vwap(
        high=pd.Series(HIGHS, dtype=float),
        low=pd.Series(LOWS, dtype=float),
        close=pd.Series(CLOSES_40, dtype=float),
        volume=pd.Series(VOLUMES, dtype=float),
        window=20,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.name == "vwap"
    assert result.status is IndicatorStatus.OK
    assert result.window == 20
    assert result.input_digest

    typical = [
        (high + low + close) / 3.0
        for high, low, close in zip(HIGHS[-20:], LOWS[-20:], CLOSES_40[-20:])
    ]
    weights = VOLUMES[-20:]
    expected = sum(t * v for t, v in zip(typical, weights)) / sum(weights)

    assert result.values["vwap"] == pytest.approx(expected, abs=1e-9)
    assert result.values["distance_pct"] == pytest.approx(
        (CLOSES_40[-1] - expected) / expected * 100, abs=1e-9
    )


def test_vwap_is_unknown_when_volume_is_missing() -> None:
    volume = pd.Series(VOLUMES, dtype=float)
    volume.iloc[5] = float("nan")

    result = vwap(
        high=pd.Series(HIGHS, dtype=float),
        low=pd.Series(LOWS, dtype=float),
        close=pd.Series(CLOSES_40, dtype=float),
        volume=volume,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.error


def test_vwap_is_unknown_when_total_volume_is_zero() -> None:
    result = vwap(
        high=pd.Series(HIGHS, dtype=float),
        low=pd.Series(LOWS, dtype=float),
        close=pd.Series(CLOSES_40, dtype=float),
        volume=pd.Series([0.0] * len(CLOSES_40), dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.error


# ---------------------------------------------------------------------------
# 背离：必须由可复算的摆动点得出，而不是由两个端点硬凑
# ---------------------------------------------------------------------------


def _reference_dif(
    values: list[float], fast: int, slow: int, signal: int
) -> list[float]:
    ema_fast = _ema(values, fast)
    ema_slow = _ema(values, slow)
    dif = [f - s for f, s in zip(ema_fast, ema_slow)]
    return dif


def _reference_pivots(
    values: list[float], *, radius: int, start: int, kind: str
) -> list[tuple[int, float]]:
    """独立实现：严格小于（或大于）左右 ``radius`` 根的局部极值。"""

    pivots: list[tuple[int, float]] = []
    for index in range(max(start, radius), len(values) - radius):
        window = values[index - radius : index + radius + 1]
        centre = values[index]
        if (
            kind == "low"
            and all(centre <= other for other in window)
            and any(centre < other for other in window)
        ):
            pivots.append((index, centre))
        if (
            kind == "high"
            and all(centre >= other for other in window)
            and any(centre > other for other in window)
        ):
            pivots.append((index, centre))
    return pivots


def test_macd_divergence_reports_full_provenance() -> None:
    result = macd_divergence(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert isinstance(result, IndicatorResult)
    assert result.name == "macd_divergence"
    assert result.algorithm
    assert result.algorithm_version
    assert result.parameters["fast"] == 12
    assert result.parameters["slow"] == 26
    assert result.parameters["signal"] == 9
    assert result.window > 0
    assert result.adjustment_mode == ADJUSTMENT
    assert result.data_date == DATA_DATE
    assert result.input_digest
    assert result.calculated_at is not None
    assert 0.0 < result.confidence <= 1.0


def test_macd_divergence_matches_an_independent_pivot_reference() -> None:
    """背离判定必须与独立的摆动点实现一致，不允许自说自话。"""

    result = macd_divergence(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )
    assert result.status is IndicatorStatus.OK

    dif = _reference_dif(CLOSES, 12, 26, 9)
    lows = _reference_pivots(CLOSES, radius=2, start=34, kind="low")
    highs = _reference_pivots(CLOSES, radius=2, start=34, kind="high")

    expected = "none"
    if len(lows) >= 2:
        (_, newer_price), (_, older_price) = lows[-1], lows[-2]
        newer_dif, older_dif = dif[lows[-1][0]], dif[lows[-2][0]]
        if newer_price < older_price and newer_dif > older_dif:
            expected = "bullish"
    if len(highs) >= 2:
        (_, newer_price), (_, older_price) = highs[-1], highs[-2]
        newer_dif, older_dif = dif[highs[-1][0]], dif[highs[-2][0]]
        if newer_price > older_price and newer_dif < older_dif:
            expected = "bearish"

    assert result.values["divergence"] == expected


def test_macd_divergence_does_not_treat_a_flat_low_as_a_new_low() -> None:
    """价格持平的摆动低点不算"创新低"，因此不构成底背离。

    为什么必须单独钉：真实切片（002185.SZ）的摆动低点各不相同，严格 ``<`` 与
    ``<=`` 在它上面表现一模一样 —— 只有两个**等深**回踩才能把两者分开。下面这段
    里 DIF 是上升的（0.61 → 1.71），所以一旦把判据放松成 ``<=``，就会凭空冒出一个
    底背离来。这正是"创新低"这个语义的边界。
    """

    values = (
        [10.0 + 0.2 * index for index in range(34)]
        + [16.0, 14.0, 12.0, 14.0, 16.0]
        + [20.0, 24.0, 28.0]
        + [26.0, 20.0, 12.0, 20.0, 26.0]
        + [30.0, 34.0]
    )

    result = macd_divergence(
        pd.Series(values, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.OK
    # 前提先立住：两个同类摆动点价格确实相同，否则这条用例什么也没测到。
    lows = _reference_pivots(values, radius=2, start=34, kind="low")
    assert len(lows) >= 2
    assert lows[-1][1] == lows[-2][1]
    # 结论：价格没有创新低，不得报底背离。
    assert result.values["divergence"] != "bullish"


def test_macd_divergence_is_unknown_when_warm_up_is_short() -> None:
    result = macd_divergence(
        pd.Series(CLOSES[:20], dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.values == {}
    assert result.error


def test_macd_divergence_is_unknown_when_inputs_are_missing() -> None:
    series = pd.Series(CLOSES, dtype=float)
    series.iloc[40:45] = float("nan")

    result = macd_divergence(series, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT)

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.error


def test_macd_divergence_is_deterministic() -> None:
    first = macd_divergence(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )
    second = macd_divergence(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert first.values == second.values
    assert first.input_digest == second.input_digest


def test_macd_divergence_rejects_unusable_parameters() -> None:
    series = pd.Series(CLOSES, dtype=float)
    with pytest.raises(ValueError, match="lookback"):
        macd_divergence(
            series, lookback=0, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT
        )
    with pytest.raises(ValueError, match="pivot_radius"):
        macd_divergence(
            series, pivot_radius=0, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT
        )
    with pytest.raises(ValueError, match="adjustment_mode"):
        macd_divergence(series, data_date=DATA_DATE, adjustment_mode="")


# ---------------------------------------------------------------------------
# 顶部结构：每个成分都要可复算，flag 只是组合结果
# ---------------------------------------------------------------------------


def test_top_structure_reports_full_provenance() -> None:
    result = top_structure(
        high=pd.Series(HIGHS, dtype=float),
        low=pd.Series(LOWS, dtype=float),
        close=pd.Series(CLOSES_40, dtype=float),
        volume=pd.Series(VOLUMES, dtype=float),
        window=20,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.name == "top_structure"
    assert result.status is IndicatorStatus.OK
    assert result.algorithm
    assert result.algorithm_version
    assert result.window == 20
    assert result.input_digest
    assert result.adjustment_mode == ADJUSTMENT
    assert result.data_date == DATA_DATE
    assert 0.0 < result.confidence <= 1.0


def test_top_structure_components_are_recomputable() -> None:
    """每个成分都由窗口内的真实 OHLCV 独立复算，flag 不得凭空出现。"""

    result = top_structure(
        high=pd.Series(HIGHS, dtype=float),
        low=pd.Series(LOWS, dtype=float),
        close=pd.Series(CLOSES_40, dtype=float),
        volume=pd.Series(VOLUMES, dtype=float),
        window=20,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    highs, lows, closes, volumes = (
        HIGHS[-20:],
        LOWS[-20:],
        CLOSES_40[-20:],
        VOLUMES[-20:],
    )
    price_low, price_high = min(lows), max(highs)
    expected_position = (closes[-1] - price_low) / (price_high - price_low)
    expected_close_position = (closes[-1] - lows[-1]) / (highs[-1] - lows[-1])
    expected_volume_ratio = volumes[-1] / (sum(volumes) / len(volumes))

    assert result.values["position_in_window"] == pytest.approx(
        expected_position, abs=1e-9
    )
    assert result.values["close_position_in_range"] == pytest.approx(
        expected_close_position, abs=1e-9
    )
    assert result.values["volume_ratio"] == pytest.approx(
        expected_volume_ratio, abs=1e-9
    )
    assert result.values["price_low"] == pytest.approx(price_low, abs=1e-9)
    assert result.values["price_high"] == pytest.approx(price_high, abs=1e-9)


def test_top_structure_flag_follows_its_stated_rule() -> None:
    """flag 必须严格等于三个成分按声明阈值的与运算。"""

    result = top_structure(
        high=pd.Series(HIGHS, dtype=float),
        low=pd.Series(LOWS, dtype=float),
        close=pd.Series(CLOSES_40, dtype=float),
        volume=pd.Series(VOLUMES, dtype=float),
        window=20,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    values = result.values
    expected = (
        values["position_in_window"] >= 0.7
        and values["close_position_in_range"] <= 0.4
        and values["volume_ratio"] >= 1.2
    )
    assert values["top_structure"] is expected


def test_top_structure_rule_fires_on_a_clear_top() -> None:
    """规则验证（非真实切片）：走到高位后放量收长上影，必须被标成顶部结构。

    为什么值得单独造：真实切片 002185.SZ 在本窗口内并不满足高位条件，用它只能
    验证"不该触发时不触发"；规则本身要能被触发这件事需要一个明确构造的样本。
    """

    highs = [10.0 + index * 0.5 for index in range(19)] + [20.0]
    lows = [9.8 + index * 0.5 for index in range(19)] + [17.5]
    closes = [10.0 + index * 0.5 for index in range(19)] + [17.8]
    volumes = [1_000_000.0] * 19 + [3_000_000.0]

    result = top_structure(
        high=pd.Series(highs, dtype=float),
        low=pd.Series(lows, dtype=float),
        close=pd.Series(closes, dtype=float),
        volume=pd.Series(volumes, dtype=float),
        window=20,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.OK
    assert result.values["position_in_window"] >= 0.7
    assert result.values["close_position_in_range"] <= 0.4
    assert result.values["volume_ratio"] >= 1.2
    assert result.values["top_structure"] is True


def test_top_structure_is_unknown_when_warm_up_is_short() -> None:
    result = top_structure(
        high=pd.Series(HIGHS[:10], dtype=float),
        low=pd.Series(LOWS[:10], dtype=float),
        close=pd.Series(CLOSES_40[:10], dtype=float),
        volume=pd.Series(VOLUMES[:10], dtype=float),
        window=20,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.values == {}
    assert result.error


def test_top_structure_is_unknown_when_inputs_are_missing() -> None:
    volumes = [float(value) for value in VOLUMES]
    volumes[2] = float("nan")

    result = top_structure(
        high=pd.Series(HIGHS, dtype=float),
        low=pd.Series(LOWS, dtype=float),
        close=pd.Series(CLOSES_40, dtype=float),
        volume=pd.Series(volumes, dtype=float),
        window=20,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.error


def test_top_structure_is_unknown_when_the_window_has_no_range() -> None:
    flat = [10.0] * len(CLOSES_40)

    result = top_structure(
        high=pd.Series(flat, dtype=float),
        low=pd.Series(flat, dtype=float),
        close=pd.Series(flat, dtype=float),
        volume=pd.Series(VOLUMES, dtype=float),
        window=20,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.error
