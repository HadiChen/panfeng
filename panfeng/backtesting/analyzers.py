"""Backtest metrics and a small Backtrader collection analyzer."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
import math
from typing import Any, Iterable, Mapping

import backtrader as bt

BACKTEST_REPORT_SCHEMA_VERSION = 2


def _as_date(value: Any, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"{field} must be an ISO date") from exc
        if parsed.isoformat() == value:
            return parsed
    raise ValueError(f"{field} must be a date")


def _finite(value: Any, field: str, *, positive: bool = False) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be finite")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be finite") from exc
    if not math.isfinite(number) or (positive and number <= 0):
        raise ValueError(f"{field} must be {'positive and ' if positive else ''}finite")
    return number


def _json_safe(value: Any, field: str) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{field} must contain only JSON-safe finite values")
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{field} must use string JSON object keys")
            result[key] = _json_safe(item, f"{field}.{key}")
        return result
    if isinstance(value, (list, tuple)):
        return [_json_safe(item, f"{field}[]") for item in value]
    raise ValueError(f"{field} must contain only JSON-safe values")


def _basic_trade_metrics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    count = len(trades)
    wins = sum(item["net_pnl"] > 0 for item in trades)
    pnl = sum(item["net_pnl"] for item in trades)
    return {
        "trade_count": count,
        "win_rate_pct": wins / count * 100.0 if count else 0.0,
        "net_pnl": pnl,
        "average_net_pnl": pnl / count if count else 0.0,
    }


def summarize_trades(closed_trades: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Validate closed trades and calculate aggregate and sliced metrics."""

    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(closed_trades):
        if not isinstance(item, Mapping):
            raise ValueError(f"closed_trades[{index}] must be a mapping")
        entry_date = _as_date(item.get("entry_date"), "entry_date")
        exit_date = _as_date(item.get("exit_date"), "exit_date")
        if exit_date < entry_date:
            raise ValueError("exit_date cannot precede entry_date")
        symbol = item.get("symbol")
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("trade symbol must be non-empty")
        normalized.append(
            {
                "symbol": symbol.strip(),
                "entry_date": entry_date,
                "exit_date": exit_date,
                "net_pnl": _finite(item.get("net_pnl"), "net_pnl"),
                "entry_regime": _label(item.get("entry_regime")),
                "group": _label(item.get("group")),
                "holding_days": (exit_date - entry_date).days,
            }
        )
    normalized.sort(
        key=lambda item: (item["exit_date"], item["symbol"], item["entry_date"])
    )

    result = _basic_trade_metrics(normalized)
    losing_run = max_losing_run = 0
    for item in normalized:
        losing_run = losing_run + 1 if item["net_pnl"] < 0 else 0
        max_losing_run = max(max_losing_run, losing_run)
    result["max_consecutive_losses"] = max_losing_run
    result["average_holding_days"] = (
        sum(item["holding_days"] for item in normalized) / len(normalized)
        if normalized
        else 0.0
    )
    result["annual"] = _slice_trades(
        normalized, lambda item: str(item["exit_date"].year)
    )
    result["by_symbol"] = _slice_trades(normalized, lambda item: item["symbol"])
    result["by_group"] = _slice_trades(normalized, lambda item: item["group"])
    result["by_regime"] = _slice_trades(normalized, lambda item: item["entry_regime"])
    return result


def _label(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else "unavailable"


def _slice_trades(trades: list[dict[str, Any]], key_fn) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in trades:
        grouped.setdefault(key_fn(item), []).append(item)
    return {key: _basic_trade_metrics(grouped[key]) for key in sorted(grouped)}


def summarize_equity(equity_curve: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Calculate drawdown and calendar-year returns from a strict equity curve."""

    rows: list[tuple[date, float]] = []
    for index, item in enumerate(equity_curve):
        if not isinstance(item, Mapping):
            raise ValueError(f"equity_curve[{index}] must be a mapping")
        rows.append(
            (
                _as_date(item.get("date"), "equity date"),
                _finite(item.get("equity"), "equity", positive=True),
            )
        )
    dates = [item[0] for item in rows]
    if any(current <= previous for previous, current in zip(dates, dates[1:])):
        raise ValueError("equity dates must be strictly increasing and unique")
    if not rows:
        return {
            "max_drawdown_pct": 0.0,
            "worst_period": {
                "peak_date": None,
                "trough_date": None,
                "recovery_date": None,
            },
            "annual": {},
        }

    peak_value = rows[0][1]
    peak_date = rows[0][0]
    worst_pct = 0.0
    worst_peak = worst_trough = rows[0][0]
    recovery_date: date | None = None
    worst_peak_value = peak_value
    for current_date, equity in rows:
        if equity > peak_value:
            peak_value, peak_date = equity, current_date
        drawdown = (peak_value - equity) / peak_value * 100.0
        if drawdown > worst_pct:
            worst_pct = drawdown
            worst_peak, worst_trough = peak_date, current_date
            worst_peak_value = peak_value
            recovery_date = None
        elif (
            worst_pct > 0
            and recovery_date is None
            and current_date > worst_trough
            and equity >= worst_peak_value
        ):
            recovery_date = current_date

    annual: dict[str, dict[str, float]] = {}
    by_year: dict[int, dict[str, float]] = {}
    previous_equity: float | None = None
    for current_date, equity in rows:
        bucket = by_year.setdefault(
            current_date.year,
            {
                "base": previous_equity if previous_equity is not None else equity,
                "end": equity,
            },
        )
        bucket["end"] = equity
        previous_equity = equity
    for year in sorted(by_year):
        bucket = by_year[year]
        annual[str(year)] = {
            "return_pct": (bucket["end"] / bucket["base"] - 1.0) * 100.0
        }
    return {
        "max_drawdown_pct": worst_pct,
        "worst_period": {
            "peak_date": worst_peak.isoformat(),
            "trough_date": worst_trough.isoformat(),
            "recovery_date": recovery_date.isoformat() if recovery_date else None,
        },
        "annual": annual,
    }


DEFAULT_ASSUMPTIONS = {
    "t_plus_one": True,
    "round_lot_shares": 100,
    "next_bar_open_execution": True,
    "minimum_commission": True,
    "sell_only_stamp_tax": True,
    "slippage": True,
    "zero_volume_rejection": True,
    "sealed_limit_rejection": True,
    "default_limit_pct": 0.10,
}

DEFAULT_LIMITATIONS = [
    "ST metadata is unavailable, so ST-specific filtering and limits are not claimed.",
    "The default 10% price-limit rule is a conservative proxy unless a symbol override is supplied.",
    "Daily bar execution is a proxy and cannot prove intraday signal or fill quality.",
    "This is research-only output and has no live broker or order-submission path.",
]


def build_backtest_report(
    *,
    metadata: Mapping[str, Any],
    closed_trades: Iterable[Mapping[str, Any]],
    equity_curve: Iterable[Mapping[str, Any]],
    rejected_orders: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Build the stable JSON/Markdown report contract."""

    required = {
        "strategy",
        "strategy_params",
        "data_start",
        "data_end",
        "source",
        "adjust",
        "start_cash",
        "end_cash",
        "end_value",
        "open_position_count",
    }
    missing = sorted(required.difference(metadata))
    if missing:
        raise ValueError(f"missing report metadata: {', '.join(missing)}")
    start_cash = _finite(metadata["start_cash"], "start_cash", positive=True)
    end_cash = _finite(metadata["end_cash"], "end_cash")
    end_value = _finite(metadata["end_value"], "end_value")
    open_positions = metadata["open_position_count"]
    if (
        isinstance(open_positions, bool)
        or not isinstance(open_positions, int)
        or open_positions < 0
    ):
        raise ValueError("open_position_count must be a nonnegative integer")

    trades = summarize_trades(closed_trades)
    equity = summarize_equity(equity_curve)
    annual: dict[str, dict[str, Any]] = {}
    for year in sorted(set(trades["annual"]) | set(equity["annual"])):
        annual[year] = {
            **trades["annual"].get(year, _basic_trade_metrics([])),
            **equity["annual"].get(year, {"return_pct": 0.0}),
        }

    reasons: Counter[str] = Counter()
    for item in rejected_orders:
        reason = item.get("reject_reason") if isinstance(item, Mapping) else None
        reasons[_label(reason)] += 1
    assumptions = dict(DEFAULT_ASSUMPTIONS)
    if isinstance(metadata.get("assumptions"), Mapping):
        assumptions.update(_json_safe(metadata["assumptions"], "assumptions"))
    elif metadata.get("assumptions") is not None:
        raise ValueError("assumptions must be a JSON-safe mapping")
    strategy_params = _json_safe(metadata["strategy_params"], "strategy_params")
    if not isinstance(strategy_params, dict):
        raise ValueError("strategy_params must be a JSON-safe mapping")
    limitations = list(DEFAULT_LIMITATIONS)
    extra_limitations = metadata.get("data_limitations")
    if extra_limitations is not None:
        if isinstance(extra_limitations, (str, bytes)) or not isinstance(
            extra_limitations, Iterable
        ):
            raise ValueError("data_limitations must be a non-string iterable")
        limitations.extend(str(item) for item in extra_limitations)

    return {
        "schema_version": BACKTEST_REPORT_SCHEMA_VERSION,
        "research_only": True,
        "strategy": str(metadata["strategy"]),
        "strategy_params": strategy_params,
        "data": {
            "start": _as_date(metadata["data_start"], "data_start").isoformat(),
            "end": _as_date(metadata["data_end"], "data_end").isoformat(),
            "source": str(metadata["source"]),
            "adjust": str(metadata["adjust"]),
        },
        "summary": {
            "start_cash": start_cash,
            "end_cash": end_cash,
            "end_value": end_value,
            "total_return_pct": (end_value / start_cash - 1.0) * 100.0,
            "open_position_count": open_positions,
        },
        "performance": {
            **{
                key: value
                for key, value in trades.items()
                if not key.startswith("by_") and key != "annual"
            },
            "max_drawdown_pct": equity["max_drawdown_pct"],
            "worst_period": equity["worst_period"],
        },
        "annual": annual,
        "by_symbol": trades["by_symbol"],
        "by_group": trades["by_group"],
        "by_regime": trades["by_regime"],
        "orders": {
            "rejected_count": sum(reasons.values()),
            "rejected_reasons": dict(sorted(reasons.items())),
        },
        "assumptions": assumptions,
        "data_limitations": limitations,
    }


class BacktestAnalyzer(bt.Analyzer):
    """Collect raw run evidence; the engine turns it into the stable report."""

    def start(self) -> None:
        self.start_cash = float(self.strategy.broker.getcash())
        self.equity_curve: list[dict[str, Any]] = []
        self.closed_trades: list[dict[str, Any]] = []
        self.rejected_orders: list[dict[str, Any]] = []
        self._entry_context: dict[str, dict[str, Any]] = {}

    def next(self) -> None:
        current_date = self.strategy.datetime.date(0).isoformat()
        equity = float(self.strategy.broker.getvalue())
        if self.equity_curve and self.equity_curve[-1]["date"] == current_date:
            self.equity_curve[-1]["equity"] = equity
        else:
            self.equity_curve.append({"date": current_date, "equity": equity})

    def notify_order(self, order: bt.Order) -> None:
        if order.status in (order.Submitted, order.Accepted):
            return
        symbol = str(getattr(order.data, "panfeng_symbol", order.data._name))
        if order.status == order.Completed and order.isbuy():
            strategy_meta = getattr(self.strategy, "_order_meta", {}).get(order.ref, {})
            recorded_event: dict[str, object] | None = next(
                (
                    item
                    for item in reversed(getattr(self.strategy, "order_events", []))
                    if item.get("symbol") == symbol
                    and item.get("side") == "buy"
                    and item.get("status") == "Completed"
                ),
                {},
            )
            event_meta = recorded_event or {}
            self._entry_context[symbol] = {
                "entry_date": bt.num2date(order.executed.dt).date().isoformat(),
                "entry_regime": order.info.get(
                    "entry_regime",
                    strategy_meta.get(
                        "entry_regime",
                        event_meta.get("entry_regime", "unavailable"),
                    ),
                ),
                "group": strategy_meta.get(
                    "group",
                    event_meta.get("group", getattr(order.data, "panfeng_group", None)),
                ),
            }
        if order.status in (
            order.Rejected,
            order.Margin,
            order.Canceled,
            order.Expired,
        ):
            self.rejected_orders.append(
                {
                    "symbol": symbol,
                    "status": order.getstatusname(),
                    "reject_reason": order.info.get("reject_reason")
                    or order.getstatusname(),
                }
            )

    def notify_trade(self, trade: bt.Trade) -> None:
        if not trade.isclosed:
            return
        symbol = str(getattr(trade.data, "panfeng_symbol", trade.data._name))
        context = self._entry_context.pop(symbol, {})
        self.closed_trades.append(
            {
                "symbol": symbol,
                "entry_date": context.get(
                    "entry_date", bt.num2date(trade.dtopen).date().isoformat()
                ),
                "exit_date": bt.num2date(trade.dtclose).date().isoformat(),
                "net_pnl": float(trade.pnlcomm),
                "entry_regime": context.get("entry_regime", "unavailable"),
                "group": context.get(
                    "group", getattr(trade.data, "panfeng_group", None)
                ),
            }
        )

    def get_analysis(self) -> dict[str, Any]:
        return {
            "start_cash": self.start_cash,
            "end_cash": float(self.strategy.broker.getcash()),
            "end_value": float(self.strategy.broker.getvalue()),
            "open_position_count": sum(
                1
                for data in self.strategy.datas
                if self.strategy.getposition(data).size
            ),
            "closed_trades": list(self.closed_trades),
            "equity_curve": list(self.equity_curve),
            "rejected_orders": list(self.rejected_orders),
        }


__all__ = [
    "BACKTEST_REPORT_SCHEMA_VERSION",
    "BacktestAnalyzer",
    "build_backtest_report",
    "summarize_equity",
    "summarize_trades",
]
