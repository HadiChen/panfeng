"""Batch 62.1 / 63.1 / 64.2: read-only lifecycle dashboard endpoints."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import yaml

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.lifecycle_api import PaperCalendarService


def _project(tmp_path: Path) -> DashboardConfig:
    configs = tmp_path / "configs"
    configs.mkdir()
    (configs / "watchlist.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 2,
                "change_log": [
                    {
                        "version": 2,
                        "as_of": "2026-12-28",
                        "rule_snapshot": "pool-screener.json",
                        "entries_in": ["600809.SH"],
                        "entries_out": ["000538.SZ"],
                        "entries_held_locked": ["601919.SH"],
                    }
                ],
                "indices": ["000001.SH"],
                "881133.TI": [
                    {
                        "symbol": "600887.SH",
                        "added_on": "2026-12-14",
                        "reason": "规则入选",
                        "sector": "881133.TI",
                    }
                ],
                "881148.TI": [{"symbol": "601919.SH", "sector": "881148.TI"}],
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    (configs / "automation.yaml").write_text(
        yaml.safe_dump(
            {
                "sector_by_symbol": {
                    "600887.SH": "881133.TI",
                    "601919.SH": "881148.TI",
                },
                "industry_by_symbol": {"600887.SH": "consumer"},
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    return DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "panfeng.duckdb",
        daily_reports_root=tmp_path / "data" / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )


def _paper_round(path: Path, equity: str, fills: int, violations: list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "settlement": {
                    "account_id": "paper-account-001",
                    "total_equity": equity,
                    "fills": fills,
                },
                "pnl": {"realized_pnl": "0.00"},
                "reconciliation": {"violations": violations},
            }
        ),
        encoding="utf-8",
    )


def test_pool_current_versions_and_unavailable_diff(tmp_path: Path) -> None:
    config = _project(tmp_path)
    client = TestClient(create_dashboard_app(config))
    current = client.get("/api/v2/pool/current")
    assert current.status_code == 200
    body = current.json()
    assert body["version"] == 2
    assert body["entries"][0]["symbol"] == "600887.SH"
    assert body["entries"][0]["sector"] == "881133.TI"
    assert body["unlabelled_symbols"] == ["601919.SH"]
    assert body["config_inconsistent"] is False
    versions = client.get("/api/v2/pool/versions")
    assert versions.status_code == 200
    assert versions.json()["versions"][0]["entries_held_locked"] == ["601919.SH"]
    diff = client.get("/api/v2/pool/diff")
    assert diff.status_code == 200
    assert diff.json()["status"] == "unavailable"
    assert diff.json()["entries_in"] == []


def test_pool_diff_reads_evidence_artifact(tmp_path: Path) -> None:
    config = _project(tmp_path)
    evidence = (
        tmp_path / "docs" / "v2" / "implementation-plan" / "evidence" / "batch-61-64"
    )
    evidence.mkdir(parents=True)
    (evidence / "pool-rotation-diff-2026-12-28.json").write_text(
        json.dumps(
            {
                "as_of": "2026-12-28",
                "rules": {"per_sector": 4},
                "entries_in": [{"symbol": "600809.SH", "sector": "881273.TI"}],
                "entries_out": [{"symbol": "000538.SZ", "reason": "排名未进前4"}],
                "entries_kept": [],
                "entries_held_locked": [
                    {
                        "symbol": "601919.SH",
                        "sector": "881148.TI",
                        "reason": "排名未进前4",
                    }
                ],
                "new_industry_unlabelled": ["600809.SH"],
            }
        ),
        encoding="utf-8",
    )
    client = TestClient(create_dashboard_app(config))
    diff = client.get("/api/v2/pool/diff").json()
    assert diff["status"] == "available"
    assert diff["as_of"] == "2026-12-28"
    assert diff["entries_held_locked"][0]["symbol"] == "601919.SH"
    assert diff["applied"] is True
    assert diff["applied_version"] == 2
    assert diff["apply_command"] is None


def test_pool_diff_pending_rotation_exposes_apply_command(tmp_path: Path) -> None:
    config = _project(tmp_path)
    evidence = (
        tmp_path / "docs" / "v2" / "implementation-plan" / "evidence" / "batch-61-64"
    )
    evidence.mkdir(parents=True)
    screener = (
        "docs/v2/implementation-plan/evidence/batch-61-64/pool-screener-2027-01-02.json"
    )
    (evidence / "pool-rotation-diff-2027-01-02.json").write_text(
        json.dumps(
            {
                "as_of": "2027-01-02",
                "screener": screener,
                "rules": {"per_sector": 4},
                "entries_in": [{"symbol": "600519.SH", "sector": "881273.TI"}],
                "entries_out": [],
                "entries_kept": [],
                "entries_held_locked": [],
                "new_industry_unlabelled": [],
            }
        ),
        encoding="utf-8",
    )
    client = TestClient(create_dashboard_app(config))
    diff = client.get("/api/v2/pool/diff").json()
    assert diff["applied"] is False
    assert diff["applied_version"] is None
    assert diff["apply_command"] == (
        "python -m tools.pool_rotation"
        f" --screener {screener}"
        " --watchlist configs/watchlist.yaml"
        " --automation configs/automation.yaml"
        f" --rule-snapshot {screener}"
        " --apply --confirm"
    )


def test_pool_diff_same_day_rerun_with_new_screener_is_not_applied(
    tmp_path: Path,
) -> None:
    config = _project(tmp_path)
    evidence = (
        tmp_path / "docs" / "v2" / "implementation-plan" / "evidence" / "batch-61-64"
    )
    evidence.mkdir(parents=True)
    (evidence / "pool-rotation-diff-2026-12-28.json").write_text(
        json.dumps(
            {
                "as_of": "2026-12-28",
                "screener": "pool-screener-2026-12-28-rerun.json",
                "entries_in": [],
                "entries_out": [],
                "entries_kept": [],
                "entries_held_locked": [],
                "new_industry_unlabelled": [],
            }
        ),
        encoding="utf-8",
    )
    client = TestClient(create_dashboard_app(config))
    diff = client.get("/api/v2/pool/diff").json()
    assert diff["applied"] is False
    assert "pool-screener-2026-12-28-rerun.json" in diff["apply_command"]


def test_pnl_calendar_gap_and_daily_delta(tmp_path: Path) -> None:
    config = _project(tmp_path)
    v2 = tmp_path / "data" / "reports" / "v2"
    _paper_round(v2 / "2026-12-24-paper" / "paper_round.json", "101495.617", 4, [])
    _paper_round(v2 / "2026-12-25-paper" / "paper_round.json", "101804.617", 0, ["v1"])
    _paper_round(v2 / "2026-12-28-paper" / "paper_round.json", "102697.617", 0, [])
    calendar = PaperCalendarService(
        tmp_path,
        trading_day_set=frozenset(
            {
                date(2026, 12, 23),
                date(2026, 12, 24),
                date(2026, 12, 25),
                date(2026, 12, 28),
            }
        ),
    )
    client = TestClient(create_dashboard_app(config, calendar_service=calendar))
    body = client.get("/api/v2/account/pnl-calendar?month=2026-12").json()
    assert body["account_id"] == "paper-account-001"
    assert body["gap_days"] == 1
    assert body["days"][0]["date"] == "2026-12-24"
    assert body["days"][0]["gap"] is True and body["days"][0]["pnl"] is None
    assert body["days"][0]["fills"] == 4
    assert abs(body["days"][1]["pnl"] - 309.0) < 1e-6
    assert body["days"][1]["violations"] == ["v1"]
    assert abs(body["days"][2]["pnl"] - 893.0) < 1e-6
    assert abs(body["month_total"] - 1202.0) < 1e-6
    assert client.get("/api/v2/account/pnl-calendar?month=202612").status_code == 422


def test_pnl_calendar_fills_unsettled_and_non_trading_days(tmp_path: Path) -> None:
    config = _project(tmp_path)
    v2 = tmp_path / "data" / "reports" / "v2"
    unsettled_dir = v2 / "2026-12-23-paper"
    unsettled_dir.mkdir(parents=True)
    (unsettled_dir / "paper_round.json").write_text(
        json.dumps(
            {"settlement": None, "pnl": None, "reconciliation": {"violations": []}}
        ),
        encoding="utf-8",
    )
    day24_dir = v2 / "2026-12-24-paper"
    day24_dir.mkdir(parents=True)
    (day24_dir / "paper_round.json").write_text(
        json.dumps(
            {
                "settlement": {
                    "account_id": "paper-account-001",
                    "total_equity": "101495.617",
                    "fills": 1,
                },
                "pnl": {"realized_pnl": "100.00"},
                "fill_batches": [
                    {
                        "trade_date": "2026-12-24",
                        "fills": [
                            {
                                "symbol": "600018.SH",
                                "side": "buy",
                                "quantity": 2800,
                                "price": "5.89589",
                                "fee": "5",
                                "fill_basis": "close",
                                "executed_at": "2026-12-24T14:57:00+08:00",
                            }
                        ],
                    }
                ],
                "reconciliation": {"violations": []},
            }
        ),
        encoding="utf-8",
    )
    (day24_dir / "paper_round.md").write_text("# 2026-12-24\n", encoding="utf-8")
    day25_dir = v2 / "2026-12-25-paper"
    day25_dir.mkdir(parents=True)
    (day25_dir / "paper_round.json").write_text(
        json.dumps(
            {
                "settlement": {
                    "account_id": "paper-account-001",
                    "total_equity": "101804.617",
                    "fills": 0,
                },
                "pnl": {"realized_pnl": "150.00"},
                "fill_batches": [],
                "reconciliation": {"violations": []},
            }
        ),
        encoding="utf-8",
    )
    calendar = PaperCalendarService(
        tmp_path,
        trading_day_set=frozenset(
            {date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 25)}
        ),
    )
    client = TestClient(create_dashboard_app(config, calendar_service=calendar))
    body = client.get("/api/v2/account/pnl-calendar?month=2026-12").json()
    assert "2026-12-26" in body["non_trading_days"]
    assert "2026-12-24" not in body["non_trading_days"]
    by_date = {row["date"]: row for row in body["days"]}
    assert by_date["2026-12-23"]["gap"] is True
    assert by_date["2026-12-23"]["has_snapshot"] is False
    assert by_date["2026-12-24"]["fees"] == 5.0
    assert by_date["2026-12-24"]["fill_items"][0]["fill_basis"] == "close"
    assert (
        by_date["2026-12-24"]["markdown_artifact"]
        == "data/reports/v2/2026-12-24-paper/paper_round.md"
    )
    assert abs(by_date["2026-12-25"]["daily_realized_pnl"] - 50.0) < 1e-6
    assert abs(by_date["2026-12-25"]["daily_unrealized_pnl"] - 259.0) < 1e-6


def test_pool_current_supports_legacy_bare_strings_and_ignores_non_date_diff(
    tmp_path: Path,
) -> None:
    config = _project(tmp_path)
    (tmp_path / "configs" / "watchlist.yaml").write_text(
        yaml.safe_dump(
            {
                "indices": ["000001.SH"],
                "etfs": ["159652.SZ"],
                "sector_indices": ["881133.TI"],
                "consumer_staples": ["600887.SH"],
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    (tmp_path / "configs" / "automation.yaml").write_text(
        yaml.safe_dump(
            {
                "sector_by_symbol": {"600887.SH": "881133.TI"},
                "industry_by_symbol": {"600887.SH": "consumer"},
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    bad_diff = (
        tmp_path
        / "data"
        / "reports"
        / "factors"
        / "scratch"
        / "pool-rotation-diff.json"
    )
    bad_diff.parent.mkdir(parents=True)
    bad_diff.write_text(json.dumps({"as_of": "2099-01-01"}), encoding="utf-8")
    client = TestClient(create_dashboard_app(config))
    current = client.get("/api/v2/pool/current").json()
    assert current["groups"] == {"consumer_staples": ["600887.SH"]}
    assert current["entries"][0]["symbol"] == "600887.SH"
    assert current["config_inconsistent"] is False
    assert client.get("/api/v2/pool/diff").json()["status"] == "unavailable"


def test_today_runs_and_get_only(tmp_path: Path) -> None:
    config = _project(tmp_path)
    run_dir = (
        tmp_path
        / "data"
        / "reports"
        / "v2"
        / "2026-12-28-preopen-20261228T012845000000Z"
    )
    run_dir.mkdir(parents=True)
    (run_dir / "report.json").write_text(
        json.dumps(
            {
                "status": "ready",
                "payload": {
                    "run_id": run_dir.name,
                    "mode": "preopen",
                    "execution_plans": [
                        {"symbol": "600887.SH", "plan": {"action_type": "open"}},
                        {"symbol": "600519.SH", "plan": {"action_type": "no_action"}},
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    noact_dir = (
        tmp_path / "data" / "reports" / "v2" / "2026-12-28-close-20261228T073729000000Z"
    )
    noact_dir.mkdir(parents=True)
    (noact_dir / "report.json").write_text(
        json.dumps(
            {
                "status": "ready",
                "payload": {
                    "run_id": noact_dir.name,
                    "mode": "close",
                    "execution_plans": [
                        {"symbol": "600887.SH", "plan": {"action_type": "no_action"}}
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    stale_dir = (
        tmp_path
        / "data"
        / "reports"
        / "v2"
        / "2026-12-27-preopen-20261227T012845000000Z"
    )
    stale_dir.mkdir(parents=True)
    (stale_dir / "report.json").write_text(
        json.dumps({"status": "ready", "payload": {"mode": "preopen"}}),
        encoding="utf-8",
    )
    _paper_round(
        tmp_path / "data" / "reports" / "v2" / "2026-12-28-paper" / "paper_round.json",
        "102697.617",
        0,
        [],
    )
    client = TestClient(create_dashboard_app(config))
    runs = client.get("/api/v2/ops/today-runs?date=2026-12-28").json()
    assert len(runs["runs"]) == 3
    by_kind = {row["kind"]: row for row in runs["runs"]}
    assert by_kind["preopen"]["status"] == "ready"
    assert by_kind["preopen"]["final_actions"] == 1
    assert by_kind["close"]["final_actions"] == 0
    assert by_kind["paper_round"]["fills"] == 0
    for method in ("post", "put", "patch", "delete"):
        response = getattr(client, method)("/api/v2/pool/current")
        assert response.status_code == 405
