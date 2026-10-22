from __future__ import annotations

from datetime import date, datetime, timezone

import json
from pathlib import Path

from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.decision_api import (
    DecisionBundleStore,
    DecisionProjectionService,
)
from panfeng.reports.decision_bundle import build_decision_bundle

REPORT_ID = "2026-09-15-intraday-20260915T043656488840Z"
RAW_PATH = "/Users/someone/secret/raw/hithink/index.history/deadbeef.json"

AVAILABLE_GATE = {
    "gate_id": "v2-point-in-time-source:2026-09-15:intraday",
    "status": "available",
    "reason": "point-in-time source observations and facts are available",
    "reason_codes": [],
    "data_date": "2026-09-15",
    "last_success_at": "2026-09-15T03:25:49.762919+00:00",
    "source_identity": ["hithink:hithink-finance:forward"],
    "evidence_refs": ["fact:000001.SH:hithink:daily_history:2026-09-14:none"],
    "error_refs": [],
    "adjustment_mode": None,
}

CONFLICT_GATE = {
    **AVAILABLE_GATE,
    "gate_id": "v2-point-in-time-source:2026-09-14:intraday",
    "status": "conflict",
    "reason": "point-in-time source status is conflict",
    "reason_codes": ["source_fact_identity_conflict", "source_gate_conflict"],
    "error_refs": ["source-error:000001.SH:hithink:2026-09-14T01:47:34+00:00"],
}

FACT = {
    "fact_key": "000001.SH:hithink:daily_history:2026-09-14:none",
    "thscode": "000001.SH",
    "source": "hithink",
    "data_kind": "daily_history",
    "data_date": "2026-09-14",
    "checked_at": "2026-09-15T03:25:11.531839+00:00",
    "requested_at": "2026-09-15T01:45:29.207643+00:00",
    "effective_adjust": "none",
    "requested_adjust": "none",
    "reason_codes": [],
    "close": 3885.33,
    # 下面两项绝不能出现在只读 API 响应里
    "raw_path": RAW_PATH,
    "raw_content_hash": "sha256:be9f09ab89356b336d3b2e15cd51a82b71d932",
    "raw_metadata": {
        "source": "hithink",
        "endpoint": "index.history",
        "request_key": "history:000001.SH:2026-09-09:2026-09-15",
    },
}


def _payload(
    *, gates: dict[str, object], items: list[object], status: str = "ready"
) -> dict[str, object]:
    return {
        "data_integrity": {
            "status": status,
            "reason_codes": [],
            "source_gates": gates,
            "facts": {"items": items},
        },
        "market_state": {"regime": "risk_on"},
        "sector_state": {"stage": "rotation"},
        "strategy_candidates": [],
        "position_actions": [],
        "execution_plan": {"action_type": "no_action", "executable": False},
        "t1_plan": {"buy_day": "tomorrow"},
        "review_hooks": {"horizon": 3},
        "canonical_objects": [],
        "source_dates": {"daily": "2026-09-15"},
        "evidence_refs": [],
        "transition_history": [],
        "account_constraints": {"cash_available": 100000},
    }


def _write(root: Path, report_id: str, payload: dict[str, object]) -> None:
    report_dir = root / report_id
    report_dir.mkdir(parents=True, exist_ok=True)
    bundle = build_decision_bundle(
        report_id=report_id,
        input_manifest_hash=f"sha256:{report_id}",
        status="ready",
        payload=payload,
    )
    (report_dir / "report.json").write_text(
        json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )


def _service(
    tmp_path: Path,
    *,
    gates: dict[str, object],
    items: list[object],
    status: str = "ready",
) -> DecisionProjectionService:
    root = tmp_path / "v2"
    _write(root, REPORT_ID, _payload(gates=gates, items=items, status=status))
    return DecisionProjectionService(DecisionBundleStore(root))


def test_data_quality_projects_v2_gates(tmp_path):
    """v1 的 `/reports/{id}/data-quality` 没有 v2 对应物；DataQualityPage 只能吃 v1。

    v2 的 source_gates 形状与 v1 完全不同（无 allowed / observations），
    这里把它们投影成稳定的只读行。
    """
    service = _service(
        tmp_path,
        gates={"v2-point-in-time-source:2026-09-15:intraday": AVAILABLE_GATE},
        items=[FACT],
    )

    quality = service.data_quality(REPORT_ID)

    assert quality.report_id == REPORT_ID
    assert quality.status == "ready"
    assert len(quality.rows) == 1
    row = quality.rows[0]
    assert row.gate_key == "v2-point-in-time-source:2026-09-15:intraday"
    assert row.status == "available"
    assert row.allowed is True
    assert row.data_date == date(2026, 9, 15)
    assert row.last_success_at == datetime(
        2026, 9, 15, 3, 25, 49, 762919, tzinfo=timezone.utc
    )
    assert row.source_identity == ["hithink:hithink-finance:forward"]
    assert row.evidence_count == 1
    assert row.error_count == 0


def test_data_quality_allowed_follows_the_production_blocking_rule(tmp_path):
    """`allowed` 不是猜的：`v2_pipeline.py:674` 规定闸门非 available 即 BLOCKED。"""
    service = _service(
        tmp_path,
        gates={"v2-point-in-time-source:2026-09-14:intraday": CONFLICT_GATE},
        items=[],
    )

    row = service.data_quality(REPORT_ID).rows[0]

    assert row.status == "conflict"
    assert row.allowed is False
    assert row.reason_codes == ["source_fact_identity_conflict", "source_gate_conflict"]
    assert row.error_count == 1


def test_data_quality_unknown_status_is_not_allowed(tmp_path):
    """认不出的状态一律按不放行处理，fail-closed。"""
    service = _service(
        tmp_path,
        gates={"gate": {**AVAILABLE_GATE, "status": "something_new"}},
        items=[],
    )

    assert service.data_quality(REPORT_ID).rows[0].allowed is False


def test_data_quality_observations_come_from_facts_without_raw_paths(tmp_path):
    """facts 里有 `raw_path`（绝对路径）和 `raw_content_hash`，只读 API 不能吐出去。"""
    service = _service(
        tmp_path,
        gates={"v2-point-in-time-source:2026-09-15:intraday": AVAILABLE_GATE},
        items=[FACT],
    )

    quality = service.data_quality(REPORT_ID)
    observation = quality.observations[0]

    assert observation.source == "hithink"
    assert observation.thscode == "000001.SH"
    assert observation.data_date == date(2026, 9, 14)
    assert observation.adjustment == "none"
    assert observation.fact_key == "000001.SH:hithink:daily_history:2026-09-14:none"
    assert RAW_PATH not in json.dumps(quality.model_dump(mode="json"))


def test_data_quality_without_gates_is_empty_and_does_not_fail(tmp_path):
    service = _service(tmp_path, gates={}, items=[])

    quality = service.data_quality(REPORT_ID)

    assert quality.rows == []
    assert quality.observations == []


def _client(tmp_path: Path) -> TestClient:
    service = _service(
        tmp_path,
        gates={"v2-point-in-time-source:2026-09-15:intraday": AVAILABLE_GATE},
        items=[FACT],
    )
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    return TestClient(create_dashboard_app(config, decision_service=service))


def test_data_quality_endpoint_is_get_only(tmp_path):
    client = _client(tmp_path)

    response = client.get(f"/api/v1/decisions/{REPORT_ID}/data-quality")
    assert response.status_code == 200
    assert response.json()["rows"][0]["gate_key"] == (
        "v2-point-in-time-source:2026-09-15:intraday"
    )
    assert RAW_PATH not in response.text

    for method in ("post", "put", "delete"):
        assert (
            getattr(client, method)(
                f"/api/v1/decisions/{REPORT_ID}/data-quality"
            ).status_code
            == 405
        )


def test_data_quality_endpoint_reports_missing_decision(tmp_path):
    response = _client(tmp_path).get("/api/v1/decisions/not-present/data-quality")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "decision_artifact_missing"
