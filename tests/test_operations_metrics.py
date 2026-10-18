"""P3-2 operations metrics guards (TODO:754, 767)."""

from datetime import datetime, timezone
from typing import Any

import pytest

from panfeng.ops.metrics import (
    METRIC_CANDIDATE_COUNT,
    METRIC_SOURCE_SUCCESS_RATE,
    METRIC_T1_ERRORS,
    collect_operations_metrics,
    collect_operations_metrics_from_store,
)
from panfeng.storage.duckdb_store import DuckDBStore

DAY = "2026-10-16"
NOW = datetime(2026, 10, 16, 10, 0, 0, tzinfo=timezone.utc)


def _collect(**overrides: Any):
    kwargs: dict[str, Any] = {
        "trade_date": DAY,
        "session": "close",
        "run_id": "ops-run",
        "heartbeat_steps": [
            {
                "layer": "fetch",
                "status": "ok",
                "started_at": "2026-10-16T09:00:00+00:00",
                "finished_at": "2026-10-16T09:01:10+00:00",
            },
            {
                "layer": "decide",
                "status": "ok",
                "started_at": "2026-10-16T09:01:10+00:00",
                "finished_at": "2026-10-16T09:01:40+00:00",
            },
        ],
        "source_status_rows": [
            {
                "thscode": "000001.SH",
                "data_kind": "daily_history",
                "source": "hithink",
                "status": "ok",
                "data_date": DAY,
            },
            {
                "thscode": "300750.SZ",
                "data_kind": "daily_history",
                "source": "hithink",
                "status": "ok",
                "data_date": DAY,
            },
        ],
        "source_status_history_rows": [
            {
                "thscode": "000001.SH",
                "data_kind": "daily_history",
                "source": "hithink",
                "status": "stale",
                "checked_at": "2026-10-16T01:00:00",
            },
            {
                "thscode": "000001.SH",
                "data_kind": "daily_history",
                "source": "hithink",
                "status": "ok",
                "checked_at": "2026-10-16T02:00:00",
            },
            {
                "thscode": "000001.SH",
                "data_kind": "daily_history",
                "source": "hithink",
                "status": "ok",
                "checked_at": "2026-10-16T03:00:00",
            },
        ],
        "signal_rows": [
            {"code": "600000.SH", "executable": True},
            {"code": "000426.SZ", "executable": False},
        ],
        "strategy_candidates": [
            {"strategy_id": "range_ma5_pullback"},
            {"strategy_id": "range_ma5_pullback"},
            {"strategy_id": "trend_breakout_pullback"},
        ],
        "daily_review": {
            "review_id": "review-1",
            "confirmed_count": 2,
            "missed_count": 1,
            "false_positive_count": 0,
            "pending_count": 3,
            "ambiguous_count": 0,
            "blocked_count": 1,
        },
        "conflict_resolutions": [{"symbol": "000426.SZ"}],
        "t1_error_count": 0,
        "collected_at": NOW,
    }
    kwargs.update(overrides)
    return collect_operations_metrics(**kwargs)  # type: ignore[arg-type]


def _by_key(rows):
    return {row["metric_key"]: row for row in rows}


def test_source_success_rate_and_drift():
    rows = _by_key(_collect())
    rate = rows[METRIC_SOURCE_SUCCESS_RATE]
    assert rate["metric_value"] == 1.0
    assert rate["detail"]["checked_rows"] == 2
    drift = rows["source_date_drift_days"]
    assert drift["metric_value"] == 0.0


def test_layer_latency_rows():
    rows = _by_key(_collect())
    assert rows["latency_seconds:fetch"]["metric_value"] == 70.0
    assert rows["latency_seconds:decide"]["metric_value"] == 30.0
    assert rows["latency_seconds:pipeline"]["metric_value"] == 100.0


def test_signal_and_strategy_frequency():
    rows = _by_key(_collect())
    assert rows[METRIC_CANDIDATE_COUNT]["metric_value"] == 2.0
    assert rows["executable_count"]["metric_value"] == 1.0
    assert rows["strategy_signal_frequency:range_ma5_pullback"]["metric_value"] == 2.0
    assert (
        rows["strategy_signal_frequency:trend_breakout_pullback"]["metric_value"] == 1.0
    )


def test_review_and_conflict_and_t1():
    rows = _by_key(_collect())
    assert rows["missed"]["metric_value"] == 1.0
    assert rows["pending_review"]["metric_value"] == 3.0
    assert rows["mutually_exclusive_action_conflicts"]["metric_value"] == 1.0
    assert rows[METRIC_T1_ERRORS]["metric_value"] == 0.0


def test_absent_sources_are_explicit_not_zero():
    rows = _by_key(
        _collect(
            source_status_rows=[],
            source_status_history_rows=[],
            heartbeat_steps=None,
            strategy_candidates=None,
            daily_review=None,
            conflict_resolutions=None,
            t1_error_count=None,
        )
    )
    for key in (
        METRIC_SOURCE_SUCCESS_RATE,
        "source_status_flaps",
        "latency_seconds:pipeline",
        "strategy_signal_frequency:*",
        "missed",
        "mutually_exclusive_action_conflicts",
        METRIC_T1_ERRORS,
    ):
        row = rows[key]
        assert row["metric_value"] is None, key
        assert row["detail"].get("status") == "source_absent", key


def test_status_flaps_counts_transitions():
    rows = _by_key(_collect(source_status_rows=[]))
    # stale -> ok -> ok = exactly one flap
    assert rows["source_status_flaps"]["metric_value"] == 1.0


def test_from_store_roundtrip(tmp_path):
    db_path = tmp_path / "proj.duckdb"
    store = DuckDBStore(db_path)
    try:
        store.initialize()
        rows = collect_operations_metrics_from_store(
            store,
            trade_date=DAY,
            session="close",
            run_id="ops-run",
            heartbeat_payload=None,
            close_report=None,
            t1_error_count=None,
            collected_at=NOW,
        )
        inserted = store.write_operations_metrics(rows)
        assert len(inserted) > 0
        # idempotent replay
        again = store.write_operations_metrics(rows)
        assert again == []
        # conflicting content is rejected
        conflicting = [dict(rows[0], metric_value=42.0)]
        with pytest.raises(ValueError, match="operations metrics conflict"):
            store.write_operations_metrics(conflicting)
        loaded = store.load_operations_metrics(trade_date=DAY)
        assert len(loaded) == len(rows)
        assert {row["metric_key"] for row in loaded} == {
            row["metric_key"] for row in rows
        }
    finally:
        store.close()


def test_non_finite_metric_value_rejected(tmp_path):
    db_path = tmp_path / "proj.duckdb"
    store = DuckDBStore(db_path)
    try:
        store.initialize()
        with pytest.raises(ValueError, match="finite"):
            store.write_operations_metrics(
                [
                    {
                        "trade_date": DAY,
                        "session": "close",
                        "metric_key": "x",
                        "metric_value": float("nan"),
                        "detail": {},
                        "run_id": "r",
                    }
                ]
            )
    finally:
        store.close()
