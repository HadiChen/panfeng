from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb


ARTIFACT_PREFIX = Path("data/reports/daily")
FAKE_PROVIDER_ERROR = (
    "provider stderr from /Users/fake/private/provider/raw.log: "
    "RAW_PROVIDER_RESPONSE=https://provider.invalid/raw?api_key=e2e-secret "
    "Traceback: quota exceeded for account 123"
)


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
CREATE TABLE stock_universe (
  thscode VARCHAR NOT NULL,
  as_of_date DATE NOT NULL,
  name VARCHAR,
  asset_type VARCHAR,
  exchange VARCHAR,
  list_date DATE,
  is_st BOOLEAN,
  is_recent_listing BOOLEAN,
  source VARCHAR,
  ingested_at TIMESTAMP
);
"""


# 代码 → 名称目录的夹具样本（真实库里这张表由全市场快照灌入）。只覆盖部分
# 代码，让「查不到名称就只显示代码」也有 e2e 覆盖。
SYMBOL_NAME_ROWS = [
    ("600460.SH", "士兰微"),
    ("002185.SZ", "华天科技"),
]


def _report_rows(*, include_artifact_cases: bool = False) -> list[dict[str, Any]]:
    rows = [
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
    if include_artifact_cases:
        rows.insert(
            0,
            {
                "report_id": "2026-08-29-close-20260829T070000000000Z",
                "trade_date": date(2026, 8, 29),
                "session": "close",
                "generated_at": datetime(2026, 8, 27, 15, 2, 0),
                "decision_status": "ready",
                "schema_version": 1,
                "input_digest": "sha256:r0",
                "snapshot_path": "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/snapshot.json",
                "json_path": "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/report.json",
                "markdown_path": "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/report.md",
            },
        )
        rows.insert(
            1,
            {
                "report_id": "2026-08-28-preopen-20260828T002500000000Z",
                "trade_date": date(2026, 8, 28),
                "session": "preopen",
                "generated_at": datetime(2026, 8, 28, 8, 20, 0),
                "decision_status": "blocked",
                "schema_version": 1,
                "input_digest": "sha256:r0-blocked",
                "snapshot_path": "data/reports/daily/2026-08-28/2026-08-28-preopen-20260828T002500000000Z/snapshot.json",
                "json_path": "data/reports/daily/2026-08-28/2026-08-28-preopen-20260828T002500000000Z/report.json",
                "markdown_path": "data/reports/daily/2026-08-28/2026-08-28-preopen-20260828T002500000000Z/report.md",
            },
        )
    return rows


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


def _review_rows(*, include_artifact_cases: bool = False) -> list[dict[str, Any]]:
    rows = [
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
    if include_artifact_cases:
        rows.insert(
            0,
            {
                "review_id": "2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z",
                "report_id": "2026-08-29-close-20260829T070000000000Z",
                "review_date": date(2026, 9, 2),
                "evaluation_horizon_trading_days": 3,
                "confirmed_count": 0,
                "missed_count": 0,
                "false_positive_count": 0,
                "pending_count": 1,
                "ambiguous_count": 0,
                "blocked_count": 1,
                "json_path": "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/reviews/2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z.json",
                "markdown_path": "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/reviews/2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z.md",
            },
        )
    return rows


def _report_payload(row: dict[str, Any]) -> dict[str, Any]:
    gate_status = "single_source" if row["decision_status"] == "ready" else "conflict"
    trade_date = row["trade_date"].isoformat()
    checked_at = f"{trade_date}T15:00:00+00:00"
    daily_gate = {
        "status": "available",
        "allowed": True,
        "reason": "frozen daily source is qualified",
        "observations": [
            {
                "source": "hithink",
                "status": "available",
                "data_date": trade_date,
                "checked_at": checked_at,
                "last_success_at": checked_at,
                "provider": "hithink",
                "adjustment": "forward",
            }
        ],
    }
    intraday_gate = {
        "status": gate_status,
        "allowed": False,
        "reason": "dual-source confirmation is incomplete",
        "observations": [
            {
                "source": "tencent",
                "status": "available",
                "data_date": trade_date,
                "checked_at": checked_at,
                "last_success_at": checked_at,
                "provider": "tencent",
            },
            {
                "source": "eastmoney",
                "status": "unavailable"
                if gate_status == "single_source"
                else "conflict",
                "data_date": trade_date,
                "checked_at": checked_at,
                "provider": "eastmoney",
            },
        ],
    }
    return {
        "schema_version": 1,
        "report_type": "daily_decision_report",
        "research_only": True,
        "offline": True,
        "report_id": row["report_id"],
        "trade_date": row["trade_date"].isoformat(),
        "session": row["session"],
        "generated_at": row["generated_at"].isoformat(),
        "decision_status": row["decision_status"],
        "data_integrity": {
            "status": row["decision_status"],
            "source_gates": {
                "market:000001.SH:daily": {
                    "status": gate_status,
                    "allowed": False,
                    "reason": (
                        "dual-source confirmation is incomplete"
                        if gate_status == "single_source"
                        else FAKE_PROVIDER_ERROR
                    ),
                    "observations": [
                        {
                            "source": "tencent",
                            "status": "available",
                            "data_date": trade_date,
                            "checked_at": checked_at,
                            "last_success_at": checked_at,
                            "provider": "tencent",
                        },
                        {
                            "source": "eastmoney",
                            "status": "conflict"
                            if gate_status == "conflict"
                            else "unavailable",
                            "data_date": trade_date,
                            "checked_at": checked_at,
                            "provider": "eastmoney",
                            "error": FAKE_PROVIDER_ERROR,
                        },
                    ],
                },
                "watchlist:002185.SZ:daily": daily_gate,
                "watchlist:002185.SZ:intraday": {
                    **intraday_gate,
                    "status": "stale",
                    "reason": "frozen intraday quote is stale",
                },
                "sector:885756.TI:daily": {
                    "status": "unavailable",
                    "allowed": False,
                    "reason": FAKE_PROVIDER_ERROR,
                    "observations": [],
                },
                "risk:002185.SZ:intraday": {
                    **intraday_gate,
                    "status": "conflict",
                    "reason": FAKE_PROVIDER_ERROR,
                },
            },
        },
        "market_state": {
            "state": "trend",
            "summary": "市场结构保持右侧确认，执行仍受冻结数据 gate 约束。",
            "verified": True,
        },
        "opportunity_pool": {
            "candidate_count": 2,
            "actionable_count": 1,
            "blocked_count": 1,
            "candidates": [
                {
                    "code": "002185.SZ",
                    "name": "华天科技",
                    "signal_stage": "right_side_confirmed",
                    "action_strength": "actionable",
                    "classification": "today_actionable",
                    "entry_band": {"low": 20.1, "high": 20.5},
                    "no_chase": False,
                    "pressure": 22.8,
                    "invalidation": 19.4,
                    "t1_plan": {
                        "buy_day": "today",
                        "sell_earliest": "next_trading_day",
                        "starter": "1/3",
                        "add_condition": "hold_above_entry_high",
                        "note": "T+1 lock applies after entry",
                    },
                    "market_regime": "trend",
                    "sector_stage": "right_side_confirmed",
                    "indicators": {
                        "close": 20.32,
                        "ma5": 20.08,
                        "ma20": 19.76,
                        "ma60": 18.94,
                        "rsi14": 61.2,
                    },
                    "source_status": {
                        "daily": daily_gate,
                        "intraday": intraday_gate,
                    },
                    "reason_codes": [
                        "range_ma5_pullback",
                        "dual_source_confirmed",
                    ],
                },
                {
                    "code": "000001.SH",
                    "name": "上证指数",
                    "signal_stage": "pre_launch",
                    "action_strength": "small_watch",
                    "classification": "watch_only",
                    "entry_band": None,
                    "no_chase": True,
                    "pressure": 3900.0,
                    "invalidation": 3720.0,
                    "t1_plan": {
                        "buy_day": "none",
                        "sell_earliest": "not_applicable",
                        "note": "wait for confirmation",
                    },
                    "market_regime": "trend",
                    "sector_stage": "pre_launch",
                    "indicators": {"close": 3810.2, "ma20": 3766.4},
                    "source_status": {"daily": intraday_gate},
                    "reason_codes": ["review_pending_window"],
                },
            ],
        },
        "final_actions": [
            {
                "rank": 1,
                "action_type": "actionable",
                "code": "002185.SZ",
                "classification": "today_actionable",
                "executable": True,
                "summary": "actionable setup",
                "reason_codes": ["dual_source_confirmed"],
                "evidence_refs": ["#/opportunity_pool/candidates/0"],
                "entry_band": {"low": 20.1, "high": 20.5},
                "t1_plan": {"starter": "1/3"},
            },
            {
                "rank": 2,
                "action_type": "watch",
                "code": "000001.SH",
                "classification": "watch_only",
                "executable": False,
                "summary": "watch only",
                "reason_codes": ["review_pending_window"],
                "evidence_refs": ["#/opportunity_pool/candidates/1"],
            },
        ],
        "warnings": [],
    }


def _review_payload(row: dict[str, Any]) -> dict[str, Any]:
    report_parts = str(row["report_id"]).split("-")
    trade_date = report_parts[1:4] if report_parts[0] == "report" else report_parts[:3]
    signal_trade_date = "-".join(trade_date) if len(trade_date) == 3 else "2026-08-29"
    return {
        "schema_version": 1,
        "report_type": "signal_review",
        "research_only": True,
        "review_id": row["review_id"],
        "report_id": row["report_id"],
        "signal_trade_date": signal_trade_date,
        "review_date": row["review_date"].isoformat(),
        "evaluation_horizon_trading_days": row["evaluation_horizon_trading_days"],
        "generated_at": f"{row['review_date'].isoformat()}T15:30:00+00:00",
        "source_status": {
            "report": {"status": "available", "reason": "ok"},
            "probe": {"status": "unavailable", "reason": FAKE_PROVIDER_ERROR},
        },
        "window_start": signal_trade_date,
        "window_end": row["review_date"].isoformat(),
        "reviewed_signals": [
            {
                "code": "002185.SZ",
                "name": "Test A",
                "classification": "today_actionable",
                "was_final_action": True,
                "counterfactual_only": False,
                "review_result": "pending",
                "review_reason_codes": ["review_pending_window"],
            },
            {
                "code": "000001.SH",
                "name": "Test B",
                "classification": "watch_only",
                "was_final_action": False,
                "counterfactual_only": True,
                "review_result": "not_missed",
                "review_reason_codes": ["review_non_actionable_by_design"],
            },
            {
                "code": "600460.SH",
                "name": "Test C",
                "classification": "today_actionable",
                "was_final_action": True,
                "counterfactual_only": False,
                "review_result": "review_blocked",
                "review_reason_codes": ["review_source_blocked", FAKE_PROVIDER_ERROR],
            },
        ],
        "missed_signals": [],
        "false_positives": [],
        "ambiguous": [],
        "pending": ["002185.SZ"],
        "summary": {
            "confirmed_count": 0,
            "missed_count": 0,
            "false_positive_count": 0,
            "pending_count": 1,
            "ambiguous_count": 0,
            "blocked_count": 1,
        },
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False
        )
        + "\n",
        encoding="utf-8",
    )


def build_dashboard_artifacts(
    daily_reports_root: Path, *, index: dict[str, Any]
) -> dict[str, Any]:
    report_payloads: dict[str, dict[str, Any]] = {}
    review_payloads: dict[str, dict[str, Any]] = {}
    report_paths: dict[str, Path] = {}
    review_paths: dict[str, Path] = {}

    for row in index["reports"]:
        payload = _report_payload(row)
        suffix = Path(row["json_path"]).relative_to(ARTIFACT_PREFIX)
        path = daily_reports_root / suffix
        _write_json(path, payload)
        report_payloads[row["report_id"]] = payload
        report_paths[row["report_id"]] = path

    for row in index["reviews"]:
        payload = _review_payload(row)
        suffix = Path(row["json_path"]).relative_to(ARTIFACT_PREFIX)
        path = daily_reports_root / suffix
        _write_json(path, payload)
        review_payloads[row["review_id"]] = payload
        review_paths[row["review_id"]] = path

    return {
        "daily_reports_root": daily_reports_root,
        "report_payloads": report_payloads,
        "review_payloads": review_payloads,
        "report_paths": report_paths,
        "review_paths": review_paths,
        "fake_provider_error": FAKE_PROVIDER_ERROR,
    }


def build_dashboard_index(
    path: Path, *, include_artifact_cases: bool = False
) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(path))
    try:
        connection.execute(INDEX_SCHEMA_SQL)
        connection.executemany(
            """
            INSERT INTO stock_universe (
              thscode, as_of_date, name, asset_type, exchange, list_date,
              is_st, is_recent_listing, source, ingested_at
            ) VALUES (?, DATE '2026-09-04', ?, 'a-share',
                      CASE WHEN ends_with(?, '.SH') THEN 'SSE' ELSE 'SZSE' END,
                      NULL, FALSE, FALSE, 'hithink', NULL)
            """,
            [(thscode, name, thscode) for thscode, name in SYMBOL_NAME_ROWS],
        )
        report_rows = _report_rows(include_artifact_cases=include_artifact_cases)
        signal_rows = _signal_rows()
        review_rows = _review_rows(include_artifact_cases=include_artifact_cases)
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
            row["report_id"]
            for row in sorted(
                report_rows,
                key=lambda row: (row["generated_at"], row["report_id"]),
                reverse=True,
            )
        ],
    }
