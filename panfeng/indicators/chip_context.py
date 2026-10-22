"""同口径连续比较，以及筹码密集区到"潜在支撑/压力"的降级通路。

两件事在这里被强制：

1. **只有同口径才可比较**。筹码分布记录了自己的 ``symbol`` / ``source`` /
   ``adjustment_mode`` / ``algorithm_version`` / ``bins``。任何一项不同，两个分布的
   差异就同时包含了口径差异，无法归因，所以 :func:`build_chip_context` 直接拒绝。
   库里同一标的确实存在 ``hithink/forward``、``akshare/qfq``、``hithink/none`` 三组
   口径 —— 这不是假想风险。

2. **密集区不能直接叫支撑/压力**。筹码是历史成交的估算，主力可能早已换手，单看
   密集区说"这里是支撑"没有依据。所以只有价格结构、成交量、VWAP **同时**确认时，
   :func:`chip_levels` 才输出价位，而且输出始终带着 ``algorithmic_estimate`` 标签和
   一句说明 —— 它是"待验证假设"，不是结论。缺任何一项都只能是 ``unknown``。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from panfeng.data.chip_distribution import (
    DENSE_ZONE_LABEL,
    ChipDenseZone,
    ChipDistribution,
)
from panfeng.indicators.protocol import IndicatorStatus

#: 密集区位移小于这个相对幅度就算"稳定"，避免把噪声读成方向。
SHIFT_TOLERANCE = 1e-3

DENSE_ZONE_CONFIRMED_REASON = (
    "algorithmic dense zone corroborated by price structure, volume and vwap"
)
DENSE_ZONE_UNCONFIRMED_REASON = (
    "chip levels need price structure, volume and vwap confirmation"
)
DENSE_ZONE_MISSING_REASON = "no algorithmic dense zone to place a level"


@dataclass(frozen=True)
class ChipContext:
    """同一口径下两个筹码分布的连续比较结果。"""

    symbol: str
    source: str
    algorithm: str
    algorithm_version: str
    adjustment_mode: str
    data_date: str
    previous_data_date: str | None
    current_zone: ChipDenseZone | None
    previous_zone: ChipDenseZone | None
    dense_zone_shift: str
    price_vs_dense_zone: str
    latest_close: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "source": self.source,
            "algorithm": self.algorithm,
            "algorithm_version": self.algorithm_version,
            "adjustment_mode": self.adjustment_mode,
            "data_date": self.data_date,
            "previous_data_date": self.previous_data_date,
            "current_zone": self.current_zone.to_dict() if self.current_zone else None,
            "previous_zone": (
                self.previous_zone.to_dict() if self.previous_zone else None
            ),
            "dense_zone_shift": self.dense_zone_shift,
            "price_vs_dense_zone": self.price_vs_dense_zone,
            "latest_close": self.latest_close,
        }


@dataclass(frozen=True)
class ChipLevelView:
    """密集区降级后的支撑/压力读数 —— 永远是待验证假设。"""

    status: IndicatorStatus
    support: float | None
    resistance: float | None
    label: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "support": self.support,
            "resistance": self.resistance,
            "label": self.label,
            "reason": self.reason,
        }


def _reject(current: ChipDistribution, previous: ChipDistribution) -> None:
    """口径不一致就直接拒绝 —— 跨口径的差异无法归因。"""

    if previous.symbol != current.symbol:
        raise ValueError(
            "chip context requires the same symbol: "
            f"{previous.symbol!r} != {current.symbol!r}"
        )
    if previous.source != current.source:
        raise ValueError(
            "chip context requires the same source: "
            f"{previous.source!r} != {current.source!r}"
        )
    if previous.adjustment_mode != current.adjustment_mode:
        raise ValueError(
            "chip context requires the same adjustment_mode: "
            f"{previous.adjustment_mode!r} != {current.adjustment_mode!r}"
        )
    if previous.algorithm != current.algorithm:
        raise ValueError(
            "chip context requires the same algorithm: "
            f"{previous.algorithm!r} != {current.algorithm!r}"
        )
    if previous.algorithm_version != current.algorithm_version:
        raise ValueError(
            "chip context requires the same algorithm_version: "
            f"{previous.algorithm_version!r} != {current.algorithm_version!r}"
        )
    if len(previous.bins) != len(current.bins):
        raise ValueError(
            "chip context requires the same bins: "
            f"{len(previous.bins)} != {len(current.bins)}"
        )
    if previous.data_date >= current.data_date:
        raise ValueError(
            "chip context requires previous data_date to be earlier than current: "
            f"{previous.data_date!r} is not before {current.data_date!r}"
        )


def _shift(current: ChipDenseZone | None, previous: ChipDenseZone | None) -> str:
    if current is None or previous is None:
        return "unknown"
    tolerance = previous.price_low * SHIFT_TOLERANCE
    moved = current.price_low - previous.price_low
    if moved > tolerance:
        return "rising"
    if moved < -tolerance:
        return "falling"
    return "stable"


def _relative_position(zone: ChipDenseZone | None, latest_close: float | None) -> str:
    if zone is None or latest_close is None:
        return "unknown"
    if latest_close > zone.price_high:
        return "above"
    if latest_close < zone.price_low:
        return "below"
    return "inside"


def build_chip_context(
    current: ChipDistribution,
    previous: ChipDistribution | None,
    *,
    latest_close: float | None,
) -> ChipContext:
    """同口径连续比较当前与上一期筹码分布。

    ``previous`` 允许为 ``None``（首次计算），此时位移与相对位置都是 ``unknown``，
    而不是拿自己跟自己比出一个假的"稳定"。
    """

    if current.status is not IndicatorStatus.OK:
        raise ValueError("chip context requires an ok current distribution")
    if previous is not None:
        if previous.status is not IndicatorStatus.OK:
            raise ValueError(
                "chip context requires an ok previous distribution, got unknown"
            )
        _reject(current, previous)

    current_zone = current.dense_zones[0] if current.dense_zones else None
    previous_zone = (
        previous.dense_zones[0] if previous and previous.dense_zones else None
    )
    close = float(latest_close) if latest_close is not None else None

    return ChipContext(
        symbol=current.symbol,
        source=current.source,
        algorithm=current.algorithm,
        algorithm_version=current.algorithm_version,
        adjustment_mode=current.adjustment_mode,
        data_date=current.data_date,
        previous_data_date=previous.data_date if previous else None,
        current_zone=current_zone,
        previous_zone=previous_zone,
        dense_zone_shift=_shift(current_zone, previous_zone),
        price_vs_dense_zone=_relative_position(current_zone, close),
        latest_close=close,
    )


def chip_levels(
    context: ChipContext,
    *,
    price_structure_confirmed: bool,
    volume_confirmed: bool,
    vwap_confirmed: bool,
) -> ChipLevelView:
    """把密集区降级为"潜在支撑/压力"，前提是三方同时确认。

    三个布尔量必须由**上游各自的证据**给出，不能由本函数推断：它们代表"价格结构、
    成交量和 VWAP 是否独立地指向同一个价位区"。缺任何一项，本函数只能返回
    ``unknown``，并且不给出任何价位 —— 否则筹码就单独生成了一个方向性结论。
    """

    zone = context.current_zone
    if zone is None:
        return ChipLevelView(
            status=IndicatorStatus.UNKNOWN,
            support=None,
            resistance=None,
            label=DENSE_ZONE_LABEL,
            reason=DENSE_ZONE_MISSING_REASON,
        )
    if not (price_structure_confirmed and volume_confirmed and vwap_confirmed):
        return ChipLevelView(
            status=IndicatorStatus.UNKNOWN,
            support=None,
            resistance=None,
            label=DENSE_ZONE_LABEL,
            reason=DENSE_ZONE_UNCONFIRMED_REASON,
        )

    close = context.latest_close
    if close is None:
        support, resistance = zone.price_low, zone.price_high
    elif close > zone.price_high:
        support, resistance = zone.price_high, None
    elif close < zone.price_low:
        support, resistance = None, zone.price_low
    else:
        support, resistance = zone.price_low, zone.price_high

    return ChipLevelView(
        status=IndicatorStatus.OK,
        support=support,
        resistance=resistance,
        label=DENSE_ZONE_LABEL,
        reason=DENSE_ZONE_CONFIRMED_REASON,
    )


__all__ = [
    "ChipContext",
    "ChipLevelView",
    "build_chip_context",
    "chip_levels",
]
