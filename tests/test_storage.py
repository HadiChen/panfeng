from datetime import date, datetime, timezone

import duckdb
import pandas as pd
import pytest

from panfeng.data.normalize import normalize_history
from panfeng.storage.duckdb_store import ALL_TABLES, DATA_TABLES, DuckDBStore


def _daily_run() -> dict[str, object]:
    return {
        "report_id": "2026-08-26-close-20260826T071000123456Z",
        "trade_date": date(2026, 8, 26),
        "session": "close",
        "generated_at": datetime(2026, 8, 26, 7, 10, 0, 123456, tzinfo=timezone.utc),
        "decision_status": "ready",
        "schema_version": 1,
        "input_digest": "sha256:1111111111111111111111111111111111111111111111111111111111111111",
        "snapshot_path": "data/reports/daily/2026-08-26/2026-08-26-close-20260826T071000123456Z/snapshot.json",
        "json_path": "data/reports/daily/2026-08-26/2026-08-26-close-20260826T071000123456Z/report.json",
        "markdown_path": "data/reports/daily/2026-08-26/2026-08-26-close-20260826T071000123456Z/report.md",
    }


def _daily_signals() -> list[dict[str, object]]:
    return [
        {
            "report_id": "2026-08-26-close-20260826T071000123456Z",
            "code": "002185.SZ",
            "trade_date": date(2026, 8, 26),
            "classification": "today_actionable",
            "action_strength": "actionable",
            "signal_stage": "right_side_confirmed",
            "executable": True,
            "artifact_path": "data/reports/daily/2026-08-26/2026-08-26-close-20260826T071000123456Z/signal-002185.SZ.json",
        },
        {
            "report_id": "2026-08-26-close-20260826T071000123456Z",
            "code": "000001.SH",
            "trade_date": date(2026, 8, 26),
            "classification": "watch_only",
            "action_strength": "small_watch",
            "signal_stage": "pre_launch",
            "executable": False,
            "artifact_path": "data/reports/daily/2026-08-26/2026-08-26-close-20260826T071000123456Z/signal-000001.SH.json",
        },
    ]


def _daily_review(
    review_id: str,
    review_date: date,
    *,
    report_id: str = "2026-08-26-close-20260826T071000123456Z",
    json_path: str = "data/reports/daily/2026-08-26/2026-08-26-close-20260826T071000123456Z/reviews/review.json",
) -> dict[str, object]:
    return {
        "review_id": review_id,
        "report_id": report_id,
        "review_date": review_date,
        "evaluation_horizon_trading_days": 3,
        "confirmed_count": 1,
        "missed_count": 0,
        "false_positive_count": 0,
        "pending_count": 0,
        "ambiguous_count": 0,
        "blocked_count": 0,
        "json_path": json_path,
        "markdown_path": json_path.replace(".json", ".md"),
    }


def test_schema_and_idempotent_daily_write(tmp_path):
    frame = normalize_history(
        {
            "data": {
                "adjust": "forward",
                "item": [
                    {
                        "date_ms": 1787587200000,
                        "open_price": 16.5,
                        "high_price": 16.77,
                        "low_price": 16,
                        "close_price": 16.65,
                        "volume": 10,
                        "turnover": 100,
                    }
                ],
            }
        },
        "002185.SZ",
    )
    with DuckDBStore(tmp_path / "test.duckdb") as store:
        store.write_dataframe(
            "daily_bars", frame, ["thscode", "trade_date", "source", "adjust"]
        )
        store.write_dataframe(
            "daily_bars", frame, ["thscode", "trade_date", "source", "adjust"]
        )
        assert store.count("daily_bars") == 1
        row = store.connection.execute(
            "SELECT thscode, trade_date, adjust FROM daily_bars"
        ).fetchone()
        assert row == ("002185.SZ", date(2026, 8, 25), "forward")


def test_non_null_adjust_key_is_idempotent_for_index_bars(tmp_path):
    frame = pd.DataFrame(
        [
            {
                "thscode": "000001.SH",
                "trade_date": date(2026, 8, 25),
                "open": 1.0,
                "high": 1.1,
                "low": 0.9,
                "close": 1.05,
                "volume": 10,
                "turnover": 100.0,
                "source": "hithink",
                "adjust": "forward",
                "timestamp": 1787587200000,
                "ingested_at": pd.Timestamp("2026-08-25"),
            }
        ]
    )
    with DuckDBStore(tmp_path / "index.duckdb") as store:
        store.write_dataframe(
            "index_daily_bars", frame, ["thscode", "trade_date", "source", "adjust"]
        )
        store.write_dataframe(
            "index_daily_bars", frame, ["thscode", "trade_date", "source", "adjust"]
        )
        assert store.count("index_daily_bars") == 1


def test_index_daily_bars_reject_null_adjust_keys(tmp_path):
    frame = pd.DataFrame(
        [
            {
                "thscode": "000001.SH",
                "trade_date": date(2026, 8, 25),
                "open": 1.0,
                "high": 1.1,
                "low": 0.9,
                "close": 1.05,
                "volume": 10,
                "turnover": 100.0,
                "source": "hithink",
                "adjust": None,
                "timestamp": 1787587200000,
                "ingested_at": pd.Timestamp("2026-08-25"),
            }
        ]
    )
    with DuckDBStore(tmp_path / "index-null.duckdb") as store:
        with pytest.raises(Exception):
            store.write_dataframe(
                "index_daily_bars", frame, ["thscode", "trade_date", "source", "adjust"]
            )


def test_initialize_preserves_invalid_legacy_index_table_on_failure(tmp_path):
    path = tmp_path / "legacy-invalid.duckdb"
    conn = duckdb.connect(str(path))
    conn.execute(
        "CREATE TABLE index_daily_bars ("
        "thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, "
        "volume BIGINT, turnover DOUBLE, source VARCHAR, adjust VARCHAR, timestamp BIGINT, ingested_at TIMESTAMP)"
    )
    conn.executemany(
        "INSERT INTO index_daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                "000001.SH",
                date(2026, 8, 25),
                1.0,
                1.1,
                0.9,
                1.05,
                10,
                100.0,
                "hithink",
                None,
                1787587200000,
                pd.Timestamp("2026-08-25"),
            ),
            (
                "000001.SH",
                date(2026, 8, 25),
                1.0,
                1.1,
                0.9,
                1.05,
                10,
                100.0,
                "hithink",
                None,
                1787587200000,
                pd.Timestamp("2026-08-25"),
            ),
        ],
    )
    conn.close()

    with pytest.raises(Exception):
        with DuckDBStore(path):
            pass

    conn = duckdb.connect(str(path))
    assert conn.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'index_daily_bars'"
    ).fetchone() == (1,)
    assert conn.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'index_daily_bars__legacy'"
    ).fetchone() == (0,)
    assert conn.execute("SELECT COUNT(*) FROM index_daily_bars").fetchone() == (2,)
    conn.close()


def test_initialize_migrates_valid_legacy_index_table_and_installs_constraints(
    tmp_path,
):
    path = tmp_path / "legacy-valid.duckdb"
    conn = duckdb.connect(str(path))
    conn.execute(
        "CREATE TABLE index_daily_bars ("
        "thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, "
        "volume BIGINT, turnover DOUBLE, source VARCHAR, adjust VARCHAR, timestamp BIGINT, ingested_at TIMESTAMP)"
    )
    row = (
        "000001.SH",
        date(2026, 8, 25),
        1.0,
        1.1,
        0.9,
        1.05,
        10,
        100.0,
        "hithink",
        "forward",
        1787587200000,
        pd.Timestamp("2026-08-25"),
    )
    conn.execute(
        "INSERT INTO index_daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", row
    )
    conn.close()

    with DuckDBStore(path) as store:
        assert store.count("index_daily_bars") == 1
        with pytest.raises(Exception):
            store.connection.execute(
                "INSERT INTO index_daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                row,
            )


def test_same_bar_from_two_sources_is_retained_separately(tmp_path):
    frame = pd.DataFrame(
        [
            {
                "thscode": "002185.SZ",
                "trade_date": date(2026, 8, 25),
                "open": 1.0,
                "high": 1.1,
                "low": 0.9,
                "close": 1.05,
                "volume": 10,
                "turnover": 100.0,
                "source": "hithink",
                "adjust": "forward",
                "timestamp": 1787587200000,
                "ingested_at": pd.Timestamp("2026-08-25"),
            }
        ]
    )
    alternate = frame.copy()
    alternate["source"] = "akshare"
    with DuckDBStore(tmp_path / "sources.duckdb") as store:
        store.write_dataframe(
            "daily_bars", frame, ["thscode", "trade_date", "source", "adjust"]
        )
        store.write_dataframe(
            "daily_bars", alternate, ["thscode", "trade_date", "source", "adjust"]
        )
        assert store.count("daily_bars") == 2


def test_failed_replace_keeps_existing_rows(tmp_path):
    frame = pd.DataFrame(
        [
            {
                "thscode": "002185.SZ",
                "trade_date": date(2026, 8, 25),
                "open": 1.0,
                "high": 1.1,
                "low": 0.9,
                "close": 1.05,
                "volume": 10,
                "turnover": 100.0,
                "source": "hithink",
                "adjust": "forward",
                "timestamp": 1787587200000,
                "ingested_at": pd.Timestamp("2026-08-25"),
            }
        ]
    )
    broken = frame.assign(unexpected_column="must fail")
    with DuckDBStore(tmp_path / "transaction.duckdb") as store:
        store.write_dataframe(
            "daily_bars", frame, ["thscode", "trade_date", "source", "adjust"]
        )
        with pytest.raises(Exception):
            store.write_dataframe(
                "daily_bars", broken, ["thscode", "trade_date", "source", "adjust"]
            )
        assert store.count("daily_bars") == 1


def test_dataframe_column_names_are_validated_before_sql_interpolation(tmp_path):
    frame = pd.DataFrame(
        [
            {
                "thscode": "002185.SZ",
                "trade_date": date(2026, 8, 25),
                "close); DROP TABLE symbols; --": 1.0,
            }
        ]
    )
    with DuckDBStore(tmp_path / "identifiers.duckdb") as store:
        with pytest.raises(ValueError, match="invalid SQL identifier"):
            store.write_dataframe("daily_bars", frame, ["thscode"])
        assert store.count("symbols") == 0


def test_count_rejects_unknown_sql_identifier(tmp_path):
    with DuckDBStore(tmp_path / "count.duckdb") as store:
        with pytest.raises(ValueError, match="unsupported table"):
            store.count("daily_bars; DROP TABLE symbols")


def test_phase6_index_tables_are_counted_but_not_write_dataframe_targets(tmp_path):
    with DuckDBStore(tmp_path / "indexes.duckdb") as store:
        for table in ("report_runs", "signals", "daily_reviews"):
            assert table in ALL_TABLES
            assert table not in DATA_TABLES
            assert store.count(table) == 0
            with pytest.raises(ValueError, match="unsupported table"):
                store.write_dataframe(table, pd.DataFrame([{"id": 1}]), ["id"])


def test_index_daily_report_exact_replay_is_a_no_op(tmp_path):
    run = _daily_run()
    signals = _daily_signals()
    with DuckDBStore(tmp_path / "daily.duckdb") as store:
        store.index_daily_report(run, signals)
        store.index_daily_report(run, signals)
        assert store.count("report_runs") == 1
        assert store.count("signals") == 2


def test_index_daily_report_accepts_valid_unclassified_signal_stage(tmp_path):
    run = _daily_run()
    signals = [
        {
            **_daily_signals()[0],
            "classification": "reject",
            "action_strength": "delete",
            "signal_stage": "unclassified",
            "executable": False,
        }
    ]

    with DuckDBStore(tmp_path / "unclassified.duckdb") as store:
        store.index_daily_report(run, signals)
        row = store.connection.execute(
            "SELECT signal_stage, classification, executable FROM signals WHERE report_id = ?",
            [run["report_id"]],
        ).fetchone()

    assert row == ("unclassified", "reject", False)


def test_index_daily_report_conflict_preserves_existing_paths_and_digest(tmp_path):
    run = _daily_run()
    signals = _daily_signals()
    with DuckDBStore(tmp_path / "conflict.duckdb") as store:
        store.index_daily_report(run, signals)
        with pytest.raises(ValueError, match="immutable report_id conflict"):
            store.index_daily_report(
                {**run, "input_digest": "sha256:different"}, signals
            )
        row = store.connection.execute(
            "SELECT input_digest, snapshot_path FROM report_runs WHERE report_id = ?",
            [run["report_id"]],
        ).fetchone()
        assert row == (run["input_digest"], run["snapshot_path"])


def test_index_daily_report_rolls_back_when_any_signal_row_is_invalid(tmp_path):
    run = _daily_run()
    signals = _daily_signals() + [{**_daily_signals()[0], "code": "bad code"}]
    with DuckDBStore(tmp_path / "rollback.duckdb") as store:
        with pytest.raises(ValueError):
            store.index_daily_report(run, signals)
        assert store.count("report_runs") == 0
        assert store.count("signals") == 0


def test_index_daily_review_rolls_back_when_row_is_invalid(tmp_path):
    with DuckDBStore(tmp_path / "review-rollback.duckdb") as store:
        with pytest.raises(ValueError):
            store.index_daily_review(
                _daily_review(
                    "review-1", date(2026, 8, 26), json_path="/tmp/review.json"
                )
            )
        assert store.count("daily_reviews") == 0


def test_index_daily_review_allows_same_review_date_across_reports_and_keeps_review_id_idempotent(
    tmp_path,
):
    with DuckDBStore(tmp_path / "review-conflict.duckdb") as store:
        first = _daily_review(
            "review-1",
            date(2026, 8, 25),
            report_id="2026-08-22-close-20260822T071000123456Z",
            json_path="data/reports/daily/2026-08-22/2026-08-22-close-20260822T071000123456Z/reviews/review-1.json",
        )
        second = _daily_review(
            "review-2",
            date(2026, 8, 25),
            report_id="2026-08-23-close-20260823T071000123456Z",
            json_path="data/reports/daily/2026-08-23/2026-08-23-close-20260823T071000123456Z/reviews/review-2.json",
        )

        store.index_daily_review(first)
        store.index_daily_review(first)
        store.index_daily_review(second)

        with pytest.raises(ValueError, match="immutable review_id conflict"):
            store.index_daily_review({**first, "confirmed_count": 2})

        rows = store.connection.execute(
            """
            SELECT review_id, report_id, review_date
            FROM daily_reviews
            ORDER BY review_id ASC
            """
        ).fetchall()
        assert rows == [
            ("review-1", "2026-08-22-close-20260822T071000123456Z", date(2026, 8, 25)),
            ("review-2", "2026-08-23-close-20260823T071000123456Z", date(2026, 8, 25)),
        ]
        assert store.count("daily_reviews") == 2


def test_index_daily_review_latest_lookup_uses_review_id_tiebreaker_for_same_day_reviews(
    tmp_path,
):
    with DuckDBStore(tmp_path / "review-latest-conflict.duckdb") as store:
        store.index_daily_review(
            _daily_review(
                "review-1",
                date(2026, 8, 25),
                report_id="2026-08-22-close-20260822T071000123456Z",
                json_path="data/reports/daily/2026-08-22/2026-08-22-close-20260822T071000123456Z/reviews/review-1.json",
            )
        )
        store.index_daily_review(
            _daily_review(
                "review-2",
                date(2026, 8, 25),
                report_id="2026-08-23-close-20260823T071000123456Z",
                json_path="data/reports/daily/2026-08-23/2026-08-23-close-20260823T071000123456Z/reviews/review-2.json",
            )
        )

        row = store.latest_review_index(before_or_on=date(2026, 8, 25))
        assert row is not None
        assert row[0] == "review-2"
        assert row[1] == "2026-08-23-close-20260823T071000123456Z"


def test_latest_review_index_returns_latest_review_before_or_on_date(tmp_path):
    with DuckDBStore(tmp_path / "latest-review.duckdb") as store:
        store.index_daily_review(
            _daily_review(
                "review-1",
                date(2026, 8, 25),
                json_path="data/reports/daily/2026-08-25/reviews/review-1.json",
            )
        )
        store.index_daily_review(
            _daily_review(
                "review-2",
                date(2026, 8, 26),
                json_path="data/reports/daily/2026-08-26/reviews/review-2.json",
            )
        )

        row = store.latest_review_index(before_or_on=date(2026, 8, 25))
        assert row is not None
        assert row[0] == "review-1"
        assert row[3] == 3
        assert store.latest_review_index(before_or_on=date(2026, 8, 24)) is None


@pytest.mark.parametrize(
    "path",
    [
        "   ",
        "~/x",
        "C:\\tmp\\x",
        "C:/tmp/x",
        "/tmp/x",
        "../x",
        "data/../x",
        ".\\x",
        "./x",
    ],
)
def test_relative_path_rejects_non_relative_forms(tmp_path, path):
    with DuckDBStore(tmp_path / "paths.duckdb") as store:
        run = _daily_run()
        run["snapshot_path"] = path
        with pytest.raises(ValueError, match="relative path"):
            store.index_daily_report(run, _daily_signals())
