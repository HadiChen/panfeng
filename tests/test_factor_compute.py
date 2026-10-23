"""Factor family Task 4: extended windows and fundamental factor wiring."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from panfeng.factors.compute import (
    FACTOR_NAMES,
    compute_extended_factors,
    factor_status,
)


def _history(closes: list[float], start: date = date(2026, 1, 1)) -> list[dict]:
    rows = []
    day = start
    for index, close in enumerate(closes):
        rows.append(
            {
                "trade_date": (day + timedelta(days=index)).isoformat(),
                "close": close,
                "volume": 1000.0,
                "turnover": 1.0 + index * 0.01,
            }
        )
    return rows


def test_short_history_all_unknown_never_fabricated():
    values = compute_extended_factors(_history([10.0, 10.5, 11.0]))
    assert set(values) == set(FACTOR_NAMES)
    assert all(value is None for value in values.values())
    assert factor_status(values) == "unknown"


def test_momentum_60_and_120_hand_recompute():
    # Strictly linear closes: close_n = 100 + n.
    closes = [100.0 + index for index in range(121)]
    values = compute_extended_factors(_history(closes))
    # 60d window uses closes[-61] as base: index 60 -> 160; last index 120 -> 220.
    assert values["momentum_60d"] == pytest.approx((220.0 / 160.0 - 1.0) * 100.0)
    # 120d window uses closes[-121] = index 0 -> 100.
    assert values["momentum_120d"] == pytest.approx((220.0 / 100.0 - 1.0) * 100.0)


def test_61_rows_gives_momentum_60_but_120_unknown():
    closes = [50.0 + index * 0.5 for index in range(61)]
    values = compute_extended_factors(_history(closes))
    assert values["momentum_60d"] == pytest.approx(
        (closes[-1] / closes[0] - 1.0) * 100.0
    )
    assert values["momentum_120d"] is None
    assert factor_status(values) == "partial"


def test_missing_close_in_long_window_voids_longer_factors():
    closes = [100.0 + index for index in range(121)]
    history = _history(closes)
    history[5]["close"] = None  # non-finite inside the 120d window
    values = compute_extended_factors(history)
    assert values["momentum_120d"] is None
    # The 60d window (last 61 rows) does not include the broken early row.
    assert values["momentum_60d"] is not None


def test_valuation_and_fundamentals_are_copied_finite_only():
    closes = [100.0 + index for index in range(121)]
    values = compute_extended_factors(
        _history(closes),
        valuation={"pe_ttm": 8.5, "pb_mrq": 1.2, "ps_ttm": float("inf")},
        fundamentals={
            "roe_weighted": 12.0,
            "net_profit_yoy": -2.0,
            "revenue_yoy": None,
        },
    )
    assert values["pe_ttm"] == pytest.approx(8.5)
    assert values["pb_mrq"] == pytest.approx(1.2)
    assert values["ps_ttm"] is None  # inf rejected, not clamped
    assert values["roe_weighted"] == pytest.approx(12.0)
    assert values["net_profit_yoy"] == pytest.approx(-2.0)
    assert values["revenue_yoy"] is None
    assert factor_status(values) == "partial"


def test_complete_status_when_every_factor_present():
    closes = [100.0 + index for index in range(121)]
    values = compute_extended_factors(
        _history(closes),
        benchmark_by_date={date(2026, 1, 1): 3000.0},
        valuation={"pe_ttm": 8.5, "pb_mrq": 1.2, "ps_ttm": 1.1},
        fundamentals={
            "roe_weighted": 12.0,
            "net_profit_yoy": -2.0,
            "revenue_yoy": 5.0,
        },
    )
    # benchmark has a single value for both endpoints -> 0% benchmark return,
    # so the 20d excess return equals the stock 20d return: closes[-21] -> [-1].
    stock_20d = (closes[-1] / closes[-21] - 1.0) * 100.0
    assert values["relative_strength_20d"] == pytest.approx(stock_20d)
    assert factor_status(values) == "complete"


def test_fundamentals_do_not_rescue_unknown_price_factors():
    values = compute_extended_factors(
        _history([1.0]),
        valuation={"pe_ttm": 8.5},
        fundamentals={"roe_weighted": 12.0},
    )
    assert values["momentum_20d"] is None
    assert values["pe_ttm"] == pytest.approx(8.5)
    assert factor_status(values) == "partial"
