"""P3-3 acceptance (TODO 792-800): read-only guarantee, rejection matrix, and
verbatim file↔API projection for the v2 decision endpoints.

These run under pytest with disposable artifacts (no live market data, no
browser), so they pin the guarantees that do not depend on a time window:

- 793: v2 reads are GET-only and mutate neither the database nor the artifact.
- 794: unsafe requests are rejected explicitly, without leaking on-disk content.
- 795: the API projects the frozen artifact verbatim (action order + reason
  codes), never reordering or recomputing.

The browser E2E (799) and the real-market-data items (797, 794 source-chain)
are time/environment gated and run separately in an operator terminal.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

import duckdb
from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.decision_api import (
    DecisionBundleStore,
    DecisionProjectionService,
)
from panfeng.dashboard.repository import ReadOnlyReportRepository
from panfeng.dashboard.service import DashboardService
from panfeng.reports.artifacts import make_report_id
from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.risk.action_plan import build_action_plan


REPORT_ID = make_report_id(
    date(2026, 9, 4), "close", datetime(2026, 9, 4, 23, 0, tzinfo=timezone.utc)
)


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
            "source_gates": {},
            "reason_codes": [],
        },
        "market_state": {"status": "risk_on", "trade_date": "2026-09-04"},
        "sector_state": {"stage": "rotation"},
        "strategy_candidates": [
            {
                "candidate_id": "candidate-600460",
                "code": "600460.SH",
                "classification": "tomorrow_confirm",
                "evidence_refs": ["#/canonical_objects/0"],
            }
        ],
        "position_actions": [action],
        "execution_plan": {
            "action_type": "no_action",
            "entry_band": None,
            "executable": False,
            "reason_codes": [],
        },
        "t1_plan": {
            "buy_day": "tomorrow",
            "sell_earliest": "not_applicable",
            "note": "x",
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


def _build_db(db_path: Path) -> None:
    connection = duckdb.connect(str(db_path))
    connection.execute(
        """
        CREATE TABLE minute_bars (
            thscode VARCHAR, timestamp TIMESTAMP, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume DOUBLE, turnover DOUBLE, source VARCHAR
        )
        """
    )
    connection.executemany(
        "INSERT INTO minute_bars VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (
                "600460.SH",
                datetime(2026, 9, 4, 2, 0),
                10.5,
                10.6,
                10.4,
                10.5,
                1000.0,
                10500.0,
                "hithink",
            ),
            (
                "600460.SH",
                datetime(2026, 9, 4, 2, 1),
                10.5,
                10.7,
                10.5,
                10.6,
                1000.0,
                10600.0,
                "hithink",
            ),
        ],
    )
    connection.close()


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
    db_path = tmp_path / "market.duckdb"
    _build_db(db_path)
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
    return (
        create_dashboard_app(
            config, service=service, decision_service=decision_service
        ),
        db_path,
        report_path,
    )


_READ_ENDPOINTS = (
    "/api/v1/decisions/latest",
    f"/api/v1/decisions/{REPORT_ID}",
    f"/api/v1/decisions/{REPORT_ID}/candidates/candidate-600460",
    f"/api/v1/decisions/{REPORT_ID}/evidence",
    f"/api/v1/decisions/{REPORT_ID}/account",
    f"/api/v1/decisions/{REPORT_ID}/data-quality",
    f"/api/v1/decisions/{REPORT_ID}/review",
    f"/api/v1/decisions/{REPORT_ID}/timeseries/600460.SH",
)


def test_v2_reads_are_get_only_and_do_not_mutate(tmp_path):
    app, db_path, report_path = _app(tmp_path)
    db_before = hashlib.sha256(db_path.read_bytes()).hexdigest()
    report_before = hashlib.sha256(report_path.read_bytes()).hexdigest()

    client = TestClient(app)
    for url in _READ_ENDPOINTS:
        assert client.get(url).status_code == 200, url
    # 793: no mutating verb is routed at all.
    for method in ("post", "put", "patch", "delete"):
        assert (
            getattr(client, method)(f"/api/v1/decisions/{REPORT_ID}").status_code == 405
        )

    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == db_before
    assert hashlib.sha256(report_path.read_bytes()).hexdigest() == report_before


def test_v2_endpoints_reject_unsafe_requests_without_leaking(tmp_path):
    app, _, _ = _app(tmp_path)
    client = TestClient(app)

    # 794: over-long identifier -> 422 from the bounded-id guard.
    assert (
        client.get(
            f"/api/v1/decisions/{REPORT_ID}/timeseries/{'600460.SH' * 40}"
        ).status_code
        == 422
    )
    # 794: missing artifact -> explicit 404, not a 500 or a guess.
    missing = client.get("/api/v1/decisions/not-present/timeseries/600460.SH")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "decision_artifact_missing"

    # 794: error bodies never leak on-disk paths, SQL, or content hashes.
    for response in (
        client.get(f"/api/v1/decisions/{REPORT_ID}/timeseries/{'x' * 300}"),
        missing,
    ):
        body = response.text
        assert "/Users/" not in body
        assert "SELECT" not in body
        assert "sha256:" not in body


def test_v2_rejects_non_research_only_artifact(tmp_path):
    root = tmp_path / "v2-reports"
    report_dir = root / REPORT_ID
    report_dir.mkdir(parents=True)
    value = build_decision_bundle(
        report_id=REPORT_ID,
        input_manifest_hash="sha256:manifest",
        status="partial",
        payload=_payload(),
    ).to_dict()
    value["research_only"] = False  # tamper the safety flag
    (report_dir / "report.json").write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    app = create_dashboard_app(
        config,
        decision_service=DecisionProjectionService(DecisionBundleStore(root)),
    )
    response = TestClient(app).get(f"/api/v1/decisions/{REPORT_ID}")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "decision_artifact_invalid"


def test_v2_api_projects_on_disk_artifact_verbatim(tmp_path):
    app, _, report_path = _app(tmp_path)
    on_disk = json.loads(report_path.read_text(encoding="utf-8"))["payload"][
        "position_actions"
    ]

    body = TestClient(app).get(f"/api/v1/decisions/{REPORT_ID}").json()

    # 795: action order and content are byte-for-byte the frozen artifact's.
    assert body["position_actions"] == on_disk
    for api_action, disk_action in zip(body["position_actions"], on_disk):
        assert api_action["reason_codes"] == disk_action["reason_codes"]
    # The time-series projection likewise carries the frozen values unchanged.
    series = (
        TestClient(app)
        .get(f"/api/v1/decisions/{REPORT_ID}/timeseries/600460.SH")
        .json()
    )
    assert [point["price"] for point in series["points"]] == [10.5, 10.6]
    assert series["source_status"] == "available"
