"""Trend breakout rule with non-lookahead prior-high and pullback window."""

from __future__ import annotations

from dataclasses import dataclass

from panfeng.backtesting.strategies.base import AShareStrategyBase

_EPSILON = 1e-9


@dataclass
class _BreakoutState:
    trigger_length: int


class TrendBreakoutPullbackStrategy(AShareStrategyBase):
    def __init__(self) -> None:
        super().__init__()
        self._breakout_states: dict[str, _BreakoutState] = {}

    def _observe_bar(self, data) -> None:
        symbol = self._symbol(data)
        if self._is_breakout_signal(data):
            self._breakout_states[symbol] = _BreakoutState(trigger_length=len(data))

    def _should_enter(self, data) -> bool:
        symbol = self._symbol(data)
        if self._is_breakout_signal(data):
            return True

        close_price = self._line_value(data.close)
        low_price = self._line_value(data.low)
        ma20 = self._line_value(data.ma20)
        rsi14 = self._line_value(data.rsi14)
        if close_price is None or low_price is None or ma20 is None or rsi14 is None:
            return False
        if ma20 <= 0:
            return False

        state = self._breakout_states.get(symbol)
        if state is None:
            return False
        age = len(data) - state.trigger_length
        if age > 10:
            del self._breakout_states[symbol]
            return False
        if age < 1:
            return False
        if close_price >= (ma20 * 1.08) - _EPSILON or rsi14 >= 80.0:
            return False
        if low_price - (ma20 * 1.01) > _EPSILON:
            return False
        if close_price + _EPSILON < ma20 or close_price - (ma20 * 1.03) > _EPSILON:
            return False
        return True

    def _on_order_finalized(self, order, meta) -> None:
        del meta
        if order.isbuy() and order.status == order.Completed:
            self._breakout_states.pop(self._symbol(order.data), None)

    def _is_breakout_signal(self, data) -> bool:
        close_price = self._line_value(data.close)
        ma20 = self._line_value(data.ma20)
        rsi14 = self._line_value(data.rsi14)
        distance_ma20_pct = self._distance_ma20_pct(data)
        prior_high_20 = self._prior_high_20(data)
        if (
            close_price is None
            or ma20 is None
            or rsi14 is None
            or distance_ma20_pct is None
            or prior_high_20 is None
        ):
            return False
        if ma20 <= 0:
            return False
        return (
            close_price > prior_high_20
            and close_price < (ma20 * 1.08) - _EPSILON
            and rsi14 < 80.0
        )


__all__ = ["TrendBreakoutPullbackStrategy"]
