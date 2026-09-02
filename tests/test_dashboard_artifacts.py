from __future__ import annotations

import importlib
import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from tests.dashboard_fixtures import build_dashboard_artifacts, build_dashboard_index


@pytest.fixture
def artifact_fixture(tmp_path):
    index = build_dashboard_index(
        tmp_path / "dashboard-index.duckdb", include_artifact_cases=True
    )
    daily_reports_root = (tmp_path / "approved-root" / "reports" / "daily").resolve()
    artifacts = build_dashboard_artifacts(daily_reports_root, index=index)
    return {
        "index": index,
        **artifacts,
    }


def _load_artifacts_module():
    sys.modules.pop("panfeng.dashboard.artifacts", None)
    return importlib.import_module("panfeng.dashboard.artifacts")


def _load_repository_module():
    sys.modules.pop("panfeng.dashboard.repository", None)
    return importlib.import_module("panfeng.dashboard.repository")


def _report_record(index, report_id):
    module = _load_repository_module()
    row = next(item for item in index["reports"] if item["report_id"] == report_id)
    return module.ReportIndexRecord(**row)


def _review_record(index, review_id):
    module = _load_repository_module()
    row = next(item for item in index["reviews"] if item["review_id"] == review_id)
    return module.ReviewIndexRecord(**row)


def _write_raw_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")


def test_load_report_artifact_returns_frozen_payload_and_preserves_identity(
    artifact_fixture,
):
    module = _load_artifacts_module()
    record = _report_record(
        artifact_fixture["index"], "2026-08-29-close-20260829T070000000000Z"
    )

    artifact = module.load_report_artifact(
        record, daily_reports_root=artifact_fixture["daily_reports_root"]
    )

    assert artifact.report_id == record.report_id
    assert artifact.trade_date == record.trade_date
    assert artifact.session == record.session
    assert artifact.path == artifact_fixture["report_paths"][record.report_id]
    assert artifact.payload["report_id"] == record.report_id
    assert artifact.payload["trade_date"] == record.trade_date.isoformat()
    assert artifact.payload["session"] == record.session
    assert artifact.payload["final_actions"][0]["executable"] is True
    assert artifact.payload["final_actions"][1]["executable"] is False
    with pytest.raises(FrozenInstanceError):
        artifact.report_id = "mutated"
    with pytest.raises(TypeError):
        artifact.payload["report_id"] = "mutated"
    with pytest.raises(TypeError):
        artifact.payload["final_actions"][0]["executable"] = False


def test_load_report_artifact_preserves_blocked_decision_and_conflict_gate(
    artifact_fixture,
):
    module = _load_artifacts_module()
    record = _report_record(
        artifact_fixture["index"], "2026-08-28-preopen-20260828T002500000000Z"
    )

    artifact = module.load_report_artifact(
        record, daily_reports_root=artifact_fixture["daily_reports_root"]
    )

    assert artifact.payload["decision_status"] == "blocked"
    assert (
        artifact.payload["data_integrity"]["source_gates"]["market:000001.SH:daily"][
            "status"
        ]
        == "conflict"
    )


def test_load_review_artifact_returns_frozen_payload_and_preserves_identity(
    artifact_fixture,
):
    module = _load_artifacts_module()
    record = _review_record(
        artifact_fixture["index"],
        "2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z",
    )

    artifact = module.load_review_artifact(
        record, daily_reports_root=artifact_fixture["daily_reports_root"]
    )

    assert artifact.review_id == record.review_id
    assert artifact.report_id == record.report_id
    assert artifact.review_date == record.review_date
    assert artifact.path == artifact_fixture["review_paths"][record.review_id]
    assert artifact.payload["review_id"] == record.review_id
    assert artifact.payload["report_id"] == record.report_id
    assert artifact.payload["review_date"] == record.review_date.isoformat()
    assert artifact.payload["reviewed_signals"][0]["review_result"] == "pending"
    assert artifact.payload["reviewed_signals"][1]["review_result"] == "not_missed"
    assert artifact.payload["reviewed_signals"][2]["review_result"] == "review_blocked"
    with pytest.raises(FrozenInstanceError):
        artifact.review_id = "mutated"
    with pytest.raises(TypeError):
        artifact.payload["review_id"] = "mutated"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("json_path", "../escape/report.json"),
        ("json_path", "/tmp/absolute/report.json"),
        ("json_path", "report.json"),
        ("json_path", "data/reports/not-daily/report.json"),
    ],
)
def test_load_report_artifact_rejects_non_confined_index_paths(
    artifact_fixture, field, value
):
    module = _load_artifacts_module()
    record = _report_record(
        artifact_fixture["index"], "2026-08-29-close-20260829T070000000000Z"
    )
    record = _load_repository_module().ReportIndexRecord(
        **{**record.__dict__, field: value}
    )

    with pytest.raises(module.DashboardArtifactValidationError):
        module.load_report_artifact(
            record, daily_reports_root=artifact_fixture["daily_reports_root"]
        )


def test_load_report_artifact_rejects_symlink_escape(artifact_fixture):
    module = _load_artifacts_module()
    record = _report_record(
        artifact_fixture["index"], "2026-08-29-close-20260829T070000000000Z"
    )
    outside = artifact_fixture["daily_reports_root"].parent / "outside-report.json"
    outside.write_text("{}", encoding="utf-8")
    target = artifact_fixture["report_paths"][record.report_id]
    target.unlink()
    target.symlink_to(outside)

    with pytest.raises(module.DashboardArtifactValidationError):
        module.load_report_artifact(
            record, daily_reports_root=artifact_fixture["daily_reports_root"]
        )


@pytest.mark.parametrize(
    "loader_name, record_name",
    [("load_report_artifact", "report"), ("load_review_artifact", "review")],
)
@pytest.mark.parametrize(
    ("rewrite", "needle"),
    [
        ("invalid_utf8", "artifact validation failed"),
        ("array_root", "artifact validation failed"),
        ("non_finite", "artifact validation failed"),
        ("unsupported_schema", "artifact schema is unsupported"),
    ],
)
def test_loaders_fail_closed_on_invalid_artifact_content(
    artifact_fixture, loader_name, record_name, rewrite, needle
):
    module = _load_artifacts_module()
    if record_name == "report":
        record = _report_record(
            artifact_fixture["index"], "2026-08-29-close-20260829T070000000000Z"
        )
        path = artifact_fixture["report_paths"][record.report_id]
    else:
        record = _review_record(
            artifact_fixture["index"],
            "2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z",
        )
        path = artifact_fixture["review_paths"][record.review_id]

    if rewrite == "invalid_utf8":
        path.write_bytes(b'{"schema_version":1,\xff}')
    elif rewrite == "array_root":
        _write_raw_json(path, [1, 2, 3])
    elif rewrite == "non_finite":
        path.write_text('{"schema_version": 1, "bad": NaN}\n', encoding="utf-8")
    elif rewrite == "unsupported_schema":
        _write_raw_json(path, {"schema_version": 2})

    with pytest.raises(module.DashboardArtifactValidationError, match=needle):
        getattr(module, loader_name)(
            record, daily_reports_root=artifact_fixture["daily_reports_root"]
        )


@pytest.mark.parametrize(
    ("path_value", "payload_updates"),
    [
        (
            "data/reports/daily/2026-08-29/other-report/report.json",
            {},
        ),
        (
            "data/reports/daily/2026-08-30/2026-08-29-close-20260829T070000000000Z/report.json",
            {},
        ),
        (
            "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/report.json",
            {"report_id": "other-report"},
        ),
        (
            "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/report.json",
            {"trade_date": "2026-08-30"},
        ),
        (
            "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/report.json",
            {"session": "preopen"},
        ),
    ],
)
def test_load_report_artifact_enforces_directory_and_payload_identity(
    artifact_fixture, path_value, payload_updates
):
    module = _load_artifacts_module()
    repo_module = _load_repository_module()
    record = _report_record(
        artifact_fixture["index"], "2026-08-29-close-20260829T070000000000Z"
    )
    payload = dict(artifact_fixture["report_payloads"][record.report_id])
    payload.update(payload_updates)
    bad_record = repo_module.ReportIndexRecord(
        **{**record.__dict__, "json_path": path_value}
    )
    bad_path = artifact_fixture["daily_reports_root"] / Path(path_value).relative_to(
        "data/reports/daily"
    )
    _write_raw_json(bad_path, payload)

    with pytest.raises(module.DashboardArtifactValidationError):
        module.load_report_artifact(
            bad_record, daily_reports_root=artifact_fixture["daily_reports_root"]
        )


@pytest.mark.parametrize(
    ("path_value", "payload_updates"),
    [
        (
            "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/reviews/other-review.json",
            {},
        ),
        (
            "data/reports/daily/2099-01-01/2026-08-29-close-20260829T070000000000Z/reviews/2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z.json",
            {},
        ),
        (
            "data/reports/daily/2026-08-29/other-report/reviews/2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z.json",
            {},
        ),
        (
            "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/reviews/2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z.json",
            {"review_id": "other-review"},
        ),
        (
            "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/reviews/2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z.json",
            {"report_id": "other-report"},
        ),
        (
            "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/reviews/2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z.json",
            {"review_date": "2026-09-03"},
        ),
        (
            "data/reports/daily/2026-08-29/2026-08-29-close-20260829T070000000000Z/reviews/2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z.json",
            {"evaluation_horizon_trading_days": 4},
        ),
    ],
)
def test_load_review_artifact_enforces_directory_and_payload_identity(
    artifact_fixture, path_value, payload_updates
):
    module = _load_artifacts_module()
    repo_module = _load_repository_module()
    record = _review_record(
        artifact_fixture["index"],
        "2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z",
    )
    payload = dict(artifact_fixture["review_payloads"][record.review_id])
    payload.update(payload_updates)
    bad_record = repo_module.ReviewIndexRecord(
        **{**record.__dict__, "json_path": path_value}
    )
    bad_path = artifact_fixture["daily_reports_root"] / Path(path_value).relative_to(
        "data/reports/daily"
    )
    _write_raw_json(bad_path, payload)

    with pytest.raises(module.DashboardArtifactValidationError):
        module.load_review_artifact(
            bad_record, daily_reports_root=artifact_fixture["daily_reports_root"]
        )


def test_load_report_artifact_never_searches_nearby_replacement(artifact_fixture):
    module = _load_artifacts_module()
    record = _report_record(
        artifact_fixture["index"], "2026-08-29-close-20260829T070000000000Z"
    )
    indexed_path = artifact_fixture["report_paths"][record.report_id]
    indexed_path.unlink()
    indexed_path.with_name("report-copy.json").write_text("{}", encoding="utf-8")

    with pytest.raises(module.DashboardArtifactNotFoundError):
        module.load_report_artifact(
            record, daily_reports_root=artifact_fixture["daily_reports_root"]
        )


@pytest.mark.parametrize(
    "loader_name, record_name",
    [("load_report_artifact", "report"), ("load_review_artifact", "review")],
)
def test_public_errors_redact_paths_and_provider_payloads(
    artifact_fixture, loader_name, record_name
):
    module = _load_artifacts_module()
    if record_name == "report":
        record = _report_record(
            artifact_fixture["index"], "2026-08-28-preopen-20260828T002500000000Z"
        )
        path = artifact_fixture["report_paths"][record.report_id]
        payload = dict(artifact_fixture["report_payloads"][record.report_id])
    else:
        record = _review_record(
            artifact_fixture["index"],
            "2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z",
        )
        path = artifact_fixture["review_paths"][record.review_id]
        payload = dict(artifact_fixture["review_payloads"][record.review_id])
    payload["schema_version"] = 2
    _write_raw_json(path, payload)

    with pytest.raises(module.DashboardArtifactValidationError) as excinfo:
        getattr(module, loader_name)(
            record, daily_reports_root=artifact_fixture["daily_reports_root"]
        )

    message = str(excinfo.value)
    assert "/Users/fake/private/provider/raw.log" not in message
    assert "RAW_PROVIDER_RESPONSE=quota exceeded for account 123" not in message
    assert str(artifact_fixture["daily_reports_root"]) not in message
