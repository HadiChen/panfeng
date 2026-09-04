from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import math
from typing import Any, Mapping, Sequence, cast


@dataclass(frozen=True)
class ValidationWindow:
    label: str
    kind: str
    start: date
    end: date
    train_start: date
    train_end: date
    test_start: date
    test_end: date


@dataclass(frozen=True)
class EvaluationResult:
    trades: int
    win_rate: float
    total_return: float
    benchmark_return: float
    max_drawdown: float
    turnover: float
    commission: float
    stamp_tax: float
    slippage: float
    limit_rejects: int
    confidence_interval: tuple[float, float]
    missing_bars: int
    consecutive_losses: int
    mfe: float
    mae: float


def build_train_test_windows(
    *,
    start: date,
    end: date,
    train_days: int,
    test_days: int,
) -> tuple[ValidationWindow, ValidationWindow]:
    _validate_span(start, end, train_days, test_days)
    train_start = start
    train_end = start + timedelta(days=train_days - 1)
    test_start = train_end + timedelta(days=1)
    test_end = test_start + timedelta(days=test_days - 1)
    if test_end > end:
        raise ValueError("window span exceeds end date")
    return (
        ValidationWindow(
            label="train",
            kind="train",
            start=train_start,
            end=train_end,
            train_start=train_start,
            train_end=train_end,
            test_start=test_start,
            test_end=test_end,
        ),
        ValidationWindow(
            label="test",
            kind="test",
            start=test_start,
            end=test_end,
            train_start=train_start,
            train_end=train_end,
            test_start=test_start,
            test_end=test_end,
        ),
    )


def build_rolling_windows(
    *,
    start: date,
    end: date,
    train_days: int,
    test_days: int,
    step_days: int | None = None,
) -> tuple[ValidationWindow, ...]:
    _validate_span(start, end, train_days, test_days)
    step = test_days if step_days is None else step_days
    if not isinstance(step, int) or isinstance(step, bool) or step < 1:
        raise ValueError("step_days must be a positive integer")

    windows: list[ValidationWindow] = []
    cursor = start
    index = 1
    while True:
        train_start = cursor
        train_end = train_start + timedelta(days=train_days - 1)
        test_start = train_end + timedelta(days=1)
        test_end = test_start + timedelta(days=test_days - 1)
        if test_end > end:
            break
        windows.append(
            ValidationWindow(
                label=f"roll_{index}",
                kind="rolling",
                start=train_start,
                end=test_end,
                train_start=train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
            )
        )
        cursor = cursor + timedelta(days=step)
        index += 1
    if not windows:
        raise ValueError("rolling settings do not leave any test window")
    return tuple(windows)


def evaluate_returns(
    returns: Sequence[float],
    *,
    benchmark_returns: Sequence[float] = (),
    turnover: float = 0.0,
    commission: float = 0.0,
    stamp_tax: float = 0.0,
    slippage: float = 0.0,
    limit_rejects: int = 0,
    missing_bars: int = 0,
    trade_outcomes: Sequence[Mapping[str, object]] = (),
) -> EvaluationResult:
    values = tuple(_finite(value, "returns") for value in returns)
    benchmark_values = tuple(
        _finite(value, "benchmark_returns") for value in benchmark_returns
    )
    if any(not isinstance(value, Mapping) for value in trade_outcomes):
        raise ValueError("trade_outcomes must contain mappings")

    turnover = _non_negative_float(turnover, "turnover")
    commission = _non_negative_float(commission, "commission")
    stamp_tax = _non_negative_float(stamp_tax, "stamp_tax")
    slippage = _non_negative_float(slippage, "slippage")
    limit_rejects = _non_negative_int(limit_rejects, "limit_rejects")
    missing_bars = _non_negative_int(missing_bars, "missing_bars")

    total_return, max_drawdown = _equity_metrics(values)
    benchmark_return, _ = _equity_metrics(benchmark_values)
    win_rate, confidence_interval = _win_rate(values)
    consecutive_losses = _max_consecutive_losses(values)
    mfe, mae = _trade_extremes(trade_outcomes, fallback_values=values)

    return EvaluationResult(
        trades=len(values),
        win_rate=win_rate,
        total_return=total_return,
        benchmark_return=benchmark_return,
        max_drawdown=max_drawdown,
        turnover=turnover,
        commission=commission,
        stamp_tax=stamp_tax,
        slippage=slippage,
        limit_rejects=limit_rejects,
        confidence_interval=confidence_interval,
        missing_bars=missing_bars,
        consecutive_losses=consecutive_losses,
        mfe=mfe,
        mae=mae,
    )


def _validate_span(start: date, end: date, train_days: int, test_days: int) -> None:
    if not isinstance(start, date) or not isinstance(end, date):
        raise ValueError("start and end must be dates")
    if start > end:
        raise ValueError("start must be on or before end")
    if (
        not isinstance(train_days, int)
        or isinstance(train_days, bool)
        or train_days < 1
    ):
        raise ValueError("train_days must be a positive integer")
    if not isinstance(test_days, int) or isinstance(test_days, bool) or test_days < 1:
        raise ValueError("test_days must be a positive integer")


def _finite(value: object, field_name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be finite")
    try:
        number = float(cast(Any, value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be finite") from exc
    if not math.isfinite(number):
        raise ValueError(f"{field_name} must be finite")
    return number


def _non_negative_float(value: object, field_name: str) -> float:
    number = _finite(value, field_name)
    if number < 0:
        raise ValueError(f"{field_name} must be non-negative")
    return number


def _non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer")
    return value


def _equity_metrics(values: Sequence[float]) -> tuple[float, float]:
    equity = 1.0
    peak = 1.0
    max_drawdown = 0.0
    for value in values:
        equity *= 1.0 + value
        if equity > peak:
            peak = equity
        drawdown = equity / peak - 1.0
        if drawdown < max_drawdown:
            max_drawdown = drawdown
    return equity - 1.0, max_drawdown


def _win_rate(values: Sequence[float]) -> tuple[float, tuple[float, float]]:
    if not values:
        return 0.0, (0.0, 0.0)
    wins = sum(value > 0 for value in values)
    win_rate = wins / len(values)
    margin = 1.96 * math.sqrt(win_rate * (1.0 - win_rate) / len(values))
    return win_rate, (max(0.0, win_rate - margin), min(1.0, win_rate + margin))


def _max_consecutive_losses(values: Sequence[float]) -> int:
    longest = current = 0
    for value in values:
        if value < 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def _trade_extremes(
    trade_outcomes: Sequence[Mapping[str, object]],
    *,
    fallback_values: Sequence[float],
) -> tuple[float, float]:
    if trade_outcomes:
        mfes = [
            _finite(item.get("mfe", 0.0), "trade_outcomes.mfe")
            for item in trade_outcomes
        ]
        maes = [
            _finite(item.get("mae", 0.0), "trade_outcomes.mae")
            for item in trade_outcomes
        ]
        return (max(mfes) if mfes else 0.0, min(maes) if maes else 0.0)
    if not fallback_values:
        return 0.0, 0.0
    return max(fallback_values), min(fallback_values)
