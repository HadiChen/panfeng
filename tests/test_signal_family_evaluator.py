"""Core caliber checks for the signal-family evaluator."""

from __future__ import annotations

from datetime import date, timedelta

from tools.signal_family_evaluator import (
    HOLDING_DAYS,
    SLOPE_UP_THRESHOLD,
    _generate_signals,
    _slope_pct_5d,
    _sma,
    _stats,
)


def test_sma_uses_exact_window_and_stays_unknown_when_short() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    assert _sma(values, 5, 3) is None
    assert _sma(values, 5, 4) == 3.0
    assert _sma(values, 5, 5) == 4.0


def test_slope_pct_5d_is_positive_for_rising_series() -> None:
    values = [10.0, 11.0, 12.0, 13.0, 14.0]
    slope = _slope_pct_5d(values, 4)  # type: ignore[arg-type]
    assert slope is not None and slope > SLOPE_UP_THRESHOLD
    assert _slope_pct_5d([None, None, None, None, 10.0], 4) is None  # type: ignore[list-item]


def test_signals_use_only_prior_20_closes_and_t_plus_20_return() -> None:
    """Synthetic uptrend: one breakout with known T+20 return, no look-ahead."""

    start = date(2022, 1, 4)
    closes = [100.0 + i * 0.5 for i in range(90)]
    closes[65:] = [140.0 + (i - 65) * 0.5 for i in range(65, 90)]
    closes[65 + HOLDING_DAYS] = 154.0  # +10% from the breakout close of 140
    rows = [
        (start + timedelta(days=i), close, 1000.0) for i, close in enumerate(closes)
    ]
    # simple caliber: every rising day is a breakout, so the jump day is hit.
    signals = _generate_signals({"000001.SZ": rows}, caliber="simple")
    breakouts = [item for item in signals if item["setup"] == "breakout"]
    assert breakouts
    hit = [item for item in breakouts if item["date"] == rows[65][0]]
    assert len(hit) == 1
    assert abs(hit[0]["gross_return"] - 0.10) < 1e-9


def test_stats_reports_net_return_gross_minus_round_trip_cost() -> None:
    stats = _stats(
        [
            {"gross_return": 0.05, "net_return": 0.05 - 0.00276},
            {"gross_return": -0.05, "net_return": -0.05 - 0.00276},
        ]
    )
    assert stats["count"] == 2
    assert stats["win_rate"] == 0.5
    assert abs(stats["gross_mean"]) < 1e-9
    assert abs(stats["net_mean"] + 0.00276) < 1e-9
