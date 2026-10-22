"""P3-3 v2 dashboard namespace guards (TODO:778-784, 794-797)."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.decision_api import (
    DecisionBundleStore,
    DecisionProjectionService,
)
from panfeng.reports.artifacts import make_report_id
from panfeng.reports.decision_bundle import build_decision_bundle
from tests.test_dashboard_decision_api import _payload, _app  # noqa: F401

REPORT_ID = make_report_id(
    date(2026, 9, 4), "close", datetime(2026, 9, 4, 1, 0, tzinfo=timezone.utc)
)


def test_v2_routes_mirror_v1_responses_verbatim(tmp_path):
    app, _report_path = _app(tmp_path)
    client = TestClient(app)
    v1 = client.get(f"/api/v1/decisions/{REPORT_ID}")
    v2 = client.get(f"/api/v2/decisions/{REPORT_ID}")
    assert v1.status_code == 200
    assert v2.status_code == 200
    assert v2.json() == v1.json()
    for suffix in ("evidence", "account", "review", "data-quality"):
        r1 = client.get(f"/api/v1/decisions/{REPORT_ID}/{suffix}")
        r2 = client.get(f"/api/v2/decisions/{REPORT_ID}/{suffix}")
        assert r2.status_code == r1.status_code == 200, suffix
        assert r2.json() == r1.json(), suffix


def test_v2_list_and_candidate_routes(tmp_path):
    app, _report_path = _app(tmp_path)
    client = TestClient(app)
    assert client.get("/api/v2/decisions").status_code == 200
    assert client.get("/api/v2/decisions/latest").status_code == 200
    candidate = client.get(f"/api/v2/decisions/{REPORT_ID}/candidates/candidate-600460")
    assert candidate.status_code == 200
    assert candidate.json()["candidate_id"] == "candidate-600460"


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
@pytest.mark.parametrize(
    "path", ["/api/v2/decisions", "/api/v2/decisions/latest", "/api/v2/anything"]
)
def test_write_methods_are_explicitly_rejected(tmp_path, method, path):
    app, report_path = _app(tmp_path)
    before = report_path.read_bytes()
    kwargs = {"json": {"any": "payload"}} if method in ("post", "put", "patch") else {}
    response = getattr(TestClient(app), method)(path, **kwargs)
    assert response.status_code == 405
    body = response.json()
    assert body["error"]["code"] == "v2_read_only"
    # 工件零变化：拒绝不得产生任何写入副作用
    assert report_path.read_bytes() == before


def test_v2_artifact_flags_fail_closed(tmp_path):
    root = tmp_path / "v2-reports"
    report_dir = root / REPORT_ID
    report_dir.mkdir(parents=True)
    bundle = build_decision_bundle(
        report_id=REPORT_ID,
        input_manifest_hash="sha256:manifest",
        status="partial",
        payload=_payload(),
    )
    raw = json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)
    tampered = json.loads(raw)
    tampered["research_only"] = False
    (report_dir / "report.json").write_text(json.dumps(tampered), encoding="utf-8")
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    service = DecisionProjectionService(DecisionBundleStore(root))
    app = create_dashboard_app(config, decision_service=service)
    response = TestClient(app).get(f"/api/v2/decisions/{REPORT_ID}")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "decision_artifact_invalid"


def test_sidecar_digest_tampering_is_rejected(tmp_path):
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
    raw = (
        json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n"
    )
    report_path.write_text(raw, encoding="utf-8")
    # content does not match its sidecar -> fail-closed
    (report_dir / "report.json.sha256").write_text(
        "sha256:" + "0" * 64, encoding="utf-8"
    )
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    service = DecisionProjectionService(DecisionBundleStore(root))
    app = create_dashboard_app(config, decision_service=service)
    response = TestClient(app).get(f"/api/v2/decisions/{REPORT_ID}")
    assert response.status_code == 422


def test_symlink_escape_is_rejected(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "report.json").write_text("{}", encoding="utf-8")
    root = tmp_path / "v2-reports"
    report_dir = root / REPORT_ID
    report_dir.mkdir(parents=True)
    (report_dir / "report.json").symlink_to(outside / "report.json")
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    service = DecisionProjectionService(DecisionBundleStore(root))
    app = create_dashboard_app(config, decision_service=service)
    response = TestClient(app).get(f"/api/v2/decisions/{REPORT_ID}")
    assert response.status_code == 422


def test_traversal_report_id_is_rejected(tmp_path):
    app, _report_path = _app(tmp_path)
    client = TestClient(app)
    for rid in ("..", "../outside", "a/b", "a\\b"):
        response = client.get(f"/api/v2/decisions/{rid}")
        assert response.status_code in (404, 422), rid


def test_request_handlers_never_open_writers_or_network(tmp_path, monkeypatch):
    """请求处理期间不得出现写入锁、写连接或行情刷新（TODO:781, :794）。"""

    import panfeng.storage.write_coordinator as wc

    def _no_writer(*args, **kwargs):
        raise AssertionError("writer lease was opened during request handling")

    monkeypatch.setattr(wc, "writer_lease", _no_writer)

    import panfeng.data.hithink as hithink_module

    monkeypatch.setattr(
        hithink_module,
        "HithinkClient",
        lambda *a, **kw: (_ for _ in ()).throw(
            AssertionError("HithinkClient was constructed during request handling")
        ),
    )

    app, _report_path = _app(tmp_path)
    client = TestClient(app)
    assert client.get(f"/api/v2/decisions/{REPORT_ID}").status_code == 200
    assert client.get("/api/v2/decisions").status_code == 200


def test_loopback_binding_is_enforced_by_config():
    with pytest.raises(ValueError, match="127.0.0.1"):
        DashboardConfig(
            project_root=Path("."),
            database_path=Path("x.duckdb"),
            daily_reports_root=Path("r"),
            static_root=Path("s"),
            host="0.0.0.0",
        )


def test_v1_routes_unaffected_by_v2_namespace(tmp_path):
    app, _report_path = _app(tmp_path)
    client = TestClient(app)
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/meta").json()["api_version"] == "v1"
    assert client.get(f"/api/v1/decisions/{REPORT_ID}").status_code == 200


def test_same_artifact_digest_matches_file_and_api(tmp_path):
    app, report_path = _app(tmp_path)
    client = TestClient(app)
    file_digest = hashlib.sha256(report_path.read_bytes()).hexdigest()
    detail = client.get(f"/api/v2/decisions/{REPORT_ID}").json()
    assert detail["content_sha256"] == file_digest
