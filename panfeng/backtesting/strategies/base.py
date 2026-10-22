"""Shared Backtrader strategy helpers for conservative A-share backtests."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from collections.abc import Iterable
import math
from typing import Any

from panfeng.contracts import MarketRegime

import backtrader as bt
import pandas as pd

from panfeng.backtesting.brokers import ROUND_LOT_SIZE
from panfeng.backtesting.feeds import BENCHMARK_SYMBOL, DEFAULT_WARMUP_BARS

_EPSILON = 1e-9
_KNOWN_MARKET_REGIMES = frozenset(MarketRegime)  # P0-2: was a literal copy


@dataclass(frozen=True)
class BenchmarkContext:
    regime: str
    benchmark_date: date | None


class AShareStrategyBase(bt.Strategy):
    """Common execution policy for next-bar A-share entry rules."""

    params = (
        ("position_cash_pct", 0.2),
        ("max_positions", 3),
        ("trading_start_date", None),
        ("allowed_groups", None),
        ("allowed_market_regimes", ("trend", "range")),
        ("warmup_bars", DEFAULT_WARMUP_BARS),
    )

    def __init__(self) -> None:
        self._validate_params()
        self.order_events: list[dict[str, Any]] = []
        self.latest_regime_by_symbol: dict[str, str] = {}
        self._tradable_datas = [data for data in self.datas if self._is_tradable(data)]
        self._benchmark_data = next(
            (data for data in self.datas if self._is_benchmark(data)), None
        )
        self._pending_orders: dict[str, bt.Order] = {}
        self._order_meta: dict[int, dict[str, Any]] = {}
        self._allowed_groups = self._normalize_allowed_groups(self.p.allowed_groups)
        self._allowed_market_regimes = self._normalize_allowed_market_regimes(
            self.p.allowed_market_regimes
        )
        self._benchmark_dates: list[date] = []
        self._benchmark_regimes: list[str] = []
        self._bootstrap_benchmark_history()

    def next(self) -> None:
        for data in self._tradable_datas:
            symbol = self._symbol(data)
            self.latest_regime_by_symbol[symbol] = self._benchmark_context_for(
                data
            ).regime

        for data in self._tradable_datas:
            if self._observation_checks_pass(data):
                self._observe_bar(data)

            symbol = self._symbol(data)
            if symbol in self._pending_orders:
                continue

            if not self._order_submission_allowed(data):
                continue

            position = self.getposition(data)
            if position.size > 0:
                if self._should_exit_on_ma20(data):
                    self._submit_exit(data, position.size)
                continue

            if not self._entry_checks_pass(data):
                continue
            if not self._should_enter(data):
                continue
            self._submit_entry(data)

    def notify_order(self, order: bt.Order) -> None:
        if order.status in (order.Submitted, order.Accepted):
            return

        symbol = self._symbol(order.data)
        pending = self._pending_orders.get(symbol)
        if pending is not None and pending.ref == order.ref:
            del self._pending_orders[symbol]

        meta = self._order_meta.pop(
            order.ref,
            {
                "signal_date": None,
                "submitted_date": None,
                "entry_regime": None,
                "entry_benchmark_date": None,
                "group": self._group(order.data),
            },
        )
        executed_date = (
            bt.num2date(order.executed.dt).date()
            if order.executed.dt
            else self.datetime.date(0)
        )
        self.order_events.append(
            {
                "symbol": symbol,
                "side": "buy" if order.isbuy() else "sell",
                "status": order.getstatusname(),
                "signal_date": meta["signal_date"],
                "submitted_date": meta["submitted_date"],
                "executed_date": executed_date,
                "executed_price": float(order.executed.price),
                "executed_size": int(order.executed.size),
                "reject_reason": order.info.get("reject_reason"),
                "entry_regime": meta["entry_regime"],
                "entry_benchmark_date": meta["entry_benchmark_date"],
                "group": meta["group"],
            }
        )
        self._on_order_finalized(order, meta)

    def _on_order_finalized(self, order: bt.Order, meta: dict[str, Any]) -> None:
        del order, meta

    def _observe_bar(self, data: bt.LineSeries) -> None:
        del data

    def _should_enter(self, data: bt.LineSeries) -> bool:
        raise NotImplementedError

    def _observation_checks_pass(self, data: bt.LineSeries) -> bool:
        if len(data) < self.p.warmup_bars:
            return False
        if (
            self._allowed_groups is not None
            and self._group(data) not in self._allowed_groups
        ):
            return False
        return self._benchmark_context_for(data).regime in self._allowed_market_regimes

    def _order_submission_allowed(self, data: bt.LineSeries) -> bool:
        current_date = self._current_date(data)
        return (
            self.p.trading_start_date is None
            or current_date >= self.p.trading_start_date
        )

    def _entry_checks_pass(self, data: bt.LineSeries) -> bool:
        if len(data) < self.p.warmup_bars:
            return False
        if self.getposition(data).size > 0:
            return False
        if (
            self._allowed_groups is not None
            and self._group(data) not in self._allowed_groups
        ):
            return False

        benchmark = self._benchmark_context_for(data)
        if benchmark.regime not in self._allowed_market_regimes:
            return False
        return self._entry_slots_used() < self.p.max_positions

    def _entry_slots_used(self) -> int:
        live_positions = sum(
            1 for data in self._tradable_datas if self.getposition(data).size > 0
        )
        pending_entries = sum(
            1 for order in self._pending_orders.values() if order.isbuy()
        )
        return live_positions + pending_entries

    def _submit_entry(self, data: bt.LineSeries) -> bt.Order | None:
        comminfo = self.broker.getcommissioninfo(data)
        budget = self.broker.getcash() * self.p.position_cash_pct
        size = comminfo.getsize(self._line_value(data.close), budget)
        if size < ROUND_LOT_SIZE:
            return None

        benchmark = self._benchmark_context_for(data)
        current_date = self._current_date(data)
        order = self.buy(data=data, size=size)
        self._pending_orders[self._symbol(data)] = order
        self._order_meta[order.ref] = {
            "signal_date": current_date,
            "submitted_date": current_date,
            "entry_regime": benchmark.regime,
            "entry_benchmark_date": benchmark.benchmark_date,
            "group": self._group(data),
        }
        return order

    def _submit_exit(self, data: bt.LineSeries, size: int) -> bt.Order:
        current_date = self._current_date(data)
        order = self.sell(data=data, size=size)
        self._pending_orders[self._symbol(data)] = order
        self._order_meta[order.ref] = {
            "signal_date": current_date,
            "submitted_date": current_date,
            "entry_regime": None,
            "entry_benchmark_date": None,
            "group": self._group(data),
        }
        return order

    def _should_exit_on_ma20(self, data: bt.LineSeries) -> bool:
        close_price = self._line_value(data.close)
        ma20 = self._line_value(data.ma20)
        if close_price is None or ma20 is None or ma20 <= 0:
            return False
        return close_price < ma20

    def _benchmark_context_for(self, data: bt.LineSeries) -> BenchmarkContext:
        current_date = self._current_date(data)
        if self._benchmark_dates:
            if current_date > self._benchmark_dates[-1]:
                return BenchmarkContext("unavailable", None)
            index = bisect_right(self._benchmark_dates, current_date) - 1
            if index < 0 or index + 1 < self.p.warmup_bars:
                return BenchmarkContext("unavailable", None)
            return BenchmarkContext(
                self._benchmark_regimes[index], self._benchmark_dates[index]
            )

        if (
            self._benchmark_data is None
            or len(self._benchmark_data) < self.p.warmup_bars
        ):
            return BenchmarkContext("unavailable", None)
        benchmark_date = self._current_date(self._benchmark_data)
        if benchmark_date > current_date:
            return BenchmarkContext("unavailable", None)
        return BenchmarkContext(
            self._classify_market_regime(self._benchmark_data), benchmark_date
        )

    def _bootstrap_benchmark_history(self) -> None:
        if self._benchmark_data is None:
            return
        frame = getattr(self._benchmark_data.p, "dataname", None)
        if not isinstance(frame, pd.DataFrame):
            return
        if not {"close", "ma20", "ma60"}.issubset(frame.columns):
            return
        index = frame.index
        if not isinstance(index, pd.DatetimeIndex):
            return
        for trade_date, row in frame.loc[:, ["close", "ma20", "ma60"]].iterrows():
            current_date = trade_date.date()
            self._benchmark_dates.append(current_date)
            self._benchmark_regimes.append(self._classify_market_regime(row))

    @staticmethod
    def _classify_market_regime(row: Any) -> str:
        close_price = _extract_numeric(row, "close")
        ma20 = _extract_numeric(row, "ma20")
        ma60 = _extract_numeric(row, "ma60")
        if close_price is None or ma20 is None or ma60 is None:
            return "unavailable"
        if close_price > ma20 > ma60:
            return "trend"
        if close_price < ma20 < ma60:
            return "weak"
        return "range"

    @staticmethod
    def _is_benchmark(data: bt.LineSeries) -> bool:
        return (
            not getattr(data, "panfeng_tradable", True)
            or getattr(data, "panfeng_symbol", data._name) == BENCHMARK_SYMBOL
        )

    @classmethod
    def _is_tradable(cls, data: bt.LineSeries) -> bool:
        return not cls._is_benchmark(data)

    @staticmethod
    def _symbol(data: bt.LineSeries) -> str:
        return str(getattr(data, "panfeng_symbol", getattr(data, "_name", "")))

    @staticmethod
    def _group(data: bt.LineSeries) -> str | None:
        group = getattr(data, "panfeng_group", None)
        return str(group) if group is not None else None

    @staticmethod
    def _current_date(data: bt.LineSeries) -> date:
        return bt.num2date(data.datetime[0]).date()

    @staticmethod
    def _line_value(line: bt.LineBuffer) -> float | None:
        try:
            value = float(line[0])
        except (TypeError, ValueError, IndexError):
            return None
        if not math.isfinite(value):
            return None
        return value

    def _distance_ma20_pct(self, data: bt.LineSeries) -> float | None:
        close_price = self._line_value(data.close)
        ma20 = self._line_value(data.ma20)
        if close_price is None or ma20 is None or ma20 <= 0:
            return None
        return (close_price / ma20 - 1.0) * 100.0

    def _prior_high_20(self, data: bt.LineSeries) -> float | None:
        if len(data) < 21:
            return None
        highs: list[float] = []
        for offset in range(1, 21):
            try:
                value = float(data.high[-offset])
            except (TypeError, ValueError, IndexError):
                return None
            if not math.isfinite(value) or value <= 0:
                return None
            highs.append(value)
        return max(highs)

    def _validate_params(self) -> None:
        if (
            not isinstance(self.p.max_positions, int)
            or isinstance(self.p.max_positions, bool)
            or self.p.max_positions < 1
        ):
            raise ValueError("max_positions must be a positive integer")
        if (
            not math.isfinite(self.p.position_cash_pct)
            or self.p.position_cash_pct <= 0
            or self.p.position_cash_pct > 1
        ):
            raise ValueError("position_cash_pct must be within (0, 1]")
        if (self.p.position_cash_pct * self.p.max_positions) - 1.0 > _EPSILON:
            raise ValueError(
                "position_cash_pct * max_positions must be <= 1 without leverage"
            )
        if (
            not isinstance(self.p.warmup_bars, int)
            or isinstance(self.p.warmup_bars, bool)
            or self.p.warmup_bars < 1
        ):
            raise ValueError("warmup_bars must be a positive integer")
        if self.p.trading_start_date is not None and not isinstance(
            self.p.trading_start_date, date
        ):
            raise ValueError("trading_start_date must be a date")

    @staticmethod
    def _normalize_allowed_groups(allowed_groups: Any) -> frozenset[str] | None:
        if allowed_groups is None:
            return None
        if isinstance(allowed_groups, str) or not isinstance(allowed_groups, Iterable):
            raise ValueError(
                "allowed_groups must be a non-string iterable of unique non-empty strings"
            )

        normalized: list[str] = []
        seen: set[str] = set()
        for group in allowed_groups:
            if not isinstance(group, str):
                raise ValueError("allowed_groups must contain only strings")
            cleaned = group.strip()
            if not cleaned:
                raise ValueError("allowed_groups must contain non-empty strings")
            if cleaned in seen:
                raise ValueError(
                    "allowed_groups must not contain duplicate or ambiguous values"
                )
            seen.add(cleaned)
            normalized.append(cleaned)
        return frozenset(normalized)

    @staticmethod
    def _normalize_allowed_market_regimes(
        allowed_market_regimes: Any,
    ) -> frozenset[str]:
        if isinstance(allowed_market_regimes, str) or not isinstance(
            allowed_market_regimes, Iterable
        ):
            raise ValueError("allowed_market_regimes must be a non-string iterable")
        normalized = frozenset(allowed_market_regimes)
        if not normalized:
            raise ValueError("allowed_market_regimes must not be empty")
        if not all(isinstance(regime, str) for regime in normalized):
            raise ValueError("allowed_market_regimes must contain only strings")
        unknown = normalized.difference(_KNOWN_MARKET_REGIMES)
        if unknown:
            expected = ", ".join(sorted(_KNOWN_MARKET_REGIMES))
            raise ValueError(f"allowed_market_regimes must contain only {expected}")
        return normalized


def _extract_numeric(row: Any, key: str) -> float | None:
    try:
        if isinstance(row, pd.Series):
            value = row[key]
        else:
            value = getattr(row, key)
        number = float(value)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


__all__ = ["AShareStrategyBase", "BenchmarkContext"]
