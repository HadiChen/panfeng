""":term:`VCP` 上下文：五类"压缩后蓄势"线索的辅助证据生产者（P2-4）。

这里刻意只回答"线索在不在"，不回答"该不该买"：

- 五类线索（均线黏合、布林收口、振幅递减、量能递减、突破温和放量）都是同一批
  日线 OHLCV 的确定性重算，任何一条单独出现都不构成买点 —— VCP 只允许作为
  ``compression_turn`` 的辅助确认和解释证据，不得单独生成候选、买点、失效位、
  止损线、结构阶段、预算或账户动作。组合裁决在 ``setup_evaluator`` 里，而且
  永远是 ``required=False`` 的支撑项。
- 阈值全部是**显式参数**而不是隐藏常量：黏合阈值、收口比例、递减比例、温和放量
  区间随结果一起保存，报告层可以直接引用"为什么这算收口"。
- 预热不足或输入缺失时输出 ``unknown``，绝不用部分线索凑一个"看起来像 VCP"的
  结论。
"""

from __future__ import annotations

from panfeng.indicators.protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)
import pandas as pd

VCP_ALGORITHM = "vcp_five_clue_context"
VCP_ALGORITHM_VERSION = "1.0.0"

#: 均线黏合：MA5/MA20/MA60 相互价差相对收盘价的最大百分比不超过该值。
MA_CONVERGENCE_THRESHOLD = 0.05

#: 布林收口：当前带宽不大于趋势窗口前带宽的该比例。
BOLLINGER_SQUEEZE_RATIO = 0.8

#: 振幅/量能递减：近窗均值不大于前窗均值的该比例。
CONTRACTION_RATIO = 0.8

#: 突破温和放量：突破日 volume_ratio_5 落在该闭区间内（放量但不失控）。
MODERATE_VOLUME_LOW = 1.0
MODERATE_VOLUME_HIGH = 2.5

#: 辅助确认需要的最少线索数（组合裁决用它，永远不单独触发动作）。
VCP_CONFIRM_MIN_CLUES = 3

DEFAULT_MA_SHORT = 5
DEFAULT_MA_MID = 20
DEFAULT_MA_LONG = 60
DEFAULT_RANGE_WINDOW = 10
DEFAULT_BREAKOUT_LOOKBACK = 20
#: MA60 + 布林趋势窗 + 突破回看 的最大预热需求。
MIN_SESSIONS = DEFAULT_MA_LONG + 1


def _ratio(later: float, earlier: float) -> float | None:
    """三态比率：``earlier`` 不可测（非正或 NaN）→ ``None``，绝不冒充 0。"""

    if earlier != earlier or earlier <= 0 or later != later:
        return None
    return later / earlier


def vcp_context(
    frame: pd.DataFrame,
    *,
    data_date: str,
    adjustment_mode: str,
    ma_short: int = DEFAULT_MA_SHORT,
    ma_mid: int = DEFAULT_MA_MID,
    ma_long: int = DEFAULT_MA_LONG,
    range_window: int = DEFAULT_RANGE_WINDOW,
    breakout_lookback: int = DEFAULT_BREAKOUT_LOOKBACK,
) -> IndicatorResult:
    """从日线 OHLCV 计算五类 VCP 线索；任何一类都不单独构成交易依据。"""

    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    for name, value in (
        ("ma_short", ma_short),
        ("ma_mid", ma_mid),
        ("ma_long", ma_long),
        ("range_window", range_window),
        ("breakout_lookback", breakout_lookback),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")

    parameters = {
        "ma_convergence_threshold": MA_CONVERGENCE_THRESHOLD,
        "bollinger_squeeze_ratio": BOLLINGER_SQUEEZE_RATIO,
        "contraction_ratio": CONTRACTION_RATIO,
        "moderate_volume_low": MODERATE_VOLUME_LOW,
        "moderate_volume_high": MODERATE_VOLUME_HIGH,
        "vcp_confirm_min_clues": VCP_CONFIRM_MIN_CLUES,
        "ma_short": ma_short,
        "ma_mid": ma_mid,
        "ma_long": ma_long,
        "range_window": range_window,
        "breakout_lookback": breakout_lookback,
    }

    required = {"high", "low", "close", "volume"}
    missing = sorted(required - set(frame.columns))
    if missing:
        # 辅助证据缺输入时降级 unknown 而不是 raise（与 anchored_vwap 同一纪律）：
        # 个别列缺失不该炸掉整条生产链。
        return unknown_result(
            name="vcp_context",
            algorithm=VCP_ALGORITHM,
            algorithm_version=VCP_ALGORITHM_VERSION,
            parameters=parameters,
            window=len(frame),
            input_digest=slice_digest([]),
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error=f"vcp context input missing columns: {missing}",
        )

    highs = pd.to_numeric(frame["high"], errors="coerce").tolist()
    lows = pd.to_numeric(frame["low"], errors="coerce").tolist()
    closes = pd.to_numeric(frame["close"], errors="coerce").tolist()
    volumes = pd.to_numeric(frame["volume"], errors="coerce").tolist()
    payload: list[float] = []
    for row in zip(highs, lows, closes, volumes, strict=False):
        payload.extend(float(value) for value in row)
    digest = slice_digest(payload)

    def unknown(error: str, confidence: float = 0.0) -> IndicatorResult:
        return unknown_result(
            name="vcp_context",
            algorithm=VCP_ALGORITHM,
            algorithm_version=VCP_ALGORITHM_VERSION,
            parameters=parameters,
            window=len(closes),
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence,
            error=error,
        )

    if any(value != value for value in payload):
        return unknown("vcp context input contains missing bars")
    count = len(closes)
    if count < MIN_SESSIONS:
        return unknown(
            f"vcp context warm-up short: {count} of {MIN_SESSIONS} sessions",
            confidence=confidence_from_depth(count, MIN_SESSIONS),
        )

    series = pd.Series([float(value) for value in closes], dtype=float)
    ma_short_s = series.rolling(ma_short, min_periods=ma_short).mean()
    ma_mid_s = series.rolling(ma_mid, min_periods=ma_mid).mean()
    ma_long_s = series.rolling(ma_long, min_periods=ma_long).mean()

    latest_close = float(closes[-1])
    mas = (ma_short_s.iloc[-1], ma_mid_s.iloc[-1], ma_long_s.iloc[-1])
    ma_spread_pct = (max(mas) - min(mas)) / latest_close if latest_close else 0.0
    ma_convergence = bool(ma_spread_pct <= MA_CONVERGENCE_THRESHOLD)

    # 布林带宽趋势：与 volatility.bollinger 同口径（总体标准差、同一窗口）。
    roll_mean = series.rolling(ma_mid, min_periods=ma_mid).mean()
    roll_std = series.rolling(ma_mid, min_periods=ma_mid).std(ddof=0)
    bandwidth = (2.0 * 2.0 * roll_std) / roll_mean
    trend_window = max(1, ma_mid // 2)
    bandwidth_now = bandwidth.iloc[-1]
    bandwidth_before = bandwidth.iloc[-1 - trend_window]
    bollinger_squeeze = bool(
        bandwidth_now == bandwidth_now
        and bandwidth_before == bandwidth_before
        and bandwidth_now <= bandwidth_before * BOLLINGER_SQUEEZE_RATIO
    )

    high_s = pd.Series([float(value) for value in highs], dtype=float)
    low_s = pd.Series([float(value) for value in lows], dtype=float)
    amplitude = (high_s - low_s) / series
    amplitude_recent = float(amplitude.iloc[-range_window:].mean())
    amplitude_prior = float(amplitude.iloc[-2 * range_window : -range_window].mean())
    amplitude_ratio = _ratio(amplitude_recent, amplitude_prior)
    # 比率为 0（连续一字板/完全持平）是最强收缩形态，必须算收缩；
    # 只有"不可测"（None）才不算证据，不冒充 False。
    range_contraction = bool(
        amplitude_ratio is not None and amplitude_ratio <= CONTRACTION_RATIO
    )

    volume_s = pd.Series([float(value) for value in volumes], dtype=float)
    volume_recent = float(volume_s.iloc[-ma_short:].mean())
    volume_prior = float(volume_s.iloc[-2 * ma_short : -ma_short].mean())
    volume_ratio = _ratio(volume_recent, volume_prior)
    volume_contraction = bool(
        volume_ratio is not None and volume_ratio <= CONTRACTION_RATIO
    )

    # 突破温和放量：收盘价站上前 N 日高点（不含当日），量比处于温和区间。
    prior_high = float(high_s.iloc[-1 - breakout_lookback : -1].max())
    vol_ma5 = volume_s.rolling(ma_short, min_periods=ma_short).mean()
    volume_ratio_5 = float(
        (volume_s.iloc[-1] / vol_ma5.iloc[-1]) if vol_ma5.iloc[-1] else 0.0
    )
    breakout_moderate_volume = bool(
        latest_close > prior_high
        and MODERATE_VOLUME_LOW <= volume_ratio_5 <= MODERATE_VOLUME_HIGH
    )

    clues = {
        "ma_convergence": ma_convergence,
        "bollinger_squeeze": bollinger_squeeze,
        "range_contraction": range_contraction,
        "volume_contraction": volume_contraction,
        "breakout_moderate_volume": breakout_moderate_volume,
    }
    clues_met = sum(1 for met in clues.values() if met)

    return IndicatorResult(
        name="vcp_context",
        status=IndicatorStatus.OK,
        algorithm=VCP_ALGORITHM,
        algorithm_version=VCP_ALGORITHM_VERSION,
        parameters=parameters,
        window=count,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=now_utc(),
        confidence=confidence_from_depth(count, MIN_SESSIONS),
        values={
            **clues,
            "clues_met": clues_met,
            "confirm_min_clues": VCP_CONFIRM_MIN_CLUES,
            "ma_spread_pct": ma_spread_pct,
            "bandwidth_ratio": _ratio(bandwidth_now, bandwidth_before)
            if bandwidth_before == bandwidth_before
            else None,
            "amplitude_ratio": amplitude_ratio,
            "volume_ratio": volume_ratio,
            "volume_ratio_5": volume_ratio_5,
            "prior_breakout_high": prior_high,
        },
    )


__all__ = [
    "BOLLINGER_SQUEEZE_RATIO",
    "CONTRACTION_RATIO",
    "MA_CONVERGENCE_THRESHOLD",
    "MIN_SESSIONS",
    "MODERATE_VOLUME_HIGH",
    "MODERATE_VOLUME_LOW",
    "VCP_ALGORITHM",
    "VCP_ALGORITHM_VERSION",
    "VCP_CONFIRM_MIN_CLUES",
    "vcp_context",
]
