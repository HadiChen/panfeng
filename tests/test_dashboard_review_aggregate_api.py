"""批次 58：复盘组端点（anomalies 透传 + MFE/MAE 聚合）。

MFE/MAE 是全库唯一新增服务端计算：期望值由测试内独立参考实现复算，
不硬编码；缺失数据走 skipped 计数，绝不猜。
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

import duckdb
from fastapi.testclient import TestClient

import pytest

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig


# --------------------------------------------------------------------------- #
# 库表夹具（真实列形状）
# --------------------------------------------------------------------------- #


def _build_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "review.duckdb"
    con = duckdb.connect(str(db_path))

    con.execute(
        """
        CREATE TABLE daily_bars (
            thscode VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume BIGINT, turnover DOUBLE,
            source VARCHAR, adjust VARCHAR, timestamp BIGINT, ingested_at TIMESTAMP
        )
        """
    )
    bars = [
        # 000426.SZ：信号日 10-09（baseline=10.0），窗口 10-12/10-13
        ("000426.SZ", "2026-10-09", 10.0, 10.2, 9.9, 10.0),
        ("000426.SZ", "2026-10-12", 10.5, 11.0, 9.5, 10.8),
        ("000426.SZ", "2026-10-13", 10.9, 10.2, 9.0, 9.8),
        # 002185.SZ：仅信号日，窗口无行 → missing_window_bars
        ("002185.SZ", "2026-10-09", 5.0, 5.1, 4.9, 5.0),
    ]
    con.executemany(
        "INSERT INTO daily_bars VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                code,
                trade_date,
                o,
                h,
                lo,
                c,
                1000,
                o * 1000,
                "hithink",
                "forward",
                0,
                None,
            )
            for code, trade_date, o, h, lo, c in bars
        ],
    )

    con.execute(
        """
        CREATE TABLE daily_reviews (
            review_id VARCHAR, report_id VARCHAR, review_date DATE,
            evaluation_horizon_trading_days INTEGER, confirmed_count INTEGER,
            missed_count INTEGER, false_positive_count INTEGER,
            pending_count INTEGER, ambiguous_count INTEGER, blocked_count INTEGER,
            json_path VARCHAR, markdown_path VARCHAR
        )
        """
    )
    con.close()
    return db_path


def _review_artifact(
    signal_trade_date: str,
    window_start: str,
    window_end: str,
    *,
    classification: str,
    code: str,
    review_result: str,
    outcome_close: float | None,
    outcome_date: str | None,
    complete: bool = True,
    review_date: str = "2026-10-15",
) -> dict[str, Any]:
    return {
        "schema_version": "1",
        "report_type": "signal_review",
        "research_only": True,
        "review_id": "r-1",
        "report_id": "2026-09-07-close-1",
        "review_date": review_date,
        "signal_trade_date": signal_trade_date,
        "evaluation_horizon_trading_days": 1,
        "window_start": window_start,
        "window_end": window_end,
        "summary": {"total_count": 1},
        "reviewed_signals": [
            {
                "code": code,
                "name": "unknown",
                "review_result": review_result,
                "signal_classification": classification,
                "was_final_action": False,
                "counterfactual_only": False,
                "outcome_close": outcome_close,
                "outcome_date": outcome_date,
                "evaluation_window": {
                    "complete": complete,
                    "start_date": window_start,
                    "observed_through_date": window_end if complete else None,
                    "target_end_date": window_end,
                },
                "review_reason_codes": [],
                "signal_reason_codes": [],
                "evidence_refs": [],
                "verdict": "ok",
                "invalidation": None,
                "pressure": None,
                "note": None,
            }
        ],
    }


def _register_review(
    con: duckdb.DuckDBPyConnection, review_id: str, json_path: str
) -> None:
    con.execute(
        "INSERT INTO daily_reviews VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            review_id,
            "2026-09-07-close-1",
            "2026-10-15",
            1,
            0,
            0,
            0,
            0,
            0,
            1,
            json_path,
            "review.md",
        ],
    )


def _setup(tmp_path: Path) -> tuple[TestClient, Path, Path]:
    db_path = _build_db(tmp_path)
    root = tmp_path / "data" / "reports" / "v2"
    con = duckdb.connect(str(db_path))

    # 信号 1：000426.SZ breakout_pullback，完整窗口 + outcome
    a1 = root / "r1" / "review-1.json"
    a1.parent.mkdir(parents=True, exist_ok=True)
    a1.write_text(
        json.dumps(
            _review_artifact(
                "2026-10-09",
                "2026-10-12",
                "2026-10-13",
                classification="breakout_pullback",
                code="000426.SZ",
                review_result="not_missed",
                outcome_close=10.8,
                outcome_date="2026-10-12",
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _register_review(con, "review-1", "data/reports/v2/r1/review-1.json")

    # 信号 2：000426.SZ trend_continuation，无 outcome
    a2 = root / "r2" / "review-2.json"
    a2.parent.mkdir(parents=True, exist_ok=True)
    a2.write_text(
        json.dumps(
            _review_artifact(
                "2026-10-09",
                "2026-10-12",
                "2026-10-12",
                classification="trend_continuation",
                code="000426.SZ",
                review_result="review_blocked",
                outcome_close=None,
                outcome_date=None,
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _register_review(con, "review-2", "data/reports/v2/r2/review-2.json")

    # 信号 3：600460.SH 无 daily_bars → missing_baseline
    a3 = root / "r3" / "review-3.json"
    a3.parent.mkdir(parents=True, exist_ok=True)
    a3.write_text(
        json.dumps(
            _review_artifact(
                "2026-10-09",
                "2026-10-12",
                "2026-10-12",
                classification="breakout_pullback",
                code="600460.SH",
                review_result="review_blocked",
                outcome_close=9.9,
                outcome_date="2026-10-12",
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _register_review(con, "review-3", "data/reports/v2/r3/review-3.json")

    # 信号 4：002185.SZ 窗口无 bar → missing_window_bars
    a4 = root / "r4" / "review-4.json"
    a4.parent.mkdir(parents=True, exist_ok=True)
    a4.write_text(
        json.dumps(
            _review_artifact(
                "2026-10-09",
                "2026-10-12",
                "2026-10-13",
                classification="trend_continuation",
                code="002185.SZ",
                review_result="review_blocked",
                outcome_close=None,
                outcome_date=None,
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _register_review(con, "review-4", "data/reports/v2/r4/review-4.json")

    con.close()

    # p2-7 扫描工件
    scan = root / "p2-7-scans" / "2026-10-30" / "p2-7-scan-20261030T102448Z.json"
    scan.parent.mkdir(parents=True, exist_ok=True)
    scan.write_text(
        json.dumps(
            {
                "schema_version": "1",
                "report_type": "p2_7_scan",
                "research_only": True,
                "offline": True,
                "scan_date": "2026-10-30",
                "reports_scanned": 24,
                "anomalies": [{"rule": "r1", "severity": "low"}],
                "summary": {"anomaly_count": 1},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    config = DashboardConfig(
        project_root=tmp_path,
        database_path=db_path,
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    return TestClient(create_dashboard_app(config)), root, scan


# --------------------------------------------------------------------------- #
# 独立参考实现
# --------------------------------------------------------------------------- #


def _reference_signal(
    baseline: float,
    highs: list[float],
    lows: list[float],
    outcome: float | None,
    next_open: float | None,
) -> dict[str, Any]:
    mfe = (max(highs) / baseline - 1) * 100
    mae = (min(lows) / baseline - 1) * 100
    ret = None if outcome is None else (outcome / baseline - 1) * 100
    gap = None if next_open is None else (next_open / baseline - 1) * 100
    return {"mfe": mfe, "mae": mae, "ret": ret, "gap": gap}


# --------------------------------------------------------------------------- #
# anomalies 透传
# --------------------------------------------------------------------------- #


def test_anomalies_returns_latest_scan(tmp_path):
    client, root, scan = _setup(tmp_path)

    response = client.get("/api/v2/reviews/anomalies")
    assert response.status_code == 200
    body = response.json()
    assert body["date"] == "2026-10-30"
    assert body["artifact"]["report_type"] == "p2_7_scan"
    assert body["artifact"]["anomalies"] == [{"rule": "r1", "severity": "low"}]


def test_anomalies_rejects_non_research_artifact(tmp_path):
    client, root, scan = _setup(tmp_path)
    payload = json.loads(scan.read_text(encoding="utf-8"))
    payload["research_only"] = False
    scan.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    response = client.get("/api/v2/reviews/anomalies")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "artifact_invalid"


def test_anomalies_rejects_missing_date(tmp_path):
    client, _, _ = _setup(tmp_path)

    response = client.get("/api/v2/reviews/anomalies", params={"date": "2020-01-01"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "artifact_missing"


def test_anomalies_rejects_bad_json_and_nan(tmp_path):
    client, root, _ = _setup(tmp_path)
    bad = root / "p2-7-scans" / "2026-10-01" / "p2-7-scan-x.json"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("{oops", encoding="utf-8")
    nan = root / "p2-7-scans" / "2026-10-02" / "p2-7-scan-y.json"
    nan.parent.mkdir(parents=True, exist_ok=True)
    nan.write_text('{"research_only": true, "value": NaN}', encoding="utf-8")

    for date in ("2026-10-01", "2026-10-02"):
        response = client.get("/api/v2/reviews/anomalies", params={"date": date})
        assert response.status_code == 422, date
        assert response.json()["error"]["code"] == "artifact_invalid"


# --------------------------------------------------------------------------- #
# MFE/MAE 聚合（独立参考实现复算）
# --------------------------------------------------------------------------- #


def test_mfe_mae_aggregates_by_classification_with_reference_recompute(tmp_path):
    client, _, _ = _setup(tmp_path)

    response = client.get(
        "/api/v2/reviews/mfe-mae",
        params={"from": "2026-10-01", "to": "2026-10-31"},
    )
    assert response.status_code == 200
    body = response.json()

    assert body["window"] == {"from": "2026-10-01", "to": "2026-10-31"}
    assert body["artifact_count"] == 4
    assert body["signal_count"] == 4
    assert body["skipped_counts"] == {
        "missing_baseline": 1,
        "missing_window_bars": 1,
    }
    assert body["review_result_dist"] == {"not_missed": 1, "review_blocked": 3}

    groups = {group["classification"]: group for group in body["groups"]}
    assert set(groups) == {"breakout_pullback", "trend_continuation"}

    # 独立复算信号 1（000426.SZ baseline=10.0，窗口 10-12..10-13）
    s1 = _reference_signal(10.0, [11.0, 10.2], [9.5, 9.0], 10.8, 10.5)
    # 独立复算信号 2（同 baseline，窗口 10-12..10-12，无 outcome）
    s2 = _reference_signal(10.0, [11.0], [9.5], None, 10.5)

    breakout = groups["breakout_pullback"]
    assert breakout["signal_count"] == 1
    assert breakout["mfe_samples"] == 1
    assert breakout["mfe_mean"] == pytest.approx(s1["mfe"])
    assert breakout["mfe_median"] == pytest.approx(s1["mfe"])
    assert breakout["mae_mean"] == pytest.approx(s1["mae"])
    assert breakout["outcome_samples"] == 1
    assert breakout["win_count"] == 1
    assert breakout["win_rate_pct"] == 100.0
    assert breakout["gap_samples"] == 1
    assert breakout["gap_mean"] == pytest.approx(s1["gap"])

    trend = groups["trend_continuation"]
    assert trend["signal_count"] == 1
    assert trend["mfe_mean"] == pytest.approx(s2["mfe"])
    assert trend["mae_mean"] == pytest.approx(s2["mae"])
    assert trend["outcome_samples"] == 0
    assert trend["win_count"] == 0
    assert trend["win_rate_pct"] is None
    assert trend["gap_mean"] == pytest.approx(s2["gap"])


def test_mfe_mae_multiple_signals_use_median_and_means(tmp_path):
    client, root, _ = _setup(tmp_path)
    # 再加一条 breakout_pullback 信号：同码同窗口（10-13..10-13）
    con = duckdb.connect(str(tmp_path / "review.duckdb"))
    a5 = root / "r5" / "review-5.json"
    a5.parent.mkdir(parents=True, exist_ok=True)
    a5.write_text(
        json.dumps(
            _review_artifact(
                "2026-10-13",
                "2026-10-13",
                "2026-10-13",
                classification="breakout_pullback",
                code="000426.SZ",
                review_result="review_blocked",
                outcome_close=9.8,
                outcome_date="2026-10-13",
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _register_review(con, "review-5", "data/reports/v2/r5/review-5.json")
    con.close()

    response = client.get(
        "/api/v2/reviews/mfe-mae",
        params={"from": "2026-10-01", "to": "2026-10-31"},
    )
    assert response.status_code == 200
    body = response.json()
    breakout = next(
        g for g in body["groups"] if g["classification"] == "breakout_pullback"
    )
    assert breakout["signal_count"] == 2
    # 信号 5：baseline=9.8（10-13 close），窗口 10-13：high=10.2 low=9.0
    # MFE=(10.2/9.8-1)*100=4.0816...；MAE=(9.0/9.8-1)*100=-8.1632...；
    # outcome=(9.8/9.8-1)=0（非胜）；gap：次一交易日 10-14 无行 → None
    mfe5 = (10.2 / 9.8 - 1) * 100
    mae5 = (9.0 / 9.8 - 1) * 100
    expected_mfe = statistics.median([4.0, mfe5])  # 信号 1 MFE=10? 见下
    # 信号 1 MFE = (11.0/10.0-1)*100 = 10.0
    expected_mfe = statistics.median([10.0, mfe5])
    assert breakout["mfe_median"] == pytest.approx(expected_mfe)
    assert breakout["mfe_mean"] == pytest.approx(statistics.mean([10.0, mfe5]))
    assert breakout["mae_mean"] == pytest.approx(statistics.mean([-10.0, mae5]))
    assert breakout["outcome_samples"] == 2
    assert breakout["win_count"] == 1  # 信号 1 收益 8% > 0；信号 5 收益 0 非胜
    assert breakout["win_rate_pct"] == 50.0


def test_mfe_mae_rejects_invalid_window(tmp_path):
    client, _, _ = _setup(tmp_path)

    for params in (
        {"from": "2026/10/01"},
        {"to": "2026-10-31T00:00:00"},
        {"from": "2026-10-31", "to": "2026-10-01"},
    ):
        response = client.get("/api/v2/reviews/mfe-mae", params=params)
        assert response.status_code == 422, params


def test_mfe_mae_empty_window_reports_zero_not_guess(tmp_path):
    client, _, _ = _setup(tmp_path)

    response = client.get(
        "/api/v2/reviews/mfe-mae", params={"from": "2020-01-01", "to": "2020-01-31"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["artifact_count"] == 0
    assert body["signal_count"] == 0
    assert body["groups"] == []
    assert body["skipped_counts"] == {
        "missing_baseline": 0,
        "missing_window_bars": 0,
    }


def test_mfe_mae_rejects_path_traversal_in_review_index(tmp_path):
    client, _, _ = _setup(tmp_path)
    con = duckdb.connect(str(tmp_path / "review.duckdb"))
    _register_review(con, "review-evil", "../../../etc/passwd")
    con.close()

    response = client.get(
        "/api/v2/reviews/mfe-mae",
        params={"from": "2026-10-01", "to": "2026-10-31"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "artifact_invalid"


def test_review_endpoints_are_get_only(tmp_path):
    client, _, _ = _setup(tmp_path)

    for path in ("/api/v2/reviews/anomalies", "/api/v2/reviews/mfe-mae"):
        for method in ("post", "put", "patch", "delete"):
            response = getattr(client, method)(path)
            assert response.status_code == 405, (path, method)
