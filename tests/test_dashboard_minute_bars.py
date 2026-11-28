"""minute_bars 只读出口（TODO 189 数据基建）。

``GET /api/v1/market/minute-bars/{thscode}?trade_date=``：probe sidecar 落库的
分钟证据首次有了消费出口；表缺失返回空表而非错误（证据缺失是空，不是故障）。
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.repository import ReadOnlyReportRepository
from panfeng.dashboard.service import DashboardService
from panfeng.storage.duckdb_store import DuckDBStore


def _app(tmp_path: Path, index_path: Path) -> TestClient:
    repository = ReadOnlyReportRepository(index_path)
    service = DashboardService(repository, daily_reports_root=tmp_path / "daily")
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=index_path,
        daily_reports_root=tmp_path / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    return TestClient(create_dashboard_app(config, service=service))


def _seed_db(tmp_path: Path) -> Path:
    db = tmp_path / "index.duckdb"
    store = DuckDBStore(db)
    store.initialize()
    try:
        # One provider covering consecutive minutes: mixing providers for the
        # same minute would double-count it, so the reader only ever returns a
        # single source's rows.
        store.connection.execute(
            "INSERT INTO minute_bars (thscode, timestamp, open, high, low, close, "
            "volume, turnover, source, ingested_at) VALUES "
            "('000426.SZ', TIMESTAMP '2026-10-12 09:30:00', 10.0, 10.1, 9.9, 10.0, "
            "5000, 50000.0, 'tencent', TIMESTAMP '2026-10-12 15:05:00'), "
            "('000426.SZ', TIMESTAMP '2026-10-12 09:31:00', 10.0, 10.2, 10.0, 10.1, "
            "6000, 60600.0, 'tencent', TIMESTAMP '2026-10-12 15:05:00')"
        )
    finally:
        store.connection.close()
    return db


def test_minute_bars_endpoint_returns_stored_evidence(tmp_path):
    db = _seed_db(tmp_path)
    client = _app(tmp_path, db)

    response = client.get(
        "/api/v1/market/minute-bars/000426.SZ",
        params={"trade_date": "2026-10-12"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["thscode"] == "000426.SZ"
    assert body["trade_date"] == "2026-10-12"
    assert body["count"] == 2
    assert body["bars"][0]["volume"] == 5000
    assert body["bars"][0]["source"] == "tencent"
    assert body["bars"][1]["volume"] == 6000


def test_minute_bars_endpoint_other_date_is_empty_not_error(tmp_path):
    db = _seed_db(tmp_path)
    client = _app(tmp_path, db)

    response = client.get(
        "/api/v1/market/minute-bars/000426.SZ",
        params={"trade_date": "2026-10-01"},
    )
    assert response.status_code == 200
    assert response.json()["count"] == 0
    assert response.json()["bars"] == []


def test_minute_bars_endpoint_without_table_returns_empty(tmp_path):
    db = tmp_path / "empty.duckdb"
    store = DuckDBStore(db)
    store.initialize()
    store.connection.execute("DROP TABLE minute_bars")
    store.connection.close()

    client = _app(tmp_path, db)
    response = client.get(
        "/api/v1/market/minute-bars/000426.SZ",
        params={"trade_date": "2026-10-12"},
    )
    assert response.status_code == 200
    assert response.json()["count"] == 0


def test_minute_bars_endpoint_requires_trade_date(tmp_path):
    db = _seed_db(tmp_path)
    client = _app(tmp_path, db)
    response = client.get("/api/v1/market/minute-bars/000426.SZ")
    assert response.status_code == 422
