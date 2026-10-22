"""Pure, provenance-bearing structure features."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math
from numbers import Real

import pandas as pd

from .ma import (
    convergence_score,
    distance_from_moving_averages,
    moving_average_slopes,
    moving_averages,
)


UNKNOWN = "unknown"

#: Per-moving-average slope thresholds in percent-per-day.  The default keeps
#: the historical behaviour (up >= +0.10, down <= -0.10, in between flat) for
#: every window, but the classifier reads each window's own entry so a window
#: may tighten or loosen its deadband without touching the others.
SLOPE_THRESHOLDS: dict[str, tuple[float, float]] = {
    "ma5": (0.10, -0.10),
    "ma10": (0.10, -0.10),
    "ma20": (0.10, -0.10),
    "ma60": (0.10, -0.10),
}


@dataclass(frozen=True)
class FeatureFact:
    value: float | bool | str
    provenance: tuple[str, ...]


def classify_slope_state(
    value: float | str,
    *,
    up_threshold: float = 0.10,
    down_threshold: float = -0.10,
) -> str:
    if (
        value == UNKNOWN
        or not isinstance(value, Real)
        or not math.isfinite(float(value))
    ):
        return UNKNOWN
    slope_value = float(value)
    if slope_value >= up_threshold:
        return "up"
    if slope_value <= down_threshold:
        return "down"
    return "flat"


def slope_state(value: float | str, *, window: str) -> str:
    """Classify a slope with its own moving average's thresholds."""

    try:
        up_threshold, down_threshold = SLOPE_THRESHOLDS[window]
    except KeyError as exc:
        raise ValueError(f"no slope thresholds registered for {window}") from exc
    return classify_slope_state(
        value, up_threshold=up_threshold, down_threshold=down_threshold
    )


def cross_state_fact(
    fast: pd.Series, slow: pd.Series, *, provenance: Sequence[str]
) -> FeatureFact:
    """Describe the fast/slow MA relationship and the latest crossing event.

    Needs the previous and current difference to be finite; with fewer than
    two usable points the state is ``unknown`` rather than guessed from one
    observation.
    """

    difference = pd.to_numeric(fast, errors="coerce") - pd.to_numeric(
        slow, errors="coerce"
    )
    valid = difference.dropna()
    if len(valid) < 2 or not _series_is_finite(valid.tail(2)):
        return FeatureFact(UNKNOWN, tuple(provenance))
    current = float(valid.iloc[-1])
    previous = float(valid.iloc[-2])
    if previous <= 0 < current:
        return FeatureFact("golden_cross", tuple(provenance))
    if previous >= 0 > current:
        return FeatureFact("dead_cross", tuple(provenance))
    if current > 0:
        return FeatureFact("above", tuple(provenance))
    if current < 0:
        return FeatureFact("below", tuple(provenance))
    return FeatureFact("level", tuple(provenance))


def slope_pct_5d_fact(values: pd.Series, *, provenance: Sequence[str]) -> FeatureFact:
    numeric = pd.to_numeric(values, errors="coerce")
    if len(numeric) < 5:
        return FeatureFact(UNKNOWN, tuple(provenance))
    frame = moving_average_slopes(
        pd.DataFrame({"value": numeric}), columns=("value",), lookback=5
    )
    latest = frame.iloc[-1]["value_slope_pct_5d"]
    if pd.isna(latest):
        return FeatureFact(UNKNOWN, tuple(provenance))
    return FeatureFact(float(latest), tuple(provenance))


def convergence_score_fact(
    *,
    close: object,
    ma_values: Mapping[str, object],
    provenance: Sequence[str],
) -> FeatureFact:
    try:
        close_value = _finite_number(close)
        averages = [_finite_number(ma_values[key]) for key in ("ma5", "ma20", "ma60")]
    except (KeyError, ValueError):
        return FeatureFact(UNKNOWN, tuple(provenance))
    if close_value <= 0:
        return FeatureFact(UNKNOWN, tuple(provenance))
    score = (max(averages) - min(averages)) / close_value * 100.0
    return FeatureFact(float(score), tuple(provenance))


def distance_pct_fact(
    *, close: object, average: object, provenance: Sequence[str]
) -> FeatureFact:
    try:
        close_value = _finite_number(close)
        average_value = _finite_number(average)
    except ValueError:
        return FeatureFact(UNKNOWN, tuple(provenance))
    if average_value == 0:
        return FeatureFact(UNKNOWN, tuple(provenance))
    return FeatureFact(((close_value / average_value) - 1.0) * 100.0, tuple(provenance))


def build_structure_feature_snapshot(
    frame: pd.DataFrame,
    *,
    intraday: pd.DataFrame | None = None,
    daily_provenance: Sequence[str] = (),
    intraday_provenance: Sequence[str] = (),
) -> dict[str, FeatureFact]:
    required = {"close", "volume"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"structure feature input missing columns: {missing}")
    daily_refs = tuple(daily_provenance)
    intraday_refs = tuple(intraday_provenance)
    if frame.empty:
        snapshot = _unknown_daily_snapshot(daily_refs)
        snapshot.update(_intraday_snapshot(intraday, provenance=intraday_refs))
        return snapshot
    close = pd.to_numeric(frame["close"], errors="coerce")
    moving = moving_averages(close, windows=(5, 10, 20, 60))
    slopes = moving_average_slopes(
        moving, columns=("ma5", "ma10", "ma20", "ma60"), lookback=5
    )
    distances = distance_from_moving_averages(close, windows=(5, 20, 60))
    combined = pd.concat(
        [pd.DataFrame({"close": close}), moving, slopes, distances],
        axis=1,
    )
    combined["ma_convergence_score"] = convergence_score(
        close,
        moving,
        columns=("ma5", "ma20", "ma60"),
    )
    latest = combined.iloc[-1]
    snapshot = {
        "ma5": _fact(latest["ma5"], daily_refs),
        "ma10": _fact(latest["ma10"], daily_refs),
        "ma20": _fact(latest["ma20"], daily_refs),
        "ma60": _fact(latest["ma60"], daily_refs),
        "ma5_slope_pct_5d": _fact(latest["ma5_slope_pct_5d"], daily_refs),
        "ma10_slope_pct_5d": _fact(latest["ma10_slope_pct_5d"], daily_refs),
        "ma20_slope_pct_5d": _fact(latest["ma20_slope_pct_5d"], daily_refs),
        "ma60_slope_pct_5d": _fact(latest["ma60_slope_pct_5d"], daily_refs),
        "ma_convergence_score": _fact(latest["ma_convergence_score"], daily_refs),
        "distance_ma5_pct": _fact(latest["distance_ma5_pct"], daily_refs),
        "distance_ma20_pct": _fact(latest["distance_ma20_pct"], daily_refs),
        "distance_ma60_pct": _fact(latest["distance_ma60_pct"], daily_refs),
        "ma5_ma20_cross": cross_state_fact(
            moving["ma5"], moving["ma20"], provenance=daily_refs
        ),
        "ma20_ma60_cross": cross_state_fact(
            moving["ma20"], moving["ma60"], provenance=daily_refs
        ),
    }
    snapshot.update(_intraday_snapshot(intraday, provenance=intraday_refs))
    return snapshot


def _intraday_snapshot(
    intraday: pd.DataFrame | None,
    *,
    provenance: tuple[str, ...],
) -> dict[str, FeatureFact]:
    if intraday is None:
        unknown = FeatureFact(UNKNOWN, provenance)
        return {
            "intraday_vwap": unknown,
            "last_above_intraday_vwap": unknown,
            "new_low_15m": unknown,
            "new_low_30m": unknown,
        }
    required = {"close", "low", "volume"}
    missing = sorted(required - set(intraday.columns))
    if missing:
        raise ValueError(f"intraday feature input missing columns: {missing}")
    close = pd.to_numeric(intraday["close"], errors="coerce")
    low = pd.to_numeric(intraday["low"], errors="coerce")
    volume = pd.to_numeric(intraday["volume"], errors="coerce")
    if (
        close.empty
        or volume.empty
        or low.empty
        or not _series_is_finite(close)
        or not _series_is_finite(low)
        or not _series_is_finite(volume)
        or volume.le(0).any()
        or volume.sum() <= 0
    ):
        vwap_fact = FeatureFact(UNKNOWN, provenance)
        above_fact = FeatureFact(UNKNOWN, provenance)
    else:
        vwap = float((close * volume).sum() / volume.sum())
        vwap_fact = FeatureFact(vwap, provenance)
        above_fact = FeatureFact(bool(float(close.iloc[-1]) >= vwap), provenance)
    return {
        "intraday_vwap": vwap_fact,
        "last_above_intraday_vwap": above_fact,
        "new_low_15m": _new_low_fact(low, bars=3, provenance=provenance),
        "new_low_30m": _new_low_fact(low, bars=6, provenance=provenance),
    }


def _new_low_fact(
    low: pd.Series, *, bars: int, provenance: tuple[str, ...]
) -> FeatureFact:
    numeric = pd.to_numeric(low, errors="coerce")
    if len(numeric) < bars or not _series_is_finite(numeric.tail(bars)):
        return FeatureFact(UNKNOWN, provenance)
    window = numeric.tail(bars)
    latest = float(window.iloc[-1])
    previous = window.iloc[:-1]
    return FeatureFact(bool(latest < float(previous.min())), provenance)


def _fact(value: object, provenance: tuple[str, ...]) -> FeatureFact:
    if pd.isna(value):
        return FeatureFact(UNKNOWN, provenance)
    if isinstance(value, bool):
        return FeatureFact(value, provenance)
    if isinstance(value, Real):
        return FeatureFact(float(value), provenance)
    return FeatureFact(UNKNOWN, provenance)


def _finite_number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("value must be numeric")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("value must be finite")
    return number


def _unknown_daily_snapshot(provenance: tuple[str, ...]) -> dict[str, FeatureFact]:
    unknown = FeatureFact(UNKNOWN, provenance)
    return {
        "ma5": unknown,
        "ma10": unknown,
        "ma20": unknown,
        "ma60": unknown,
        "ma5_slope_pct_5d": unknown,
        "ma10_slope_pct_5d": unknown,
        "ma20_slope_pct_5d": unknown,
        "ma60_slope_pct_5d": unknown,
        "ma_convergence_score": unknown,
        "distance_ma5_pct": unknown,
        "distance_ma20_pct": unknown,
        "distance_ma60_pct": unknown,
        "ma5_ma20_cross": unknown,
        "ma20_ma60_cross": unknown,
    }


def _series_is_finite(series: pd.Series) -> bool:
    return bool(pd.Series(series, dtype=float).map(math.isfinite).all())
