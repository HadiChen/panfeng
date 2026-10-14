"""P2-2 producer integration: RSI, relative sector strength, and the three-way
divergence (MACD / RSI / relative strength) wired into the production chain.

These lock down the half of P2-2 that batch 9 had not connected yet: RSI and
relative sector strength were raw features, not audited producers, and only the
MACD divergence existed.  The tests pin:

- ``rsi_indicator`` / ``relative_strength_indicator`` report through the P2-1
  protocol (algorithm identity, provenance, warm-up ``unknown``).
- relative strength is ``unknown`` when the sector benchmark is missing, never a
  fabricated number that would let the core setting be graded against nothing.
- ``_extended_indicator_fields`` runs the three divergence producers
  independently and never lets one missing type masquerade as another.
- the run is deterministic (idempotent re-run yields identical fields).
"""

from __future__ import annotations

import pandas as pd
import pytest

from panfeng.automation.signal_input import _extended_indicator_fields
from panfeng.indicators.divergence import (
    relative_strength_divergence,
    rsi_divergence,
)
from panfeng.indicators.protocol import IndicatorStatus
from panfeng.indicators.relative_strength_producer import relative_strength_indicator
from panfeng.indicators.rsi import rsi, rsi_indicator


def _ohlcv(n: int = 100, *, seed: int = 1) -> pd.DataFrame:
    rng = __import__("numpy").random.default_rng(seed)
    close = 100.0 + rng.normal(0, 1, n).cumsum()
    close = pd.Series(close).clip(lower=1.0)
    high = (close + rng.uniform(0, 1.5, n)).to_numpy()
    low = (close - rng.uniform(0, 1.5, n)).to_numpy()
    volume = rng.integers(1_000_000, 5_000_000, n).astype(float)
    dates = pd.date_range("2024-01-02", periods=n, freq="B")
    return pd.DataFrame(
        {
            "trade_date": dates,
            "open": close.to_numpy(),
            "high": high,
            "low": low,
            "close": close.to_numpy(),
            "volume": volume,
        }
    )


# --------------------------------------------------------------------------
# Individual producers
# --------------------------------------------------------------------------


def test_rsi_indicator_reports_provenance_and_state():
    close = _ohlcv(60)["close"]
    result = rsi_indicator(close, data_date="2026-01-01", adjustment_mode="qfq")
    assert result.status is IndicatorStatus.OK
    assert result.algorithm == "wilder_rsi"
    assert result.values["rsi"] == pytest.approx(rsi(close, 14).iloc[-1])
    assert result.values["state"] in {"overbought", "oversold", "neutral"}
    # input digest is stable for identical input
    again = rsi_indicator(close, data_date="2026-01-01", adjustment_mode="qfq")
    assert again.input_digest == result.input_digest


def test_rsi_indicator_unknown_on_warmup_short():
    close = _ohlcv(10)["close"]
    result = rsi_indicator(close, data_date="2026-01-01", adjustment_mode="qfq")
    assert result.status is IndicatorStatus.UNKNOWN
    assert "warm-up" in (result.error or "")


def test_rsi_indicator_rejects_unusable_parameters():
    close = _ohlcv(60)["close"]
    with pytest.raises(ValueError):
        rsi_indicator(close, period=0, data_date="2026-01-01", adjustment_mode="qfq")


def test_relative_strength_indicator_compares_against_benchmark():
    frame = _ohlcv(60)
    close = frame["close"]
    benchmark = (close * 0.95).reset_index(drop=True)
    result = relative_strength_indicator(
        close, benchmark, data_date="2026-01-01", adjustment_mode="qfq"
    )
    assert result.status is IndicatorStatus.OK
    assert result.values["relative_strength"] is not None
    assert result.values["window"] == 20


def test_relative_strength_indicator_unknown_when_benchmark_missing():
    close = _ohlcv(60)["close"]
    missing = pd.Series([float("nan")] * len(close))
    result = relative_strength_indicator(
        close, missing, data_date="2026-01-01", adjustment_mode="qfq"
    )
    assert result.status is IndicatorStatus.UNKNOWN
    assert "benchmark" in (result.error or "")


def test_rsi_divergence_and_relative_strength_divergence_run():
    frame = _ohlcv(80)
    close = frame["close"]
    rsi_series = rsi(close, 14)
    rd = rsi_divergence(
        close, rsi_series, data_date="2026-01-01", adjustment_mode="qfq"
    )
    assert rd.status is IndicatorStatus.OK
    assert rd.values["divergence"] in {"bullish", "bearish", "none"}

    benchmark = (close * 0.95).reset_index(drop=True)
    from panfeng.indicators.features import relative_strength as _rs

    rs_series = _rs(close, benchmark, 20)
    rsd = relative_strength_divergence(
        close, rs_series, data_date="2026-01-01", adjustment_mode="qfq"
    )
    assert rsd.status is IndicatorStatus.OK
    assert rsd.values["divergence"] in {"bullish", "bearish", "none"}


def test_divergence_unknown_on_warmup_short():
    frame = _ohlcv(10)
    close = frame["close"]
    rd = rsi_divergence(
        close, rsi(close, 14), data_date="2026-01-01", adjustment_mode="qfq"
    )
    assert rd.status is IndicatorStatus.UNKNOWN


# --------------------------------------------------------------------------
# Wiring into the production chain
# --------------------------------------------------------------------------


def test_extended_indicator_fields_produces_three_independent_divergences():
    frame = _ohlcv(120)
    benchmark = (frame["close"] * 0.95).reset_index(drop=True)
    fields = _extended_indicator_fields(
        frame,
        code="000001.SZ",
        data_date="2026-06-01",
        adjust="qfq",
        source="hithink",
        benchmark_close=benchmark,
    )
    # MACD values + axis/cross state are now persisted
    assert "macd_dif" in fields and fields["macd_dif"] is not None
    assert fields["macd_cross"] in {"golden", "dead", "none"}
    assert fields["macd_above_zero_axis"] in (True, False)
    assert fields["macd_histogram_state"] in {"expanding", "shrinking"}
    # RSI + relative strength producers are wired
    assert fields.get("rsi14") is not None
    assert fields.get("rsi_state") in {"overbought", "oversold", "neutral"}
    assert fields.get("relative_strength") is not None
    # three divergences are saved independently
    assert fields["macd_divergence_kind"] in {"bullish", "bearish", "none", "unknown"}
    assert fields["rsi_divergence_kind"] in {"bullish", "bearish", "none", "unknown"}
    assert fields["relative_strength_divergence_kind"] in {
        "bullish",
        "bearish",
        "none",
        "unknown",
    }
    # provenance blob records every producer, including the three divergences
    provenance = fields["extended_indicators"]
    assert isinstance(provenance, dict)
    assert "macd" in provenance
    assert "rsi" in provenance
    assert "relative_strength" in provenance
    assert "macd_divergence" in provenance
    assert "rsi_divergence" in provenance
    assert "relative_strength_divergence" in provenance


def test_extended_indicator_fields_missing_benchmark_yields_unknown_relative_strength():
    frame = _ohlcv(120)
    fields = _extended_indicator_fields(
        frame,
        code="000001.SZ",
        data_date="2026-06-01",
        adjust="qfq",
        source="hithink",
        benchmark_close=None,
    )
    # MACD / RSI still compute; relative strength + its divergence are unknown,
    # never a fabricated value.
    assert fields.get("macd_dif") is not None
    assert fields.get("rsi14") is not None
    assert fields.get("relative_strength") is None
    assert fields["relative_strength_divergence_kind"] == "unknown"
    provenance = fields["extended_indicators"]
    assert isinstance(provenance, dict)
    relative_strength = provenance["relative_strength"]
    assert isinstance(relative_strength, dict)
    assert relative_strength["status"] == "unknown"


def test_extended_indicator_fields_is_idempotent():
    frame = _ohlcv(120)
    benchmark = (frame["close"] * 0.95).reset_index(drop=True)
    first = _extended_indicator_fields(
        frame,
        code="000001.SZ",
        data_date="2026-06-01",
        adjust="qfq",
        source="hithink",
        benchmark_close=benchmark,
    )
    second = _extended_indicator_fields(
        frame,
        code="000001.SZ",
        data_date="2026-06-01",
        adjust="qfq",
        source="hithink",
        benchmark_close=benchmark,
    )
    for key in (
        "macd_dif",
        "macd_dea",
        "macd_histogram",
        "rsi14",
        "rsi_state",
        "relative_strength",
        "macd_divergence_kind",
        "rsi_divergence_kind",
        "relative_strength_divergence_kind",
    ):
        assert first.get(key) == second.get(key), key
    assert first["extended_indicators"] == second["extended_indicators"]
