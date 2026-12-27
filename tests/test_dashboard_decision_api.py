from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.decision_api import (
    DecisionBundleStore,
    DecisionProjectionService,
)
from panfeng.reports.artifacts import make_report_id
from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.risk.action_plan import build_action_plan


# `latest` only considers ids produced by make_report_id; a hand-written name
# has no ordering information and must never be picked as the newest decision.
REPORT_ID = make_report_id(
    date(2026, 9, 4), "close", datetime(2026, 9, 4, 1, 0, tzinfo=timezone.utc)
)


def _payload() -> dict[str, Any]:
    action = build_action_plan(
        action_plan_id="action-600460",
        action="hold",
        classification="hold_manage",
        decision_status="partial",
        structure_stage="unknown",
        setup_type="unknown",
        risk_overlay="unknown",
        evidence_status="single_source",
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
            "status": "partial",
            "source_gates": {"intraday": {"status": "single_source", "allowed": False}},
            "reason_codes": ["intraday_confirmation_missing"],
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


def _app(tmp_path: Path, *, payload: dict[str, object] | None = None):
    root = tmp_path / "v2-reports"
    report_dir = root / REPORT_ID
    report_dir.mkdir(parents=True)
    bundle = build_decision_bundle(
        report_id=REPORT_ID,
        input_manifest_hash="sha256:manifest",
        status="partial",
        payload=payload or _payload(),
    )
    report_path = report_dir / "report.json"
    report_path.write_text(
        json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    service = DecisionProjectionService(DecisionBundleStore(root))
    return create_dashboard_app(config, decision_service=service), report_path


def test_v2_decision_projection_reads_immutable_bundle_sections(tmp_path):
    app, report_path = _app(tmp_path)
    before = hashlib.sha256(report_path.read_bytes()).hexdigest()
    response = TestClient(app).get(f"/api/v1/decisions/{REPORT_ID}")

    assert response.status_code == 200
    body = response.json()
    assert body["report_id"] == REPORT_ID
    assert body["schema_version"] == 2
    assert body["status"] == "partial"
    assert body["execution_plan"]["executable"] is False
    assert body["strategy_candidates"][0]["candidate_id"] == "candidate-600460"
    assert body["account_constraints"]["locked_quantity"] == 100
    assert hashlib.sha256(report_path.read_bytes()).hexdigest() == before


def test_v2_decision_endpoints_project_candidate_evidence_account_and_review(tmp_path):
    app, _ = _app(tmp_path)
    client = TestClient(app)

    assert client.get("/api/v1/decisions/latest").json()["report_id"] == REPORT_ID
    assert client.get("/api/v1/decisions").json()["items"][0]["report_id"] == REPORT_ID
    candidate = client.get(f"/api/v1/decisions/{REPORT_ID}/candidates/candidate-600460")
    assert candidate.status_code == 200
    assert candidate.json()["index"] == 0
    assert candidate.json()["candidate"]["code"] == "600460.SH"

    evidence = client.get(f"/api/v1/decisions/{REPORT_ID}/evidence")
    assert evidence.json()["data_integrity"]["status"] == "partial"
    assert evidence.json()["evidence_refs"] == ["#/strategy_candidates/0"]

    account = client.get(f"/api/v1/decisions/{REPORT_ID}/account")
    assert account.json()["account_constraints"]["sellable_quantity"] == 500
    assert account.json()["t1_plan"]["buy_day"] == "tomorrow"

    review = client.get(f"/api/v1/decisions/{REPORT_ID}/review")
    assert review.json()["review_hooks"]["horizon"] == 3
    assert review.json()["transition_history"][0]["to"] == "setup_confirmed"


def test_v2_decision_list_skips_non_decision_directories(tmp_path):
    """v2 根下并存 paper 结算与扫描目录，它们没有 report.json，不是决策工件。

    列表只投影真正存在决策工件的目录；不能因为无关目录而整页 fail-closed。
    按 id 直接读取无工件目录仍须 fail-closed 404，损坏/冲突工件也仍须报错。
    """

    app, report_path = _app(tmp_path)
    root = report_path.parent.parent
    (root / "2026-12-24-paper").mkdir()
    (root / "p2-7-scans").mkdir()
    client = TestClient(app)

    response = client.get("/api/v1/decisions")
    assert response.status_code == 200
    assert [item["report_id"] for item in response.json()["items"]] == [REPORT_ID]
    assert client.get("/api/v1/decisions/2026-12-24-paper").status_code == 404


def test_v2_decision_projection_is_get_only_and_fail_closed(tmp_path):
    app, _ = _app(tmp_path)
    client = TestClient(app)

    for method in ("post", "put", "delete"):
        response = getattr(client, method)(f"/api/v1/decisions/{REPORT_ID}")
        assert response.status_code == 405

    missing = client.get("/api/v1/decisions/not-present")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "decision_artifact_missing"

    no_data_config = DashboardConfig(
        project_root=tmp_path / "empty",
        database_path=tmp_path / "empty" / "missing.duckdb",
        daily_reports_root=tmp_path / "empty" / "reports" / "daily",
        static_root=tmp_path / "empty" / "web" / "dist",
    )
    empty_app = create_dashboard_app(no_data_config)
    empty_response = TestClient(empty_app).get("/api/v1/decisions/latest")
    assert empty_response.status_code == 404
    assert empty_response.json()["error"]["code"] == "decision_not_found"


def test_v2_decision_projection_surfaces_conflict_and_lifecycle(tmp_path):
    payload = _payload()
    payload["conflict_resolutions"] = [
        {"conflict": "intraday_vs_daily", "resolution": "prefer_daily"}
    ]
    app, _ = _app(tmp_path, payload=payload)

    body = TestClient(app).get(f"/api/v1/decisions/{REPORT_ID}").json()
    assert body["conflict_resolutions"] == [
        {"conflict": "intraday_vs_daily", "resolution": "prefer_daily"}
    ]
    # A bundle without registered metadata has no lifecycle scope; the
    # projection reports an empty object rather than inventing one.
    assert body["lifecycle_scope"] == {}


def test_v2_decision_projection_rejects_top_level_payload_conflict(tmp_path):
    app, report_path = _app(tmp_path)
    value = json.loads(report_path.read_text(encoding="utf-8"))
    value["market_state"] = {"regime": "tampered"}
    report_path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )

    response = TestClient(app).get(f"/api/v1/decisions/{REPORT_ID}")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "decision_artifact_conflict"


def test_v2_decision_projection_rejects_incomplete_payload(tmp_path):
    app, report_path = _app(tmp_path)
    value = json.loads(report_path.read_text(encoding="utf-8"))
    value["payload"].pop("execution_plan")
    value.pop("execution_plan", None)
    report_path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )

    response = TestClient(app).get(f"/api/v1/decisions/{REPORT_ID}")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "decision_artifact_invalid"


def test_v2_decision_projection_rejects_malformed_nested_section(tmp_path):
    app, report_path = _app(tmp_path)
    value = json.loads(report_path.read_text(encoding="utf-8"))
    value["payload"]["account_constraints"] = ["erased"]
    value["account_constraints"] = ["erased"]
    report_path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )

    response = TestClient(app).get(f"/api/v1/decisions/{REPORT_ID}/account")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "decision_artifact_invalid"


def test_decision_detail_surfaces_behavioral_reminders_and_auxiliary_evidence(
    tmp_path: Path,
) -> None:
    payload = _payload()
    payload["strategy_candidates"][0]["auxiliary_evidence"] = {
        "atr": 0.15,
        "atr_pct": 1.5,
        "vcp_clues_met": 4,
        "anchored_vwap": 9.8,
        "anchored_vwap_kind": "breakout",
        "chip_status": "ok",
        "chip_dense_zone_low": 9.5,
    }
    payload["behavioral_reminders"] = [
        {
            "kind": "fomo_risk",
            "trigger": "price_extended_no_chase",
            "evidence": "#/strategy_candidates/candidate-600460",
            "counter_evidence": "chasing has asymmetric downside",
            "invalidation_ref": "#/execution_plan",
            "next_day_plan_ref": "#/t1_plan",
        }
    ]
    app, _ = _app(tmp_path, payload=payload)
    client = TestClient(app)

    detail = client.get(f"/api/v1/decisions/{REPORT_ID}").json()
    assert detail["behavioral_reminders"][0]["kind"] == "fomo_risk"
    assert detail["strategy_candidates"][0]["auxiliary_evidence"]["vcp_clues_met"] == 4

    candidate = client.get(
        f"/api/v1/decisions/{REPORT_ID}/candidates/candidate-600460"
    ).json()
    assert candidate["candidate"]["auxiliary_evidence"]["chip_status"] == "ok"


def test_legacy_bundle_without_behavioral_reminders_defaults_to_empty(
    tmp_path: Path,
) -> None:
    # 旧于该段的工件：展示层缺省为空，不补值、不重算。
    app, _ = _app(tmp_path)
    client = TestClient(app)
    detail = client.get(f"/api/v1/decisions/{REPORT_ID}").json()
    assert detail["behavioral_reminders"] == []


def test_v2_decision_detail_surfaces_per_symbol_execution_plans(
    tmp_path: Path,
) -> None:
    # 批次 56：execution_plans（每标的执行计划）原样透传，展示层不做加工。
    plans = [
        {
            "symbol": "600460.SH",
            "plan": {
                "action_type": "hold",
                "order_side": "hold",
                "size": 500,
                "entry_band": None,
                "no_chase": True,
                "reason_codes": ["intraday_confirmation_missing"],
            },
        }
    ]
    payload = _payload()
    payload["execution_plans"] = plans
    payload["pipeline_stage"] = "review_pending"
    app, _ = _app(tmp_path, payload=payload)

    detail = TestClient(app).get(f"/api/v1/decisions/{REPORT_ID}").json()
    assert detail["execution_plans"] == plans
    assert detail["pipeline_stage"] == "review_pending"


def test_legacy_bundle_without_execution_plans_defaults_to_empty(
    tmp_path: Path,
) -> None:
    # 旧工件缺该段：缺省空列表 / None，不补值、不重算。
    app, _ = _app(tmp_path)
    detail = TestClient(app).get(f"/api/v1/decisions/{REPORT_ID}").json()
    assert detail["execution_plans"] == []
    assert detail["pipeline_stage"] is None


def test_decision_summary_endpoint_projects_ten_field_candidates(
    tmp_path: Path,
) -> None:
    """R-5 / 7.4：类型化摘要端点是纯加法，缺字段为 None，不为 0。"""
    app, _ = _app(tmp_path)
    response = TestClient(app).get(f"/api/v2/decisions/{REPORT_ID}/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["report_id"] == REPORT_ID
    assert len(body["candidates"]) == 1
    row = body["candidates"][0]
    assert set(row) == {
        "code",
        "name",
        "structure",
        "setup",
        "classification",
        "price",
        "trigger",
        "invalidation",
        "blockers",
        "executable",
    }
    assert row["code"] == "600460.SH"
    assert row["price"] is None
    assert row["trigger"] is None
    assert row["invalidation"] is None
    assert row["blockers"] == []
    assert row["executable"] is None
    # 该夹具候选缺 reason_codes → 派生层 fail-closed，verdict=None，
    # 摘要端点不编造结论（前端据此显示未取证）。
    assert body["verdict"] is None
    assert body["gates"][0]["key"] == "intraday"


def test_v2_decision_market_context_expands_benchmarks_fail_closed(tmp_path):
    """R-4：市场状态词旁可展开的基准数字走真源分派与只读行情服务。"""

    app, _ = _app(tmp_path)

    class _FakeMarket:
        seen: list[tuple[str, str]] = []

        def benchmark_context(self, *, thscode: str, trade_date: str) -> dict[str, Any]:
            self.seen.append((thscode, trade_date))
            if thscode == "000001.SH":
                return {
                    "thscode": thscode,
                    "trade_date": date.fromisoformat(trade_date),
                    "close": 3000.0,
                    "ma20": 3100.0,
                    "ma60": 3200.0,
                    "status": "weak",
                    "bar_count": 60,
                }
            return {
                "thscode": thscode,
                "trade_date": date.fromisoformat(trade_date),
                "close": None,
                "ma20": None,
                "ma60": None,
                "status": "unavailable",
                "bar_count": 0,
            }

    market = _FakeMarket()
    app.state.market_service = market
    response = TestClient(app).get(f"/api/v2/decisions/{REPORT_ID}/market-context")

    assert response.status_code == 200
    body = response.json()
    assert body["report_id"] == REPORT_ID
    assert body["trade_date"] == "2026-09-04"
    assert [row["thscode"] for row in body["benchmarks"]] == ["000001.SH"]
    assert market.seen == [("000001.SH", "2026-09-04")]
    row = body["benchmarks"][0]
    assert (row["close"], row["ma20"], row["ma60"]) == (3000.0, 3100.0, 3200.0)
    assert row["status"] == "weak"
