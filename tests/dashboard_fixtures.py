from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb


INDEX_SCHEMA_SQL = """
CREATE TABLE report_runs (
  report_id VARCHAR PRIMARY KEY,
  trade_date DATE NOT NULL,
  session VARCHAR NOT NULL,
  generated_at TIMESTAMP NOT NULL,
  decision_status VARCHAR NOT NULL,
  schema_version INTEGER NOT NULL,
  input_digest VARCHAR NOT NULL,
  snapshot_path VARCHAR NOT NULL,
  json_path VARCHAR NOT NULL,
  markdown_path VARCHAR NOT NULL
);
CREATE TABLE signals (
  report_id VARCHAR NOT NULL,
  code VARCHAR NOT NULL,
  trade_date DATE NOT NULL,
  classification VARCHAR NOT NULL,
  action_strength VARCHAR NOT NULL,
  signal_stage VARCHAR NOT NULL,
  executable BOOLEAN NOT NULL,
  artifact_path VARCHAR NOT NULL,
  PRIMARY KEY (report_id, code)
);
CREATE TABLE daily_reviews (
  review_id VARCHAR PRIMARY KEY,
  report_id VARCHAR NOT NULL,
  review_date DATE NOT NULL,
  evaluation_horizon_trading_days INTEGER NOT NULL,
  confirmed_count INTEGER NOT NULL,
  missed_count INTEGER NOT NULL,
  false_positive_count INTEGER NOT NULL,
  pending_count INTEGER NOT NULL,
  ambiguous_count INTEGER NOT NULL,
  blocked_count INTEGER NOT NULL,
  json_path VARCHAR NOT NULL,
  markdown_path VARCHAR NOT NULL
);
"""


def _report_rows() -> list[dict[str, Any]]:
    return [
        {
            "report_id": "report-2026-08-28-close-a",
            "trade_date": date(2026, 8, 28),
            "session": "close",
            "generated_at": datetime(2026, 8, 28, 15, 10, 0),
            "decision_status": "ready",
            "schema_version": 1,
            "input_digest": "sha256:r1",
            "snapshot_path": "data/reports/daily/2026-08-28/report-2026-08-28-close-a/snapshot.json",
            "json_path": "data/reports/daily/2026-08-28/report-2026-08-28-close-a/report.json",
            "markdown_path": "data/reports/daily/2026-08-28/report-2026-08-28-close-a/report.md",
        },
        {
            "report_id": "report-2026-08-29-preopen-a",
            "trade_date": date(2026, 8, 29),
            "session": "preopen",
            "generated_at": datetime(2026, 8, 29, 8, 25, 0),
            "decision_status": "blocked",
            "schema_version": 1,
            "input_digest": "sha256:r2",
            "snapshot_path": "data/reports/daily/2026-08-29/report-2026-08-29-preopen-a/snapshot.json",
            "json_path": "data/reports/daily/2026-08-29/report-2026-08-29-preopen-a/report.json",
            "markdown_path": "data/reports/daily/2026-08-29/report-2026-08-29-preopen-a/report.md",
        },
        {
            "report_id": "report-2026-08-29-close-a",
            "trade_date": date(2026, 8, 29),
            "session": "close",
            "generated_at": datetime(2026, 8, 29, 15, 0, 0),
            "decision_status": "ready",
            "schema_version": 1,
            "input_digest": "sha256:r3",
            "snapshot_path": "data/reports/daily/2026-08-29/report-2026-08-29-close-a/snapshot.json",
            "json_path": "data/reports/daily/2026-08-29/report-2026-08-29-close-a/report.json",
            "markdown_path": "data/reports/daily/2026-08-29/report-2026-08-29-close-a/report.md",
        },
        {
            "report_id": "report-2026-08-29-intraday-z",
            "trade_date": date(2026, 8, 29),
            "session": "intraday",
            "generated_at": datetime(2026, 8, 29, 15, 0, 0),
            "decision_status": "partial",
            "schema_version": 1,
            "input_digest": "sha256:r4",
            "snapshot_path": "data/reports/daily/2026-08-29/report-2026-08-29-intraday-z/snapshot.json",
            "json_path": "data/reports/daily/2026-08-29/report-2026-08-29-intraday-z/report.json",
            "markdown_path": "data/reports/daily/2026-08-29/report-2026-08-29-intraday-z/report.md",
        },
        {
            "report_id": "report-2026-08-30-preopen-a",
            "trade_date": date(2026, 8, 30),
            "session": "preopen",
            "generated_at": datetime(2026, 8, 30, 8, 30, 0),
            "decision_status": "blocked",
            "schema_version": 1,
            "input_digest": "sha256:r5",
            "snapshot_path": "data/reports/daily/2026-08-30/report-2026-08-30-preopen-a/snapshot.json",
            "json_path": "data/reports/daily/2026-08-30/report-2026-08-30-preopen-a/report.json",
            "markdown_path": "data/reports/daily/2026-08-30/report-2026-08-30-preopen-a/report.md",
        },
        {
            "report_id": "report-2026-08-31-close-a",
            "trade_date": date(2026, 8, 31),
            "session": "close",
            "generated_at": datetime(2026, 8, 31, 15, 5, 0),
            "decision_status": "ready",
            "schema_version": 1,
            "input_digest": "sha256:r6",
            "snapshot_path": "data/reports/daily/2026-08-31/report-2026-08-31-close-a/snapshot.json",
            "json_path": "data/reports/daily/2026-08-31/report-2026-08-31-close-a/report.json",
            "markdown_path": "data/reports/daily/2026-08-31/report-2026-08-31-close-a/report.md",
        },
    ]


def _signal_rows() -> list[dict[str, Any]]:
    return [
        {
            "report_id": "report-2026-08-29-close-a",
            "code": "002185.SZ",
            "trade_date": date(2026, 8, 29),
            "classification": "today_actionable",
            "action_strength": "actionable",
            "signal_stage": "right_side_confirmed",
            "executable": True,
            "artifact_path": "data/reports/daily/2026-08-29/report-2026-08-29-close-a/signal-002185.SZ.json",
        },
        {
            "report_id": "report-2026-08-29-close-a",
            "code": "000001.SH",
            "trade_date": date(2026, 8, 29),
            "classification": "watch_only",
            "action_strength": "small_watch",
            "signal_stage": "pre_launch",
            "executable": False,
            "artifact_path": "data/reports/daily/2026-08-29/report-2026-08-29-close-a/signal-000001.SH.json",
        },
        {
            "report_id": "report-2026-08-31-close-a",
            "code": "600460.SH",
            "trade_date": date(2026, 8, 31),
            "classification": "tomorrow_confirm",
            "action_strength": "hold_manage",
            "signal_stage": "repair_watch",
            "executable": True,
            "artifact_path": "data/reports/daily/2026-08-31/report-2026-08-31-close-a/signal-600460.SH.json",
        },
    ]


def _review_rows() -> list[dict[str, Any]]:
    return [
        {
            "review_id": "review-2026-08-29-close-a",
            "report_id": "report-2026-08-29-close-a",
            "review_date": date(2026, 9, 1),
            "evaluation_horizon_trading_days": 3,
            "confirmed_count": 1,
            "missed_count": 0,
            "false_positive_count": 1,
            "pending_count": 0,
            "ambiguous_count": 0,
            "blocked_count": 0,
            "json_path": "data/reports/daily/2026-08-29/report-2026-08-29-close-a/reviews/review-2026-09-01.json",
            "markdown_path": "data/reports/daily/2026-08-29/report-2026-08-29-close-a/reviews/review-2026-09-01.md",
        },
        {
            "review_id": "review-2026-08-31-close-a",
            "report_id": "report-2026-08-31-close-a",
            "review_date": date(2026, 9, 3),
            "evaluation_horizon_trading_days": 3,
            "confirmed_count": 1,
            "missed_count": 1,
            "false_positive_count": 0,
            "pending_count": 0,
            "ambiguous_count": 0,
            "blocked_count": 0,
            "json_path": "data/reports/daily/2026-08-31/report-2026-08-31-close-a/reviews/review-2026-09-03.json",
            "markdown_path": "data/reports/daily/2026-08-31/report-2026-08-31-close-a/reviews/review-2026-09-03.md",
        },
    ]


def build_dashboard_index(path: Path) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(path))
    try:
        connection.execute(INDEX_SCHEMA_SQL)
        report_rows = _report_rows()
        signal_rows = _signal_rows()
        review_rows = _review_rows()
        connection.executemany(
            """
            INSERT INTO report_runs (
              report_id, trade_date, session, generated_at, decision_status,
              schema_version, input_digest, snapshot_path, json_path, markdown_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["report_id"],
                    row["trade_date"],
                    row["session"],
                    row["generated_at"],
                    row["decision_status"],
                    row["schema_version"],
                    row["input_digest"],
                    row["snapshot_path"],
                    row["json_path"],
                    row["markdown_path"],
                )
                for row in report_rows
            ],
        )
        connection.executemany(
            """
            INSERT INTO signals (
              report_id, code, trade_date, classification, action_strength,
              signal_stage, executable, artifact_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["report_id"],
                    row["code"],
                    row["trade_date"],
                    row["classification"],
                    row["action_strength"],
                    row["signal_stage"],
                    row["executable"],
                    row["artifact_path"],
                )
                for row in signal_rows
            ],
        )
        connection.executemany(
            """
            INSERT INTO daily_reviews (
              review_id, report_id, review_date, evaluation_horizon_trading_days,
              confirmed_count, missed_count, false_positive_count, pending_count,
              ambiguous_count, blocked_count, json_path, markdown_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["review_id"],
                    row["report_id"],
                    row["review_date"],
                    row["evaluation_horizon_trading_days"],
                    row["confirmed_count"],
                    row["missed_count"],
                    row["false_positive_count"],
                    row["pending_count"],
                    row["ambiguous_count"],
                    row["blocked_count"],
                    row["json_path"],
                    row["markdown_path"],
                )
                for row in review_rows
            ],
        )
    finally:
        connection.close()
    return {
        "path": path,
        "reports": report_rows,
        "signals": signal_rows,
        "reviews": review_rows,
        "ordered_report_ids": [
            "report-2026-08-31-close-a",
            "report-2026-08-30-preopen-a",
            "report-2026-08-29-intraday-z",
            "report-2026-08-29-close-a",
            "report-2026-08-29-preopen-a",
            "report-2026-08-28-close-a",
        ],
    }
