"""Derived indicator snapshots persist and feed the next run (P0-5)."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from panfeng.storage.duckdb_store import DuckDBStore


def _row(thscode: str, trade_date: str, *, stage: str = "prelaunch_turn") -> dict:
    return {
        "thscode": thscode,
        "trade_date": trade_date,
        "algorithm_version": "1.0.0",
        "session": "close",
        "close": 100.0,
        "ma5": 99.0,
        "ma10": 98.5,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.30,
        "ma20_slope_pct_5d": 0.02,
        "ma60_slope_pct_5d": -0.25,
        "ma5_slope_state": "up",
        "ma20_slope_state": "flat",
        "ma60_slope_state": "down",
        "ma5_ma20_cross": "above",
        "ma20_ma60_cross": "below",
        "ma_convergence_score": 2.2,
        "distance_ma5_pct": 1.01,
        "distance_ma20_pct": 2.04,
        "distance_ma60_pct": -4.76,
        "structure_stage": stage,
        "structure_transition": "stage_candidate",
        "structure_rule": "prelaunch_turn",
        "acceleration_risk": "none",
        # P2-2 extended indicators (persisted alongside the MA/structure columns)
        "macd_dif": 1.2,
        "macd_dea": 1.0,
        "macd_histogram": 0.4,
        "macd_cross": "golden",
        "macd_above_zero_axis": True,
        "macd_histogram_state": "expanding",
        "rsi6": 55.0,
        "rsi14": 60.0,
        "rsi_state": "neutral",
        "relative_strength": 2.5,
        "macd_divergence_kind": "none",
        "rsi_divergence_kind": "bullish",
        "relative_strength_divergence_kind": "none",
        "extended_indicators_json": json.dumps({"macd": {"status": "ok"}}),
    }


def _store(tmp_path):
    return DuckDBStore(tmp_path / "panfeng.duckdb")


def test_snapshots_round_trip_and_previous_read(tmp_path):
    with _store(tmp_path) as store:
        store.record_indicator_snapshots(
            [_row("000426.SZ", "2026-09-03")],
            computed_at=datetime(2026, 9, 3, 15, 30),
        )
        previous = store.read_previous_indicator_snapshot(
            thscode="000426.SZ", before_date="2026-09-04"
        )
        assert previous is not None
        assert previous["structure_stage"] == "prelaunch_turn"
        assert previous["ma60_slope_pct_5d"] == pytest.approx(-0.25)
        assert previous["ma5_ma20_cross"] == "above"
        # Strictly before: the same trade date is not its own previous state.
        assert (
            store.read_previous_indicator_snapshot(
                thscode="000426.SZ", before_date="2026-09-03"
            )
            is None
        )


def test_first_write_per_date_wins_and_history_is_never_rewritten(tmp_path):
    with _store(tmp_path) as store:
        store.record_indicator_snapshots(
            [_row("000426.SZ", "2026-09-03", stage="prelaunch_turn")],
            computed_at=datetime(2026, 9, 3, 11, 30),
        )
        # A later refresh of the same date (intraday -> close) must not
        # rewrite the stage a run already recorded: the previous-date read
        # downstream anchors on it.
        store.record_indicator_snapshots(
            [_row("000426.SZ", "2026-09-03", stage="downtrend")],
            computed_at=datetime(2026, 9, 3, 15, 30),
        )
        previous = store.read_previous_indicator_snapshot(
            thscode="000426.SZ", before_date="2026-09-04"
        )
        assert previous["structure_stage"] == "prelaunch_turn"
        rows = store.connection.execute(
            "SELECT COUNT(*) FROM indicator_snapshots"
        ).fetchone()
        assert rows[0] == 1


def test_other_symbols_and_versions_do_not_collide(tmp_path):
    with _store(tmp_path) as store:
        store.record_indicator_snapshots([_row("000426.SZ", "2026-09-03")])
        store.record_indicator_snapshots([_row("002156.SZ", "2026-09-03")])
        assert (
            store.read_previous_indicator_snapshot(
                thscode="002156.SZ", before_date="2026-09-04"
            )
            is not None
        )


def test_extended_indicators_persist_and_round_trip(tmp_path):
    """P2-2: MACD / RSI / relative strength / divergences are durably stored."""
    with _store(tmp_path) as store:
        store.record_indicator_snapshots(
            [_row("000426.SZ", "2026-09-03")],
            computed_at=datetime(2026, 9, 3, 15, 30),
        )
        previous = store.read_previous_indicator_snapshot(
            thscode="000426.SZ", before_date="2026-09-04"
        )
        assert previous is not None
        assert previous["macd_dif"] == pytest.approx(1.2)
        assert previous["macd_above_zero_axis"] is True
        assert previous["macd_histogram_state"] == "expanding"
        assert previous["rsi14"] == pytest.approx(60.0)
        assert previous["rsi_state"] == "neutral"
        assert previous["relative_strength"] == pytest.approx(2.5)
        # The three divergence kinds are stored independently, not collapsed.
        assert previous["macd_divergence_kind"] == "none"
        assert previous["rsi_divergence_kind"] == "bullish"
        assert previous["relative_strength_divergence_kind"] == "none"
        # Full provenance blob survives the round-trip as JSON.
        assert json.loads(previous["extended_indicators_json"]) == {
            "macd": {"status": "ok"}
        }
