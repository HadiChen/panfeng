from datetime import datetime, timedelta, timezone

import pytest

from panfeng.data.source_status import (
    SourceGateVerdict,
    SourceGateError,
    SourceObservation,
    evaluate,
    observe,
    require_signal_ready,
    source_gate_from_dict,
    source_gate_to_dict,
    source_observation_from_dict,
    source_observation_to_dict,
)
from panfeng.storage.duckdb_store import DuckDBStore
import tools.a_share_intraday_probe as intraday_probe_module
from tools.a_share_intraday_probe import cross_validate, fetch_eastmoney, normalize_code


UTC = timezone.utc


def test_single_source_is_diagnostic_only_and_fails_closed():
    item = observe("tencent", ok=True, checked_at=datetime(2026, 8, 25, tzinfo=UTC))
    gate = evaluate([item], require_dual=True)

    assert gate.status == "single_source"
    assert gate.allowed is False
    try:
        require_signal_ready(gate)
    except SourceGateError as exc:
        assert "single_source" in str(exc)
    else:
        raise AssertionError("single-source data must not pass a signal gate")


def test_duplicate_source_cannot_satisfy_dual_source_gate():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = evaluate(
        [
            observe("tencent", ok=True, checked_at=checked),
            observe("Tencent", ok=True, checked_at=checked),
        ],
        require_dual=True,
    )

    assert gate.status == "single_source"
    assert gate.allowed is False


def test_conflict_blocks_even_when_both_sources_are_available():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = evaluate(
        [
            observe("tencent", ok=True, checked_at=checked),
            observe("akshare", ok=True, checked_at=checked),
        ],
        require_dual=True,
        conflict=True,
    )
    assert gate.status == "conflict"
    assert gate.allowed is False


def test_adjustment_mismatch_is_a_conflict_not_available_data():
    item = observe("akshare", ok=True, requested_adjust="qfq", effective_adjust="none")
    assert item.status == "conflict"
    assert "adjustments differ" in (item.error_message or "")
    assert evaluate([item]).allowed is False
    missing_effective = observe(
        "akshare", ok=True, requested_adjust="qfq", effective_adjust=None
    )
    assert missing_effective.status == "conflict"


def test_success_with_hidden_error_is_not_available():
    item = observe("hithink", ok=True, error_message="upstream timeout")

    assert item.status == "conflict"
    assert evaluate([item]).allowed is False


@pytest.mark.parametrize("ok", [1, "false"])
def test_observe_rejects_non_boolean_ok_flag(ok):
    with pytest.raises(ValueError, match="ok must be boolean"):
        observe("hithink", ok=ok)


@pytest.mark.parametrize("source", ["", "   ", 123])
def test_observe_rejects_invalid_source_identity(source):
    with pytest.raises(ValueError, match="source must be a non-empty string"):
        observe(source, ok=True)


def test_success_timestamp_after_check_is_not_available():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    item = observe(
        "hithink",
        ok=True,
        checked_at=checked,
        last_success_at=checked + timedelta(minutes=1),
    )

    assert item.status == "conflict"
    assert evaluate([item]).allowed is False


@pytest.mark.parametrize(
    "kwargs",
    [
        {"checked_at": datetime(2026, 8, 25, 9, 30)},
        {
            "checked_at": datetime(2026, 8, 25, 9, 30, tzinfo=UTC),
            "last_success_at": datetime(2026, 8, 25, 9, 29),
        },
    ],
)
def test_observe_rejects_naive_timestamps(kwargs):
    with pytest.raises(ValueError, match="timezone-aware"):
        observe("hithink", ok=True, **kwargs)


@pytest.mark.parametrize(
    "observation",
    [
        SourceObservation(
            "hithink",
            "available",
            datetime(2026, 8, 25),
            datetime(2026, 8, 25),
        ),
        SourceObservation(
            "hithink",
            "available",
            datetime(2026, 8, 25, tzinfo=UTC),
            datetime(2026, 8, 25, 0, 1, tzinfo=UTC),
        ),
        SourceObservation(
            "hithink",
            "available",
            datetime(2026, 8, 25, tzinfo=UTC),
            datetime(2026, 8, 25, tzinfo=UTC),
            error_message="hidden error",
        ),
    ],
)
def test_evaluate_revalidates_forged_available_observations(observation):
    gate = evaluate([observation])

    assert gate.status == "conflict"
    assert gate.allowed is False


def test_require_signal_ready_revalidates_forged_gate():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    forged = SourceGateVerdict(
        "available",
        True,
        "manually forged",
        (
            SourceObservation(
                "hithink",
                "available",
                checked,
                checked,
                error_message="hidden error",
            ),
        ),
    )

    with pytest.raises(SourceGateError, match="invalid source observation metadata"):
        require_signal_ready(forged)


def test_persisted_conflict_observation_blocks_gate():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    conflict = SourceObservation(
        "akshare", "conflict", checked, error_message="last price mismatch"
    )
    gate = evaluate([observe("tencent", ok=True, checked_at=checked), conflict])
    assert gate.status == "conflict"
    assert gate.allowed is False


def test_stale_success_retains_last_success_without_becoming_available():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    success = checked - timedelta(days=3)
    item = observe(
        "hithink",
        ok=True,
        checked_at=checked,
        last_success_at=success,
        max_age=timedelta(days=1),
    )
    gate = evaluate([item])
    assert item.status == "stale"
    assert gate.status == "stale"
    assert gate.allowed is False


def test_failed_status_persists_last_success_timestamp(tmp_path):
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    with DuckDBStore(tmp_path / "status.duckdb") as store:
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe("hithink", ok=True, checked_at=checked),
        )
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=False,
                checked_at=checked + timedelta(minutes=1),
                error_message="timeout",
            ),
        )
        row = store.connection.execute(
            "SELECT status, last_success_at, error_message FROM source_status WHERE thscode = '002185.SZ'"
        ).fetchone()
    assert row is not None
    assert row[0] == "unavailable"
    assert row[1] is not None
    assert row[2] == "timeout"


def test_store_canonicalizes_source_identity_and_preserves_last_success_across_casing(
    tmp_path,
):
    checked = datetime(2026, 8, 25, 9, 30, tzinfo=UTC)
    with DuckDBStore(tmp_path / "canonical-source.duckdb") as store:
        store.write_source_status(
            "002185.SZ", "intraday", observe("Tencent", ok=True, checked_at=checked)
        )
        store.write_source_status(
            "002185.SZ",
            "intraday",
            observe(
                " tencent ",
                ok=False,
                checked_at=checked + timedelta(minutes=1),
                error_message="timeout",
            ),
        )
        rows = store.connection.execute(
            """SELECT source, status, last_success_at, error_message
               FROM source_status
               WHERE thscode = '002185.SZ' AND data_kind = 'intraday'"""
        ).fetchall()

    assert rows == [("tencent", "unavailable", datetime(2026, 8, 25, 9, 30), "timeout")]


def test_store_source_gate_aggregates_persisted_observations(tmp_path):
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    with DuckDBStore(tmp_path / "aggregate.duckdb") as store:
        store.write_source_status(
            "002185.SZ", "intraday", observe("tencent", ok=True, checked_at=checked)
        )
        store.write_source_status(
            "002185.SZ", "intraday", observe("akshare", ok=True, checked_at=checked)
        )
        gate = store.source_gate("002185.SZ", "intraday", require_dual=True)
    assert gate.status == "available"
    assert gate.allowed is True


def test_store_round_trips_observation_data_date(tmp_path):
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    with DuckDBStore(tmp_path / "data-date.duckdb") as store:
        store.write_source_status(
            "002185.SZ",
            "intraday",
            observe("tencent", ok=True, checked_at=checked, data_date="2026-08-25"),
        )
        gate = store.source_gate("002185.SZ", "intraday")
    assert gate.observations[0].data_date == "2026-08-25"


def test_store_reads_source_status_at_historical_cutoff(tmp_path):
    db_path = tmp_path / "source-history.duckdb"
    with DuckDBStore(db_path) as store:
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=True,
                checked_at=datetime(2026, 9, 10, 10, 0, tzinfo=UTC),
                last_success_at=datetime(2026, 9, 10, 10, 0, tzinfo=UTC),
                provider="hithink-finance",
                requested_adjust="forward",
                effective_adjust="forward",
                data_date="2026-09-10",
            ),
        )
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=False,
                checked_at=datetime(2026, 9, 11, 10, 0, tzinfo=UTC),
                error_message="future outage",
                requested_adjust="forward",
                effective_adjust="forward",
                data_date="2026-09-11",
            ),
        )

        observations = store.read_source_status_as_of(
            "002185.SZ",
            "daily_history",
            checked_at=datetime(2026, 9, 10, 10, 30, tzinfo=UTC),
        )

    assert len(observations) == 1
    assert observations[0].status == "available"
    assert observations[0].data_date == "2026-09-10"


def test_store_rejects_conflicting_source_history_at_same_timestamp(tmp_path):
    checked_at = datetime(2026, 9, 10, 10, 0, tzinfo=UTC)
    with DuckDBStore(tmp_path / "source-conflict.duckdb") as store:
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe(
                "hithink",
                ok=True,
                checked_at=checked_at,
                last_success_at=checked_at,
                provider="hithink-finance",
                requested_adjust="forward",
                effective_adjust="forward",
                data_date="2026-09-10",
            ),
        )

        with pytest.raises(
            ValueError, match="immutable source status history conflict"
        ):
            store.write_source_status(
                "002185.SZ",
                "daily_history",
                SourceObservation(
                    source="hithink",
                    status="unavailable",
                    checked_at=checked_at,
                    last_success_at=checked_at,
                    provider="hithink-finance",
                    requested_adjust="forward",
                    effective_adjust="forward",
                    error_message="same-time outage",
                    data_date="2026-09-10",
                ),
            )


def test_store_rejects_conflicting_fact_versions_at_same_checked_at(tmp_path):
    from panfeng.data.facts import DailyBarFact, FrozenRunInputManifest

    checked = datetime(2026, 9, 10, 10, 0, tzinfo=UTC)

    def fact(close: float) -> DailyBarFact:
        return DailyBarFact(
            fact_key="002185.SZ:hithink:daily_history:2026-09-10:forward",
            thscode="002185.SZ",
            asset_type="stock",
            data_kind="daily_history",
            source="hithink",
            requested_at=checked,
            checked_at=checked,
            as_of=checked,
            data_date="2026-09-10",
            timezone="Asia/Shanghai",
            requested_adjust="forward",
            effective_adjust="forward",
            raw_path="data/raw/example.json",
            raw_content_hash="sha256:" + "1" * 64,
            close=close,
            volume=1,
        )

    with DuckDBStore(tmp_path / "fact-conflict.duckdb") as store:
        store.write_fact_provenance(
            FrozenRunInputManifest.freeze(run_id="run-a", payload={"version": 1}),
            [fact(1.0)],
        )
        with pytest.raises(
            ValueError, match="immutable fact provenance history conflict"
        ):
            store.write_fact_provenance(
                FrozenRunInputManifest.freeze(run_id="run-b", payload={"version": 2}),
                [fact(2.0)],
            )


def test_store_round_trips_content_hash_and_diverged_status(tmp_path):
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    observation = SourceObservation(
        source="tencent",
        status="diverged",
        checked_at=checked,
        last_success_at=checked,
        provider="quote",
        data_date="2026-08-25",
        content_hash="sha256:" + "1" * 64,
    )

    with DuckDBStore(tmp_path / "diverged.duckdb") as store:
        store.write_source_status("002185.SZ", "intraday", observation)
        rows = store.read_all_source_status()

    assert len(rows) == 1
    assert rows[0][2].status == "diverged"
    assert rows[0][2].content_hash == "sha256:" + "1" * 64


def test_store_normalizes_offset_timestamps_to_utc(tmp_path):
    shanghai = timezone(timedelta(hours=8))
    checked = datetime(2026, 8, 25, 16, 0, tzinfo=shanghai)
    with DuckDBStore(tmp_path / "utc.duckdb") as store:
        store.write_source_status(
            "002185.SZ",
            "intraday",
            observe("tencent", ok=True, checked_at=checked, data_date="2026-08-25"),
        )
        gate = store.source_gate("002185.SZ", "intraday")
    assert gate.observations[0].checked_at == datetime(2026, 8, 25, 8, 0, tzinfo=UTC)


def test_store_rejects_naive_observation_timestamp(tmp_path):
    observation = SourceObservation(
        "hithink",
        "unavailable",
        datetime(2026, 8, 25, 9, 30),
        error_message="timeout",
    )
    with DuckDBStore(tmp_path / "naive.duckdb") as store:
        with pytest.raises(ValueError, match="timezone-aware"):
            store.write_source_status("002185.SZ", "daily_history", observation)


def test_store_rejects_available_observation_without_own_success_time(tmp_path):
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    with DuckDBStore(tmp_path / "missing-success.duckdb") as store:
        store.write_source_status(
            "002185.SZ",
            "daily_history",
            observe("hithink", ok=True, checked_at=checked),
        )
        forged = SourceObservation(
            "hithink",
            "available",
            checked + timedelta(minutes=1),
            last_success_at=None,
        )
        with pytest.raises(ValueError, match="last_success_at"):
            store.write_source_status("002185.SZ", "daily_history", forged)


def test_source_observation_to_dict_serializes_aware_timestamps_with_offsets():
    shanghai = timezone(timedelta(hours=8))
    checked = datetime(2026, 8, 25, 16, 0, tzinfo=shanghai)
    observation = SourceObservation(
        "hithink",
        "available",
        checked,
        checked - timedelta(minutes=1),
        provider="hithink-finance",
        requested_adjust="qfq",
        effective_adjust="qfq",
        data_date="2026-08-25",
    )

    result = source_observation_to_dict(observation)

    assert result["checked_at"] == "2026-08-25T16:00:00+08:00"
    assert result["last_success_at"] == "2026-08-25T15:59:00+08:00"
    assert result["error"] is None


def test_source_observation_to_dict_rejects_forged_naive_timestamp():
    forged = SourceObservation(
        "hithink",
        "unavailable",
        datetime(2026, 8, 25, 9, 30),
        error_message="timeout",
    )

    with pytest.raises(ValueError, match="timezone-aware"):
        source_observation_to_dict(forged)


def test_source_gate_to_dict_revalidates_required_sources():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = SourceGateVerdict(
        "available",
        True,
        "forged",
        (observe("akshare", ok=True, checked_at=checked, data_date="2026-08-25"),),
    )

    result = source_gate_to_dict(gate, required_sources=frozenset({"hithink"}))

    assert result["status"] == "unavailable"
    assert result["allowed"] is False
    assert result["reason"] == "required signal sources are missing: hithink"


def test_source_gate_to_dict_recomputes_reason_for_allowed_gate():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = SourceGateVerdict(
        "available",
        True,
        "forged reason",
        (observe("hithink", ok=True, checked_at=checked, data_date="2026-08-25"),),
    )

    result = source_gate_to_dict(gate, required_sources=frozenset({"hithink"}))

    assert result["status"] == "available"
    assert result["allowed"] is True
    assert result["reason"] == "required source coverage is available"


def test_source_gate_to_dict_reports_only_missing_required_sources():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = SourceGateVerdict(
        "available",
        True,
        "forged reason",
        (observe("tencent", ok=True, checked_at=checked, data_date="2026-08-25"),),
    )

    result = source_gate_to_dict(
        gate,
        required_sources=frozenset({"tencent", "akshare"}),
    )

    assert result["status"] == "single_source"
    assert result["allowed"] is False
    assert result["reason"] == "required signal sources are missing: akshare"


def test_source_gate_to_dict_revalidates_expected_data_date():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = SourceGateVerdict(
        "available",
        True,
        "forged",
        (observe("hithink", ok=True, checked_at=checked, data_date="2026-08-24"),),
    )

    result = source_gate_to_dict(
        gate,
        required_sources=frozenset({"hithink"}),
        expected_data_date="2026-08-25",
    )

    assert result["status"] == "conflict"
    assert result["allowed"] is False
    assert result["reason"] == "source data_date provenance is missing or inconsistent"


def test_source_observation_from_dict_accepts_z_as_utc():
    observation = source_observation_from_dict(
        {
            "source": "hithink",
            "status": "available",
            "checked_at": "2026-08-25T08:00:00Z",
            "last_success_at": "2026-08-25T07:59:00Z",
            "data_date": "2026-08-25",
        }
    )

    assert observation.checked_at == datetime(2026, 8, 25, 8, 0, tzinfo=UTC)
    assert observation.last_success_at == datetime(2026, 8, 25, 7, 59, tzinfo=UTC)


def test_source_observation_json_boundary_canonicalizes_source_identity():
    observation = source_observation_from_dict(
        {
            "source": " Tencent ",
            "status": "available",
            "checked_at": "2026-08-25T08:00:00Z",
            "last_success_at": "2026-08-25T07:59:00Z",
            "data_date": "2026-08-25",
        }
    )

    serialized = source_observation_to_dict(
        SourceObservation(
            " Tencent ",
            "available",
            datetime(2026, 8, 25, 8, 0, tzinfo=UTC),
            datetime(2026, 8, 25, 7, 59, tzinfo=UTC),
            data_date="2026-08-25",
        )
    )

    assert observation.source == "tencent"
    assert serialized["source"] == "tencent"


def test_source_observation_from_dict_rejects_naive_timestamp():
    with pytest.raises(ValueError, match="timezone"):
        source_observation_from_dict(
            {
                "source": "hithink",
                "status": "unavailable",
                "checked_at": "2026-08-25T09:30:00",
                "error": "timeout",
            }
        )


def test_source_observation_from_dict_rejects_invalid_data_date():
    with pytest.raises(ValueError, match="ISO date"):
        source_observation_from_dict(
            {
                "source": "hithink",
                "status": "available",
                "checked_at": "2026-08-25T09:30:00+00:00",
                "last_success_at": "2026-08-25T09:29:00+00:00",
                "data_date": "2026-02-30",
            }
        )


@pytest.mark.parametrize(
    "value, match",
    [
        (
            {
                "source": "hithink",
                "status": "available",
                "checked_at": "2026-08-25T09:30:00+00:00",
                "last_success_at": "2026-08-25T09:31:00+00:00",
            },
            "after checked_at",
        ),
        (
            {
                "source": "hithink",
                "status": "available",
                "checked_at": "2026-08-25T09:30:00+00:00",
                "last_success_at": "2026-08-25T09:29:00+00:00",
                "error": "hidden error",
            },
            "cannot include an error",
        ),
        (
            {
                "source": "hithink",
                "status": "available",
                "checked_at": "2026-08-25T09:30:00+00:00",
                "last_success_at": "2026-08-25T09:29:00+00:00",
                "requested_adjust": "qfq",
                "effective_adjust": "hfq",
            },
            "adjustments must match",
        ),
    ],
)
def test_source_observation_from_dict_rejects_invalid_adjustment_error_and_ordering(
    value, match
):
    with pytest.raises(ValueError, match=match):
        source_observation_from_dict(value)


def test_source_gate_from_dict_revalidates_forged_allowed_gate():
    gate = source_gate_from_dict(
        {
            "status": "available",
            "allowed": True,
            "reason": "forged",
            "observations": [
                {
                    "source": "hithink",
                    "status": "stale",
                    "checked_at": "2026-08-25T09:30:00+00:00",
                    "last_success_at": "2026-08-23T09:30:00+00:00",
                }
            ],
        }
    )

    assert gate is not None
    assert gate.status == "stale"
    assert gate.allowed is False
    assert gate.reason == "only stale source coverage is available"


def test_intraday_probe_marks_single_source_not_signal_ready():
    result = cross_validate([{"source": "tencent", "last": 10, "high": 10, "low": 9}])
    assert result == {
        "status": "single_source",
        "allowed_for_signal": False,
        "usable_sources": 1,
        "note": "only one source available; path is useful but not cross-validated",
    }


def test_intraday_probe_marks_zero_sources_unavailable():
    result = cross_validate([])
    assert result["status"] == "unavailable"
    assert result["usable_sources"] == 0
    assert result["allowed_for_signal"] is False


def test_intraday_probe_rejects_sector_suffix_instead_of_guessing_market():
    try:
        normalize_code("885530.TI")
    except ValueError as exc:
        assert "unsupported market suffix" in str(exc)
    else:
        raise AssertionError(
            "sector index must not be coerced into an A-share vendor code"
        )


def test_intraday_probe_drops_nonfinite_or_unstamped_source_values():
    result = cross_validate(
        [
            {
                "source": "tencent",
                "date": "20260824",
                "last": float("nan"),
                "high": 10,
                "low": 9,
            },
            {
                "source": "akshare",
                "date": "20260824",
                "last": 10,
                "high": 10,
                "low": 9,
            },
        ],
        expected_date="20260824",
    )
    assert result["status"] == "single_source"
    assert result["usable_sources"] == 1


def test_intraday_probe_requires_date_when_validating_requested_date():
    result = cross_validate(
        [{"source": "tencent", "last": 10, "high": 10, "low": 9}],
        expected_date="20260824",
    )
    assert result["status"] == "unavailable"
    assert result["usable_sources"] == 0


def test_eastmoney_probe_uses_actual_response_date(monkeypatch):
    monkeypatch.setattr(
        "tools.a_share_intraday_probe.http_json",
        lambda *_args, **_kwargs: {
            "data": {
                "trends": ["2026-08-25 09:30,10,10,10,10,1,100"],
                "preClose": 9.9,
            }
        },
    )
    result = fetch_eastmoney("0.002185", "20260824", "1")
    assert result["date"] == "20260825"


def test_intraday_probe_marks_wrong_trading_date_as_stale():
    result = cross_validate(
        [{"source": "tencent", "date": "20260825", "last": 10, "high": 10, "low": 9}],
        expected_date="20260824",
    )
    assert result["status"] == "stale"
    assert result["allowed_for_signal"] is False


def test_intraday_probe_marks_divergence_as_conflict():
    result = cross_validate(
        [
            {"source": "tencent", "last": 10, "high": 10, "low": 9},
            {"source": "akshare", "last": 10.2, "high": 10, "low": 9},
        ]
    )
    assert result["status"] == "conflict"
    assert result["allowed_for_signal"] is False


def test_intraday_probe_allows_matching_dual_sources():
    result = cross_validate(
        [
            {"source": "tencent", "last": 10, "high": 10, "low": 9},
            {"source": "akshare", "last": 10.001, "high": 10.001, "low": 9.001},
        ]
    )
    assert result["status"] == "available"
    assert result["allowed_for_signal"] is True


def test_build_probe_artifact_adds_v1_metadata_without_changing_payload():
    result = {
        "ok": True,
        "thscode": "002185.SZ",
        "tencent_code": "sz002185",
        "eastmoney_code": "0.002185",
        "trade_date": "20260825",
        "validation": {
            "status": "available",
            "allowed_for_signal": True,
            "usable_sources": 2,
        },
        "sources": [{"source": "tencent", "last": 10.0, "high": 10.1, "low": 9.8}],
        "signal_ready": True,
    }

    artifact = intraday_probe_module.build_probe_artifact(
        result,
        generated_at=datetime(2026, 8, 26, 0, 0, tzinfo=UTC),
    )

    assert artifact["schema_version"] == 1
    assert artifact["artifact_type"] == "intraday_probe"
    assert artifact["generated_at"].endswith("+00:00")
    assert artifact["trade_date"] == result["trade_date"]
    assert artifact["validation"] == result["validation"]
    assert artifact["sources"] == result["sources"]


def test_build_probe_artifact_rejects_naive_generated_at():
    result = {
        "ok": True,
        "thscode": "002185.SZ",
        "tencent_code": "sz002185",
        "eastmoney_code": "0.002185",
        "trade_date": "20260825",
        "validation": {
            "status": "available",
            "allowed_for_signal": True,
            "usable_sources": 2,
        },
        "sources": [],
        "signal_ready": True,
    }

    with pytest.raises(ValueError, match="timezone-aware"):
        intraday_probe_module.build_probe_artifact(
            result, generated_at=datetime(2026, 8, 26, 0, 0)
        )
