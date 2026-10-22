"""Batch 9 red light: 筹码分布必须携带安全语义，不得被包装成事实。

钉住什么：

- **筹码峰只能称"算法估算密集区"**。筹码分布是算法对历史成交价的估算，它无法知道
  谁以什么成本持仓。一旦把某个价格冠以"主力成本"，下游会当成事实使用 —— 那是制造
  市场从未打印过的信息。
- **跨来源 / 跨算法 / 跨复权不可直接比较**。库里同一标的（002185.SZ）确实同时存在
  ``hithink/forward``、``akshare/qfq``、``hithink/none`` 三组口径，混比得到的"变化"
  是口径差异而不是筹码变化。比较必须 fail-closed 拒绝不同口径。
- **潜在支撑/压力必须三方确认**。只有价格结构、成交量、VWAP 同时确认时，才允许把
  算法估算密集区降级表述为"待验证假设"；筹码作为软指标永远不得单独生成硬动作。

为什么输入是真实切片：下方 OHLCV 是 ``002185.SZ`` 2026-04-02 → 2026-09-23 共 120 个
交易日的持久化真实数据（``source='hithink'``、``adjust='forward'``），不是合成夹具。
筹码分布对价格路径敏感，合成数据测不出真实权重结构。
"""

from __future__ import annotations

from dataclasses import replace
from typing import Mapping

import pandas as pd
import pytest

from panfeng.data.chip_distribution import (
    ChipDistribution,
    build_chip_distribution,
)
from panfeng.indicators.chip_context import (
    build_chip_context,
    chip_levels,
)
from panfeng.indicators.protocol import IndicatorStatus
from panfeng.risk.overlay import apply_risk_overlay


def _all_keys(payload: object) -> list[str]:
    """递归收集嵌套产出里的全部键名，用于"不得出现某种语义"的契约检查。"""

    found: list[str] = []
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            found.append(str(key))
            found.extend(_all_keys(value))
    elif isinstance(payload, (list, tuple)):
        for item in payload:
            found.extend(_all_keys(item))
    return found


DATES = [
    "2026-04-02",
    "2026-04-03",
    "2026-04-07",
    "2026-04-08",
    "2026-04-09",
    "2026-04-10",
    "2026-04-13",
    "2026-04-14",
    "2026-04-15",
    "2026-04-16",
    "2026-04-17",
    "2026-04-20",
    "2026-04-21",
    "2026-04-22",
    "2026-04-23",
    "2026-04-24",
    "2026-04-27",
    "2026-04-28",
    "2026-04-29",
    "2026-04-30",
    "2026-05-06",
    "2026-05-07",
    "2026-05-08",
    "2026-05-11",
    "2026-05-12",
    "2026-05-13",
    "2026-05-14",
    "2026-05-15",
    "2026-05-18",
    "2026-05-19",
    "2026-05-20",
    "2026-05-21",
    "2026-05-22",
    "2026-05-25",
    "2026-05-26",
    "2026-05-27",
    "2026-05-28",
    "2026-05-29",
    "2026-06-01",
    "2026-06-02",
    "2026-06-03",
    "2026-06-04",
    "2026-06-05",
    "2026-06-08",
    "2026-06-09",
    "2026-06-10",
    "2026-06-11",
    "2026-06-12",
    "2026-06-15",
    "2026-06-16",
    "2026-06-17",
    "2026-06-18",
    "2026-06-22",
    "2026-06-23",
    "2026-06-24",
    "2026-06-25",
    "2026-06-26",
    "2026-06-29",
    "2026-06-30",
    "2026-07-01",
    "2026-07-02",
    "2026-07-03",
    "2026-07-06",
    "2026-07-07",
    "2026-07-08",
    "2026-07-09",
    "2026-07-10",
    "2026-07-13",
    "2026-07-14",
    "2026-07-15",
    "2026-07-16",
    "2026-07-17",
    "2026-07-20",
    "2026-07-21",
    "2026-07-22",
    "2026-07-23",
    "2026-07-24",
    "2026-07-27",
    "2026-07-28",
    "2026-07-29",
    "2026-07-30",
    "2026-07-31",
    "2026-08-03",
    "2026-08-04",
    "2026-08-05",
    "2026-08-06",
    "2026-08-07",
    "2026-08-10",
    "2026-08-11",
    "2026-08-12",
    "2026-08-13",
    "2026-08-14",
    "2026-08-17",
    "2026-08-18",
    "2026-08-19",
    "2026-08-20",
    "2026-08-21",
    "2026-08-24",
    "2026-08-25",
    "2026-08-26",
    "2026-08-27",
    "2026-08-28",
    "2026-08-31",
    "2026-09-01",
    "2026-09-02",
    "2026-09-03",
    "2026-09-04",
    "2026-09-07",
    "2026-09-08",
    "2026-09-09",
    "2026-09-10",
    "2026-09-11",
    "2026-09-14",
    "2026-09-15",
    "2026-09-16",
    "2026-09-17",
    "2026-09-18",
    "2026-09-21",
    "2026-09-22",
    "2026-09-23",
]
OPENS = [
    11.908,
    11.538,
    11.428,
    11.778,
    11.978,
    12.298,
    12.108,
    12.498,
    12.718,
    12.428,
    12.478,
    12.758,
    12.678,
    12.478,
    12.858,
    12.388,
    12.628,
    12.848,
    12.628,
    12.838,
    13.658,
    13.828,
    13.678,
    13.988,
    14.778,
    14.058,
    14.648,
    14.258,
    14.278,
    14.478,
    15.128,
    15.978,
    15.408,
    15.978,
    18.648,
    19.728,
    20.128,
    21.048,
    19.628,
    18.228,
    18.458,
    18.638,
    18.958,
    16.898,
    17.368,
    17.310,
    17.060,
    17.350,
    16.380,
    17.300,
    17.500,
    19.300,
    19.990,
    20.080,
    19.400,
    21.380,
    21.900,
    22.730,
    21.850,
    22.540,
    20.690,
    20.280,
    20.100,
    19.840,
    22.970,
    21.750,
    26.100,
    25.070,
    23.720,
    25.040,
    20.800,
    19.500,
    18.600,
    16.800,
    17.600,
    18.550,
    17.220,
    18.300,
    18.000,
    17.710,
    16.310,
    16.010,
    15.110,
    14.970,
    15.550,
    16.100,
    17.270,
    18.180,
    17.880,
    18.070,
    18.650,
    18.130,
    18.000,
    19.000,
    18.010,
    17.600,
    17.250,
    17.520,
    16.500,
    16.910,
    16.960,
    17.120,
    16.550,
    17.050,
    16.360,
    16.270,
    16.170,
    15.880,
    16.080,
    16.100,
    16.000,
    16.010,
    15.940,
    15.860,
    16.370,
    16.680,
    16.770,
    18.680,
    18.910,
    18.280,
]
HIGHS = [
    11.908,
    11.588,
    11.558,
    12.138,
    12.318,
    12.458,
    12.508,
    12.698,
    12.778,
    12.528,
    12.828,
    12.878,
    12.708,
    12.818,
    12.898,
    12.748,
    12.948,
    12.868,
    12.888,
    13.138,
    14.038,
    13.958,
    13.828,
    14.728,
    14.778,
    14.728,
    14.858,
    14.748,
    15.028,
    15.418,
    16.758,
    16.438,
    15.498,
    16.948,
    18.648,
    20.518,
    21.938,
    21.478,
    20.248,
    18.628,
    20.078,
    19.478,
    19.138,
    17.528,
    17.708,
    17.760,
    17.200,
    17.530,
    17.140,
    18.050,
    19.190,
    19.940,
    20.490,
    20.880,
    21.210,
    22.650,
    23.860,
    23.500,
    22.680,
    23.640,
    21.470,
    20.540,
    20.860,
    21.930,
    23.420,
    23.730,
    26.100,
    26.810,
    26.400,
    25.220,
    21.740,
    19.870,
    18.710,
    18.500,
    19.500,
    18.720,
    18.850,
    18.820,
    18.950,
    17.930,
    16.510,
    16.150,
    15.480,
    15.650,
    16.990,
    17.660,
    18.050,
    18.190,
    18.430,
    18.390,
    18.700,
    18.390,
    19.020,
    19.220,
    18.770,
    17.890,
    17.620,
    17.680,
    17.060,
    16.970,
    17.260,
    17.440,
    17.050,
    17.050,
    16.370,
    16.290,
    16.280,
    16.130,
    16.370,
    16.450,
    16.560,
    16.260,
    16.200,
    16.530,
    16.930,
    16.910,
    18.030,
    18.830,
    18.950,
    18.620,
]
LOWS = [
    11.408,
    11.278,
    11.368,
    11.768,
    11.898,
    12.208,
    12.068,
    12.468,
    12.358,
    12.338,
    12.438,
    12.648,
    12.318,
    12.438,
    12.368,
    12.388,
    12.568,
    12.438,
    12.548,
    12.748,
    13.558,
    13.508,
    13.428,
    13.988,
    14.288,
    13.888,
    14.228,
    13.868,
    14.198,
    14.208,
    15.028,
    15.058,
    14.658,
    15.888,
    18.138,
    19.378,
    20.128,
    19.318,
    18.238,
    17.488,
    18.338,
    18.528,
    17.868,
    16.528,
    16.788,
    16.850,
    16.520,
    16.010,
    16.070,
    17.200,
    17.450,
    19.050,
    19.500,
    19.280,
    19.080,
    20.730,
    21.710,
    20.580,
    20.820,
    21.280,
    19.670,
    19.440,
    19.510,
    19.460,
    20.700,
    21.410,
    25.100,
    23.850,
    23.720,
    23.110,
    20.800,
    18.720,
    16.850,
    15.170,
    17.600,
    17.420,
    17.080,
    17.190,
    17.260,
    16.050,
    14.910,
    15.460,
    14.700,
    14.810,
    15.550,
    16.090,
    17.120,
    17.510,
    17.660,
    17.850,
    17.870,
    17.600,
    17.930,
    18.500,
    17.180,
    17.140,
    17.020,
    16.470,
    16.000,
    16.430,
    16.670,
    16.910,
    16.530,
    16.460,
    15.950,
    15.830,
    15.450,
    15.750,
    15.860,
    16.010,
    15.900,
    15.600,
    15.650,
    15.860,
    16.210,
    16.350,
    16.610,
    18.240,
    18.160,
    17.820,
]
CLOSES = [
    11.528,
    11.338,
    11.438,
    12.138,
    12.108,
    12.218,
    12.338,
    12.668,
    12.438,
    12.518,
    12.718,
    12.738,
    12.528,
    12.788,
    12.448,
    12.428,
    12.868,
    12.628,
    12.748,
    13.088,
    13.598,
    13.918,
    13.718,
    14.718,
    14.408,
    14.608,
    14.238,
    14.278,
    14.668,
    15.278,
    15.858,
    15.168,
    15.408,
    16.948,
    18.648,
    20.128,
    21.468,
    19.318,
    18.408,
    18.308,
    19.138,
    19.238,
    18.058,
    16.778,
    17.618,
    17.110,
    16.750,
    16.060,
    17.130,
    17.820,
    19.050,
    19.610,
    20.440,
    19.540,
    20.980,
    22.400,
    22.560,
    21.920,
    22.310,
    21.860,
    20.270,
    19.510,
    19.940,
    21.930,
    21.570,
    23.730,
    25.310,
    24.130,
    25.680,
    23.110,
    20.800,
    18.720,
    16.850,
    18.350,
    18.420,
    17.690,
    18.590,
    18.590,
    17.470,
    16.570,
    14.910,
    15.470,
    14.770,
    15.530,
    16.590,
    17.260,
    17.980,
    18.060,
    17.930,
    18.300,
    17.880,
    17.980,
    19.000,
    18.700,
    17.360,
    17.350,
    17.420,
    16.880,
    16.840,
    16.660,
    17.180,
    16.920,
    17.050,
    16.520,
    16.050,
    16.020,
    15.570,
    16.080,
    15.970,
    16.170,
    16.380,
    16.200,
    16.000,
    16.360,
    16.850,
    16.390,
    18.030,
    18.550,
    18.280,
    18.370,
]
VOLUMES = [
    67716581,
    58127698,
    48767599,
    107139794,
    115402931,
    88562265,
    84925720,
    114690837,
    99541518,
    70188443,
    108545528,
    90776637,
    92371439,
    96958856,
    92251537,
    84633787,
    145713140,
    115562768,
    110750530,
    194773930,
    280884710,
    219316250,
    184470960,
    319499570,
    223551420,
    249372520,
    208665760,
    254828520,
    293784130,
    341909510,
    500069580,
    460179070,
    342251170,
    291241310,
    603930930,
    1210651570,
    923732500,
    801797720,
    674793680,
    554840870,
    669444770,
    431319880,
    408868030,
    331161120,
    274634830,
    237907120,
    214048790,
    303292750,
    295044240,
    344388820,
    519774900,
    471182460,
    565622510,
    414931090,
    593693170,
    548376575,
    659178886,
    609053936,
    468346720,
    526779207,
    428533324,
    323590189,
    346767491,
    562638385,
    671512880,
    462101284,
    494881704,
    815676586,
    839060602,
    641107986,
    512588611,
    530516432,
    436123753,
    696241399,
    668730673,
    416783660,
    526619629,
    448416791,
    446012990,
    419862964,
    399613735,
    376468426,
    281236334,
    313597630,
    452176146,
    473222342,
    434953507,
    318535792,
    294633874,
    259892930,
    314202609,
    245151924,
    392030990,
    318263411,
    316686563,
    203135948,
    154722508,
    197946339,
    191422261,
    138673732,
    218271409,
    195253519,
    147061818,
    151631047,
    130542812,
    118142071,
    156522920,
    165898126,
    180640672,
    185387395,
    219944450,
    203894160,
    114469038,
    218076312,
    259626839,
    211134031,
    363108781,
    579522397,
    405446799,
    331465357,
]


DATA_DATE = "2026-09-23"
ADJUSTMENT = "forward"
SOURCE = "hithink"
SYMBOL = "002185.SZ"


def _frame(
    *,
    closes: list[float] | None = None,
    volumes: list[float] | None = None,
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": DATES,
            "open": OPENS,
            "high": HIGHS,
            "low": LOWS,
            "close": closes if closes is not None else CLOSES,
            "volume": volumes if volumes is not None else VOLUMES,
        }
    )


def _distribution(**overrides: object) -> ChipDistribution:
    kwargs: dict[str, object] = {
        "frame": _frame(),
        "symbol": SYMBOL,
        "source": SOURCE,
        "adjustment_mode": ADJUSTMENT,
        "data_date": DATA_DATE,
        "bins": 60,
    }
    kwargs.update(overrides)
    return build_chip_distribution(**kwargs)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 契约：筹码分布必须可审计
# ---------------------------------------------------------------------------


def test_chip_distribution_reports_full_provenance() -> None:
    result = _distribution()

    assert isinstance(result, ChipDistribution)
    assert result.status is IndicatorStatus.OK
    assert result.symbol == SYMBOL
    assert result.source == SOURCE
    assert result.adjustment_mode == ADJUSTMENT
    assert result.data_date == DATA_DATE
    assert result.algorithm
    assert result.algorithm_version
    assert result.window > 0
    assert result.parameters["bins"] == 60
    assert result.input_digest
    assert result.calculated_at is not None
    assert 0.0 < result.confidence <= 1.0
    assert result.error is None


def test_chip_distribution_bins_partition_the_traded_range() -> None:
    """每个 bin 必须落在真实成交过的价格区间内，且首尾相接不留缝。"""

    result = _distribution()

    assert len(result.bins) == 60
    assert result.bins[0].price_low == pytest.approx(min(LOWS), abs=1e-9)
    assert result.bins[-1].price_high == pytest.approx(max(HIGHS), abs=1e-9)
    for earlier, later in zip(result.bins, result.bins[1:]):
        assert earlier.price_high == pytest.approx(later.price_low, abs=1e-9)


def test_chip_distribution_weight_is_conserved() -> None:
    """衰减只重新分配权重总量，不允许凭空创造或丢失筹码。"""

    full = _distribution(decay=1.0)
    decayed = _distribution(decay=0.9)

    assert sum(b.weight for b in full.bins) > 0
    assert sum(b.weight for b in full.bins) == pytest.approx(full.total_weight)
    assert sum(b.weight for b in decayed.bins) == pytest.approx(decayed.total_weight)
    # decay=1.0 时总量应等于全部成交量；衰减只压缩早期成交的贡献。
    assert full.total_weight == pytest.approx(sum(VOLUMES), rel=1e-9)
    assert decayed.total_weight < full.total_weight


def test_chip_distribution_is_deterministic() -> None:
    first = _distribution()
    second = _distribution()

    assert first.bins == second.bins
    assert first.input_digest == second.input_digest
    assert first.total_weight == second.total_weight


# ---------------------------------------------------------------------------
# 安全语义：不得伪造主力成本
# ---------------------------------------------------------------------------


def test_chip_distribution_never_claims_a_main_holder_cost() -> None:
    """钉住什么：产出里不得出现任何"主力成本/持仓成本"语义的字段。

    为什么：筹码分布是**算法对历史成交价的估算**，它不可能知道谁持有什么成本。
    一旦把某个价格冠以"主力成本"，下游会把它当事实使用 —— 那是在制造市场从未
    打印过的信息，与 fail-closed 直接冲突。唯一允许的表述是"算法估算密集区"。
    """

    result = _distribution()
    payload = result.to_dict()

    forbidden = ("main_cost", "main_holder", "holder_cost", "chip_cost", "主力")
    flat_keys = _all_keys(payload)
    for key in flat_keys:
        for token in forbidden:
            assert token not in key.lower(), f"筹码产出不得含 {token!r} 语义字段：{key}"


def test_chip_dense_zones_are_labelled_as_algorithmic_estimates() -> None:
    """密集区必须自报是算法估算，而不是客观事实。"""

    result = _distribution()

    assert result.dense_zones, "真实切片应当至少有一个算法估算密集区"
    zone = result.dense_zones[0]
    assert zone.price_low <= zone.price_high
    assert zone.weight > 0
    assert zone.label == "algorithmic_estimate"
    assert 0.0 < zone.share <= 1.0
    assert sum(z.share for z in result.dense_zones) <= 1.0 + 1e-9


def test_chip_dense_zones_are_ordered_by_weight() -> None:
    result = _distribution()
    weights = [zone.weight for zone in result.dense_zones]

    assert weights == sorted(weights, reverse=True)


# ---------------------------------------------------------------------------
# fail-closed：缺输入必须 unknown，不得降级
# ---------------------------------------------------------------------------


def test_chip_distribution_is_unknown_when_history_is_short() -> None:
    result = _distribution(frame=_frame().tail(5), lookback=120)

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.bins == ()
    assert result.dense_zones == ()
    assert result.error


def test_chip_distribution_is_unknown_when_volume_is_missing() -> None:
    volumes = [float(value) for value in VOLUMES]
    volumes[10] = float("nan")
    result = _distribution(frame=_frame(volumes=volumes))

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.bins == ()
    assert result.error


def test_chip_distribution_is_unknown_when_a_price_is_missing() -> None:
    closes = list(CLOSES)
    closes[3] = float("nan")
    result = _distribution(frame=_frame(closes=closes))

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.bins == ()
    assert result.error


def test_chip_distribution_is_unknown_when_total_volume_is_zero() -> None:
    result = _distribution(frame=_frame(volumes=[0.0] * len(CLOSES)))

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.error


def test_chip_distribution_requires_an_explicit_source_and_adjustment() -> None:
    """来源与复权口径是筹码可比性的前提，缺了就必须拒绝而不是默认。"""

    frame = _frame()
    with pytest.raises(ValueError, match="source"):
        build_chip_distribution(
            frame,
            symbol=SYMBOL,
            source="",
            adjustment_mode=ADJUSTMENT,
            data_date=DATA_DATE,
        )
    with pytest.raises(ValueError, match="adjustment_mode"):
        build_chip_distribution(
            frame,
            symbol=SYMBOL,
            source=SOURCE,
            adjustment_mode="",
            data_date=DATA_DATE,
        )
    with pytest.raises(ValueError, match="symbol"):
        build_chip_distribution(
            frame,
            symbol="",
            source=SOURCE,
            adjustment_mode=ADJUSTMENT,
            data_date=DATA_DATE,
        )


def test_chip_distribution_rejects_unusable_bin_counts() -> None:
    frame = _frame()
    for bad in (0, -1, True, 1.5):
        with pytest.raises(ValueError, match="bins"):
            build_chip_distribution(
                frame,
                symbol=SYMBOL,
                source=SOURCE,
                adjustment_mode=ADJUSTMENT,
                data_date=DATA_DATE,
                bins=bad,  # type: ignore[arg-type]
            )


# ---------------------------------------------------------------------------
# 跨来源 / 跨算法 / 跨复权不可直接比较
# ---------------------------------------------------------------------------


def test_chip_context_rejects_a_different_source() -> None:
    """库里同一标的确实存在 hithink/akshare 两组来源，混比会得到无意义的差异。"""

    current = _distribution()
    previous = _distribution(source="akshare")

    with pytest.raises(ValueError, match="source"):
        build_chip_context(current, previous, latest_close=CLOSES[-1])


def test_chip_context_rejects_a_different_adjustment_mode() -> None:
    current = _distribution()
    previous = _distribution(adjustment_mode="none")

    with pytest.raises(ValueError, match="adjustment_mode"):
        build_chip_context(current, previous, latest_close=CLOSES[-1])


def test_chip_context_rejects_a_different_algorithm_version() -> None:
    current = _distribution()
    previous = _distribution()
    tampered = replace(previous, algorithm_version="0.0.0-other")

    with pytest.raises(ValueError, match="algorithm_version"):
        build_chip_context(current, tampered, latest_close=CLOSES[-1])


def test_chip_context_rejects_a_different_bin_count() -> None:
    current = _distribution(bins=60)
    previous = _distribution(bins=30)

    with pytest.raises(ValueError, match="bins"):
        build_chip_context(current, previous, latest_close=CLOSES[-1])


def test_chip_context_rejects_a_different_symbol() -> None:
    current = _distribution()
    previous = _distribution(symbol="600183.SH")

    with pytest.raises(ValueError, match="symbol"):
        build_chip_context(current, previous, latest_close=CLOSES[-1])


def test_chip_context_rejects_an_unknown_distribution() -> None:
    current = _distribution()
    previous = _distribution(frame=_frame().tail(5), lookback=120)
    assert previous.status is IndicatorStatus.UNKNOWN

    with pytest.raises(ValueError, match="unknown"):
        build_chip_context(current, previous, latest_close=CLOSES[-1])


def test_chip_context_rejects_out_of_order_dates() -> None:
    current = _distribution()
    previous = _distribution()

    with pytest.raises(ValueError, match="data_date"):
        build_chip_context(previous, current, latest_close=CLOSES[-1])


# ---------------------------------------------------------------------------
# 同口径连续比较
# ---------------------------------------------------------------------------


def test_chip_context_compares_same_convention_distributions() -> None:
    earlier = _distribution(frame=_frame().head(90), data_date=DATES[89])
    later = _distribution(frame=_frame(), data_date=DATES[-1])

    context = build_chip_context(later, earlier, latest_close=CLOSES[-1])

    assert context.symbol == SYMBOL
    assert context.source == SOURCE
    assert context.adjustment_mode == ADJUSTMENT
    assert context.data_date == DATES[-1]
    assert context.previous_data_date == DATES[89]
    assert context.dense_zone_shift in {"rising", "falling", "stable"}
    assert context.current_zone is not None
    assert context.previous_zone is not None
    assert context.price_vs_dense_zone in {"above", "inside", "below"}


def test_chip_context_is_unknown_without_a_previous_distribution() -> None:
    current = _distribution()

    context = build_chip_context(current, None, latest_close=CLOSES[-1])

    assert context.dense_zone_shift == "unknown"
    assert context.previous_zone is None
    assert context.current_zone is not None


def test_chip_context_shift_matches_the_dense_zone_displacement() -> None:
    """方向判定必须与密集区的实际位移一致，不允许自说自话。

    这里刻意不预设方向：真实切片的价格路径（11.34 ~ 25.68）在不同窗口下密集区
    落点不同，硬编码"应当上移"会把测试变成对数据的记忆而不是对逻辑的约束。
    """

    earlier = _distribution(frame=_frame().head(90), data_date=DATES[89])
    later = _distribution(frame=_frame(), data_date=DATES[-1])

    context = build_chip_context(later, earlier, latest_close=CLOSES[-1])

    assert context.current_zone is not None and context.previous_zone is not None
    moved = context.current_zone.price_low - context.previous_zone.price_low
    tolerance = context.previous_zone.price_low * 1e-3
    if moved > tolerance:
        assert context.dense_zone_shift == "rising"
    elif moved < -tolerance:
        assert context.dense_zone_shift == "falling"
    else:
        assert context.dense_zone_shift == "stable"


# ---------------------------------------------------------------------------
# 潜在支撑/压力：必须三方确认
# ---------------------------------------------------------------------------


def test_chip_levels_stay_unknown_without_triple_confirmation() -> None:
    """筹码密集区只有在价格结构、成交量、VWAP 同时确认时才可解释为支撑/压力。

    为什么：单看筹码密集区说"这里是支撑"没有任何依据 —— 主力可能早已换手。
    三方确认是把"算法估算"降级为"待验证假设"的最低门槛。
    """

    context = build_chip_context(_distribution(), None, latest_close=CLOSES[-1])

    unconfirmed = [
        (False, False, False),
        (True, False, False),
        (True, True, False),
        (True, False, True),
        (False, True, True),
    ]
    for structure, volume, vwap_ok in unconfirmed:
        view = chip_levels(
            context,
            price_structure_confirmed=structure,
            volume_confirmed=volume,
            vwap_confirmed=vwap_ok,
        )
        assert view.support is None
        assert view.resistance is None
        assert view.status is IndicatorStatus.UNKNOWN
        assert view.reason


def test_chip_levels_are_reported_only_with_triple_confirmation() -> None:
    context = build_chip_context(_distribution(), None, latest_close=CLOSES[-1])

    view = chip_levels(
        context,
        price_structure_confirmed=True,
        volume_confirmed=True,
        vwap_confirmed=True,
    )

    assert view.status is IndicatorStatus.OK
    assert view.support is not None or view.resistance is not None
    assert view.support is None or view.support > 0
    assert view.resistance is None or view.resistance > 0
    assert view.label == "algorithmic_estimate"
    assert view.reason


def test_chip_levels_never_promise_a_direction() -> None:
    """支撑/压力的措辞不得包含方向性承诺（买/卖/看多等）。"""

    context = build_chip_context(_distribution(), None, latest_close=CLOSES[-1])
    view = chip_levels(
        context,
        price_structure_confirmed=True,
        volume_confirmed=True,
        vwap_confirmed=True,
    )

    text = f"{view.reason} {view.label}".lower()
    for token in ("buy", "sell", "long", "short", "bullish", "bearish", "买", "卖"):
        assert token not in text


# ---------------------------------------------------------------------------
# 软证据边界：筹码改变不了动作
# ---------------------------------------------------------------------------


def test_chip_evidence_never_changes_the_resolved_action() -> None:
    """持有筹码证据、完全没有、或换成另一个密集区，风险层动作必须一致。

    为什么单独钉：筹码是**算法估算**。把它接进风险层最容易出的事故，就是某天因为
    一个估算出来的密集区，把 `no_action` 变成动作（或反过来）。这条用同一份 candidate
    只翻转筹码相关字段，直接比较风险层的 `action_after` —— 不跑整条 pipeline，但钉的
    是同一个不变量。
    """

    base = {"code": SYMBOL, "action_type": "no_action", "has_position": False}

    without_chip = apply_risk_overlay(dict(base))
    with_rising_zone = apply_risk_overlay(
        {
            **base,
            "chip_source": SOURCE,
            "chip_adjustment_mode": ADJUSTMENT,
            "chip_dense_zone_low": 15.68,
            "chip_dense_zone_high": 19.04,
            "chip_dense_zone_shift": "rising",
            "chip_price_vs_dense_zone": "above",
        }
    )
    with_falling_zone = apply_risk_overlay(
        {
            **base,
            "chip_source": SOURCE,
            "chip_adjustment_mode": ADJUSTMENT,
            "chip_dense_zone_low": 21.0,
            "chip_dense_zone_high": 24.5,
            "chip_dense_zone_shift": "falling",
            "chip_price_vs_dense_zone": "below",
        }
    )

    assert with_rising_zone.action_after == without_chip.action_after
    assert with_falling_zone.action_after == without_chip.action_after
    assert with_rising_zone.status is without_chip.status
    assert with_falling_zone.status is without_chip.status


def test_missing_chip_evidence_blocks_chip_levels_without_inventing_one() -> None:
    """筹码缺失时被阻断的是**筹码自己的结论**，而不是整条 setup。

    为什么这样划界：筹码是可选指标，缺它就阻断整个 setup 等于让一个估算能力绑架
    决策；但让它悄悄降级成"没有支撑/压力"又会让下游以为判断过了。所以正确的形态是
    —— `chip_levels` 返回 `unknown`、不给任何价位，且 `support`/`resistance` 都是
    `None`，调用方能看出"这里没有筹码结论"。
    """

    context = build_chip_context(_distribution(), None, latest_close=CLOSES[-1])
    assert context.current_zone is not None

    # 即便三个确认位都为真，缺"上一期"也不改变密集区本身的可读性；
    # 但只要有任一项未确认，价位就必须是空的。
    for structure, volume, vwap_ok in (
        (False, False, False),
        (True, True, False),
        (True, False, True),
        (False, True, True),
    ):
        view = chip_levels(
            context,
            price_structure_confirmed=structure,
            volume_confirmed=volume,
            vwap_confirmed=vwap_ok,
        )
        assert view.status is IndicatorStatus.UNKNOWN
        assert view.support is None and view.resistance is None

    # 无密集区可依据时同样是 unknown，而不是随便给一个价位。
    empty = replace(context, current_zone=None)
    view = chip_levels(
        empty,
        price_structure_confirmed=True,
        volume_confirmed=True,
        vwap_confirmed=True,
    )
    assert view.status is IndicatorStatus.UNKNOWN
    assert view.support is None and view.resistance is None
    assert view.reason
