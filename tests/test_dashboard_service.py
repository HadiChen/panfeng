from __future__ import annotations

import json

import pytest

from tests.dashboard_fixtures import build_dashboard_artifacts, build_dashboard_index


@pytest.fixture
def dashboard_service(tmp_path):
    from panfeng.dashboard.repository import ReadOnlyReportRepository
    from panfeng.dashboard.service import DashboardService

    index = build_dashboard_index(
        tmp_path / "dashboard-index.duckdb", include_artifact_cases=True
    )
    reports_root = tmp_path / "approved-reports" / "daily"
    artifacts = build_dashboard_artifacts(reports_root, index=index)
    repository = ReadOnlyReportRepository(index["path"])
    service = DashboardService(repository, daily_reports_root=reports_root)
    try:
        yield service, index, artifacts
    finally:
        repository.close()


def _valid_report_id() -> str:
    return "2026-08-29-close-20260829T070000000000Z"


def _valid_review_id() -> str:
    return (
        "2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-"
        "20260902T073000000000Z"
    )


def test_list_reports_preserves_index_order_and_narrow_summary(dashboard_service):
    service, index, _ = dashboard_service

    page = service.list_reports(limit=50)

    expected = sorted(
        index["reports"],
        key=lambda row: (row["generated_at"], row["report_id"]),
        reverse=True,
    )
    assert [item.report_id for item in page.items] == [
        row["report_id"] for row in expected
    ]
    assert page.items[0].decision_status.value == "ready"
    assert not hasattr(page.items[0], "json_path")


def test_report_detail_preserves_actions_reason_codes_and_t1_facts(dashboard_service):
    service, _, artifacts = dashboard_service

    detail = service.get_report_detail(_valid_report_id())
    payload = artifacts["report_payloads"][_valid_report_id()]

    assert detail.decision_status.value == payload["decision_status"]
    assert [action.model_dump() for action in detail.final_actions] == payload[
        "final_actions"
    ]
    assert (
        detail.opportunity_pool.candidates == payload["opportunity_pool"]["candidates"]
    )
    assert detail.opportunity_pool.candidate_count == payload["opportunity_pool"].get(
        "candidate_count", 0
    )


def test_review_detail_preserves_exact_result_enums_and_summary(dashboard_service):
    service, _, artifacts = dashboard_service

    detail = service.get_review_detail(_valid_review_id())
    payload = artifacts["review_payloads"][_valid_review_id()]

    assert [item.review_result.value for item in detail.reviewed_signals] == [
        "pending",
        "not_missed",
        "review_blocked",
    ]
    assert detail.summary.model_dump(exclude_unset=True) == payload["summary"]
    assert (
        detail.evaluation_horizon_trading_days
        == payload["evaluation_horizon_trading_days"]
    )


def test_data_quality_flattens_only_selected_report_frozen_gates_and_sanitizes_errors(
    dashboard_service,
):
    service, _, artifacts = dashboard_service

    result = service.get_data_quality(_valid_report_id())
    gate = artifacts["report_payloads"][_valid_report_id()]["data_integrity"][
        "source_gates"
    ]

    assert [row.gate_key for row in result.rows] == sorted(gate)
    assert result.rows[0].status.value == gate[sorted(gate)[0]]["status"]
    assert result.rows[0].observations[0].source == "tencent"
    rendered = result.model_dump_json()
    assert "/Users/fake/private/provider/raw.log" not in rendered
    assert "RAW_PROVIDER_RESPONSE=quota exceeded" not in rendered


def test_service_redacts_sensitive_keys_urls_paths_and_tracebacks(dashboard_service):
    service, _, artifacts = dashboard_service
    payload = artifacts["report_payloads"][_valid_report_id()]
    payload["inputs"] = {
        "api_key": "secret-value",
        "access_token": "token-value",
        "provider_url": "https://provider.example/raw?id=123",
        "nested": {
            "safe": "retained evidence",
            "error": "Traceback (most recent call last): /tmp/private.py",
        },
    }
    payload["warnings"] = [
        r"raw response at C:\\Users\\tester\\private.json",
        "request failed at https://provider.example/raw",
    ]
    artifacts["report_paths"][_valid_report_id()].write_text(
        json.dumps(payload) + "\n", encoding="utf-8"
    )

    rendered = service.get_report_detail(_valid_report_id()).model_dump_json()

    assert "retained evidence" in rendered
    for forbidden in (
        "api_key",
        "access_token",
        "provider_url",
        "secret-value",
        "token-value",
        "https://provider.example",
        "Traceback",
        "/tmp/private.py",
        r"C:\\Users\\tester",
    ):
        assert forbidden not in rendered


def test_service_reports_missing_and_invalid_artifacts_as_distinct_errors(
    dashboard_service,
):
    service, _, artifacts = dashboard_service
    from panfeng.dashboard.service import (
        ArtifactIdentityConflictError,
        ArtifactNotFoundError,
    )

    artifacts["report_paths"][_valid_report_id()].unlink()
    with pytest.raises(ArtifactNotFoundError):
        service.get_report_detail(_valid_report_id())

    replacement = artifacts["report_paths"][_valid_report_id()]
    replacement.parent.mkdir(parents=True, exist_ok=True)
    invalid_payload = dict(artifacts["report_payloads"][_valid_report_id()])
    invalid_payload["report_id"] = "wrong"
    replacement.write_text(json.dumps(invalid_payload) + "\n", encoding="utf-8")
    with pytest.raises(ArtifactIdentityConflictError):
        service.get_report_detail(_valid_report_id())


def test_service_does_not_read_mutable_source_status_or_recompute_actionability(
    dashboard_service, monkeypatch
):
    service, _, artifacts = dashboard_service
    payload = artifacts["report_payloads"][_valid_report_id()]
    payload["final_actions"][0]["executable"] = False
    payload["final_actions"][0]["classification"] = "today_actionable"
    artifacts["report_paths"][_valid_report_id()].write_text(
        json.dumps(payload) + "\n", encoding="utf-8"
    )

    def fail_if_called(*args, **kwargs):
        raise AssertionError("mutable source status must not be read")

    monkeypatch.setattr(
        service.repository, "list_source_status", fail_if_called, raising=False
    )
    detail = service.get_report_detail(_valid_report_id())
    assert detail.final_actions[0].executable is False
