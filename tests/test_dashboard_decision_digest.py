"""P3-3 / 781, 794: v2 artifact content-digest verification.

The producer persists ``report.json.sha256`` as an external integrity reference;
the read-only store must reject a silently tampered ``report.json`` (fail-closed),
accept a matching digest, and still load legacy artifacts that carry no sidecar.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.decision_api import (
    DecisionBundleStore,
    DecisionProjectionService,
)
from panfeng.reports.artifacts import make_report_id
from panfeng.reports.decision_bundle import build_decision_bundle, write_decision_bundle


REPORT_ID = make_report_id(
    date(2026, 9, 4), "close", datetime(2026, 9, 4, 23, 0, tzinfo=timezone.utc)
)


def _payload() -> dict:
    from panfeng.risk.action_plan import build_action_plan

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
        "market_state": {"regime": "risk_on"},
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


def _write_report(report_dir: Path, *, with_sidecar: bool) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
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
    if with_sidecar:
        digest = hashlib.sha256(report_path.read_bytes()).hexdigest()
        (report_dir / "report.json.sha256").write_text(f"{digest}\n", encoding="utf-8")
    return report_path


def _app(tmp_path: Path):
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    decision_service = DecisionProjectionService(
        DecisionBundleStore(tmp_path / "v2-reports")
    )
    return create_dashboard_app(config, decision_service=decision_service)


def test_matching_sidecar_loads_and_exposes_digest(tmp_path):
    root = tmp_path / "v2-reports"
    report_path = _write_report(root / REPORT_ID, with_sidecar=True)
    expected = hashlib.sha256(report_path.read_bytes()).hexdigest()

    body = TestClient(_app(tmp_path)).get(f"/api/v1/decisions/{REPORT_ID}").json()
    assert body["content_sha256"] == expected
    assert body["report_id"] == REPORT_ID


def test_tampered_report_with_sidecar_is_rejected(tmp_path):
    root = tmp_path / "v2-reports"
    report_path = _write_report(root / REPORT_ID, with_sidecar=True)
    # Change the bytes without updating the sidecar -> digest mismatch.
    report_path.write_text(
        report_path.read_text(encoding="utf-8") + "\n", encoding="utf-8"
    )

    response = TestClient(_app(tmp_path)).get(f"/api/v1/decisions/{REPORT_ID}")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "decision_artifact_invalid"
    # No on-disk content leaks through the error body.
    assert (
        "sha256" not in response.text.lower()
        or "digest mismatch" in response.text.lower()
    )


def test_legacy_report_without_sidecar_still_loads(tmp_path):
    root = tmp_path / "v2-reports"
    report_path = _write_report(root / REPORT_ID, with_sidecar=False)
    expected = hashlib.sha256(report_path.read_bytes()).hexdigest()

    body = TestClient(_app(tmp_path)).get(f"/api/v1/decisions/{REPORT_ID}").json()
    assert body["content_sha256"] == expected  # computed, not rejected
    assert body["report_id"] == REPORT_ID


def test_list_and_latest_carry_digest(tmp_path):
    root = tmp_path / "v2-reports"
    report_path = _write_report(root / REPORT_ID, with_sidecar=True)
    expected = hashlib.sha256(report_path.read_bytes()).hexdigest()
    client = TestClient(_app(tmp_path))

    assert (
        client.get("/api/v1/decisions").json()["items"][0]["content_sha256"] == expected
    )
    assert client.get("/api/v1/decisions/latest").json()["content_sha256"] == expected


def test_producer_writes_matching_sidecar(tmp_path):
    # Round-trip: the digest persisted next to a producer-written artifact must
    # verify cleanly in the read-only store.
    root = tmp_path / "v2-reports"
    report_dir = root / REPORT_ID
    report_dir.mkdir(parents=True)
    bundle = build_decision_bundle(
        report_id=REPORT_ID,
        input_manifest_hash="sha256:manifest",
        status="partial",
        payload=_payload(),
    )
    written = write_decision_bundle(report_dir, bundle)
    # Mirror the producer sidecar write in v2_pipeline.
    sidecar = Path(str(written["report_path"])).with_name("report.json.sha256")
    sidecar.write_text(f"{written['report_sha256']}\n", encoding="utf-8")

    loaded, digest = DecisionBundleStore(root).load_with_digest(REPORT_ID)
    assert digest == written["report_sha256"]
    assert loaded.report_id == REPORT_ID


def test_producer_writes_single_payload_shape_and_preserves_digest(tmp_path):
    """R-5 契约收敛：新工件不再平铺 payload 顶层副本，digest 形状不变。

    存量双份工件与摘要端点都从 ``payload`` 键取数；顶层平铺段在新工件里
    不存在，但 ``to_dict()`` / ``digest()`` 保持不变，210 个存量工件不必迁移。
    """

    root = tmp_path / "v2-reports"
    report_dir = root / REPORT_ID
    report_dir.mkdir(parents=True)
    bundle = build_decision_bundle(
        report_id=REPORT_ID,
        input_manifest_hash="sha256:manifest",
        status="partial",
        payload=_payload(),
    )
    digest_before = bundle.digest()

    written = write_decision_bundle(report_dir, bundle)
    raw = Path(str(written["report_path"])).read_text(encoding="utf-8")
    stored = json.loads(raw)

    assert "payload" in stored
    for section in bundle.payload:
        assert section not in stored, f"顶层重复段未移除: {section}"
    # digest() 依赖 to_dict()，必须仍是历史双份形状。
    assert bundle.digest() == digest_before
    assert set(bundle.to_dict()) > set(bundle.to_storage_dict())

    loaded = DecisionBundleStore(root).load(REPORT_ID)
    assert loaded.payload == bundle.payload
    # 存量双份工件仍可读（放在另一个根目录，report_id 保持一致）。
    legacy_root = tmp_path / "legacy-reports"
    legacy_dir = legacy_root / REPORT_ID
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "report.json").write_text(
        json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    assert DecisionBundleStore(legacy_root).load(REPORT_ID).payload == bundle.payload
