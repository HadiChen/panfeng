"""v2 决策列表必须能分页，而且分页不能改变排序、不能漏项或重复。

列表此前一次返回全部工件。工件随每个交易日的心跳增长，前端拿到的响应会
一路变大 —— 而 v1 的 ``/reports`` 早就有 ``limit`` + ``cursor``。

这里的游标就是上一页最后一项的 ``report_id``：排序键
``(trade_date, generated_at, session)`` 可能并列，而 ``report_id`` 唯一，
用它定位不会在并列处漏项或重复。游标非法时 fail-closed，绝不猜一个位置。
"""

from __future__ import annotations

import json
from datetime import date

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


INTRADAY_0914 = "2026-09-14-intraday-20260914T050148111134Z"
CLOSE_0914 = "2026-09-14-close-20260914T095036399958Z"
INTRADAY_0915 = "2026-09-15-intraday-20260915T043656488840Z"
CLOSE_0915 = "2026-09-15-close-20260915T095036399958Z"
CLOSE_0916 = "2026-09-16-close-20260916T095036399958Z"

ALL_IDS = (INTRADAY_0914, CLOSE_0914, INTRADAY_0915, CLOSE_0915, CLOSE_0916)

# 列表按 (trade_date, generated_at, session) 降序：同一天里 close 晚于 intraday。
DESCENDING = (CLOSE_0916, CLOSE_0915, INTRADAY_0915, CLOSE_0914, INTRADAY_0914)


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


def _service(tmp_path) -> DecisionProjectionService:
    root = tmp_path / "v2"
    for report_id in ALL_IDS:
        _write(root, report_id)
    return DecisionProjectionService(DecisionBundleStore(root))


def _client(tmp_path) -> TestClient:
    service = _service(tmp_path)
    config = DashboardConfig(
        project_root=tmp_path,
        database_path=tmp_path / "missing.duckdb",
        daily_reports_root=tmp_path / "reports" / "daily",
        static_root=tmp_path / "web" / "dist",
    )
    return TestClient(create_dashboard_app(config, decision_service=service))


def test_paging_walks_the_whole_list_without_gaps_or_repeats(tmp_path):
    service = _service(tmp_path)

    seen: list[str] = []
    cursor = None
    for _ in range(len(ALL_IDS) + 2):
        page = service.list_decisions(limit=2, cursor=cursor)
        seen.extend(item.report_id for item in page.items)
        cursor = page.next_cursor
        if cursor is None:
            break

    assert tuple(seen) == DESCENDING


def test_cursor_is_the_last_item_of_the_page(tmp_path):
    page = _service(tmp_path).list_decisions(limit=2)

    assert [item.report_id for item in page.items] == list(DESCENDING[:2])
    assert page.next_cursor == DESCENDING[1]


def test_the_last_page_carries_no_cursor(tmp_path):
    page = _service(tmp_path).list_decisions(limit=len(ALL_IDS))

    assert len(page.items) == len(ALL_IDS)
    assert page.next_cursor is None


def test_filters_apply_before_paging(tmp_path):
    """筛选后的第二页不能混进被过滤掉的工件。"""
    page = _service(tmp_path).list_decisions(
        DecisionFilters(trade_date=date(2026, 9, 14)), limit=1
    )

    assert [item.report_id for item in page.items] == [CLOSE_0914]
    assert page.next_cursor == CLOSE_0914


def test_an_unknown_cursor_is_rejected(tmp_path):
    with pytest.raises(DecisionFilterError):
        _service(tmp_path).list_decisions(limit=2, cursor="not-a-known-report")


@pytest.mark.parametrize("limit", [0, -1, 501])
def test_limit_bounds_are_enforced(tmp_path, limit):
    with pytest.raises(DecisionFilterError):
        _service(tmp_path).list_decisions(limit=limit)


def test_the_endpoint_pages_with_limit_and_cursor(tmp_path):
    client = _client(tmp_path)

    first = client.get("/api/v1/decisions", params={"limit": 2})
    assert first.status_code == 200
    body = first.json()
    assert [item["report_id"] for item in body["items"]] == list(DESCENDING[:2])

    second = client.get(
        "/api/v1/decisions",
        params={"limit": 2, "cursor": body["next_cursor"]},
    )
    assert second.status_code == 200
    assert [item["report_id"] for item in second.json()["items"]] == list(
        DESCENDING[2:4]
    )


def test_the_endpoint_rejects_an_unknown_cursor(tmp_path):
    response = _client(tmp_path).get("/api/v1/decisions", params={"cursor": "nope"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "decision_filter_invalid"
