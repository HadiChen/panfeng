"""顶部结构：一个**组合**信号，但每个成分都必须能被独立复算。

"顶部"很容易变成看图说话 —— 随手一指就能说这里是顶。所以这里不输出任何主观
判断，只输出四个由窗口内真实 OHLCV 直接算出的量，再加一个把它们的与运算：

- ``position_in_window``：当前收盘在窗口价格区间里的分位。越高说明越"高位"。
- ``close_position_in_range``：当根收盘落在当根 ``[low, high]`` 的哪个位置。偏低
  意味着冲高之后被卖回，是长上影的量化形式。
- ``volume_ratio``：当根成交量相对窗口均量的倍数。放量才有承接/派发的含义。
- ``lower_highs``：窗口内的高点是否依次下移（辅助信号，不参与 flag）。

``top_structure`` 为真，当且仅当：高位 **且** 收盘偏弱 **且** 放量。三个阈值都是
模块常量，改动它们会改变结论，所以它们和算法的其他参数一起写进产出的
``parameters`` 里，而不是散落在代码里。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

import pandas as pd

from .protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

TOP_STRUCTURE_ALGORITHM = "top_structure_composite"
TOP_STRUCTURE_ALGORITHM_VERSION = "1.0.0"

#: 三条件阈值。改这些数字等于改结论，所以必须随 parameters 一起留痕。
HIGH_POSITION_THRESHOLD = 0.7
WEAK_CLOSE_THRESHOLD = 0.4
VOLUME_EXPANSION_THRESHOLD = 1.2


def _positive_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")
    return value


def _required_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def top_structure(
    *,
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    window: int = 20,
    data_date: str,
    adjustment_mode: str,
    calculated_at: datetime | None = None,
) -> IndicatorResult:
    """按窗口内的 OHLCV 计算顶部结构组合信号。"""

    window = _positive_int(window, "window")
    adjustment_mode = _required_text(adjustment_mode, "adjustment_mode")
    data_date = _required_text(data_date, "data_date")

    parameters: Mapping[str, Any] = {
        "window": window,
        "high_position_threshold": HIGH_POSITION_THRESHOLD,
        "weak_close_threshold": WEAK_CLOSE_THRESHOLD,
        "volume_expansion_threshold": VOLUME_EXPANSION_THRESHOLD,
    }

    highs = pd.to_numeric(high, errors="coerce").tolist()
    lows = pd.to_numeric(low, errors="coerce").tolist()
    closes = pd.to_numeric(close, errors="coerce").tolist()
    volumes = pd.to_numeric(volume, errors="coerce").tolist()
    digest = slice_digest(
        [float(value) for value in [*highs, *lows, *closes, *volumes]]
    )

    def _unknown(error: str, confidence: float) -> IndicatorResult:
        return unknown_result(
            name="top_structure",
            algorithm=TOP_STRUCTURE_ALGORITHM,
            algorithm_version=TOP_STRUCTURE_ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode,
            data_date=data_date,
            confidence=confidence,
            error=error,
        )

    lengths = {len(highs), len(lows), len(closes), len(volumes)}
    if len(lengths) != 1 or not lengths or 0 in lengths:
        return _unknown(
            "top structure input series have mismatched or empty lengths", 0.0
        )

    if any(value != value for value in [*highs, *lows, *closes, *volumes]):
        return _unknown("top structure input contains missing bars", 0.0)

    if len(closes) < window:
        return _unknown(
            f"top structure warm-up short: {len(closes)} of {window} sessions",
            confidence_from_depth(len(closes), window),
        )

    window_highs = [float(value) for value in highs[-window:]]
    window_lows = [float(value) for value in lows[-window:]]
    window_closes = [float(value) for value in closes[-window:]]
    window_volumes = [float(value) for value in volumes[-window:]]

    price_low = min(window_lows)
    price_high = max(window_highs)
    if price_high <= price_low:
        return _unknown(
            "top structure window has no price dispersion",
            confidence_from_depth(len(closes), window),
        )

    session_high = window_highs[-1]
    session_low = window_lows[-1]
    if session_high <= session_low:
        return _unknown(
            "top structure session has no intraday range",
            confidence_from_depth(len(closes), window),
        )

    position_in_window = (window_closes[-1] - price_low) / (price_high - price_low)
    close_position_in_range = (window_closes[-1] - session_low) / (
        session_high - session_low
    )

    mean_volume = sum(window_volumes) / len(window_volumes)
    if mean_volume <= 0:
        return _unknown(
            "top structure window has no traded volume",
            confidence_from_depth(len(closes), window),
        )
    volume_ratio = window_volumes[-1] / mean_volume

    previous_high = max(window_highs[:-1])
    lower_highs = session_high < previous_high

    flag = (
        position_in_window >= HIGH_POSITION_THRESHOLD
        and close_position_in_range <= WEAK_CLOSE_THRESHOLD
        and volume_ratio >= VOLUME_EXPANSION_THRESHOLD
    )

    return IndicatorResult(
        name="top_structure",
        status=IndicatorStatus.OK,
        algorithm=TOP_STRUCTURE_ALGORITHM,
        algorithm_version=TOP_STRUCTURE_ALGORITHM_VERSION,
        parameters=parameters,
        window=window,
        input_digest=digest,
        adjustment_mode=adjustment_mode,
        data_date=data_date,
        calculated_at=calculated_at or now_utc(),
        confidence=confidence_from_depth(len(closes), window),
        values={
            "position_in_window": position_in_window,
            "close_position_in_range": close_position_in_range,
            "volume_ratio": volume_ratio,
            "price_low": price_low,
            "price_high": price_high,
            "lower_highs": lower_highs,
            "top_structure": flag,
        },
    )


__all__ = [
    "HIGH_POSITION_THRESHOLD",
    "TOP_STRUCTURE_ALGORITHM",
    "TOP_STRUCTURE_ALGORITHM_VERSION",
    "VOLUME_EXPANSION_THRESHOLD",
    "WEAK_CLOSE_THRESHOLD",
    "top_structure",
]
