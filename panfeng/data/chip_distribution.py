"""筹码分布：把持久化的日线 OHLCV 适配成**算法估算**的价格-权重分布。

这个模块存在的理由，是让"筹码"这个词在下游只能是假设而不能是事实：

- 输出里不存在、也不允许存在"主力成本"这类字段。筹码分布只知道历史成交价和成交量
  落在哪里，不可能知道谁以什么成本持有。把最高权重区间叫做"主力成本"，等于把算法
  输出包装成市场从未打印过的信息 —— 这正是 fail-closed 要挡的事。它只能叫
  ``ChipDenseZone``，并且自带 ``label="algorithmic_estimate"``。
- ``source`` 与 ``adjustment_mode`` 是必填参数，不是可选注释。库里同一标的确实同时
  存在 ``hithink/forward``、``akshare/qfq``、``hithink/none`` 三组口径，跨口径比较
  得到的"变化"是口径差异而不是筹码变化，所以口径必须随产出一起流下去，由
  :mod:`panfeng.indicators.chip_context` 负责拒绝不一致的比较。

算法是经典三角分布：每个交易日的成交量按以典型价 ``(H+L+C)/3`` 为顶点的三角形摊到
当日的 ``[low, high]`` 区间，越早的成交按 ``decay`` 衰减（换手会让旧筹码稀释）。权重
总量因此等于"衰减后的成交量之和"，既不凭空创造也不丢失筹码。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

import pandas as pd

from panfeng.indicators.protocol import (
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
)

CHIP_ALGORITHM = "triangular_chip_distribution"
CHIP_ALGORITHM_VERSION = "1.0.0"

DEFAULT_BINS = 60
DEFAULT_DECAY = 0.99
DEFAULT_LOOKBACK = 120
MIN_SESSIONS = 20

#: 密集区判据：bin 权重达到平均权重的这个倍数才算"密集"。
DENSE_ZONE_MULTIPLE = 1.5

#: 密集区唯一的合法标签。任何更"确定"的表述都是伪造事实。
DENSE_ZONE_LABEL = "algorithmic_estimate"


@dataclass(frozen=True)
class ChipBin:
    """价格区间 ``[price_low, price_high]`` 上估算出的筹码权重。"""

    price_low: float
    price_high: float
    weight: float

    def to_dict(self) -> dict[str, float]:
        return {
            "price_low": self.price_low,
            "price_high": self.price_high,
            "weight": self.weight,
        }


@dataclass(frozen=True)
class ChipDenseZone:
    """算法估算的密集区 —— 一个待验证的假设，不是一个已知成本。"""

    price_low: float
    price_high: float
    weight: float
    share: float
    label: str = DENSE_ZONE_LABEL

    def to_dict(self) -> dict[str, object]:
        return {
            "price_low": self.price_low,
            "price_high": self.price_high,
            "weight": self.weight,
            "share": self.share,
            "label": self.label,
        }


@dataclass(frozen=True)
class ChipDistribution:
    symbol: str
    source: str
    algorithm: str
    algorithm_version: str
    parameters: Mapping[str, Any]
    window: int
    bins: tuple[ChipBin, ...]
    dense_zones: tuple[ChipDenseZone, ...]
    price_low: float
    price_high: float
    total_weight: float
    data_date: str
    adjustment_mode: str
    input_digest: str
    calculated_at: datetime
    status: IndicatorStatus
    confidence: float
    error: str | None = None

    def __post_init__(self) -> None:
        for field_name in (
            "symbol",
            "source",
            "algorithm",
            "algorithm_version",
            "data_date",
            "adjustment_mode",
            "input_digest",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        if not isinstance(self.status, IndicatorStatus):
            raise ValueError("status must be an IndicatorStatus")
        if self.status is IndicatorStatus.UNKNOWN:
            if self.bins or self.dense_zones or self.total_weight:
                raise ValueError("unknown chip distributions must not carry values")
            if not (self.error or "").strip():
                raise ValueError("unknown chip distributions must carry an error")
        elif self.error is not None:
            raise ValueError("ok chip distributions must not carry an error")

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "source": self.source,
            "algorithm": self.algorithm,
            "algorithm_version": self.algorithm_version,
            "parameters": dict(self.parameters),
            "window": self.window,
            "bins": [item.to_dict() for item in self.bins],
            "dense_zones": [item.to_dict() for item in self.dense_zones],
            "price_low": self.price_low,
            "price_high": self.price_high,
            "total_weight": self.total_weight,
            "data_date": self.data_date,
            "adjustment_mode": self.adjustment_mode,
            "input_digest": self.input_digest,
            "calculated_at": self.calculated_at.isoformat(),
            "status": self.status.value,
            "confidence": self.confidence,
            "error": self.error,
        }


def _positive_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")
    return value


def _required_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _triangle_cdf(x: float, low: float, high: float, apex: float) -> float:
    """以 ``apex`` 为顶点、底边 ``[low, high]`` 的三角分布 CDF。"""

    span = high - low
    if span <= 0:
        return 1.0 if x >= apex else 0.0
    if x <= low:
        return 0.0
    if x >= high:
        return 1.0
    scale = 2.0 / span
    if x <= apex:
        left = apex - low
        if left <= 0:
            return 0.0
        area = (x - low) - (apex * (x - low) - (x * x - low * low) / 2.0) / left
        return scale * area
    right = high - apex
    if right <= 0:
        return 1.0
    area = (high - x) - ((high * high - x * x) / 2.0 - apex * (high - x)) / right
    return 1.0 - scale * area


def _unknown(
    *,
    symbol: str,
    source: str,
    parameters: Mapping[str, Any],
    window: int,
    input_digest: str,
    adjustment_mode: str,
    data_date: str,
    confidence: float,
    error: str,
    calculated_at: datetime | None = None,
) -> ChipDistribution:
    return ChipDistribution(
        symbol=symbol,
        source=source,
        algorithm=CHIP_ALGORITHM,
        algorithm_version=CHIP_ALGORITHM_VERSION,
        parameters=parameters,
        window=max(1, window),
        bins=(),
        dense_zones=(),
        price_low=0.0,
        price_high=0.0,
        total_weight=0.0,
        data_date=data_date,
        adjustment_mode=adjustment_mode,
        input_digest=input_digest,
        calculated_at=calculated_at or now_utc(),
        status=IndicatorStatus.UNKNOWN,
        confidence=confidence,
        error=error,
    )


def _dense_zones(
    weights: list[float], edges: list[float], total: float
) -> tuple[ChipDenseZone, ...]:
    """把超过平均权重 ``DENSE_ZONE_MULTIPLE`` 倍的相邻 bin 并成密集区。"""

    if total <= 0:
        return ()
    threshold = (total / len(weights)) * DENSE_ZONE_MULTIPLE
    zones: list[ChipDenseZone] = []
    index = 0
    while index < len(weights):
        if weights[index] < threshold:
            index += 1
            continue
        end = index
        while end + 1 < len(weights) and weights[end + 1] >= threshold:
            end += 1
        zone_weight = sum(weights[index : end + 1])
        zones.append(
            ChipDenseZone(
                price_low=edges[index],
                price_high=edges[end + 1],
                weight=zone_weight,
                share=zone_weight / total,
            )
        )
        index = end + 1
    zones.sort(key=lambda zone: zone.weight, reverse=True)
    return tuple(zones)


def build_chip_distribution(
    frame: pd.DataFrame,
    *,
    symbol: str,
    source: str,
    adjustment_mode: str,
    data_date: str,
    bins: int = DEFAULT_BINS,
    decay: float = DEFAULT_DECAY,
    lookback: int = DEFAULT_LOOKBACK,
    min_sessions: int = MIN_SESSIONS,
    calculated_at: datetime | None = None,
) -> ChipDistribution:
    """把按时间升序排列的日线 OHLCV 适配成筹码分布。

    ``source`` / ``adjustment_mode`` / ``symbol`` / ``data_date`` 全部必填：缺少任何
    一个，这个分布就失去了可比性的前提，只能拒绝而不是替调用方猜一个默认值。
    """

    symbol = _required_text(symbol, "symbol")
    source = _required_text(source, "source")
    adjustment_mode = _required_text(adjustment_mode, "adjustment_mode")
    data_date = _required_text(data_date, "data_date")
    bins = _positive_int(bins, "bins")
    lookback = _positive_int(lookback, "lookback")
    min_sessions = _positive_int(min_sessions, "min_sessions")
    if isinstance(decay, bool) or not isinstance(decay, (int, float)):
        raise ValueError("decay must be a number in (0, 1]")
    decay = float(decay)
    if not 0.0 < decay <= 1.0:
        raise ValueError("decay must be a number in (0, 1]")

    parameters: dict[str, Any] = {
        "bins": bins,
        "decay": decay,
        "lookback": lookback,
        "min_sessions": min_sessions,
    }

    required = {"high", "low", "close", "volume"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"chip distribution input missing columns: {missing}")

    highs = pd.to_numeric(frame["high"], errors="coerce").tolist()
    lows = pd.to_numeric(frame["low"], errors="coerce").tolist()
    closes = pd.to_numeric(frame["close"], errors="coerce").tolist()
    volumes = pd.to_numeric(frame["volume"], errors="coerce").tolist()
    raw = [*highs, *lows, *closes, *volumes]
    digest = _payload_digest(highs, lows, closes, volumes)

    if not highs:
        return _unknown(
            symbol=symbol,
            source=source,
            parameters=parameters,
            window=min_sessions,
            input_digest=digest,
            adjustment_mode=adjustment_mode,
            data_date=data_date,
            confidence=0.0,
            error="chip distribution input is empty",
            calculated_at=calculated_at,
        )

    if any(value != value for value in raw):
        return _unknown(
            symbol=symbol,
            source=source,
            parameters=parameters,
            window=len(highs),
            input_digest=digest,
            adjustment_mode=adjustment_mode,
            data_date=data_date,
            confidence=0.0,
            error="chip distribution input contains missing bars",
            calculated_at=calculated_at,
        )

    if len(highs) < min_sessions:
        return _unknown(
            symbol=symbol,
            source=source,
            parameters=parameters,
            window=len(highs),
            input_digest=digest,
            adjustment_mode=adjustment_mode,
            data_date=data_date,
            confidence=confidence_from_depth(len(highs), min_sessions),
            error=f"chip distribution warm-up short: {len(highs)} of {min_sessions} sessions",
            calculated_at=calculated_at,
        )

    highs = [float(value) for value in highs[-lookback:]]
    lows = [float(value) for value in lows[-lookback:]]
    closes = [float(value) for value in closes[-lookback:]]
    volumes = [float(value) for value in volumes[-lookback:]]
    window = len(highs)

    if any(value < 0 for value in volumes) or sum(volumes) <= 0:
        return _unknown(
            symbol=symbol,
            source=source,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode,
            data_date=data_date,
            confidence=0.0,
            error="chip distribution window has no traded volume",
            calculated_at=calculated_at,
        )

    price_low = min(lows)
    price_high = max(highs)
    if price_high <= price_low:
        return _unknown(
            symbol=symbol,
            source=source,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode,
            data_date=data_date,
            confidence=0.0,
            error="chip distribution window has no price dispersion",
            calculated_at=calculated_at,
        )

    span = price_high - price_low
    edges = [price_low + span * index / bins for index in range(bins + 1)]
    weights = [0.0] * bins

    for index, (high, low, close, volume) in enumerate(
        zip(highs, lows, closes, volumes)
    ):
        days_ago = window - 1 - index
        contribution = volume * (decay**days_ago)
        if contribution <= 0:
            continue
        apex = (high + low + close) / 3.0
        previous = 0.0
        for slot in range(bins):
            current = _triangle_cdf(edges[slot + 1], low, high, apex)
            weights[slot] += contribution * max(0.0, current - previous)
            previous = current

    total_weight = sum(weights)
    if total_weight <= 0:
        return _unknown(
            symbol=symbol,
            source=source,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode,
            data_date=data_date,
            confidence=0.0,
            error="chip distribution produced no weight",
            calculated_at=calculated_at,
        )

    bin_items = tuple(
        ChipBin(price_low=edges[slot], price_high=edges[slot + 1], weight=weight)
        for slot, weight in enumerate(weights)
    )

    return ChipDistribution(
        symbol=symbol,
        source=source,
        algorithm=CHIP_ALGORITHM,
        algorithm_version=CHIP_ALGORITHM_VERSION,
        parameters=parameters,
        window=window,
        bins=bin_items,
        dense_zones=_dense_zones(weights, edges, total_weight),
        price_low=price_low,
        price_high=price_high,
        total_weight=total_weight,
        data_date=data_date,
        adjustment_mode=adjustment_mode,
        input_digest=digest,
        calculated_at=calculated_at or now_utc(),
        status=IndicatorStatus.OK,
        confidence=confidence_from_depth(window, lookback),
    )


def _payload_digest(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
) -> str:
    """摘要必须覆盖全部输入序列，任何一根 K 线变化都要改变它。

    缺失值按 ``nan`` 参与摘要而不是被剔除：把缺失的一根删掉再算，会让"同一批输入
    少了一根"和"输入完全一致"得到同一个摘要。
    """

    payload = [*highs, *lows, *closes, *volumes]
    return slice_digest([float(value) for value in payload])


__all__ = [
    "CHIP_ALGORITHM",
    "CHIP_ALGORITHM_VERSION",
    "DENSE_ZONE_LABEL",
    "ChipBin",
    "ChipDenseZone",
    "ChipDistribution",
    "build_chip_distribution",
]
