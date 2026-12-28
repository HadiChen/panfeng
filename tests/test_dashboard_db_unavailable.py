"""Database unavailability must fail closed (503), never masquerade as empty data.

DuckDB writers (fetch_hithink / decision runs) hold an exclusive file lock.
A locked or otherwise unreadable database is an operational failure, distinct
from a legitimately empty result set and from an absent database file (which
the read-only dashboard intentionally treats as empty state).
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import duckdb
import pytest
from fastapi.testclient import TestClient

from panfeng.dashboard.account_api import AccountQueryService
from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.repository import ReadOnlyReportRepository
from tests.test_dashboard_account_api import _build_db

UNAVAILABLE_CODE = "database_unavailable"


@pytest.fixture
def locked_db(tmp_path: Path):
    """Hold a real exclusive DuckDB write lock from a child process."""
    db_path = _build_db(tmp_path)
    code = (
        "import duckdb,sys,time; "
        "c=duckdb.connect(sys.argv[1]); "
        "print('LOCKED', flush=True); "
        "time.sleep(60)"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", code, str(db_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        line = holder.stdout.readline().strip() if holder.stdout else ""
        assert line == "LOCKED", f"lock holder failed to start: {line!r}"
        yield db_path
    finally:
        holder.terminate()
        holder.wait(timeout=10)


def _client(tmp_path: Path, db_path: Path) -> TestClient:
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=db_path,
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    return TestClient(create_dashboard_app(config))


def test_locked_database_account_endpoints_fail_closed_503(tmp_path, locked_db):
    client = _client(tmp_path, locked_db)
    for path in (
        "/api/v2/account/summary",
        "/api/v2/account/transactions",
        "/api/v2/account/lots",
        "/api/v2/ops/source-status",
        "/api/v2/ops/metrics",
        "/api/v2/ops/runs",
    ):
        response = client.get(path)
        assert response.status_code == 503, (path, response.status_code, response.text)
        assert response.json()["error"]["code"] == UNAVAILABLE_CODE, path


def test_locked_database_market_review_and_v1_endpoints_fail_closed_503(
    tmp_path, locked_db
):
    client = _client(tmp_path, locked_db)
    for path in (
        "/api/v2/market/daily-bars/000426.SZ",
        "/api/v2/market/symbols",
        "/api/v2/reviews/mfe-mae",
        "/api/v1/reports",
    ):
        response = client.get(path)
        assert response.status_code == 503, (path, response.status_code, response.text)
        assert response.json()["error"]["code"] == UNAVAILABLE_CODE, path


def test_paper_round_artifact_endpoints_still_work_when_database_is_locked(
    tmp_path, locked_db
):
    """Paper round reads immutable artifacts, not DuckDB — no false 503."""
    from tests.test_dashboard_account_api import _write_paper, _paper_payload

    _write_paper(tmp_path, _paper_payload())
    client = _client(tmp_path, locked_db)
    response = client.get("/api/v2/account/paper-round")
    assert response.status_code == 200
    assert response.json()["date"] == "2026-10-30"


def test_missing_database_keeps_documented_empty_state(tmp_path):
    client = _client(tmp_path, tmp_path / "missing.duckdb")
    for path in (
        "/api/v2/account/summary",
        "/api/v2/account/transactions",
        "/api/v2/account/lots",
    ):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.json()["row_count"] == 0, path


class _FailingConnection:
    def execute(self, *args, **kwargs):
        raise duckdb.IOException("conflicting lock")

    def close(self):
        return None


def test_query_error_after_connection_open_fails_closed(tmp_path, monkeypatch):
    """A DuckDB failure during a query must not be converted into empty rows."""
    db_path = _build_db(tmp_path)
    service = AccountQueryService(db_path, v2_reports_root=tmp_path)
    try:
        monkeypatch.setattr(service, "_connection", _FailingConnection())
        with pytest.raises(Exception) as exc_info:
            service.summary()
        assert exc_info.type.__name__ == "DashboardDatabaseUnavailableError"
    finally:
        service.close()


def test_repository_query_error_fails_closed(tmp_path, monkeypatch):
    from datetime import date

    db_path = _build_db(tmp_path)
    repo = ReadOnlyReportRepository(db_path)
    try:
        monkeypatch.setattr(repo, "_connection", _FailingConnection())
        with pytest.raises(Exception) as exc_info:
            repo.read_minute_bars(thscode="000426.SZ", trade_date=date(2026, 10, 30))
        assert exc_info.type.__name__ == "DashboardDatabaseUnavailableError"
        with pytest.raises(Exception) as exc_info:
            repo.read_prior_close(thscode="000426.SZ", trade_date=date(2026, 10, 30))
        assert exc_info.type.__name__ == "DashboardDatabaseUnavailableError"
    finally:
        repo.close()
