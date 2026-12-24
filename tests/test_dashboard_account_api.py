"""批次 58：账户/运维组只读端点（summary/transactions/lots/paper-round/source-status/metrics/runs）。

夹具按真实库表与 paper_round 工件形状构造，期望值由测试内独立参考实现复算。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import duckdb
from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig

PAPER_DATE = "2026-10-30"


def _build_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "account.duckdb"
    con = duckdb.connect(str(db_path))

    con.execute(
        """
        CREATE TABLE holding_accounts (
            account_id VARCHAR, starting_cash DECIMAL(18,6),
            cash_available DECIMAL(18,6), cash_reserved DECIMAL(18,6),
            total_equity DECIMAL(18,6), risk_budget DECIMAL(18,6),
            used_risk_budget DECIMAL(18,6), snapshot_at TIMESTAMP WITH TIME ZONE,
            version BIGINT, reconciliation_status VARCHAR, content_hash VARCHAR,
            peak_equity DECIMAL(18,6), total_risk_budget DECIMAL(18,6)
        )
        """
    )
    con.execute(
        """
        INSERT INTO holding_accounts VALUES
            ('paper-account-001', 100000, 100000, 10000, 100000, 1000, 0,
             '2026-10-30T15:05:00+08', 2, 'reconciled', 'sha256:a', 100000, 3000),
            ('real-ths-account-001', 500000, 500000, 0, 500000, 0, 0,
             '2026-10-30T15:05:00+08', 1, 'ledger-only', 'sha256:b', 500000, 0)
        """
    )

    con.execute(
        """
        CREATE TABLE portfolio_transactions (
            transaction_id VARCHAR, symbol VARCHAR, side VARCHAR,
            quantity BIGINT, price DECIMAL(18,6), executed_at TIMESTAMP WITH TIME ZONE,
            role VARCHAR, strategy_id VARCHAR, reconciliation_source VARCHAR,
            account_id VARCHAR, holding_horizon VARCHAR, source_action_id VARCHAR,
            content_hash VARCHAR, created_at TIMESTAMP WITH TIME ZONE,
            fee DECIMAL(18,6)
        )
        """
    )
    con.execute(
        """
        INSERT INTO portfolio_transactions VALUES
            ('tx-4', '000426.SZ', 'sell', 100, 10.5, '2026-10-30T09:35:00+08',
             'position_close', 's1', 'paper_round', 'paper-account-001', 'swing',
             'act-4', 'sha256:4', NULL, 5.25),
            ('tx-3', '000426.SZ', 'buy', 100, 10.0, '2026-10-29T09:35:00+08',
             'position_open', 's1', 'paper_round', 'paper-account-001', 'swing',
             'act-3', 'sha256:3', NULL, 2.60),
            ('tx-2', '600460.SH', 'sell', 200, 20.5, '2026-10-28T14:55:00+08',
             'position_close', 's2', 'paper_round', 'paper-account-001', 'swing',
             'act-2', 'sha256:2', NULL, 10.25),
            ('tx-1', '600460.SH', 'buy', 200, 20.0, '2026-10-27T09:35:00+08',
             'position_open', 's2', 'paper_round', 'paper-account-001', 'swing',
             'act-1', 'sha256:1', NULL, 4.00)
        """
    )

    con.execute(
        """
        CREATE TABLE position_lots (
            lot_id VARCHAR, account_id VARCHAR, symbol VARCHAR,
            transaction_id VARCHAR, opened_at TIMESTAMP WITH TIME ZONE,
            opened_quantity BIGINT, remaining_quantity BIGINT,
            cost_basis DECIMAL(18,6), available_on DATE, sellability VARCHAR,
            role VARCHAR, holding_horizon VARCHAR, strategy_id VARCHAR,
            source_action_id VARCHAR, reconciliation_source VARCHAR,
            status VARCHAR, snapshot_at TIMESTAMP WITH TIME ZONE
        )
        """
    )
    con.execute(
        """
        INSERT INTO position_lots VALUES
            ('lot-1', 'paper-account-001', '600460.SH', 'tx-1',
             '2026-10-27T09:35:00+08', 200, 0, 20.0, '2026-10-28', 'sellable',
             'position_open', 'swing', 's2', 'act-1', 'paper_round', 'closed', NULL),
            ('lot-2', 'paper-account-001', '000426.SZ', 'tx-3',
             '2026-10-29T09:35:00+08', 100, 0, 10.0, '2026-10-30', 'sellable',
             'position_open', 'swing', 's1', 'act-3', 'paper_round', 'closed', NULL)
        """
    )

    con.execute(
        """
        CREATE TABLE source_status (
            thscode VARCHAR, data_kind VARCHAR, source VARCHAR, status VARCHAR,
            checked_at TIMESTAMP, last_success_at TIMESTAMP, provider VARCHAR,
            requested_adjust VARCHAR, effective_adjust VARCHAR,
            error_message VARCHAR, data_date DATE, content_hash VARCHAR
        )
        """
    )
    con.execute(
        """
        CREATE TABLE source_status_history (
            observation_id VARCHAR, thscode VARCHAR, data_kind VARCHAR,
            source VARCHAR, status VARCHAR, checked_at TIMESTAMP,
            last_success_at TIMESTAMP, provider VARCHAR, requested_adjust VARCHAR,
            effective_adjust VARCHAR, error_message VARCHAR, data_date DATE,
            content_hash VARCHAR, created_at TIMESTAMP
        )
        """
    )
    current = [
        (
            "000426.SZ",
            "daily",
            "hithink",
            "ok",
            "2026-10-30 15:10:00",
            "2026-10-30 15:09:00",
        ),
        (
            "600460.SH",
            "daily",
            "hithink",
            "stale",
            "2026-10-30 15:10:00",
            "2026-10-28 15:09:00",
        ),
    ]
    for thscode, kind, source, status, checked, last_ok in current:
        con.execute(
            "INSERT INTO source_status VALUES (?,?,?,?,?,?,NULL,NULL,NULL,NULL,NULL,NULL)",
            [thscode, kind, source, status, checked, last_ok],
        )
    history = [
        ("obs-1", "000426.SZ", "daily", "hithink", "ok", "2026-10-29 15:10:00"),
        ("obs-2", "000426.SZ", "daily", "hithink", "ok", "2026-10-30 15:10:00"),
        ("obs-3", "600460.SH", "daily", "hithink", "stale", "2026-10-30 15:10:00"),
        ("obs-4", "600460.SH", "daily", "hithink", "ok", "2026-10-27 15:10:00"),
    ]
    for obs_id, thscode, kind, source, status, checked in history:
        con.execute(
            "INSERT INTO source_status_history VALUES "
            "(?,?,?,?,?,?,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)",
            [obs_id, thscode, kind, source, status, checked],
        )

    con.execute(
        """
        CREATE TABLE operations_metrics (
            trade_date VARCHAR, session VARCHAR, metric_key VARCHAR,
            metric_value DOUBLE, detail_json JSON, run_id VARCHAR,
            created_at TIMESTAMP WITH TIME ZONE
        )
        """
    )
    con.execute(
        """
        INSERT INTO operations_metrics VALUES
            ('2026-10-30', 'close', 'pipeline_stage_seconds.fetch', 12.5,
             '{"n": 3}', 'run-1', NULL),
            ('2026-10-30', 'close', 'artifacts_written', 24.0, '[]', 'run-1', NULL),
            ('2026-10-29', 'close', 'artifacts_written', 22.0, '[]', 'run-0', NULL)
        """
    )

    con.execute(
        """
        CREATE TABLE report_runs (
            report_id VARCHAR, trade_date DATE, session VARCHAR,
            generated_at TIMESTAMP, decision_status VARCHAR,
            schema_version INTEGER, input_digest VARCHAR, snapshot_path VARCHAR,
            json_path VARCHAR, markdown_path VARCHAR
        )
        """
    )
    con.execute(
        """
        INSERT INTO report_runs VALUES
            ('2026-10-30-close-1', '2026-10-30', 'close', '2026-10-30 17:30:00',
             'ready', 2, 'sha256:x', 'snap.md', 'report.json', 'report.md'),
            ('2026-10-30-intraday-1', '2026-10-30', 'intraday',
             '2026-10-30 10:30:00', 'partial', 2, 'sha256:y', 'snap.md',
             'report.json', 'report.md')
        """
    )
    con.close()
    return db_path


def _paper_payload() -> dict:
    return {
        "schema_version": 1,
        "research_only": True,
        "trade_date": PAPER_DATE,
        "session_clock": "close",
        "fill_batches": [],
        "order_batches": [{"order_id": "o-1", "status": "refused"}],
        "pnl": None,
        "settlement": None,
        "reconciliation": {
            "consistent": True,
            "counts": {"executed": 0, "refused": 1},
            "executed": [],
            "refused": ["o-1"],
            "replayed": [],
            "violations": [],
        },
        "state_mismatches": [],
        "warnings": [],
    }


def _write_paper(tmp_path: Path, payload: dict, date: str = PAPER_DATE) -> Path:
    root = tmp_path / "data" / "reports" / "v2"
    path = root / f"{date}-paper" / "paper_round.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _client(tmp_path: Path, *, db_path: Path | None = None) -> TestClient:
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=db_path or tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    return TestClient(create_dashboard_app(config))


# --------------------------------------------------------------------------- #
# 正常路径
# --------------------------------------------------------------------------- #


def test_account_summary_returns_all_accounts(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/account/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["row_count"] == 2
    ids = {row["account_id"] for row in body["accounts"]}
    assert ids == {"paper-account-001", "real-ths-account-001"}
    paper = next(r for r in body["accounts"] if r["account_id"] == "paper-account-001")
    assert paper["starting_cash"] == 100000
    assert paper["risk_budget"] == 1000
    assert paper["total_risk_budget"] == 3000
    assert paper["peak_equity"] == 100000
    assert paper["reconciliation_status"] == "reconciled"


def test_account_transactions_ordered_desc_with_truncation(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/account/transactions", params={"limit": 2})
    assert response.status_code == 200
    body = response.json()
    assert body["row_count"] == 2
    assert body["truncated"] is True
    # 独立复算：4 行按 executed_at 倒序取前 2
    assert [row["transaction_id"] for row in body["transactions"]] == [
        "tx-4",
        "tx-3",
    ]
    assert body["transactions"][0]["price"] == 10.5
    assert body["transactions"][0]["fee"] == 5.25


def test_account_lots_returns_rows(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/account/lots")
    assert response.status_code == 200
    body = response.json()
    assert body["row_count"] == 2
    assert {row["lot_id"] for row in body["lots"]} == {"lot-1", "lot-2"}
    lot = next(row for row in body["lots"] if row["lot_id"] == "lot-1")
    assert lot["cost_basis"] == 20.0
    assert lot["status"] == "closed"


def test_paper_round_returns_latest_with_available_dates(tmp_path):
    _write_paper(tmp_path, _paper_payload(), date="2026-10-29")
    path = _write_paper(tmp_path, _paper_payload())
    client = _client(tmp_path, db_path=tmp_path / "missing.duckdb")

    before = path.read_bytes()
    response = client.get("/api/v2/account/paper-round")
    assert response.status_code == 200
    body = response.json()

    assert body["date"] == PAPER_DATE
    assert body["artifact"]["session_clock"] == "close"
    assert body["artifact"]["reconciliation"]["counts"] == {
        "executed": 0,
        "refused": 1,
    }
    assert body["available_dates"] == ["2026-10-29", PAPER_DATE]
    assert path.read_bytes() == before


def test_paper_round_by_explicit_date(tmp_path):
    _write_paper(tmp_path, _paper_payload(), date="2026-10-29")
    _write_paper(tmp_path, _paper_payload())
    client = _client(tmp_path, db_path=tmp_path / "missing.duckdb")

    response = client.get("/api/v2/account/paper-round", params={"date": "2026-10-29"})
    assert response.status_code == 200
    assert response.json()["date"] == "2026-10-29"


def test_source_status_returns_current_and_daily_history(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/ops/source-status", params={"window_days": 7})
    assert response.status_code == 200
    body = response.json()

    assert body["window_days"] == 7
    assert body["current_row_count"] == 2
    # 独立复算 history_daily：窗口内按日聚合 status 计数
    expected = {
        "2026-10-27": {"ok": 1},
        "2026-10-29": {"ok": 1},
        "2026-10-30": {"ok": 1, "stale": 1},
    }
    actual = {
        row["date"]: {g["status"]: g["count"] for g in row["by_status"]}
        for row in body["history_daily"]
    }
    assert actual == expected


def test_ops_metrics_default_latest_date_and_parse_detail(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/ops/metrics")
    assert response.status_code == 200
    body = response.json()
    assert body["trade_date"] == "2026-10-30"
    assert body["row_count"] == 2
    keys = {row["metric_key"] for row in body["metrics"]}
    assert keys == {"pipeline_stage_seconds.fetch", "artifacts_written"}
    fetch = next(
        r for r in body["metrics"] if r["metric_key"] == "pipeline_stage_seconds.fetch"
    )
    assert fetch["detail"] == {"n": 3}


def test_ops_runs_reuses_report_index(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    response = client.get("/api/v2/ops/runs", params={"limit": 1})
    assert response.status_code == 200
    body = response.json()
    assert body["row_count"] == 1
    assert body["truncated"] is True
    assert body["runs"][0]["report_id"] == "2026-10-30-close-1"
    assert body["runs"][0]["decision_status"] == "ready"
    assert body["runs"][0]["session"] == "close"


# --------------------------------------------------------------------------- #
# fail-closed 对抗
# --------------------------------------------------------------------------- #


def test_account_limit_is_bounded(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    for path in ("/api/v2/account/transactions", "/api/v2/account/lots"):
        for params in ({"limit": 0}, {"limit": 501}, {"limit": "abc"}, {"limit": True}):
            response = client.get(path, params=params)
            assert response.status_code == 422, (path, params)


def test_source_status_window_is_bounded(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    for params in ({"window_days": 0}, {"window_days": 91}, {"window_days": "x"}):
        response = client.get("/api/v2/ops/source-status", params=params)
        assert response.status_code == 422, params


def test_paper_round_date_is_validated_and_missing_is_404(tmp_path):
    client = _client(tmp_path, db_path=tmp_path / "missing.duckdb")

    for bad in ("2026/10/30", "2026-10-30T00:00:00", "../../2026-10-30"):
        response = client.get("/api/v2/account/paper-round", params={"date": bad})
        assert response.status_code == 422, bad

    response = client.get("/api/v2/account/paper-round", params={"date": "2020-01-01"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "artifact_missing"


def test_paper_round_rejects_non_research_artifact(tmp_path):
    payload = _paper_payload()
    payload["research_only"] = False
    _write_paper(tmp_path, payload)
    client = _client(tmp_path, db_path=tmp_path / "missing.duckdb")

    response = client.get("/api/v2/account/paper-round")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "artifact_invalid"


def test_paper_round_rejects_tampered_sidecar(tmp_path):
    path = _write_paper(tmp_path, _paper_payload())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sidecar = path.with_suffix(".json.sha256")
    sidecar.write_text(digest[::-1] + "\n", encoding="utf-8")
    client = _client(tmp_path, db_path=tmp_path / "missing.duckdb")

    response = client.get("/api/v2/account/paper-round")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "artifact_invalid"


def test_paper_round_rejects_malformed_json_and_nan(tmp_path):
    root = tmp_path / "data" / "reports" / "v2"
    bad = root / "2026-10-01-paper" / "paper_round.json"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("{not json", encoding="utf-8")
    nan = root / "2026-10-02-paper" / "paper_round.json"
    nan.parent.mkdir(parents=True, exist_ok=True)
    nan.write_text('{"value": NaN, "research_only": true}', encoding="utf-8")
    client = _client(tmp_path, db_path=tmp_path / "missing.duckdb")

    for date in ("2026-10-01", "2026-10-02"):
        response = client.get("/api/v2/account/paper-round", params={"date": date})
        assert response.status_code == 422, date
        assert response.json()["error"]["code"] == "artifact_invalid"


def test_account_endpoints_are_get_only(tmp_path):
    db_path = _build_db(tmp_path)
    client = _client(tmp_path, db_path=db_path)

    for path in (
        "/api/v2/account/summary",
        "/api/v2/account/transactions",
        "/api/v2/account/lots",
        "/api/v2/account/paper-round",
        "/api/v2/ops/source-status",
        "/api/v2/ops/metrics",
        "/api/v2/ops/runs",
    ):
        for method in ("post", "put", "patch", "delete"):
            response = getattr(client, method)(path)
            assert response.status_code == 405, (path, method)


def test_account_query_service_is_thread_safe(tmp_path):
    """共享 DuckDB 连接不可跨线程并发 execute/fetchall。

    并发请求 /paper 会同时打 summary/lots/transactions；修复前会出现
    空行或串行结果（实测混入别的查询行导致 pydantic 校验失败）。
    """
    from concurrent.futures import ThreadPoolExecutor

    from panfeng.dashboard.account_api import AccountQueryService

    service = AccountQueryService(_build_db(tmp_path), v2_reports_root=tmp_path)
    try:

        def call(kind: str):
            if kind == "summary":
                return service.summary().model_dump()
            if kind == "lots":
                return service.lots(limit=100).model_dump()
            return service.transactions(limit=100).model_dump()

        expected = {kind: call(kind) for kind in ("summary", "lots", "transactions")}
        kinds = ["summary", "lots", "transactions"] * 80
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda kind: (kind, call(kind)), kinds))
        assert all(payload == expected[kind] for kind, payload in results)
    finally:
        service.close()
