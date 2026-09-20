from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from panfeng.dashboard.api import create_dashboard_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.dashboard.decision_api import (
    DecisionBundleStore,
    DecisionFilterError,
    DecisionFilters,
    DecisionProjectionService,
)


CLOSE_0914 = "2026-09-14-close-20260914T095036399958Z"
INTRADAY_0914 = "2026-09-14-intraday-20260914T050148111134Z"
INTRADAY_0915 = "2026-09-15-intraday-20260915T043656488840Z"
VALIDATION_ARTIFACT = "2026-09-14-intraday-batch4-validation-v4"


def _payload(status: str = "ready") -> dict[str, object]:
    return {
        "data_integrity": {"status": status, "reason_codes": []},
        "market_state": {"status": "unknown", "trade_date": "2026-09-14"},
        "sector_state": {"stage": "rotation"},
        "strategy_candidates": [],
        "position_actions": [],
        "execution_plan": {"action_type": "no_action", "executable": False},
        "t1_plan": {"buy_day": "tomorrow"},
        "review_hooks": {"horizon": 3},
        "canonical_objects": [],
        "source_dates": {"daily": "2026-09-14"},
        "evidence_refs": [],
        "transition_history": [],
        "account_constraints": {"cash_available": 100000},
    }


def _write(root, report_id: str, status: str = "ready") -> None:
    from panfeng.reports.decision_bundle import build_decision_bundle

    import json

    report_dir = root / report_id
    report_dir.mkdir(parents=True, exist_ok=True)
    bundle = build_decision_bundle(
        report_id=report_id,
        input_manifest_hash=f"sha256:{report_id}",
        status=status,
        payload=_payload(status),
    )
    (report_dir / "report.json").write_text(
        json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )


def _service(tmp_path, *specs) -> DecisionProjectionService:
    root = tmp_path / "v2"
    for spec in specs:
        if isinstance(spec, tuple):
            _write(root, spec[0], spec[1])
        else:
            _write(root, spec)
    return DecisionProjectionService(DecisionBundleStore(root))


def _ids(service: DecisionProjectionService, filters=None) -> tuple[str, ...]:
    return tuple(item.report_id for item in service.list_decisions(filters).items)


ALL_SPECS = (
    (CLOSE_0914, "ready"),
    (INTRADAY_0914, "partial"),
    (INTRADAY_0915, "blocked"),
    VALIDATION_ARTIFACT,
)


def test_summary_carries_canonical_identity(tmp_path):
    """v1 的 ReportSummary 有 trade_date/session/generated_at，v2 之前全缺。

    v2 只能靠目录名 iterdir 全扫，没有身份字段可按日期或时段筛选。
    """
    service = _service(tmp_path, *ALL_SPECS)

    summary = service.list_decisions().items[0]

    assert summary.trade_date == date(2026, 9, 15)
    assert summary.session == "intraday"
    assert summary.generated_at == datetime(
        2026, 9, 15, 4, 36, 56, 488840, tzinfo=timezone.utc
    )


def test_summary_identity_is_none_for_non_canonical_id(tmp_path):
    """手工验证工件解析不出身份，必须显式为 None 而不是猜一个日期。"""
    service = _service(tmp_path, VALIDATION_ARTIFACT)

    summary = service.list_decisions().items[0]

    assert summary.trade_date is None
    assert summary.session is None
    assert summary.generated_at is None


def test_list_decisions_filters_by_trade_date(tmp_path):
    service = _service(tmp_path, *ALL_SPECS)

    assert _ids(service, DecisionFilters(trade_date=date(2026, 9, 14))) == (
        CLOSE_0914,
        INTRADAY_0914,
    )


def test_list_decisions_filters_by_date_range(tmp_path):
    service = _service(tmp_path, *ALL_SPECS)

    filters = DecisionFilters(
        trade_date_from=date(2026, 9, 15), trade_date_to=date(2026, 9, 15)
    )

    assert _ids(service, filters) == (INTRADAY_0915,)


def test_list_decisions_filters_by_session(tmp_path):
    service = _service(tmp_path, *ALL_SPECS)

    assert _ids(service, DecisionFilters(session="close")) == (CLOSE_0914,)


def test_list_decisions_filters_by_status(tmp_path):
    service = _service(tmp_path, *ALL_SPECS)

    assert _ids(service, DecisionFilters(status="blocked")) == (INTRADAY_0915,)


def test_identity_filters_never_match_non_canonical_artifacts(tmp_path):
    """按身份筛选时，解析不出身份的工件不能命中 —— 它不是"哪一天"的决策。"""
    service = _service(tmp_path, *ALL_SPECS)

    assert _ids(service, DecisionFilters(trade_date=date(2026, 9, 14))) == (
        CLOSE_0914,
        INTRADAY_0914,
    )
    assert _ids(service, DecisionFilters(session="intraday")) == (
        INTRADAY_0915,
        INTRADAY_0914,
    )
    assert VALIDATION_ARTIFACT in _ids(service)


def test_filters_reject_invalid_session(tmp_path):
    with pytest.raises(DecisionFilterError):
        DecisionFilters(session="noon")


def test_filters_reject_inverted_date_range(tmp_path):
    with pytest.raises(DecisionFilterError):
        DecisionFilters(
            trade_date_from=date(2026, 9, 15), trade_date_to=date(2026, 9, 14)
        )


def test_filters_reject_unknown_status(tmp_path):
    with pytest.raises(DecisionFilterError):
        DecisionFilters(status="half_ready")


def _client(tmp_path):
    service = _service(tmp_path, *ALL_SPECS)
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    return TestClient(create_dashboard_app(config, decision_service=service))


def test_decisions_endpoint_accepts_identity_filters(tmp_path):
    response = _client(tmp_path).get(
        "/api/v1/decisions", params={"trade_date": "2026-09-14"}
    )

    assert response.status_code == 200
    assert [item["report_id"] for item in response.json()["items"]] == [
        CLOSE_0914,
        INTRADAY_0914,
    ]


def test_decisions_endpoint_rejects_invalid_filter(tmp_path):
    response = _client(tmp_path).get("/api/v1/decisions", params={"session": "noon"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "decision_filter_invalid"
