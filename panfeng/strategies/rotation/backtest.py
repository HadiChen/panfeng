"""Rotation family Task 7: industry-index rotation replayer (research anchor).

Self-contained daily-bar replayer (the rotation family does not depend on the
factor family's replayer — each family is its own stack per the family README).

Scope honesty (Task 0 calibre + data reality):

* This replays **industry indices**, which are the ranking anchor but are
  **not tradable**.  It answers "would rotating into the strongest industries
  have worked?" as research; the tradable layer (ETF) is data-blocked until a
  curated ``industry_etf_map`` exists.
* No T+1 / limit-up / suspension modelling: indices have none of those
  constraints.  Equal-weight top-N, periodic full rebalance at the rebalance
  day's close, zero explicit costs (indices carry no commission; a cost
  sensitivity note is disclosed instead).  Fractional index units are allowed
  because this is a research anchor, not an order generator.
* No parameter tuning: tier monotonicity is reported as-is.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

DEFAULT_TOP_N = 5
DEFAULT_REBALANCE_EVERY = 20  # trading days


@dataclass(frozen=True)
class RotationReplayConfig:
    initial_cash: float = 1_000_000.0
    top_n: int = DEFAULT_TOP_N
    rebalance_every: int = DEFAULT_REBALANCE_EVERY


@dataclass(frozen=True)
class RotationReplayResult:
    config: RotationReplayConfig
    equity_curve: tuple[tuple[date, float], ...]
    total_return: float
    max_drawdown: float
    turnover: float
    trades: tuple[dict[str, Any], ...]
    skipped: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "config": {
                "initial_cash": self.config.initial_cash,
                "top_n": self.config.top_n,
                "rebalance_every": self.config.rebalance_every,
            },
            "total_return": round(self.total_return, 6),
            "max_drawdown": round(self.max_drawdown, 6),
            "turnover": round(self.turnover, 6),
            "trades": list(self.trades),
            "skipped": list(self.skipped),
            "equity_curve": [
                [day.isoformat(), round(equity, 2)] for day, equity in self.equity_curve
            ],
            "scope_note": (
                "industry indices are a research anchor, not tradable; "
                "ETF rotation awaits a curated industry_etf_map"
            ),
        }


def _close_on(series: Mapping[date, float], day: date) -> float | None:
    """Exact-day close only — no carry-forward, no interpolation.

    Indices publish every trading day; a missing close is a data gap and must
    surface as a skip, never be silently filled with a stale price.
    """

    return series.get(day)


class IndustryRotationReplayer:
    """Equal-weight top-N industry index portfolio over a ranking schedule."""

    def __init__(self, config: RotationReplayConfig) -> None:
        if config.top_n <= 0:
            raise ValueError("top_n must be positive")
        if config.rebalance_every <= 0:
            raise ValueError("rebalance_every must be positive")
        if config.initial_cash <= 0:
            raise ValueError("initial_cash must be positive")
        self.config = config

    def replay(
        self,
        *,
        trade_days: Sequence[date],
        closes: Mapping[str, Mapping[date, float]],
        ranking_schedule: Mapping[date, Sequence[str]],
    ) -> RotationReplayResult:
        cash = self.config.initial_cash
        positions: dict[str, float] = {}  # thscode -> index units
        trades: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        equity_curve: list[tuple[date, float]] = []
        peak = self.config.initial_cash
        max_drawdown = 0.0
        traded_notional = 0.0
        for day_index, day in enumerate(trade_days):
            if day_index % self.config.rebalance_every == 0 and day in ranking_schedule:
                cash, traded_notional = self._rebalance(
                    day=day,
                    targets=list(ranking_schedule[day])[: self.config.top_n],
                    closes=closes,
                    cash=cash,
                    positions=positions,
                    trades=trades,
                    skipped=skipped,
                    traded_notional=traded_notional,
                )
            equity = self._mark(cash, positions, closes, day)
            if equity is None:
                skipped.append({"trade_date": day.isoformat(), "reason": "no_closes"})
                continue
            equity_curve.append((day, equity))
            peak = max(peak, equity)
            if peak > 0:
                max_drawdown = max(max_drawdown, (peak - equity) / peak)
        total_return = (
            equity_curve[-1][1] / self.config.initial_cash - 1.0
            if equity_curve
            else 0.0
        )
        mean_equity = (
            sum(value for _, value in equity_curve) / len(equity_curve)
            if equity_curve
            else 0.0
        )
        turnover = traded_notional / mean_equity if mean_equity > 0 else 0.0
        return RotationReplayResult(
            config=self.config,
            equity_curve=tuple(equity_curve),
            total_return=total_return,
            max_drawdown=max_drawdown,
            turnover=turnover,
            trades=tuple(trades),
            skipped=tuple(skipped),
        )

    def _rebalance(
        self,
        *,
        day: date,
        targets: list[str],
        closes: Mapping[str, Mapping[date, float]],
        cash: float,
        positions: dict[str, float],
        trades: list[dict[str, Any]],
        skipped: list[dict[str, Any]],
        traded_notional: float,
    ) -> tuple[float, float]:
        """Full equal-weight rebalance at ``day``'s close, mark-to-market.

        Every held name is marked at today's close and every target is set to
        ``total / len(targets)``: a survivor is re-weighted (trimmed or
        topped up), never left drifting at its old weight on top of a fresh
        buy.  If any held or target name lacks today's close the whole
        rebalance is skipped (fail-closed) — a partial reweight on stale
        marks would silently misprice the book.
        """

        targets = list(dict.fromkeys(targets))  # dedupe, keep order
        needed = sorted(set(targets) | set(positions))
        prices: dict[str, float] = {}
        for code in needed:
            price = _close_on(closes.get(code, {}), day)
            if price is None or price <= 0:
                skipped.append(
                    {
                        "trade_date": day.isoformat(),
                        "thscode": code,
                        "reason": "rebalance_blocked_missing_close",
                    }
                )
                return cash, traded_notional
            prices[code] = price
        total = cash + sum(units * prices[code] for code, units in positions.items())
        per_position = total / len(targets)
        target_set = set(targets)
        # (code, notional delta towards target, price).  Held names that leave
        # the basket target 0 (full exit); survivors target per_position.
        # Sells first so later buys never run against transiently negative cash.
        deltas: list[tuple[str, float, float]] = []
        for code in sorted(needed):
            price = prices[code]
            target_value = per_position if code in target_set else 0.0
            current = positions.get(code, 0.0) * price
            deltas.append((code, target_value - current, price))
        deltas.sort(key=lambda item: item[1])
        for code, delta, price in deltas:
            if abs(delta) < 1e-9:
                continue
            positions[code] = positions.get(code, 0.0) + delta / price
            if delta >= 0:
                cash -= delta
                side = "buy"
            else:
                cash += -delta
                side = "sell"
            traded_notional += abs(delta)
            trades.append(
                {
                    "trade_date": day.isoformat(),
                    "thscode": code,
                    "side": side,
                    "notional": round(abs(delta), 2),
                }
            )
        return cash, traded_notional

    @staticmethod
    def _mark(
        cash: float,
        positions: Mapping[str, float],
        closes: Mapping[str, Mapping[date, float]],
        day: date,
    ) -> float | None:
        value = cash
        for code, units in positions.items():
            price = _close_on(closes.get(code, {}), day)
            if price is None:
                return None
            value += units * price
        return value
