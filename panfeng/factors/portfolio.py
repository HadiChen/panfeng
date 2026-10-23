"""Factor family P2-1 Task 7: daily-bar tiered portfolio replayer.

Deliberately not Backtrader: the single-name signal-driven engine does not
model a periodically rebalanced equal-weight basket, and bending it to do so
would blur its contract.  This replayer is a small, fully deterministic
daily-bar portfolio simulator with explicit A-share constraints:

* T+1: shares bought on day D become sellable on day D+1.
* Limit-locked days are untradeable in the locked direction: buy orders are
  rejected when open >= close * (1 + limit_ratio - eps) (limit-up at open) and
  sell orders when open <= close * (1 - limit_ratio + eps).  ``limit_ratio``
  is 0.10 by default (main board); callers pass per-symbol ratios for
  ChiNext/STAR (0.20) if needed.
* Suspended / missing bars: the name is simply untradeable that day; rebalance
  orders targeting it are skipped and disclosed.
* Costs: commission 0.03% min 5 CNY per side, stamp tax 0.1% on sells — the
  same assumption constants as ``panfeng.backtesting.brokers``.

All thresholds and rates are explicit constructor parameters with defaults
matching the existing backtest assumptions (no hidden magic).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from panfeng.backtesting.brokers import (
    DEFAULT_COMMISSION_RATE,
    DEFAULT_MINIMUM_COMMISSION,
    DEFAULT_STAMP_TAX_RATE,
)

_EPS = 1e-6


@dataclass(frozen=True)
class Bar:
    trade_date: date
    open: float
    close: float


@dataclass(frozen=True)
class ReplayConfig:
    initial_cash: float = 1_000_000.0
    top_n: int = 10
    rebalance_every: int = 20  # trading days
    commission_rate: float = DEFAULT_COMMISSION_RATE
    minimum_commission: float = DEFAULT_MINIMUM_COMMISSION
    stamp_tax_rate: float = DEFAULT_STAMP_TAX_RATE
    slippage_rate: float = 0.0
    default_limit_ratio: float = 0.10


@dataclass(frozen=True)
class DailyMark:
    trade_date: date
    equity: float
    cash: float
    positions: Mapping[str, int]


@dataclass(frozen=True)
class ReplayResult:
    config: ReplayConfig
    marks: tuple[DailyMark, ...]
    turnover: float  # total traded notional / mean equity
    trades: tuple[dict[str, Any], ...]
    skipped: tuple[dict[str, Any], ...]
    equity_curve: tuple[tuple[date, float], ...]
    max_drawdown: float
    total_return: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "config": {
                "initial_cash": self.config.initial_cash,
                "top_n": self.config.top_n,
                "rebalance_every": self.config.rebalance_every,
                "commission_rate": self.config.commission_rate,
                "minimum_commission": self.config.minimum_commission,
                "stamp_tax_rate": self.config.stamp_tax_rate,
                "slippage_rate": self.config.slippage_rate,
                "default_limit_ratio": self.config.default_limit_ratio,
            },
            "total_return": round(self.total_return, 6),
            "max_drawdown": round(self.max_drawdown, 6),
            "turnover": round(self.turnover, 6),
            "trades": list(self.trades),
            "skipped": list(self.skipped),
            "equity_curve": [
                [day.isoformat(), round(equity, 2)] for day, equity in self.equity_curve
            ],
        }


class TieredPortfolioReplayer:
    """Equal-weight top-N portfolio over a precomputed ranking schedule."""

    def __init__(
        self,
        config: ReplayConfig,
        *,
        limit_ratios: Mapping[str, float] | None = None,
    ) -> None:
        if config.top_n <= 0:
            raise ValueError("top_n must be positive")
        if config.rebalance_every <= 0:
            raise ValueError("rebalance_every must be positive")
        if config.initial_cash <= 0:
            raise ValueError("initial_cash must be positive")
        self.config = config
        self.limit_ratios = dict(limit_ratios or {})

    def replay(
        self,
        *,
        trade_days: Sequence[date],
        bars: Mapping[str, Mapping[date, Bar]],
        ranking_schedule: Mapping[date, Sequence[str]],
    ) -> ReplayResult:
        cash = self.config.initial_cash
        positions: dict[str, int] = {}
        buyable: dict[str, int] = {}  # T+1: shares available to sell
        pending_settle: dict[str, int] = {}
        trades: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        marks: list[DailyMark] = []
        equity_curve: list[tuple[date, float]] = []
        peak = self.config.initial_cash
        max_drawdown = 0.0
        traded_notional = 0.0
        day_index = 0
        for day in trade_days:
            for thscode, shares in pending_settle.items():
                buyable[thscode] = buyable.get(thscode, 0) + shares
            pending_settle = {}
            equity = cash + self._mark_value(positions, bars, day)
            if day_index % self.config.rebalance_every == 0:
                # 空目标集也是有效调仓指令（清仓）。若整体跳过，风控退出
                # 就永远无法成交，仓位会一直悬着。
                targets = list(ranking_schedule.get(day, ()))[: self.config.top_n]
                if day in ranking_schedule:
                    cash, traded_notional = self._rebalance(
                        day=day,
                        targets=targets,
                        bars=bars,
                        cash=cash,
                        positions=positions,
                        buyable=buyable,
                        pending_settle=pending_settle,
                        trades=trades,
                        skipped=skipped,
                        traded_notional=traded_notional,
                        equity=equity,
                    )
            equity = cash + self._mark_value(positions, bars, day)
            peak = max(peak, equity)
            if peak > 0:
                max_drawdown = max(max_drawdown, (peak - equity) / peak)
            marks.append(
                DailyMark(
                    trade_date=day,
                    equity=equity,
                    cash=cash,
                    positions=dict(positions),
                )
            )
            equity_curve.append((day, equity))
            day_index += 1
        total_return = 0.0
        if self.config.initial_cash > 0 and equity_curve:
            total_return = equity_curve[-1][1] / self.config.initial_cash - 1.0
        mean_equity = (
            sum(value for _, value in equity_curve) / len(equity_curve)
            if equity_curve
            else 0.0
        )
        turnover = traded_notional / mean_equity if mean_equity > 0 else 0.0
        return ReplayResult(
            config=self.config,
            marks=tuple(marks),
            turnover=turnover,
            trades=tuple(trades),
            skipped=tuple(skipped),
            equity_curve=tuple(equity_curve),
            max_drawdown=max_drawdown,
            total_return=total_return,
        )

    def _mark_value(
        self,
        positions: Mapping[str, int],
        bars: Mapping[str, Mapping[date, Bar]],
        day: date,
    ) -> float:
        value = 0.0
        for thscode, shares in positions.items():
            bar = self._bar_on_or_before(bars.get(thscode, {}), day)
            if bar is not None:
                value += shares * bar.close
        return value

    @staticmethod
    def _bar_on_or_before(series: Mapping[date, Bar], day: date) -> Bar | None:
        candidates = [d for d in series if d <= day]
        if not candidates:
            return None
        return series[max(candidates)]

    def _rebalance(
        self,
        *,
        day: date,
        targets: list[str],
        bars: Mapping[str, Mapping[date, Bar]],
        cash: float,
        positions: dict[str, int],
        buyable: dict[str, int],
        pending_settle: dict[str, int],
        trades: list[dict[str, Any]],
        skipped: list[dict[str, Any]],
        traded_notional: float,
        equity: float,
    ) -> tuple[float, float]:
        target_set = set(targets)
        # 1) sells: names leaving the basket or overweight are sold first.
        for thscode in list(positions):
            shares = positions.get(thscode, 0)
            if shares <= 0 or thscode in target_set:
                continue
            cash, traded_notional = self._sell(
                day,
                thscode,
                shares,
                bars,
                cash,
                positions,
                buyable,
                trades,
                skipped,
                traded_notional,
            )
        # 2) buys: equal-weight by current equity across the full basket.
        # Empty target set = cash-only regime; no allocation budget at all.
        budget = equity / len(targets) if targets else 0.0
        for thscode in targets:
            bar = bars.get(thscode, {}).get(day)
            if bar is None:
                skipped.append(
                    {
                        "trade_date": day.isoformat(),
                        "thscode": thscode,
                        "side": "buy",
                        "reason": "no_bar_or_suspended",
                    }
                )
                continue
            held_value = positions.get(thscode, 0) * bar.close
            gap = budget - held_value
            if gap <= self.config.minimum_commission:
                continue
            cash, traded_notional = self._buy(
                day,
                thscode,
                gap,
                bar,
                bars,
                cash,
                positions,
                pending_settle,
                trades,
                skipped,
                traded_notional,
            )
        return cash, traded_notional

    def _buy(
        self,
        day: date,
        thscode: str,
        budget: float,
        bar: Bar,
        bars: Mapping[str, Mapping[date, Bar]],
        cash: float,
        positions: dict[str, int],
        pending_settle: dict[str, int],
        trades: list[dict[str, Any]],
        skipped: list[dict[str, Any]],
        traded_notional: float,
    ) -> tuple[float, float]:
        ratio = self.limit_ratios.get(thscode, self.config.default_limit_ratio)
        prev_close = self._prev_close(bars.get(thscode, {}), day)
        if prev_close is not None and bar.open >= prev_close * (1 + ratio) - _EPS:
            skipped.append(
                {
                    "trade_date": day.isoformat(),
                    "thscode": thscode,
                    "side": "buy",
                    "reason": "limit_up_at_open",
                }
            )
            return cash, traded_notional
        price = bar.open * (1 + self.config.slippage_rate)
        if price <= 0:
            return cash, traded_notional
        shares = int(budget / price / 100) * 100  # A-share lot size
        if shares <= 0:
            return cash, traded_notional
        notional = shares * price
        commission = max(
            notional * self.config.commission_rate, self.config.minimum_commission
        )
        cost = notional + commission
        if cost > cash + _EPS:
            shares = int((cash - self.config.minimum_commission) / price / 100) * 100
            if shares <= 0:
                return cash, traded_notional
            notional = shares * price
            commission = max(
                notional * self.config.commission_rate, self.config.minimum_commission
            )
            cost = notional + commission
            if cost > cash + _EPS:
                return cash, traded_notional
        cash -= cost
        positions[thscode] = positions.get(thscode, 0) + shares
        pending_settle[thscode] = pending_settle.get(thscode, 0) + shares
        trades.append(
            {
                "trade_date": day.isoformat(),
                "thscode": thscode,
                "side": "buy",
                "shares": shares,
                "price": round(price, 4),
                "commission": round(commission, 2),
            }
        )
        return cash, traded_notional + notional

    def _sell(
        self,
        day: date,
        thscode: str,
        shares: int,
        bars: Mapping[str, Mapping[date, Bar]],
        cash: float,
        positions: dict[str, int],
        buyable: dict[str, int],
        trades: list[dict[str, Any]],
        skipped: list[dict[str, Any]],
        traded_notional: float,
    ) -> tuple[float, float]:
        bar = bars.get(thscode, {}).get(day)
        if bar is None:
            skipped.append(
                {
                    "trade_date": day.isoformat(),
                    "thscode": thscode,
                    "side": "sell",
                    "reason": "no_bar_or_suspended",
                }
            )
            return cash, traded_notional
        ratio = self.limit_ratios.get(thscode, self.config.default_limit_ratio)
        prev_close = self._prev_close(bars.get(thscode, {}), day)
        if prev_close is not None and bar.open <= prev_close * (1 - ratio) + _EPS:
            skipped.append(
                {
                    "trade_date": day.isoformat(),
                    "thscode": thscode,
                    "side": "sell",
                    "reason": "limit_down_at_open",
                }
            )
            return cash, traded_notional
        sellable = min(shares, buyable.get(thscode, 0))
        if sellable <= 0:
            skipped.append(
                {
                    "trade_date": day.isoformat(),
                    "thscode": thscode,
                    "side": "sell",
                    "reason": "t1_not_settled",
                }
            )
            return cash, traded_notional
        price = bar.open * (1 - self.config.slippage_rate)
        notional = sellable * price
        commission = max(
            notional * self.config.commission_rate, self.config.minimum_commission
        )
        stamp = notional * self.config.stamp_tax_rate
        cash += notional - commission - stamp
        positions[thscode] = positions.get(thscode, 0) - sellable
        buyable[thscode] = buyable.get(thscode, 0) - sellable
        if positions[thscode] <= 0:
            positions.pop(thscode, None)
        trades.append(
            {
                "trade_date": day.isoformat(),
                "thscode": thscode,
                "side": "sell",
                "shares": sellable,
                "price": round(price, 4),
                "commission": round(commission, 2),
                "stamp_tax": round(stamp, 2),
            }
        )
        return cash, traded_notional + notional

    @staticmethod
    def _prev_close(series: Mapping[date, Bar], day: date) -> float | None:
        earlier = [d for d in series if d < day]
        if not earlier:
            return None
        return series[max(earlier)].close
