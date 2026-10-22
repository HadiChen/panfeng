"""Intraday VWAP readings bound to real minute bars (TODO 552).

The daily ``vwap()`` in ``volume.py`` is a session-level reading over daily bars.
TODO 552 asks for the intraday readings — day VWAP, window VWAP, whether price
left the session low and whether the tail repaired — each **bound to real minute
data, the window, the trade date and the source status**, so a reading can never
be mistaken for a session-level one or float free of its evidence.

Semantics (pinned by ``tests/test_intraday_vwap.py``):

- ``day_vwap`` — cumulative session VWAP, ``sum(turnover) / sum(volume)``.
  Turnover is authoritative because it is the actual traded value; when it is
  missing the typical-price fallback ``sum((high+low+close)/3 * volume) /
  sum(volume)`` is used, and the fact is reported in ``vwap_basis``.
- ``window_vwap`` — the same ratio over the trailing ``window`` minutes.
- ``left_low`` — price left the session low: the last close is above the session
  low by more than ``epsilon_pct``. ``False`` means it is sitting on the low, not
  "unknown": the comparison happened.
- ``tail_repaired`` — the tail window opened below the session VWAP and closed at
  or above it. A tail that never slipped below VWAP has nothing to repair, so it
  is ``False`` rather than ``unknown``.
- ``last_above_vwap`` — the last close against the session VWAP, the field the
  position gate already consumes.

Fail-closed: an empty slice, a zero/missing weight, bars that do not belong to
``data_date``, or a slice mixing two sources are all ``unknown`` — never a
division artefact, never a silently merged provider, never a drop to the plain
close. Two sources for the same minute double-count the session and hide口径
differences, so the caller must pass one source's bars and the error names the
offending sources.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from .protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

INTRADAY_VWAP_ALGORITHM = "intraday_minute_vwap"
INTRADAY_VWAP_ALGORITHM_VERSION = "1.0.0"

DEFAULT_WINDOW = 30
REQUIRED_POINTS = 2


def _vwap_ratio(
    *,
    turnover: list[float | None],
    volume: list[float | None],
    typical: list[float],
) -> tuple[float | None, str]:
    weights = [value for value in volume if value is not None and value > 0]
    if not weights:
        return None, "none"
    total_volume = sum(weights)
    if turnover and all(value is not None for value in turnover):
        total_turnover = sum(value for value in turnover if value is not None)
        return total_turnover / total_volume, "turnover"
    weighted = sum(
        price * (value if value is not None and value > 0 else 0.0)
        for price, value in zip(typical, volume)
    )
    return weighted / total_volume, "typical_price"


def intraday_vwap(
    *,
    timestamp: pd.Series,
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
    turnover: pd.Series | None = None,
    source: pd.Series | None = None,
    window: int = DEFAULT_WINDOW,
    epsilon_pct: float = 0.0,
    data_date: str,
    adjustment_mode: str,
    calculated_at: datetime | None = None,
) -> IndicatorResult:
    """Intraday VWAP readings from real minute bars for one ``data_date``."""

    if isinstance(window, bool) or not isinstance(window, int) or window <= 0:
        raise ValueError("window must be a positive integer")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")
    if not isinstance(epsilon_pct, (int, float)) or epsilon_pct < 0:
        raise ValueError("epsilon_pct must be a non-negative number")

    parameters: dict[str, Any] = {"window": window, "epsilon_pct": epsilon_pct}

    stamps = [str(value) for value in timestamp.tolist()]
    highs = pd.to_numeric(high, errors="coerce").tolist()
    lows = pd.to_numeric(low, errors="coerce").tolist()
    closes = pd.to_numeric(close, errors="coerce").tolist()
    volumes = pd.to_numeric(volume, errors="coerce").tolist()
    turnovers = (
        pd.to_numeric(turnover, errors="coerce").tolist()
        if turnover is not None
        else [None] * len(closes)
    )
    sources = [str(value) for value in source.tolist()] if source is not None else []

    lengths = {len(stamps), len(highs), len(lows), len(closes), len(volumes)}
    if len(lengths) != 1:
        raise ValueError("minute-bar series must share the same length")

    payload = [*highs, *lows, *closes, *volumes]
    digest = slice_digest([float(value) for value in payload if value is not None])

    def _unknown(error: str, confidence: float) -> IndicatorResult:
        return unknown_result(
            name="intraday_vwap",
            algorithm=INTRADAY_VWAP_ALGORITHM,
            algorithm_version=INTRADAY_VWAP_ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence,
            error=error,
        )

    if not closes:
        return _unknown("intraday vwap input is empty", 0.0)

    # Source binding: a reading may only rest on one source. Mixing two would
    # both double-count every minute and quietly merge provider口径 differences,
    # so a diverged slice is fail-closed rather than averaged.
    distinct_sources = sorted({value for value in sources if value})
    if len(distinct_sources) > 1:
        return _unknown(
            "intraday vwap sources diverged: " + ",".join(distinct_sources),
            0.0,
        )

    # Every bar must belong to the trade date the reading claims; a reading that
    # silently mixed another session would be a point-in-time violation.
    off_date = [stamp for stamp in stamps if not stamp.startswith(data_date.strip())]
    if off_date:
        return _unknown(
            f"intraday vwap bars outside {data_date.strip()}: {len(off_date)}",
            0.0,
        )

    finite = [
        index
        for index, value in enumerate(closes)
        if value is not None and value == value
    ]
    if len(finite) < REQUIRED_POINTS:
        return _unknown(
            f"intraday vwap warm-up short: {len(finite)} of {REQUIRED_POINTS} bars",
            confidence_from_depth(len(finite), REQUIRED_POINTS),
        )

    typical = [
        (highs[index] + lows[index] + closes[index]) / 3
        if highs[index] is not None and lows[index] is not None
        else closes[index]
        for index in range(len(closes))
    ]
    day_vwap, basis = _vwap_ratio(turnover=turnovers, volume=volumes, typical=typical)
    if day_vwap is None:
        return _unknown("intraday vwap has no positive volume weight", 0.0)

    tail_start = max(0, len(closes) - window)
    window_vwap, _ = _vwap_ratio(
        turnover=turnovers[tail_start:],
        volume=volumes[tail_start:],
        typical=typical[tail_start:],
    )

    # ``low`` is a per-reading input, not a precondition for the whole result: a
    # provider that carries no low (tencent) still yields a valid VWAP, and only
    # ``left_low`` becomes unknown. This must never raise - it runs in the
    # production path, where an exception would break the daily run.
    finite_lows = [value for value in lows if value is not None and value == value]
    session_low = min(finite_lows) if finite_lows else None
    last_close = closes[-1]
    last_above_vwap = last_close >= day_vwap
    left_low = (
        last_close > session_low * (1 + epsilon_pct)
        if session_low is not None
        else None
    )
    tail_opened_below = (
        closes[tail_start] < day_vwap if closes[tail_start] is not None else None
    )
    tail_repaired = bool(tail_opened_below and last_above_vwap)

    source_status = "single_source" if distinct_sources else "unknown"

    return IndicatorResult(
        name="intraday_vwap",
        status=IndicatorStatus.OK,
        algorithm=INTRADAY_VWAP_ALGORITHM,
        algorithm_version=INTRADAY_VWAP_ALGORITHM_VERSION,
        parameters=parameters,
        window=window,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=calculated_at or now_utc(),
        confidence=confidence_from_depth(len(finite), max(window, REQUIRED_POINTS)),
        values={
            "day_vwap": day_vwap,
            "window_vwap": window_vwap,
            "vwap_basis": basis,
            "left_low": left_low,
            "tail_repaired": tail_repaired,
            "last_above_vwap": last_above_vwap,
            "session_low": session_low,
            "last_close": last_close,
            "bar_count": len(finite),
            "window_bars": len(closes) - tail_start,
            "source_status": source_status,
            "sources": distinct_sources,
        },
    )


__all__ = ["intraday_vwap", "INTRADAY_VWAP_ALGORITHM_VERSION"]
