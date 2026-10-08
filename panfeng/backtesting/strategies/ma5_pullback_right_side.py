"""Right-side MA5 pullback rule with fixed phase-4 thresholds."""

from __future__ import annotations

from panfeng.backtesting.strategies.base import AShareStrategyBase

_EPSILON = 1e-9


class MA5PullbackRightSideStrategy(AShareStrategyBase):
    def _should_enter(self, data) -> bool:
        close_price = self._line_value(data.close)
        low_price = self._line_value(data.low)
        ma5 = self._line_value(data.ma5)
        ma20 = self._line_value(data.ma20)
        rsi14 = self._line_value(data.rsi14)
        distance_ma20_pct = self._distance_ma20_pct(data)
        if (
            close_price is None
            or low_price is None
            or ma5 is None
            or ma20 is None
            or rsi14 is None
            or distance_ma20_pct is None
        ):
            return False
        if ma20 <= 0 or ma5 <= 0:
            return False
        if ma5 < ma20:
            return False
        if low_price - (ma5 * 1.015) > _EPSILON:
            return False
        if close_price + _EPSILON < ma5 or close_price - (ma5 * 1.03) > _EPSILON:
            return False
        if close_price >= (ma20 * 1.08) - _EPSILON:
            return False
        if rsi14 >= 80.0:
            return False
        return True


__all__ = ["MA5PullbackRightSideStrategy"]
