"""Volatility producers: Bollinger bands (P2-4) and ATR (P2-4).

Bollinger
---------

The standard deviation uses the **population** convention (divide by ``n``),
which is what pandas does by default and what most A-share charting packages
display.  It differs from the sample convention (``n - 1``) by a widening factor
of ``sqrt(n / (n - 1))`` — about 2.6% on a 20-day window.  That is small enough
to look like noise and large enough to move a band touch, so the convention is
pinned by the cross-check in the tests rather than left implicit.

Band width and %B are reported instead of any "squeeze" verdict: whether a
narrow band *means* something depends on price structure and volume, and those
are judged downstream, not here.

ATR
---

ATR uses **Wilder's original smoothing** (``atr_t = (atr_{t-1} * (n-1) + tr_t)
/ n``), not a simple moving average of true range.  The two are routinely
conflated and they are not the same number: Wilder's form is the one the
original definition specifies and the one Chinese charting packages show, so a
plain SMA would disagree with what an operator sees on screen.  The first value
seeds from the simple mean of the first ``window`` true ranges, which is also
Wilder's convention.

True range needs the *previous* close, so ``window + 1`` bars are required for
the first ATR - one more than the window itself.  Asking for ``window`` bars and
silently getting a shorter seed would be a warm-up lie.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import pandas as pd

from .protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

ALGORITHM = "bollinger_sma_population_std"
ALGORITHM_VERSION = "1.0.0"

ATR_ALGORITHM = "atr_wilder_rma"
ATR_ALGORITHM_VERSION = "1.0.0"


def bollinger(
    close: pd.Series,
    *,
    window: int = 20,
    num_std: float = 2.0,
    data_date: str,
    adjustment_mode: str,
) -> IndicatorResult:
    """Bollinger bands over the most recent ``window`` closes."""

    if isinstance(window, bool) or not isinstance(window, int) or window <= 0:
        raise ValueError("window must be a positive integer")
    if (
        isinstance(num_std, bool)
        or not isinstance(num_std, (int, float))
        or num_std <= 0
    ):
        raise ValueError("num_std must be a positive number")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")

    parameters = {"window": window, "num_std": float(num_std)}
    values = pd.to_numeric(close, errors="coerce").tolist()
    digest = slice_digest([float(value) for value in values if value == value])

    if not values:
        return unknown_result(
            name="bollinger",
            algorithm=ALGORITHM,
            algorithm_version=ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error="bollinger input is empty",
        )

    if any(value != value for value in values):
        return unknown_result(
            name="bollinger",
            algorithm=ALGORITHM,
            algorithm_version=ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error="bollinger input contains missing closes",
        )

    if len(values) < window:
        return unknown_result(
            name="bollinger",
            algorithm=ALGORITHM,
            algorithm_version=ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence_from_depth(len(values), window),
            error=f"bollinger warm-up short: {len(values)} of {window} points",
        )

    window_values = [float(value) for value in values[-window:]]
    middle = sum(window_values) / window
    variance = sum((value - middle) ** 2 for value in window_values) / window
    std = variance**0.5
    upper = middle + float(num_std) * std
    lower = middle - float(num_std) * std
    span = upper - lower
    latest = window_values[-1]

    # Per-day rolling bandwidth so the squeeze/expansion state compares the
    # band against its own past, not against a hardcoded absolute width
    # (a 3% bandwidth is tight for one symbol and normal for another).
    series = pd.Series([float(value) for value in values], dtype=float)
    roll_mean = series.rolling(window, min_periods=window).mean()
    roll_std = series.rolling(window, min_periods=window).std(ddof=0)
    bandwidth_series = (2.0 * float(num_std) * roll_std) / roll_mean

    trend_window = max(1, window // 2)
    bandwidth_now = bandwidth_series.iloc[-1]
    bandwidth_before = (
        bandwidth_series.iloc[-1 - trend_window]
        if len(values) >= window + trend_window
        else float("nan")
    )
    if bandwidth_now == bandwidth_now and bandwidth_before == bandwidth_before:
        if bandwidth_now < bandwidth_before * 0.9:
            bandwidth_state = "squeeze"
        elif bandwidth_now > bandwidth_before * 1.1:
            bandwidth_state = "expansion"
        else:
            bandwidth_state = "neutral"
    else:
        bandwidth_state = "unknown"

    # 沿上轨运行 / 上轨外：只报告事实（连续天数、是否在轨外），不下判空结论 ——
    # P2-4 明确"沿上轨运行不得自动判空；上轨外加速只有叠加放量滞涨等证据才形成
    # 加速风险"。组合裁决发生在 assess_acceleration_risk，不在这里。
    closes = series.to_numpy()
    uppers = (roll_mean + float(num_std) * roll_std).to_numpy()
    ride_upper_days = 0
    for close_value, upper_value in zip(reversed(closes), reversed(uppers)):
        if (
            close_value == close_value
            and upper_value == upper_value
            and close_value >= upper_value
        ):
            ride_upper_days += 1
        else:
            break

    return IndicatorResult(
        name="bollinger",
        status=IndicatorStatus.OK,
        algorithm=ALGORITHM,
        algorithm_version=ALGORITHM_VERSION,
        parameters=parameters,
        window=window,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=now_utc(),
        confidence=confidence_from_depth(len(values), window),
        values={
            "middle": middle,
            "upper": upper,
            "lower": lower,
            "std": std,
            "bandwidth": span / middle if middle else 0.0,
            "percent_b": (latest - lower) / span if span else 0.5,
            "bandwidth_state": bandwidth_state,
            "ride_upper_days": ride_upper_days,
            "outside_band": bool(latest > upper),
        },
    )


def atr(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    *,
    window: int = 14,
    data_date: str,
    adjustment_mode: str,
) -> IndicatorResult:
    """Average True Range over the most recent ``window`` true ranges.

    Reports ``atr`` and ``atr_pct`` (ATR divided by the latest close).  No
    trading verdict is attached: whether a given ATR is "high" depends on the
    symbol's own history and on the structure, and both are judged downstream.
    """

    if isinstance(window, bool) or not isinstance(window, int) or window <= 0:
        raise ValueError("window must be a positive integer")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")

    parameters = {"window": window}
    highs = pd.to_numeric(high, errors="coerce").tolist()
    lows = pd.to_numeric(low, errors="coerce").tolist()
    closes = pd.to_numeric(close, errors="coerce").tolist()

    # Interleaved so the digest covers the triples in the order they were read;
    # digesting three concatenated series would make two different datasets
    # capable of hashing alike.
    interleaved: list[float] = []
    for row in zip(highs, lows, closes, strict=False):
        interleaved.extend(float(value) for value in row if value == value)
    digest = slice_digest(interleaved)

    def unknown(error: str, confidence: float = 0.0) -> IndicatorResult:
        return unknown_result(
            name="atr",
            algorithm=ATR_ALGORITHM,
            algorithm_version=ATR_ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence,
            error=error,
        )

    if len(highs) != len(lows) or len(highs) != len(closes):
        return unknown("atr inputs have different lengths")
    if not highs:
        return unknown("atr input is empty")

    missing = [value for value in (*highs, *lows, *closes) if value != value]
    if missing:
        return unknown("atr input contains missing values")

    # A bar whose high is below its low is corrupt data.  Averaging it in would
    # quietly shrink the range and understate volatility.
    if any(
        high_value < low_value
        for high_value, low_value in zip(highs, lows, strict=True)
    ):
        return unknown("atr input has a high below its low")

    # True range needs yesterday's close, so n bars give n - 1 ranges.
    if len(closes) < window + 1:
        return unknown(
            f"atr warm-up short: {len(closes)} bars for a {window}-day ATR",
            confidence=confidence_from_depth(len(closes), window + 1),
        )

    true_ranges: list[float] = []
    for index in range(1, len(closes)):
        previous_close = closes[index - 1]
        true_ranges.append(
            max(
                highs[index] - lows[index],
                abs(highs[index] - previous_close),
                abs(lows[index] - previous_close),
            )
        )

    # Wilder's seed: the simple mean of the first ``window`` ranges.
    value = sum(true_ranges[:window]) / window
    for true_range in true_ranges[window:]:
        value = (value * (window - 1) + true_range) / window

    latest_close = closes[-1]
    return IndicatorResult(
        name="atr",
        status=IndicatorStatus.OK,
        algorithm=ATR_ALGORITHM,
        algorithm_version=ATR_ALGORITHM_VERSION,
        parameters=parameters,
        window=window,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=now_utc(),
        confidence=confidence_from_depth(len(true_ranges), window),
        values={
            "atr": value,
            "atr_pct": (value / latest_close) if latest_close else 0.0,
            "true_range": true_ranges[-1],
            "latest_close": latest_close,
        },
    )


# A stop closer than one ATR sits inside ordinary noise, so it gets hit by
# movement that says nothing about the trade being wrong.  This is a reporting
# threshold, not a rule: it flags the situation rather than resizing anything.
NOISE_FLOOR_ATR = Decimal("1")


@dataclass(frozen=True)
class RiskUnits:
    """Per-share risk, reward and the size that fits a risk budget.

    Kept separate from :func:`atr` because it consumes trade levels rather than
    a time series: the same ATR can size very different trades depending on
    where invalidation sits.  ``atr_r`` is what ties the two together - it says
    how many ATRs of room the stop actually has.
    """

    entry: Decimal
    invalidation: Decimal
    pressure: Decimal
    risk_per_share: Decimal
    reward_per_share: Decimal
    reward_risk_ratio: Decimal
    risk_unit_r: Decimal
    atr_r: Decimal | None = None
    sized_quantity: int | None = None

    @property
    def stop_inside_noise(self) -> bool | None:
        """Whether the stop sits within one ATR of entry.

        ``None`` when no ATR was supplied - not ``False``, because "we did not
        check" and "we checked and it was fine" are different answers.
        """
        if self.atr_r is None:
            return None
        return self.atr_r < NOISE_FLOOR_ATR

    def to_dict(self) -> dict[str, object]:
        return {
            "entry": str(self.entry),
            "invalidation": str(self.invalidation),
            "pressure": str(self.pressure),
            "risk_per_share": str(self.risk_per_share),
            "reward_per_share": str(self.reward_per_share),
            "reward_risk_ratio": str(self.reward_risk_ratio),
            "risk_unit_r": str(self.risk_unit_r),
            "atr_r": None if self.atr_r is None else str(self.atr_r),
            "sized_quantity": self.sized_quantity,
            "stop_inside_noise": self.stop_inside_noise,
        }


def risk_units(
    *,
    entry: Decimal,
    invalidation: Decimal,
    pressure: Decimal,
    risk_budget: Decimal | None = None,
    atr_value: Decimal | None = None,
    lot_size: int = 100,
) -> RiskUnits:
    """Risk, reward and a budget-sized quantity for one buy plan.

    Requires the same ordering the buy contract requires - ``invalidation <
    entry < pressure`` - so a plan whose levels do not stack up cannot acquire
    a size here.  ``risk_budget`` and ``atr_value`` are both optional; leaving
    either out leaves the corresponding answer ``None`` rather than guessed.
    """
    if not isinstance(entry, Decimal) or entry <= 0:
        raise ValueError("entry must be a positive Decimal")
    if not isinstance(invalidation, Decimal) or invalidation <= 0:
        raise ValueError("invalidation must be a positive Decimal")
    if not isinstance(pressure, Decimal) or pressure <= 0:
        raise ValueError("pressure must be a positive Decimal")
    if not invalidation < entry < pressure:
        raise ValueError("levels must satisfy invalidation < entry < pressure")
    if isinstance(lot_size, bool) or not isinstance(lot_size, int) or lot_size <= 0:
        raise ValueError("lot_size must be a positive integer")
    if risk_budget is not None and risk_budget <= 0:
        raise ValueError("risk_budget must be positive when supplied")
    if atr_value is not None and atr_value <= 0:
        raise ValueError("atr_value must be positive when supplied")

    risk_per_share = entry - invalidation
    reward_per_share = pressure - entry
    sized: int | None = None
    if risk_budget is not None:
        affordable = int((risk_budget / risk_per_share) // lot_size) * lot_size
        sized = affordable if affordable > 0 else None

    return RiskUnits(
        entry=entry,
        invalidation=invalidation,
        pressure=pressure,
        risk_per_share=risk_per_share,
        reward_per_share=reward_per_share,
        reward_risk_ratio=reward_per_share / risk_per_share,
        # 1R is defined as the distance to invalidation; naming it explicitly
        # keeps reports from re-deriving it differently.
        risk_unit_r=risk_per_share,
        atr_r=(risk_per_share / atr_value) if atr_value is not None else None,
        sized_quantity=sized,
    )


__all__ = [
    "ALGORITHM",
    "ALGORITHM_VERSION",
    "ATR_ALGORITHM",
    "ATR_ALGORITHM_VERSION",
    "NOISE_FLOOR_ATR",
    "RiskUnits",
    "atr",
    "bollinger",
    "risk_units",
]
