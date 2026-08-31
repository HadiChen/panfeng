from __future__ import annotations

import base64
import builtins
import importlib
import json
import sys
from dataclasses import FrozenInstanceError
from datetime import date, datetime

import duckdb
import pytest

from tests.dashboard_fixtures import build_dashboard_index


@pytest.fixture
def dashboard_index(tmp_path):
    return build_dashboard_index(tmp_path / "dashboard-index.duckdb")


def _load_repository_module():
    sys.modules.pop("panfeng.dashboard.repository", None)
    return importlib.import_module("panfeng.dashboard.repository")


def _encode_cursor_payload(payload) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _build_corrupt_report_runs_db(
    path,
    *,
    trade_date,
    generated_at,
    snapshot_path="data/reports/daily/2026-08-29/report/snapshot.json",
):
    connection = duckdb.connect(str(path))
    try:
        connection.execute(
            """
            CREATE TABLE report_runs (
              report_id VARCHAR,
              trade_date DATE,
              session VARCHAR,
              generated_at VARCHAR,
              decision_status VARCHAR,
              schema_version INTEGER,
              input_digest VARCHAR,
              snapshot_path VARCHAR,
              json_path VARCHAR,
              markdown_path VARCHAR
            )
            """
        )
        connection.execute(
            "CREATE TABLE signals (report_id VARCHAR, code VARCHAR, trade_date DATE, classification VARCHAR, action_strength VARCHAR, signal_stage VARCHAR, executable BOOLEAN, artifact_path VARCHAR)"
        )
        connection.execute(
            "CREATE TABLE daily_reviews (review_id VARCHAR, report_id VARCHAR, review_date DATE, evaluation_horizon_trading_days INTEGER, confirmed_count INTEGER, missed_count INTEGER, false_positive_count INTEGER, pending_count INTEGER, ambiguous_count INTEGER, blocked_count INTEGER, json_path VARCHAR, markdown_path VARCHAR)"
        )
        connection.execute(
            """
            INSERT INTO report_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                "corrupt-report",
                trade_date,
                "close",
                generated_at,
                "ready",
                1,
                "sha256:corrupt",
                snapshot_path,
                "data/reports/daily/2026-08-29/report/report.json",
                "data/reports/daily/2026-08-29/report/report.md",
            ],
        )
    finally:
        connection.close()


def _build_corrupt_review_db(path, *, review_date, json_path):
    connection = duckdb.connect(str(path))
    try:
        connection.execute(
            """
            CREATE TABLE report_runs (
              report_id VARCHAR,
              trade_date DATE,
              session VARCHAR,
              generated_at TIMESTAMP,
              decision_status VARCHAR,
              schema_version INTEGER,
              input_digest VARCHAR,
              snapshot_path VARCHAR,
              json_path VARCHAR,
              markdown_path VARCHAR
            )
            """
        )
        connection.execute(
            "CREATE TABLE signals (report_id VARCHAR, code VARCHAR, trade_date DATE, classification VARCHAR, action_strength VARCHAR, signal_stage VARCHAR, executable BOOLEAN, artifact_path VARCHAR)"
        )
        connection.execute(
            """
            CREATE TABLE daily_reviews (
              review_id VARCHAR,
              report_id VARCHAR,
              review_date DATE,
              evaluation_horizon_trading_days INTEGER,
              confirmed_count INTEGER,
              missed_count INTEGER,
              false_positive_count INTEGER,
              pending_count INTEGER,
              ambiguous_count INTEGER,
              blocked_count INTEGER,
              json_path VARCHAR,
              markdown_path VARCHAR
            )
            """
        )
        connection.execute(
            """
            INSERT INTO report_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                "review-report",
                date(2026, 8, 31),
                "close",
                datetime(2026, 8, 31, 15, 5, 0),
                "ready",
                1,
                "sha256:review",
                "data/reports/daily/2026-08-31/report/snapshot.json",
                "data/reports/daily/2026-08-31/report/report.json",
                "data/reports/daily/2026-08-31/report/report.md",
            ],
        )
        connection.execute(
            """
            INSERT INTO daily_reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                "corrupt-review",
                "review-report",
                review_date,
                3,
                1,
                0,
                0,
                0,
                0,
                0,
                json_path,
                "data/reports/daily/2026-08-31/report/reviews/review.md",
            ],
        )
    finally:
        connection.close()


def test_opening_missing_database_fails_without_creating_file(tmp_path):
    module = _load_repository_module()
    missing_path = tmp_path / "missing-dashboard-index.duckdb"

    with pytest.raises(Exception):
        module.ReadOnlyReportRepository(missing_path)

    assert missing_path.exists() is False


def test_repository_uses_direct_read_only_duckdb_connection(
    monkeypatch, dashboard_index
):
    import duckdb

    connect_calls = []
    original_import = builtins.__import__

    class DummyConnection:
        def close(self):
            return None

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "panfeng.storage.duckdb_store":
            raise AssertionError("ReadOnlyReportRepository must not import DuckDBStore")
        return original_import(name, globals, locals, fromlist, level)

    def fake_connect(path, *, read_only=False):
        connect_calls.append((path, read_only))
        return DummyConnection()

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(duckdb, "connect", fake_connect)
    module = _load_repository_module()

    repository = module.ReadOnlyReportRepository(dashboard_index["path"])
    repository.close()

    assert connect_calls == [(str(dashboard_index["path"]), True)]


def test_list_reports_orders_by_generated_at_desc_then_report_id_desc(dashboard_index):
    module = _load_repository_module()

    with module.ReadOnlyReportRepository(dashboard_index["path"]) as repository:
        page = repository.list_reports(limit=10)

    assert [record.report_id for record in page.records] == dashboard_index[
        "ordered_report_ids"
    ]
    assert isinstance(page.records, tuple)
    assert page.next_cursor is None


def test_list_reports_filters_and_limit_are_strict(dashboard_index):
    module = _load_repository_module()

    with module.ReadOnlyReportRepository(dashboard_index["path"]) as repository:
        filtered = repository.list_reports(
            filters=module.ReportFilters(
                trade_date=date(2026, 8, 29),
                sessions=("close", "intraday"),
                decision_statuses=("ready", "partial"),
            ),
            limit=10,
        )

        assert [record.report_id for record in filtered.records] == [
            "report-2026-08-29-intraday-z",
            "report-2026-08-29-close-a",
        ]

        only_blocked = repository.list_reports(
            filters=module.ReportFilters(decision_statuses=("blocked",)),
            limit=10,
        )
        assert [record.report_id for record in only_blocked.records] == [
            "report-2026-08-30-preopen-a",
            "report-2026-08-29-preopen-a",
        ]

        with pytest.raises(ValueError):
            repository.list_reports(limit=True)
        with pytest.raises(ValueError):
            repository.list_reports(limit=0)
        with pytest.raises(ValueError):
            repository.list_reports(limit=501)
        with pytest.raises(ValueError):
            repository.list_reports(filters="bad-shape")
        with pytest.raises(ValueError):
            repository.list_reports(filters=123)

    with pytest.raises(ValueError):
        module.ReportFilters(sessions=("overnight",))
    with pytest.raises(ValueError):
        module.ReportFilters(decision_statuses=("queued",))
    with pytest.raises(ValueError):
        module.ReportFilters(trade_date="2026/08/29")
    with pytest.raises(ValueError):
        module.ReportFilters(sessions=123)
    with pytest.raises(ValueError):
        module.ReportFilters(sessions=["close"])
    with pytest.raises(ValueError):
        module.ReportFilters(sessions={"close"})
    with pytest.raises(ValueError):
        module.ReportFilters(sessions={"close": 1})
    with pytest.raises(ValueError):
        module.ReportFilters(sessions=(1,))
    with pytest.raises(ValueError):
        module.ReportFilters(decision_statuses=123)
    with pytest.raises(ValueError):
        module.ReportFilters(decision_statuses=["ready"])
    with pytest.raises(ValueError):
        module.ReportFilters(decision_statuses={"ready"})
    with pytest.raises(ValueError):
        module.ReportFilters(decision_statuses=(None,))


def test_cursor_pagination_avoids_duplicates_and_omissions_when_timestamps_tie(
    dashboard_index,
):
    module = _load_repository_module()

    with module.ReadOnlyReportRepository(dashboard_index["path"]) as repository:
        first = repository.list_reports(limit=3)
        second = repository.list_reports(limit=3, cursor=first.next_cursor)
        second_from_encoded = repository.list_reports(
            limit=3, cursor=first.next_cursor.encoded
        )

    seen = [record.report_id for record in first.records + second.records]
    assert seen == dashboard_index["ordered_report_ids"]
    assert len(seen) == len(set(seen))
    assert first.next_cursor is not None
    assert second.next_cursor is None
    assert [record.report_id for record in second_from_encoded.records] == [
        record.report_id for record in second.records
    ]


def test_cursor_decode_rejects_malformed_payloads_and_empty_ids(dashboard_index):
    module = _load_repository_module()

    with module.ReadOnlyReportRepository(dashboard_index["path"]) as repository:
        first = repository.list_reports(limit=2)

    assert first.next_cursor is not None
    round_trip = module.ReportCursor.decode(first.next_cursor.encoded)
    assert round_trip == first.next_cursor

    malformed_payloads = [
        _encode_cursor_payload(["2026-08-29T15:00:00.000000", "report-1"]),
        _encode_cursor_payload({"generated_at": "2026-08-29T15:00:00.000000"}),
        _encode_cursor_payload({"generated_at": [], "report_id": "report-1"}),
        _encode_cursor_payload(
            {"generated_at": "2026-08-29T15:00:00+00:00", "report_id": "report-1"}
        ),
        _encode_cursor_payload({"generated_at": "2026-08-29", "report_id": "report-1"}),
        _encode_cursor_payload(
            {"generated_at": "2026-08-29T15:00:00.000000", "report_id": ""}
        ),
        _encode_cursor_payload(
            {"generated_at": "2026-08-29T15:00:00.000000", "report_id": "   "}
        ),
    ]
    for payload in malformed_payloads:
        with pytest.raises(ValueError):
            module.ReportCursor.decode(payload)

    with pytest.raises(ValueError):
        module.ReportCursor(generated_at=datetime(2026, 8, 29, 15, 0, 0), report_id="")
    with pytest.raises(ValueError):
        module.ReportCursor(
            generated_at=datetime(2026, 8, 29, 15, 0, 0), report_id="   "
        )


def test_report_and_review_lookups_return_only_indexed_relative_paths(dashboard_index):
    module = _load_repository_module()

    with module.ReadOnlyReportRepository(dashboard_index["path"]) as repository:
        report = repository.get_report("report-2026-08-29-close-a")
        signals = repository.list_signals("report-2026-08-29-close-a")
        reviews = repository.list_reviews("report-2026-08-29-close-a")
        review = repository.get_review("review-2026-08-29-close-a")

    assert report is not None
    assert (
        report.snapshot_path
        == "data/reports/daily/2026-08-29/report-2026-08-29-close-a/snapshot.json"
    )
    assert (
        report.json_path
        == "data/reports/daily/2026-08-29/report-2026-08-29-close-a/report.json"
    )
    assert (
        report.markdown_path
        == "data/reports/daily/2026-08-29/report-2026-08-29-close-a/report.md"
    )
    assert isinstance(signals, tuple)
    assert [signal.artifact_path for signal in signals] == [
        "data/reports/daily/2026-08-29/report-2026-08-29-close-a/signal-000001.SH.json",
        "data/reports/daily/2026-08-29/report-2026-08-29-close-a/signal-002185.SZ.json",
    ]
    assert [item.json_path for item in reviews] == [
        "data/reports/daily/2026-08-29/report-2026-08-29-close-a/reviews/review-2026-09-01.json"
    ]
    assert review is not None
    assert (
        review.markdown_path
        == "data/reports/daily/2026-08-29/report-2026-08-29-close-a/reviews/review-2026-09-01.md"
    )
    with pytest.raises(FrozenInstanceError):
        report.report_id = "mutated"


def test_read_operations_leave_database_bytes_size_and_mtime_unchanged(dashboard_index):
    module = _load_repository_module()
    database_path = dashboard_index["path"]
    before_bytes = database_path.read_bytes()
    before_stat = database_path.stat()

    with module.ReadOnlyReportRepository(database_path) as repository:
        repository.list_reports(limit=2)
        repository.get_report("report-2026-08-31-close-a")
        repository.list_signals("report-2026-08-29-close-a")
        repository.list_reviews("report-2026-08-31-close-a")
        repository.get_review("review-2026-08-31-close-a")

    after_bytes = database_path.read_bytes()
    after_stat = database_path.stat()
    assert after_bytes == before_bytes
    assert after_stat.st_size == before_stat.st_size
    assert after_stat.st_mtime_ns == before_stat.st_mtime_ns


def test_injection_like_inputs_are_bound_values_not_sql_identifiers(dashboard_index):
    module = _load_repository_module()
    payload = "report-2026-08-29-close-a' OR 1=1 --"
    review_payload = "review-2026-08-29-close-a' OR 1=1 --"

    with module.ReadOnlyReportRepository(dashboard_index["path"]) as repository:
        assert repository.get_report(payload) is None
        assert repository.list_signals(payload) == ()
        assert repository.list_reviews(payload) == ()
        assert repository.get_review(review_payload) is None


def test_list_reports_fails_closed_on_corrupt_stored_rows(tmp_path):
    module = _load_repository_module()

    absolute_path_db = tmp_path / "absolute-path.duckdb"
    _build_corrupt_report_runs_db(
        absolute_path_db,
        trade_date=date(2026, 8, 29),
        generated_at="2026-08-29T15:00:00.000000",
        snapshot_path="/tmp/escaped.json",
    )
    with module.ReadOnlyReportRepository(absolute_path_db) as repository:
        with pytest.raises(ValueError):
            repository.list_reports(limit=10)

    traversal_path_db = tmp_path / "traversal-path.duckdb"
    _build_corrupt_report_runs_db(
        traversal_path_db,
        trade_date=date(2026, 8, 29),
        generated_at="2026-08-29T15:00:00.000000",
        snapshot_path="../escaped.json",
    )
    with module.ReadOnlyReportRepository(traversal_path_db) as repository:
        with pytest.raises(ValueError):
            repository.list_reports(limit=10)

    aware_timestamp_db = tmp_path / "aware-ts.duckdb"
    _build_corrupt_report_runs_db(
        aware_timestamp_db,
        trade_date=date(2026, 8, 29),
        generated_at="2026-08-29T15:00:00+00:00",
    )
    with module.ReadOnlyReportRepository(aware_timestamp_db) as repository:
        with pytest.raises(ValueError):
            repository.list_reports(limit=10)

    date_only_timestamp_db = tmp_path / "date-only-ts.duckdb"
    _build_corrupt_report_runs_db(
        date_only_timestamp_db,
        trade_date=date(2026, 8, 29),
        generated_at="2026-08-29",
    )
    with module.ReadOnlyReportRepository(date_only_timestamp_db) as repository:
        with pytest.raises(ValueError):
            repository.list_reports(limit=10)

    null_date_db = tmp_path / "null-date.duckdb"
    _build_corrupt_report_runs_db(
        null_date_db,
        trade_date=None,
        generated_at="2026-08-29T15:00:00.000000",
    )
    with module.ReadOnlyReportRepository(null_date_db) as repository:
        with pytest.raises(ValueError):
            repository.list_reports(limit=10)


def test_list_reviews_fails_closed_on_corrupt_review_rows(tmp_path):
    module = _load_repository_module()

    null_review_date_db = tmp_path / "null-review-date.duckdb"
    _build_corrupt_review_db(
        null_review_date_db,
        review_date=None,
        json_path="data/reports/daily/2026-08-31/report/reviews/review.json",
    )
    with module.ReadOnlyReportRepository(null_review_date_db) as repository:
        with pytest.raises(ValueError):
            repository.list_reviews("review-report")

    absolute_review_path_db = tmp_path / "absolute-review-path.duckdb"
    _build_corrupt_review_db(
        absolute_review_path_db,
        review_date=date(2026, 9, 3),
        json_path="/tmp/review.json",
    )
    with module.ReadOnlyReportRepository(absolute_review_path_db) as repository:
        with pytest.raises(ValueError):
            repository.get_review("corrupt-review")
