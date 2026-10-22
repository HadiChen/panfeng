"""Sector prelaunch proxy rule gated by explicit watchlist groups."""

from __future__ import annotations

import math

from panfeng.backtesting.strategies.base import AShareStrategyBase

_EPSILON = 1e-9


class SectorPrelaunchStarterStrategy(AShareStrategyBase):
    def __init__(self) -> None:
        super().__init__()
        if self._allowed_groups is None or not self._allowed_groups:
            raise ValueError(
                "allowed_groups must be provided for sector prelaunch backtests"
            )

    def _should_enter(self, data) -> bool:
        close_price = self._line_value(data.close)
        ma5 = self._line_value(data.ma5)
        ma20 = self._line_value(data.ma20)
        rsi14 = self._line_value(data.rsi14)
        distance_ma20_pct = self._distance_ma20_pct(data)
        volume_ratio = self._volume_ratio(data)
        if (
            close_price is None
            or ma5 is None
            or ma20 is None
            or rsi14 is None
            or distance_ma20_pct is None
            or volume_ratio is None
        ):
            return False
        if ma20 <= 0 or ma5 <= 0:
            return False
        if not self._ma5_crossed_up_today(data):
            return False
        if close_price + _EPSILON < ma20 or close_price - (ma20 * 1.05) > _EPSILON:
            return False
        if volume_ratio + _EPSILON < 1.0 or volume_ratio - 1.8 > _EPSILON:
            return False
        if rsi14 < 50.0 or rsi14 >= 75.0:
            return False
        if close_price >= (ma20 * 1.08) - _EPSILON:
            return False
        return True

    def _ma5_crossed_up_today(self, data) -> bool:
        if len(data) < 2:
            return False
        previous_ma5 = _historical_value(data.ma5, 1)
        previous_ma20 = _historical_value(data.ma20, 1)
        current_ma5 = self._line_value(data.ma5)
        current_ma20 = self._line_value(data.ma20)
        if (
            previous_ma5 is None
            or previous_ma20 is None
            or current_ma5 is None
            or current_ma20 is None
        ):
            return False
        return previous_ma5 < previous_ma20 and current_ma5 > current_ma20

    def _volume_ratio(self, data) -> float | None:
        if len(data) < 6:
            return None
        current_volume = self._line_value(data.volume)
        if current_volume is None or current_volume <= 0:
            return None
        previous_volumes = []
        for offset in range(1, 6):
            value = _historical_value(data.volume, offset)
            if value is None or value <= 0:
                return None
            previous_volumes.append(value)
        return current_volume / (sum(previous_volumes) / len(previous_volumes))


def _historical_value(line, offset: int) -> float | None:
    try:
        value = float(line[-offset])
    except (TypeError, ValueError, IndexError):
        return None
    if not math.isfinite(value):
        return None
    return value


__all__ = ["SectorPrelaunchStarterStrategy"]
