from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import Mock

import duckdb
from fastapi.testclient import TestClient
import pytest

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.repository import ReadOnlyReportRepository
from panfeng.dashboard.service import DashboardService
from tests.dashboard_fixtures import build_dashboard_artifacts, build_dashboard_index


def _app_fixture(tmp_path: Path):
    index = build_dashboard_index(
        tmp_path / "index.duckdb", include_artifact_cases=True
    )
    root = tmp_path / "reports" / "daily"
    artifacts = build_dashboard_artifacts(root, index=index)
    # Make the helper-compatible fixture the newest row for latest-route tests.
    with duckdb.connect(str(index["path"])) as connection:
        connection.execute(
            "UPDATE report_runs SET generated_at = TIMESTAMP '2099-01-01 00:00:00' "
            "WHERE report_id = ?",
            ["2026-08-29-close-20260829T070000000000Z"],
        )
    repository = ReadOnlyReportRepository(index["path"])
    service = DashboardService(repository, daily_reports_root=root)
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=index["path"],
        daily_reports_root=root,
        static_root=tmp_path / "web" / "dist",
    )
    app = create_dashboard_app(config, service=service)
    return app, repository, index, artifacts


def test_read_only_routes_and_bounded_facts(tmp_path):
    app, repository, _, _ = _app_fixture(tmp_path)
    try:
        client = TestClient(app)
        assert client.get("/api/v1/health").json() == {
            "status": "ok",
            "database_readable": True,
            "reports_readable": True,
            "read_only": True,
            "local_mode": True,
        }
        assert client.get("/api/v1/meta").json()["read_only"] is True
        assert client.get("/api/v1/reports").status_code == 200
        assert client.get("/api/v1/reports/latest").status_code == 200
        assert client.post("/api/v1/reports").status_code == 405
        assert (
            client.get(
                "/api/v1/reports/2026-08-29-close-20260829T070000000000Z"
            ).status_code
            == 200
        )
        assert (
            client.get(
                "/api/v1/reviews/2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z"
            ).status_code
            == 200
        )
    finally:
        repository.close()


def test_latest_does_not_fallback_when_newest_artifact_missing(tmp_path):
    app, repository, index, artifacts = _app_fixture(tmp_path)
    try:
        newest = "2026-08-29-close-20260829T070000000000Z"
        artifacts["report_paths"][newest].unlink()
        response = TestClient(app).get("/api/v1/reports/latest")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "artifact_missing"
        assert response.json()["error"]["request_id"]
    finally:
        repository.close()


def test_invalid_values_and_errors_are_stable_and_redacted(tmp_path):
    app, repository, _, _ = _app_fixture(tmp_path)
    try:
        client = TestClient(app)
        invalid = client.get("/api/v1/reports", params={"limit": 0})
        assert invalid.status_code == 422
        assert set(invalid.json()) == {"error"}
        assert invalid.json()["error"]["code"] == "invalid_request"

        missing = client.get("/api/v1/reports/not-a-real-report")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "report_not_found"
        assert "/Users/" not in missing.text
        assert "SELECT" not in missing.text
    finally:
        repository.close()


def test_api_reads_do_not_mutate_database_or_report_artifacts(tmp_path):
    app, repository, index, artifacts = _app_fixture(tmp_path)
    db_before = hashlib.sha256(index["path"].read_bytes()).hexdigest()
    report_path = artifacts["report_paths"]["2026-08-29-close-20260829T070000000000Z"]
    report_before = hashlib.sha256(report_path.read_bytes()).hexdigest()
    try:
        client = TestClient(app)
        client.get("/api/v1/reports/latest")
        client.get(
            "/api/v1/reports/2026-08-29-close-20260829T070000000000Z/data-quality"
        )
        assert hashlib.sha256(index["path"].read_bytes()).hexdigest() == db_before
        assert hashlib.sha256(report_path.read_bytes()).hexdigest() == report_before
    finally:
        repository.close()


def _static_app(tmp_path: Path):
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    return create_dashboard_app(config), config


def test_missing_frontend_build_keeps_api_usable_and_returns_bounded_error(tmp_path):
    app, _ = _static_app(tmp_path)
    client = TestClient(app)

    assert client.get("/api/v1/health").status_code == 200
    response = client.get("/")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ui_not_built"
    assert response.json()["error"]["message"] == "dashboard UI is not built"
    assert str(tmp_path) not in response.text


def test_built_assets_use_correct_mime_and_non_api_routes_fall_back_to_spa(tmp_path):
    app, config = _static_app(tmp_path)
    assets = config.static_root / "assets"
    assets.mkdir(parents=True)
    (config.static_root / "index.html").write_text(
        "<!doctype html><main>Panfeng dashboard</main>", encoding="utf-8"
    )
    (assets / "app.js").write_text("globalThis.PANFENG = true;", encoding="utf-8")
    (assets / "app.css").write_text("main { display: block; }", encoding="utf-8")
    client = TestClient(app)

    javascript = client.get("/assets/app.js")
    stylesheet = client.get("/assets/app.css")
    spa_route = client.get("/reports/example")

    assert javascript.status_code == 200
    assert "javascript" in javascript.headers["content-type"]
    assert stylesheet.status_code == 200
    assert stylesheet.headers["content-type"].startswith("text/css")
    assert spa_route.status_code == 200
    assert spa_route.headers["content-type"].startswith("text/html")
    assert "Panfeng dashboard" in spa_route.text


def test_spa_fallback_never_turns_api_or_missing_assets_into_html(tmp_path):
    app, config = _static_app(tmp_path)
    config.static_root.mkdir(parents=True)
    (config.static_root / "index.html").write_text("<main>SPA</main>", encoding="utf-8")
    client = TestClient(app)

    missing_api = client.get("/api/v1/not-a-route")
    missing_asset = client.get("/assets/not-built.js")

    assert missing_api.status_code == 404
    assert missing_api.headers["content-type"].startswith("application/json")
    assert missing_api.json()["error"]["code"] == "api_route_not_found"
    assert missing_asset.status_code == 404
    assert missing_asset.headers["content-type"].startswith("application/json")
    assert "<main>SPA</main>" not in missing_asset.text


@pytest.mark.parametrize(
    "path",
    [
        "/assets/%2e%2e/outside.js",
        "/assets/%252e%252e/outside.js",
        "/assets/..%2foutside.js",
        "/assets/%5c..%5coutside.js",
    ],
)
def test_static_asset_traversal_is_rejected(tmp_path, path):
    app, config = _static_app(tmp_path)
    config.static_root.mkdir(parents=True)
    (config.static_root / "index.html").write_text("<main>SPA</main>", encoding="utf-8")
    (tmp_path / "web" / "outside.js").write_text("private", encoding="utf-8")

    response = TestClient(app).get(path)

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert "private" not in response.text


def test_static_asset_symlink_escape_is_rejected(tmp_path):
    app, config = _static_app(tmp_path)
    assets = config.static_root / "assets"
    assets.mkdir(parents=True)
    (config.static_root / "index.html").write_text("<main>SPA</main>", encoding="utf-8")
    outside = tmp_path / "private.js"
    outside.write_text("private", encoding="utf-8")
    (assets / "escaped.js").symlink_to(outside)

    response = TestClient(app).get("/assets/escaped.js")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert "private" not in response.text


@pytest.mark.parametrize(
    "secret_message",
    [
        "provider failed at https://provider.example/raw?symbol=600000",
        "api_key=do-not-return-this",
        "access_token: do-not-return-this",
        "client_secret do-not-return-this",
        "token=do-not-return-this",
        "secret=do-not-return-this",
        "/etc failed with do-not-return-this",
        "path=/private/var/report.json do-not-return-this",
        r"path=C:\\Users\\operator\\report.json do-not-return-this",
        "/private/var/panfeng/report.json failed",
        r"C:\\Users\\operator\\report.json failed",
        r"\\\\server\\share\\report.json failed",
    ],
)
def test_api_errors_redact_provider_urls_credentials_and_absolute_paths(
    tmp_path, secret_message
):
    service = Mock()
    service.list_reports.side_effect = ValueError(secret_message)
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )

    response = TestClient(create_dashboard_app(config, service=service)).get(
        "/api/v1/reports"
    )

    assert response.status_code == 422
    assert response.json()["error"]["message"] == "dashboard request failed"
    assert "do-not-return-this" not in response.text
