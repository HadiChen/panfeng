from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, cast

import pytest

from panfeng.data.source_status import (
    SourceGateVerdict,
    SourceObservation,
    evaluate,
    observe,
    source_gate_to_dict,
    source_observation_from_dict,
)
from panfeng.storage.duckdb_store import DuckDBStore
from tools.data_coverage import build_coverage_report, summarize_signal_gate


UTC = timezone.utc


def ready_gate(*data_dates):
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    return evaluate(
        [
            observe(source, ok=True, checked_at=checked, data_date=data_date)
            for source, data_date in zip(("hithink", "akshare"), data_dates)
        ]
    )


def test_coverage_signal_gate_blocks_missing_data_date_provenance():
    summary = summarize_signal_gate("002185.SZ", "daily_history", ready_gate(None))

    assert summary["allowed"] is False
    assert summary["data_date"] is None
    assert summary["reason"] == "source data_date provenance is missing or inconsistent"


def test_coverage_signal_gate_blocks_inconsistent_data_dates():
    summary = summarize_signal_gate(
        "002185.SZ",
        "daily_history",
        ready_gate("2026-08-24", "2026-08-25"),
    )

    assert summary["allowed"] is False
    assert summary["data_date"] is None


def test_coverage_signal_gate_reports_verified_data_date():
    summary = summarize_signal_gate(
        "002185.SZ", "daily_history", ready_gate("2026-08-25")
    )

    assert summary["allowed"] is True
    assert summary["data_date"] == "2026-08-25"


def test_coverage_intraday_gate_requires_tencent_and_akshare():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = evaluate(
        [observe("tencent", ok=True, checked_at=checked, data_date="2026-08-25")]
    )

    summary = summarize_signal_gate("002185.SZ", "intraday", gate)

    assert summary["status"] == "single_source"
    assert summary["allowed"] is False
    assert summary["reason"] == "required signal sources are missing: akshare"
    assert "tencent" not in summary["reason"]


def test_coverage_daily_gate_requires_hithink_source():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = evaluate(
        [observe("akshare", ok=True, checked_at=checked, data_date="2026-08-25")]
    )

    summary = cast(
        dict[str, Any], summarize_signal_gate("002185.SZ", "daily_history", gate)
    )

    assert summary["status"] == "unavailable"
    assert summary["allowed"] is False
    assert "hithink" in summary["reason"]


def test_coverage_etf_gate_accepts_akshare_controlled_fallback():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = evaluate(
        [
            observe("akshare", ok=True, checked_at=checked, data_date="2026-08-25"),
        ]
    )

    summary = summarize_signal_gate(
        "159652.SZ", "daily_history", gate, asset_type="etf"
    )

    assert summary["allowed"] is True
    assert summary["data_date"] == "2026-08-25"


def test_coverage_signal_gate_reuses_shared_fail_closed_gate_semantics():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    forged = SourceGateVerdict(
        "available",
        True,
        "forged",
        (
            SourceObservation(
                "hithink",
                "available",
                checked,
                checked,
                provider=None,
                requested_adjust=None,
                effective_adjust=None,
                error_message="hidden upstream error",
                data_date="2026-08-25",
            ),
        ),
    )

    summary = summarize_signal_gate("002185.SZ", "daily_history", forged)
    shared = source_gate_to_dict(
        forged,
        required_sources=frozenset({"hithink"}),
        expected_data_date="2026-08-25",
    )

    assert summary["status"] == shared["status"]
    assert summary["allowed"] == shared["allowed"]
    assert summary["reason"] == shared["reason"]
    assert summary["allowed"] is False


def test_build_coverage_report_restores_utc_offsets_for_persisted_source_status(
    tmp_path,
):
    shanghai = timezone(timedelta(hours=8))
    checked = datetime(2026, 8, 25, 16, 0, tzinfo=shanghai)
    config = SimpleNamespace(
        storage=SimpleNamespace(database=tmp_path / "coverage.duckdb")
    )

    with DuckDBStore(config.storage.database) as store:
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=True,
                checked_at=checked,
                last_success_at=checked - timedelta(minutes=1),
                data_date="2026-08-25",
            ),
        )
        report = build_coverage_report(
            store,
            config,
            generated_at=datetime(2026, 8, 25, 8, 5, tzinfo=UTC),
        )
        raw_row = store.connection.execute(
            """SELECT thscode, data_kind, source, status, checked_at,
                      last_success_at, provider, requested_adjust,
                      effective_adjust, error_message, data_date
               FROM source_status"""
        ).fetchone()

    assert raw_row is not None
    raw_row = cast(tuple[Any, ...], raw_row)
    report = cast(dict[str, Any], report)
    source_status = cast(list[dict[str, Any]], report["source_status"])
    assert source_status[0]["checked_at"].endswith("+00:00")
    assert source_status[0]["last_success_at"].endswith("+00:00")
    with pytest.raises(ValueError, match="timezone"):
        source_observation_from_dict(
            {
                "source": raw_row[2],
                "status": raw_row[3],
                "checked_at": raw_row[4].isoformat(),
                "last_success_at": raw_row[5].isoformat(),
                "provider": raw_row[6],
                "requested_adjust": raw_row[7],
                "effective_adjust": raw_row[8],
                "error": raw_row[9],
                "data_date": raw_row[10].isoformat(),
            }
        )
