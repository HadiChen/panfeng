"""Batch 9 red light: extended indicators must be real producers, not DTO shapes.

This pins P2-1 (one indicator computation protocol) and the momentum half of
P2-2 (MACD as a real producer).  What it locks down:

- A producer must report **how** a number was produced: algorithm, algorithm
  version, parameters, window, input slice digest, adjustment mode, data date,
  calculation time, status and confidence.  A bare float cannot be audited, and
  an audited number is the whole point of the P2 evidence chain.
- Warm-up shortfall and missing inputs must surface as ``unknown`` rather than a
  synthetic value.  Forward-filling a warm-up window manufactures facts.
- The MACD histogram uses the A-share convention ``2 * (DIF - DEA)``, the one
  the desktop clients this project reconciles against display.

The closing series below is a real frozen slice (002371.SZ, 2026-07-01 →
2026-09-22, 60 sessions), not a synthetic fixture.
"""

from __future__ import annotations

import hashlib

import pandas as pd
import pytest

from panfeng.indicators.momentum import macd
from panfeng.indicators.protocol import IndicatorResult, IndicatorStatus


CLOSES: list[float] = [
    934.598,
    841.058,
    816,
    803.6,
    806.39,
    802.32,
    878.43,
    801,
    764.3,
    774.2,
    742.66,
    702.76,
    677,
    676.91,
    744.6,
    764,
    740,
    757,
    770,
    715,
    706.39,
    668.07,
    687,
    641.3,
    687,
    734.2,
    742.5,
    751.99,
    760,
    746.1,
    760,
    738.6,
    738.66,
    765.97,
    777,
    712.95,
    712.55,
    714.43,
    707.9,
    700.4,
    700.7,
    718,
    697.51,
    699.79,
    667.7,
    667,
    655.84,
    638.17,
    660.65,
    647.87,
    646.4,
    638.64,
    634,
    626,
    638.16,
    662.89,
    665.5,
    686.51,
    676.61,
    672.92,
]

DATA_DATE = "2026-09-22"
ADJUSTMENT = "hfq"


def _ema(values: list[float], period: int) -> list[float]:
    """Independent EMA reference implementation, used to cross-check the producer."""

    alpha = 2.0 / (period + 1.0)
    out: list[float] = []
    previous: float | None = None
    for value in values:
        previous = value if previous is None else alpha * value + (1 - alpha) * previous
        out.append(previous)
    return out


def _reference_macd(values: list[float], fast: int, slow: int, signal: int):
    ema_fast = _ema(values, fast)
    ema_slow = _ema(values, slow)
    dif = [f - s for f, s in zip(ema_fast, ema_slow)]
    dea = _ema(dif, signal)
    histogram = [2.0 * (d - e) for d, e in zip(dif, dea)]
    return dif[-1], dea[-1], histogram[-1]


def test_macd_reports_full_provenance() -> None:
    result = macd(
        pd.Series(CLOSES, dtype=float),
        fast=12,
        slow=26,
        signal=9,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert isinstance(result, IndicatorResult)
    assert result.name == "macd"
    assert result.status is IndicatorStatus.OK
    assert result.algorithm
    assert result.algorithm_version
    assert result.parameters == {"fast": 12, "slow": 26, "signal": 9}
    assert result.window == 26
    assert result.adjustment_mode == ADJUSTMENT
    assert result.data_date == DATA_DATE
    assert result.calculated_at is not None
    assert 0.0 < result.confidence <= 1.0
    assert result.error is None

    # The input digest must be a stable function of the slice actually used.
    assert (
        result.input_digest
        == hashlib.sha256(
            ",".join(f"{value:.6f}" for value in CLOSES).encode("utf-8")
        ).hexdigest()
    )


def test_macd_matches_independent_reference() -> None:
    result = macd(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    expected_dif, expected_dea, expected_histogram = _reference_macd(CLOSES, 12, 26, 9)
    assert result.values["dif"] == pytest.approx(expected_dif, abs=1e-9)
    assert result.values["dea"] == pytest.approx(expected_dea, abs=1e-9)
    # A-share convention: the histogram is 2 * (DIF - DEA), not DIF - DEA.
    assert result.values["histogram"] == pytest.approx(expected_histogram, abs=1e-9)


def test_macd_reports_axis_cross_and_histogram_state() -> None:
    result = macd(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.values["above_zero_axis"] in {True, False}
    assert result.values["above_zero_axis"] == (result.values["dif"] > 0)
    assert result.values["cross"] in {"golden", "dead", "none"}
    assert result.values["histogram_state"] in {"expanding", "shrinking"}
    assert result.values["histogram_state"] == (
        "expanding"
        if abs(result.values["histogram"]) > abs(result.values["previous_histogram"])
        else "shrinking"
    )


def test_macd_is_unknown_when_warm_up_is_short() -> None:
    result = macd(
        pd.Series(CLOSES[:20], dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.values == {}
    assert result.error


def test_macd_is_unknown_when_inputs_are_missing() -> None:
    series = pd.Series(CLOSES, dtype=float)
    series.iloc[10:15] = float("nan")

    result = macd(series, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT)

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.error


def test_macd_is_idempotent_and_digest_stable() -> None:
    first = macd(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )
    second = macd(
        pd.Series(CLOSES, dtype=float),
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )

    assert first.values == second.values
    assert first.input_digest == second.input_digest
    assert first.algorithm_version == second.algorithm_version


def test_macd_rejects_unusable_parameters() -> None:
    series = pd.Series(CLOSES, dtype=float)
    with pytest.raises(ValueError, match="fast"):
        macd(series, fast=0, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT)
    with pytest.raises(ValueError, match="slow"):
        macd(series, slow=0, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT)
    with pytest.raises(ValueError, match="signal"):
        macd(series, signal=0, data_date=DATA_DATE, adjustment_mode=ADJUSTMENT)
    with pytest.raises(ValueError, match="adjustment_mode"):
        macd(series, data_date=DATA_DATE, adjustment_mode="")
