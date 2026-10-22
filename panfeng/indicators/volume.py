"""Volume ratios and volume-weighted price for the phase-3 state engine."""

from __future__ import annotations

import pandas as pd

from .protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

VWAP_ALGORITHM = "vwap_typical_price"
VWAP_ALGORITHM_VERSION = "1.0.0"


def vwap(
    *,
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    window: int = 20,
    data_date: str,
    adjustment_mode: str,
) -> IndicatorResult:
    """Volume-weighted average price over the most recent ``window`` sessions.

    Uses the typical price ``(high + low + close) / 3`` — the convention the
    desktop clients this project reconciles against use.  A zero or missing
    weight makes the ratio undefined, so those are ``unknown`` rather than a
    division-by-zero artefact or a drop to the plain close.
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
    volumes = pd.to_numeric(volume, errors="coerce").tolist()

    lengths = {len(highs), len(lows), len(closes), len(volumes)}
    payload = [*highs, *lows, *closes, *volumes]
    digest = slice_digest([float(value) for value in payload])

    if len(lengths) != 1 or not lengths or 0 in lengths:
        return unknown_result(
            name="vwap",
            algorithm=VWAP_ALGORITHM,
            algorithm_version=VWAP_ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error="vwap input series have mismatched or empty lengths",
        )

    if any(value != value for value in payload):
        return unknown_result(
            name="vwap",
            algorithm=VWAP_ALGORITHM,
            algorithm_version=VWAP_ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error="vwap input contains missing bars",
        )

    count = len(closes)
    if count < window:
        return unknown_result(
            name="vwap",
            algorithm=VWAP_ALGORITHM,
            algorithm_version=VWAP_ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence_from_depth(count, window),
            error=f"vwap warm-up short: {count} of {window} points",
        )

    typical = [
        (float(hi) + float(lo) + float(cl)) / 3.0
        for hi, lo, cl in zip(highs[-window:], lows[-window:], closes[-window:])
    ]
    weights = [float(value) for value in volumes[-window:]]
    total_weight = sum(weights)
    if total_weight <= 0:
        return unknown_result(
            name="vwap",
            algorithm=VWAP_ALGORITHM,
            algorithm_version=VWAP_ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error="vwap window has no traded volume",
        )

    average = sum(t * w for t, w in zip(typical, weights)) / total_weight
    latest_close = float(closes[-1])

    return IndicatorResult(
        name="vwap",
        status=IndicatorStatus.OK,
        algorithm=VWAP_ALGORITHM,
        algorithm_version=VWAP_ALGORITHM_VERSION,
        parameters=parameters,
        window=window,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=now_utc(),
        confidence=confidence_from_depth(count, window),
        values={
            "vwap": average,
            "distance_pct": (latest_close - average) / average * 100,
            "typical_price": typical[-1],
            "traded_volume": total_weight,
        },
    )


def volume_features(volume: pd.Series) -> pd.DataFrame:
    values = pd.to_numeric(volume, errors="coerce")
    volume_ma5 = values.rolling(5, min_periods=5).mean()
    previous_5_average = values.shift(5).rolling(5, min_periods=5).mean()
    recent_5_average = values.rolling(5, min_periods=5).mean()
    return pd.DataFrame(
        {
            "volume_ma5": volume_ma5,
            "volume_ratio_5": values / volume_ma5,
            "volume_5_vs_prev5_ratio": recent_5_average / previous_5_average,
        },
        index=volume.index,
    )
