"""Mean-reversion repair strategy (batch 39, P3-1c / TODO:734-735).

小仓修复候选的回测版：只在「下跌动能衰减 + 止跌证据 + 失效位清晰」三要素
同时成立时入场——
  动能衰减：MA60 五日斜率较前一日回升（仍在零下也可）；
  止跌证据：收盘站回 MA5（昨收在昨 MA5 之下、今收在今 MA5 之上）；
  不接刀：RSI14 前值 < 35 且回升，且今日收盘未创 20 日收盘新低；
失效位：入场时点的 20 日收盘低点，收盘跌破即离场；MA20 失守同离场。

板块弱势 veto 在生产 setup_evaluator 侧覆盖（回测 feed 无板块数据，
不伪造板块条件）。仓位刻意保守（position_cash_pct=0.1，"小仓修复"）。
"""

from __future__ import annotations

import math

from panfeng.backtesting.strategies.base import AShareStrategyBase

_EPSILON = 1e-9


class MeanReversionRepairStrategy(AShareStrategyBase):
    params: tuple = (
        ("position_cash_pct", 0.1),
        ("max_positions", 3),
        ("trading_start_date", None),
        ("allowed_groups", None),
        ("allowed_market_regimes", ("trend", "range")),
        ("warmup_bars", 60),
        ("rsi_bottom_threshold", 35.0),
        ("slope_lookback", 5),
    )

    def __init__(self) -> None:
        super().__init__()
        self._entry_invalidation: dict[str, float] = {}

    def _should_enter(self, data) -> bool:
        close = self._line_value(data.close)
        prev_close = self._ago(data.close, 1)
        ma5 = self._line_value(data.ma5)
        ma5_prev = self._ago(data.ma5, 1)
        ma60 = self._line_value(data.ma60)
        ma60_prev = self._ago(data.ma60, 1)
        ma60_lookback = self._ago(data.ma60, self.p.slope_lookback)
        ma60_lookback_prev = self._ago(data.ma60, self.p.slope_lookback + 1)
        rsi14 = self._line_value(data.rsi14)
        rsi14_prev = self._ago(data.rsi14, 1)
        low_20 = self._closing_low_20(data, ago=0)
        if close is None or prev_close is None:
            return False
        if ma5 is None or ma5_prev is None:
            return False
        if ma60 is None or ma60_prev is None:
            return False
        if ma60_lookback is None or ma60_lookback_prev is None:
            return False
        if rsi14 is None or rsi14_prev is None or low_20 is None:
            return False
        # 动能衰减：MA60 五日斜率较前一日回升（下行变缓，可在零下）。
        slope_now = self._slope_pct(ma60, ma60_lookback)
        slope_prev = self._slope_pct(ma60_prev, ma60_lookback_prev)
        if slope_now is None or slope_prev is None or slope_now <= slope_prev:
            return False
        # 止跌证据：昨收在昨 MA5 之下、今收在今 MA5 之上（收盘口径站回）。
        if not (prev_close <= ma5_prev and close > ma5):
            return False
        # 不接刀：RSI14 前值 < 阈值且回升。
        if rsi14_prev >= self.p.rsi_bottom_threshold:
            return False
        if rsi14 <= rsi14_prev:
            return False
        # 失效位清晰：今日收盘未创 20 日收盘新低。
        if close <= low_20 + _EPSILON:
            return False
        return True

    def _should_exit_on_ma20(self, data) -> bool:
        if super()._should_exit_on_ma20(data):
            return True
        symbol = self._symbol(data)
        invalidation = self._entry_invalidation.get(symbol)
        close = self._line_value(data.close)
        if invalidation is None or close is None:
            return False
        return close < invalidation

    def _on_order_finalized(self, order, meta) -> None:
        super()._on_order_finalized(order, meta)
        if not order.isbuy() or order.getstatusname() != "Completed":
            return
        data = order.data
        low_20 = self._closing_low_20(data, ago=0)
        if low_20 is not None:
            self._entry_invalidation[self._symbol(data)] = low_20

    def _closing_low_20(self, data, *, ago: int) -> float | None:
        values = []
        for offset in range(ago, ago + 20):
            value = self._ago(data.close, offset)
            if value is None:
                return None
            values.append(value)
        return min(values)

    def _slope_pct(self, current: float | None, base: float | None) -> float | None:
        if current is None or base is None or base <= 0:
            return None
        result = (current / base - 1.0) * 100.0
        if not math.isfinite(result):
            return None
        return result

    def _ago(self, line, ago: int) -> float | None:
        try:
            value = float(line[-ago])
        except (TypeError, ValueError, IndexError):
            return None
        if not math.isfinite(value):
            return None
        return value


__all__ = ["MeanReversionRepairStrategy"]
