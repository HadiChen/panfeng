"""P3-3 / 784: read-only v2 time-series contract tests.

Covers the server-computed projection (VWAP, intraday MA5/MA20, overnight gap)
and the fail-closed future-data guard, plus the GET endpoint wiring. The browser
must consume the contract verbatim; these tests pin the projection so a field
drift or silent recompute fails loudly.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path

import pytest

import duckdb
from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.decision_api import (
    DecisionBundleStore,
    DecisionProjectionService,
    _build_timeseries_response,
    _find_candidate_action,
)
from panfeng.dashboard.repository import ReadOnlyReportRepository
from panfeng.dashboard.service import DashboardService
from panfeng.reports.artifacts import make_report_id
from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.risk.action_plan import build_action_plan


# Close-session decision generated after the 15:00 close: 07:10Z == 15:10 Beijing.
# Bars are stored as naive Beijing wall clock, so this decision time is the
# yardstick the future-data guard must compare against.
DECIDED_AT = datetime(2026, 9, 4, 7, 10, tzinfo=timezone.utc)
REPORT_ID = make_report_id(date(2026, 9, 4), "close", DECIDED_AT)


def _payload() -> dict:
    action = build_action_plan(
        action_plan_id="action-600460",
        action="hold",
        classification="hold_manage",
        decision_status="partial",
        structure_stage="unknown",
        setup_type="unknown",
        risk_overlay="unknown",
        evidence_status="available",
        entry_band=None,
        no_chase=False,
        pressure=None,
        invalidation=None,
        position_precondition="long",
        evidence_refs=("#/canonical_objects/0",),
        blocking_reasons=("intraday_confirmation_missing",),
    )
    return {
        "data_integrity": {
            "status": "available",
            "source_gates": {"intraday": {"status": "available", "allowed": True}},
            "reason_codes": [],
        },
        "market_state": {"regime": "risk_on"},
        "sector_state": {"stage": "rotation"},
        "strategy_candidates": [
            {
                "candidate_id": "candidate-600460",
                "code": "600460.SH",
                "classification": "tomorrow_confirm",
                "evidence_refs": ["#/canonical_objects/0"],
                "risk_overlay": {"status": "watch"},
            }
        ],
        "position_actions": [action],
        "execution_plan": {
            "action_type": "no_action",
            "entry_band": None,
            "executable": False,
            "reason_codes": ["intraday_confirmation_missing"],
        },
        "t1_plan": {
            "buy_day": "tomorrow",
            "sell_earliest": "not_applicable",
            "note": "等待次日确认",
        },
        "review_hooks": {"review_due": "2026-09-08", "horizon": 3},
        "canonical_objects": [
            {"object_type": "action_plan", "object_id": "action-600460"}
        ],
        "source_dates": {"daily": "2026-09-04", "intraday": "2026-09-04"},
        "evidence_refs": ["#/strategy_candidates/0"],
        "transition_history": [
            {"from": "candidate", "to": "setup_confirmed", "at": "2026-09-04"}
        ],
        "account_constraints": {
            "cash_available": 100000,
            "sellable_quantity": 500,
            "locked_quantity": 100,
        },
    }


def _minute_bar(ts: datetime, open_, high, low, close, volume, turnover) -> tuple:
    # Naive timestamps: duckdb TIMESTAMP is timezone-naive and the writer stores
    # Beijing wall clock (a session opens at 09:30), so the projection has to
    # read them as Asia/Shanghai rather than as UTC.
    return (
        "600460.SH",
        ts,
        open_,
        high,
        low,
        close,
        float(volume),
        float(turnover),
        "hithink",
    )


def _build_db(tmp_path: Path):
    db_path = tmp_path / "market.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE minute_bars (
            thscode VARCHAR, timestamp TIMESTAMP, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume DOUBLE, turnover DOUBLE, source VARCHAR
        )
        """
    )
    rows = [
        # Prior trading day close -> overnight gap reference.
        _minute_bar(datetime(2026, 9, 3, 14, 59), 9.9, 10.1, 9.8, 10.0, 500, 5000),
        # Intraday bars on 2026-09-04 (09:30..09:35 Beijing, all before 15:10).
        _minute_bar(datetime(2026, 9, 4, 9, 30), 10.5, 10.6, 10.4, 10.5, 1000, 10500),
        _minute_bar(datetime(2026, 9, 4, 9, 31), 10.5, 10.7, 10.5, 10.6, 1000, 10600),
        _minute_bar(datetime(2026, 9, 4, 9, 32), 10.6, 10.8, 10.6, 10.7, 1000, 10700),
        _minute_bar(datetime(2026, 9, 4, 9, 33), 10.7, 10.9, 10.7, 10.8, 1000, 10800),
        _minute_bar(datetime(2026, 9, 4, 9, 34), 10.8, 11.0, 10.8, 10.9, 1000, 10900),
        _minute_bar(datetime(2026, 9, 4, 9, 35), 10.9, 11.1, 10.9, 11.0, 1000, 11000),
        # Stamped 15:31 Beijing — after the 15:10 decision -> must be dropped.
        _minute_bar(datetime(2026, 9, 4, 15, 31), 11.0, 11.2, 11.0, 11.1, 1000, 11100),
    ]
    con.executemany("INSERT INTO minute_bars VALUES (?,?,?,?,?,?,?,?,?)", rows)
    con.close()
    return db_path


def _app(tmp_path: Path):
    root = tmp_path / "v2-reports"
    report_dir = root / REPORT_ID
    report_dir.mkdir(parents=True)
    bundle = build_decision_bundle(
        report_id=REPORT_ID,
        input_manifest_hash="sha256:manifest",
        status="partial",
        payload=_payload(),
    )
    report_path = report_dir / "report.json"
    report_path.write_text(
        json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )
    db_path = _build_db(tmp_path)
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=db_path,
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    decision_service = DecisionProjectionService(DecisionBundleStore(root))
    service = DashboardService(
        ReadOnlyReportRepository(db_path),
        daily_reports_root=tmp_path / "reports" / "daily",
    )
    return create_dashboard_app(
        config, service=service, decision_service=decision_service
    )


def _read_bars(db_path: Path, thscode: str, trade_date: date) -> list[dict]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT timestamp, open, high, low, close, volume, turnover, source
            FROM minute_bars
            WHERE thscode = ? AND CAST(timestamp AS DATE) = ?
            ORDER BY timestamp, source
            """,
            [thscode, trade_date],
        ).fetchall()
    finally:
        con.close()
    return [
        {
            "timestamp": row[0].isoformat() if row[0] is not None else None,
            "open": row[1],
            "high": row[2],
            "low": row[3],
            "close": row[4],
            "volume": int(row[5]) if row[5] is not None else None,
            "turnover": row[6],
            "source": row[7],
        }
        for row in rows
    ]


def test_build_timeseries_computes_vwap_ma_and_gap(tmp_path):
    db_path = _build_db(tmp_path)
    bars = _read_bars(db_path, "600460.SH", date(2026, 9, 4))
    response = _build_timeseries_response(
        report_id=REPORT_ID,
        thscode="600460.SH",
        trade_date=date(2026, 9, 4),
        generated_at=DECIDED_AT,
        source_status="available",
        bars=bars,
        prior_close=10.0,
        action=None,
    )

    # Future-stamped bar is dropped; only the 6 intraday bars remain.
    assert len(response.points) == 6
    first = response.points[0]
    assert first.price == 10.5
    assert first.open == 10.5
    assert first.high == 10.6
    assert first.low == 10.4
    assert first.close == 10.5
    assert first.turnover == 10500
    assert first.ma5 == 10.5  # single sample so far
    assert first.ma20 == 10.5
    # VWAP at the first bar = turnover / volume.
    assert first.vwap == 10500 / 1000

    last = response.points[-1]
    # Cumulative VWAP over the 6 intraday bars.
    assert last.vwap == pytest.approx(
        (10500 + 10600 + 10700 + 10800 + 10900 + 11000) / 6000
    )
    assert last.ma5 == pytest.approx((10.6 + 10.7 + 10.8 + 10.9 + 11.0) / 5)

    # Overnight gap: open 10.5 vs prior close 10.0 -> +5%.
    assert len(response.gaps) == 1
    assert response.gaps[0].gap_type == "overnight_open"
    assert response.gaps[0].pct == pytest.approx(0.05)
    assert response.source_status == "available"


def test_build_timeseries_drops_future_bars(tmp_path):
    db_path = _build_db(tmp_path)
    bars = _read_bars(db_path, "600460.SH", date(2026, 9, 4))
    response = _build_timeseries_response(
        report_id=REPORT_ID,
        thscode="600460.SH",
        trade_date=date(2026, 9, 4),
        generated_at=DECIDED_AT,
        source_status="available",
        bars=bars,
        prior_close=10.0,
        action=None,
    )
    # The 15:31 Beijing bar must not appear; the 09:30..09:35 session does.
    assert [p.time for p in response.points] == [
        f"2026-09-04T09:3{minute}:00" for minute in range(6)
    ]


def test_build_timeseries_reads_naive_bars_as_shanghai(tmp_path):
    """Naive bar timestamps are Beijing wall clock, not UTC.

    Regression: stamping them with the decision's UTC tzinfo made every bar
    after 09:31Z look like future data, so a full session reached the chart as
    three points (one minute) instead of 242.
    """

    db_path = _build_db(tmp_path)
    bars = _read_bars(db_path, "600460.SH", date(2026, 9, 4))
    response = _build_timeseries_response(
        report_id=REPORT_ID,
        thscode="600460.SH",
        trade_date=date(2026, 9, 4),
        generated_at=DECIDED_AT,
        source_status="available",
        bars=bars,
        prior_close=10.0,
        action=None,
    )
    # A 09:30–09:35 Beijing session is entirely behind a 15:10 Beijing decision.
    assert len(response.points) == 6
    assert response.points[0].time == "2026-09-04T09:30:00"


def test_build_timeseries_handles_missing_prior_close_and_bars():
    response = _build_timeseries_response(
        report_id=REPORT_ID,
        thscode="600460.SH",
        trade_date=date(2026, 9, 4),
        generated_at=DECIDED_AT,
        source_status="unknown",
        bars=[],
        prior_close=None,
        action=None,
    )
    assert response.points == []
    assert response.gaps == []
    assert response.source_status == "unknown"


def test_find_candidate_action_returns_decision_annotation():
    action = _find_candidate_action(_payload(), "600460.SH")
    assert action is not None
    assert action.action_type == "tomorrow_confirm"
    assert action.label == "tomorrow_confirm"

    assert _find_candidate_action(_payload(), "000001.SH") is None


def test_timeseries_endpoint_returns_contract(tmp_path):
    client = TestClient(_app(tmp_path))

    response = client.get(f"/api/v1/decisions/{REPORT_ID}/timeseries/600460.SH")
    assert response.status_code == 200
    body = response.json()
    assert body["report_id"] == REPORT_ID
    assert body["thscode"] == "600460.SH"
    assert body["trade_date"] == "2026-09-04"
    assert body["source_status"] == "available"
    # 6 intraday bars, future bar excluded.
    assert len(body["points"]) == 6
    assert body["points"][0]["price"] == 10.5
    assert body["points"][0]["open"] == 10.5
    assert body["points"][0]["high"] == 10.6
    assert body["points"][0]["low"] == 10.4
    assert body["points"][0]["close"] == 10.5
    assert body["gaps"][0]["gap_type"] == "overnight_open"
    # Candidate action annotation is surfaced.
    assert body["actions"][0]["action_type"] == "tomorrow_confirm"


def test_timeseries_endpoint_rejects_invalid_identifier(tmp_path):
    client = TestClient(_app(tmp_path))
    # An over-long symbol still routes but is rejected by the bounded-id guard
    # -> 422 (never reaches a traversal or lookup).
    long_thscode = "600460.SH" * 40
    response = client.get(f"/api/v1/decisions/{REPORT_ID}/timeseries/{long_thscode}")
    assert response.status_code == 422


def _build_dual_source_db(tmp_path: Path) -> Path:
    """One minute written by two providers: akshare carries OHLC, tencent does not.

    This is the shape the real ``minute_bars`` table has (tencent rows are
    close-only), so a reader that simply returns every row both double-counts
    each minute and feeds the candlestick null opens.
    """

    db_path = tmp_path / "dual.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE minute_bars (
            thscode VARCHAR, timestamp TIMESTAMP, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume DOUBLE, turnover DOUBLE, source VARCHAR
        )
        """
    )
    # 列值混合 str/float/None/date：显式 object 注解，避免 mypy 把推导出的
    # 首个 append 类型当成整个列表的元素类型。
    rows: list[tuple[object, ...]] = []
    for offset in range(3):
        ts = datetime(2026, 9, 4, 9, 30 + offset)
        rows.append(("600460.SH", ts, 10.5, 10.6, 10.4, 10.5, 1000, 10500, "akshare"))
        rows.append(("600460.SH", ts, None, None, None, 10.5, 900, 9400, "tencent"))
    con.executemany("INSERT INTO minute_bars VALUES (?,?,?,?,?,?,?,?,?)", rows)
    con.close()
    return db_path


def test_read_minute_bars_uses_one_provider_with_ohlc(tmp_path):
    db_path = _build_dual_source_db(tmp_path)
    repository = ReadOnlyReportRepository(db_path)

    bars = repository.read_minute_bars(thscode="600460.SH", trade_date=date(2026, 9, 4))

    # Never mix providers: one row per minute, and it must be the OHLC provider.
    assert len(bars) == 3
    assert {bar["source"] for bar in bars} == {"akshare"}
    assert all(bar["open"] is not None and bar["low"] is not None for bar in bars)
    assert [bar["timestamp"] for bar in bars] == [
        f"2026-09-04T09:3{offset}:00" for offset in range(3)
    ]


def test_timeseries_projection_never_double_counts_dual_sources(tmp_path):
    db_path = _build_dual_source_db(tmp_path)
    repository = ReadOnlyReportRepository(db_path)
    bars = repository.read_minute_bars(thscode="600460.SH", trade_date=date(2026, 9, 4))

    response = _build_timeseries_response(
        report_id=REPORT_ID,
        thscode="600460.SH",
        trade_date=date(2026, 9, 4),
        generated_at=DECIDED_AT,
        source_status="available",
        bars=bars,
        prior_close=None,
        action=None,
    )

    assert len(response.points) == 3
    assert all(point.open is not None for point in response.points)
    # VWAP from a single provider's cumulative turnover/volume.
    assert response.points[-1].vwap == pytest.approx(10.5)
