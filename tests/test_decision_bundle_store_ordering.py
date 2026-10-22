from __future__ import annotations

import json
from pathlib import Path

import pytest

from panfeng.dashboard.decision_api import (
    DecisionBundleStore,
    DecisionNotFoundError,
)
from panfeng.reports.decision_bundle import build_decision_bundle

CANONICAL_CLOSE = "2026-09-14-close-20260914T095036399958Z"
CANONICAL_INTRADAY = "2026-09-14-intraday-20260914T050148111134Z"
NEXT_DAY_INTRADAY = "2026-09-15-intraday-20260915T043656488840Z"
VALIDATION_ARTIFACT = "2026-09-14-intraday-batch4-validation-v4"


def _payload() -> dict[str, object]:
    return {
        "data_integrity": {"status": "partial", "reason_codes": []},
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


def _write(root: Path, report_id: str) -> None:
    report_dir = root / report_id
    report_dir.mkdir(parents=True, exist_ok=True)
    bundle = build_decision_bundle(
        report_id=report_id,
        input_manifest_hash=f"sha256:{report_id}",
        status="partial",
        payload=_payload(),
    )
    (report_dir / "report.json").write_text(
        json.dumps(bundle.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )


def _store(tmp_path: Path, *report_ids: str) -> DecisionBundleStore:
    root = tmp_path / "v2"
    for report_id in report_ids:
        _write(root, report_id)
    return DecisionBundleStore(root)


def test_latest_prefers_later_session_on_same_trade_date(tmp_path):
    """同一交易日，收盘决策必须盖过盘中决策。

    目录名字典序里 `intraday` > `close`，所以按名字排序会把盘中当成最新。
    这条钉住：最新必须按生成时刻判定，而不是按目录名。
    """
    store = _store(tmp_path, CANONICAL_CLOSE, CANONICAL_INTRADAY)

    assert store.latest().report_id == CANONICAL_CLOSE


def test_latest_prefers_later_trade_date_over_later_session(tmp_path):
    """跨交易日时，交易日优先：次日盘中盖过前一日收盘。"""
    store = _store(tmp_path, CANONICAL_CLOSE, NEXT_DAY_INTRADAY)

    assert store.latest().report_id == NEXT_DAY_INTRADAY


def test_latest_ignores_non_canonical_validation_artifacts(tmp_path):
    """手工验证工件不得被当成最新决策。

    `2026-09-14-intraday-batch4-validation-v4` 这类目录名不是 `make_report_id`
    产物，字典序里 `b` > `2` 会让它压过同日所有真实产物。
    """
    store = _store(tmp_path, CANONICAL_CLOSE, CANONICAL_INTRADAY, VALIDATION_ARTIFACT)

    assert store.latest().report_id == CANONICAL_CLOSE


def test_latest_orders_same_session_by_generated_at(tmp_path):
    """同一交易日同一时段的重跑，取生成时刻更晚的一份。"""
    older = "2026-09-14-close-20260914T084000000000Z"
    newer = "2026-09-14-close-20260914T095000000000Z"
    store = _store(tmp_path, older, newer)

    assert store.latest().report_id == newer


def test_latest_is_fail_closed_when_only_non_canonical_ids_exist(tmp_path):
    """没有规范命名工件时不能猜一个出来，必须报 not_found。"""
    store = _store(tmp_path, VALIDATION_ARTIFACT, "decision-2026-09-04-close")

    with pytest.raises(DecisionNotFoundError):
        store.latest()


def test_non_canonical_id_still_loads_by_id(tmp_path):
    """验证工件仍然可以按 id 单独读取，只是不参与"最新"竞争。"""
    store = _store(tmp_path, CANONICAL_CLOSE, VALIDATION_ARTIFACT)

    assert store.load(VALIDATION_ARTIFACT).report_id == VALIDATION_ARTIFACT


def test_list_report_ids_puts_canonical_first_in_recency_order(tmp_path):
    """列表顺序：先按真实先后排规范工件，非规范工件排在最后。"""
    store = _store(
        tmp_path,
        CANONICAL_INTRADAY,
        NEXT_DAY_INTRADAY,
        VALIDATION_ARTIFACT,
        CANONICAL_CLOSE,
    )

    assert store.list_report_ids() == (
        NEXT_DAY_INTRADAY,
        CANONICAL_CLOSE,
        CANONICAL_INTRADAY,
        VALIDATION_ARTIFACT,
    )
