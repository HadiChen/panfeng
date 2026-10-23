"""Factor family Task 5: cross-sectional percentile ranking reports."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from panfeng.factors.reporting import (
    FactorDailyReport,
    build_daily_factor_report,
    render_report_bytes,
    write_daily_report,
)


def _history(closes: list[float], start: date = date(2026, 1, 1)) -> list[dict]:
    return [
        {
            "trade_date": (start + timedelta(days=index)).isoformat(),
            "close": close,
            "volume": 1000.0,
            "turnover": 1.0,
        }
        for index, close in enumerate(closes)
    ]


def _providers(closes_by_symbol: dict[str, list[float]]):
    def history(thscode: str, as_of: date):
        return _history(closes_by_symbol[thscode])

    def valuation(thscode: str, as_of: date):
        return {"pe_ttm": 10.0, "pb_mrq": 1.0, "ps_ttm": 1.0}

    def fundamentals(thscode: str, as_of: date):
        return {"roe_weighted": 10.0, "net_profit_yoy": 5.0, "revenue_yoy": 5.0}

    return history, valuation, fundamentals


def test_percentile_rank_hand_recompute_and_direction():
    # Three names with steadily increasing 20d return (higher = better).
    closes = {
        "A": [100.0 + index for index in range(25)],
        "B": [100.0 + index * 2.0 for index in range(25)],
        "C": [100.0 + index * 0.5 for index in range(25)],
    }
    history, valuation, fundamentals = _providers(closes)
    report = build_daily_factor_report(
        symbols=list(closes),
        as_of=date(2026, 1, 25),
        history_provider=history,
        valuation_provider=valuation,
        fundamentals_provider=fundamentals,
    )
    assert report.status == "complete"
    rows = {row["thscode"]: row for row in report.rows}
    # momentum_20d: C < A < B -> percentiles 0.0 / 0.5 / 1.0
    assert rows["C"]["factor_percentiles"]["momentum_20d"] == pytest.approx(0.0)
    assert rows["A"]["factor_percentiles"]["momentum_20d"] == pytest.approx(0.5)
    assert rows["B"]["factor_percentiles"]["momentum_20d"] == pytest.approx(1.0)
    # pe_ttm is "lower is better", all equal -> all get median 0.5
    for row in rows.values():
        assert row["factor_percentiles"]["pe_ttm"] == pytest.approx(0.5)


def test_ties_use_average_rank():
    closes = {
        "A": [100.0 + index for index in range(25)],
        "B": [100.0 + index for index in range(25)],
        "C": [100.0 + index * 0.5 for index in range(25)],
    }
    history, valuation, fundamentals = _providers(closes)
    report = build_daily_factor_report(
        symbols=list(closes),
        as_of=date(2026, 1, 25),
        history_provider=history,
        valuation_provider=valuation,
        fundamentals_provider=fundamentals,
    )
    rows = {row["thscode"]: row for row in report.rows}
    # A and B tie at the top -> both get percentile (1+2)/2 rank -> (2.5/2)=?
    # average 0-based rank 1.5 over (n-1)=2 -> 0.75
    assert rows["A"]["factor_percentiles"]["momentum_20d"] == pytest.approx(0.75)
    assert rows["B"]["factor_percentiles"]["momentum_20d"] == pytest.approx(0.75)
    assert rows["C"]["factor_percentiles"]["momentum_20d"] == pytest.approx(0.0)


def test_blocked_cross_section_below_minimum():
    closes = {
        "A": [100.0 + index for index in range(25)],
        "B": [100.0 + index * 2.0 for index in range(25)],
    }
    history, valuation, fundamentals = _providers(closes)
    report = build_daily_factor_report(
        symbols=list(closes),
        as_of=date(2026, 1, 25),
        history_provider=history,
        valuation_provider=valuation,
        fundamentals_provider=fundamentals,
    )
    assert report.status == "blocked"
    assert report.rows == ()
    assert "too thin" in (report.blocked_reason or "")


def test_insufficient_history_and_unknown_are_rejected_not_ranked():
    closes = {
        "A": [100.0 + index for index in range(25)],
        "B": [100.0 + index * 2.0 for index in range(25)],
        "C": [100.0 + index * 0.5 for index in range(25)],
        "NEW": [100.0, 101.0],  # too short
    }
    history, valuation, fundamentals = _providers(closes)
    report = build_daily_factor_report(
        symbols=list(closes),
        as_of=date(2026, 1, 25),
        history_provider=history,
        valuation_provider=valuation,
        fundamentals_provider=fundamentals,
    )
    assert report.status == "complete"
    assert {row["thscode"] for row in report.rows} == {"A", "B", "C"}
    assert report.rejected_counts["insufficient_history"] == 1


def test_render_is_byte_idempotent(tmp_path):
    closes = {
        "A": [100.0 + index for index in range(25)],
        "B": [100.0 + index * 2.0 for index in range(25)],
        "C": [100.0 + index * 0.5 for index in range(25)],
    }
    history, valuation, fundamentals = _providers(closes)
    kwargs = dict(
        symbols=list(closes),
        as_of=date(2026, 1, 25),
        history_provider=history,
        valuation_provider=valuation,
        fundamentals_provider=fundamentals,
    )
    first = build_daily_factor_report(**kwargs)
    second = build_daily_factor_report(**kwargs)
    assert render_report_bytes(first) == render_report_bytes(second)

    root = tmp_path / "reports"
    path1 = write_daily_report(root, first)
    bytes1 = path1.read_bytes()
    path2 = write_daily_report(root, second)
    assert path1 == path2
    assert path1.read_bytes() == bytes1
    assert b'"content_digest"' in bytes1


def test_report_has_no_composite_score():
    closes = {
        "A": [100.0 + index for index in range(25)],
        "B": [100.0 + index * 2.0 for index in range(25)],
        "C": [100.0 + index * 0.5 for index in range(25)],
    }
    history, valuation, fundamentals = _providers(closes)
    report = build_daily_factor_report(
        symbols=list(closes),
        as_of=date(2026, 1, 25),
        history_provider=history,
        valuation_provider=valuation,
        fundamentals_provider=fundamentals,
    )
    for row in report.rows:
        assert "score" not in row
        assert "factor_values" in row
        assert "factor_percentiles" in row


def test_blocked_report_still_renderable():
    report = FactorDailyReport(
        as_of=date(2026, 1, 25),
        status="blocked",
        blocked_reason="cross-section too thin",
        rows=(),
        rejected_counts={"insufficient_history": 1},
    )
    payload = render_report_bytes(report)
    assert b'"blocked"' in payload
