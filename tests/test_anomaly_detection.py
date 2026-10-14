"""P2-7 异常检测引擎测试（TODO 683 行 8 条规则）。

夹具按真实工件形状编：data/reports/v2/<date>-close-*/report.json 的
strategy_candidates / position_actions 结构，词汇表来自 contracts.ActionType、
signal_candidate.SIGNAL_CLASSIFICATIONS 与真实 report.json 观测值。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from panfeng.reports.anomaly import (
    ANOMALY_RULES,
    detect_anomalies,
)


def _candidate(
    code: str,
    *,
    trade_date: str,
    strategy_id: str = "trend_v2",
    structure_stage: str | None = "prelaunch_turn",
    signal_stage: str | None = "prelaunch_turn",
    setup_status: str = "watch",
    classification: str = "watch_only",
    current_price: float | None = 10.0,
    invalidation_price: float | None = 9.0,
    reason_codes: list[str] | None = None,
    evidence: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "object_type": "signal_candidate",
        "code": code,
        "symbol": code,
        "name": f"name-{code}",
        "trade_date": trade_date,
        "strategy_id": strategy_id,
        "setup_type": "prelaunch_turn",
        "structure_stage": structure_stage,
        "signal_stage": signal_stage,
        "setup_status": setup_status,
        "classification": classification,
        "current_price": current_price,
        "invalidation_price": invalidation_price,
        "reason_codes": list(reason_codes or ()),
        "evidence": list(evidence or ()),
        "evidence_refs": [
            ref for item in (evidence or ()) for ref in item.get("evidence_refs", ())
        ],
    }


def _evidence(
    evidence_id: str,
    *,
    kind: str = "structure",
    source: str = "hithink",
    status: str = "available",
    refs: tuple[str, ...] = (),
) -> dict[str, Any]:
    return {
        "object_type": "evidence",
        "evidence_id": evidence_id,
        "kind": kind,
        "source": source,
        "status": status,
        "confidence": 0.8,
        "data_date": evidence_id.split(":")[2] if evidence_id.count(":") >= 2 else None,
        "evidence_refs": list(refs),
    }


def _position_action(
    code: str,
    *,
    trade_date: str,
    action_type: str,
    executable: bool = True,
    sellable_quantity: float = 0.0,
    quantity: float = 100.0,
) -> dict[str, Any]:
    return {
        "object_type": "position_action",
        "account_id": "paper-account-001",
        "code": code,
        "trade_date": trade_date,
        "action_type": action_type,
        "classification": "confirmed_entry",
        "executable": executable,
        "sellable_quantity": sellable_quantity,
        "quantity": quantity,
        "reason_codes": [],
    }


def _report(
    trade_date: str,
    *,
    candidates: list[dict[str, Any]] | None = None,
    actions: list[dict[str, Any]] | None = None,
    data_integrity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "report_type": "v2_close_report",
        "report_id": f"v2-{trade_date}",
        "trade_date": trade_date,
        "research_only": True,
        "strategy_candidates": list(candidates or ()),
        "position_actions": list(actions or ()),
        "final_actions": [],
        "data_integrity": dict(data_integrity or {"status": "available"}),
    }


def _codes(result: Mapping[str, Any], rule_id: str) -> set[str]:
    return {row["code"] for row in result["anomalies"] if row["rule_id"] == rule_id}


# ---------------------------------------------------------------------------
# 输入校验（fail-closed）
# ---------------------------------------------------------------------------


def test_rejects_empty_reports() -> None:
    with pytest.raises(ValueError, match="reports"):
        detect_anomalies([])


def test_rejects_duplicate_or_unordered_trade_dates() -> None:
    with pytest.raises(ValueError, match="trade_date"):
        detect_anomalies([_report("2026-10-13"), _report("2026-10-12")])
    with pytest.raises(ValueError, match="trade_date"):
        detect_anomalies([_report("2026-10-13"), _report("2026-10-13")])


def test_rejects_non_mapping_report_entries() -> None:
    with pytest.raises(ValueError, match="mapping"):
        detect_anomalies(["not-a-report"])  # type: ignore[list-item]


def test_rule_ids_are_stable() -> None:
    assert ANOMALY_RULES == frozenset(
        {
            "duplicate_round_trip",
            "state_jitter",
            "same_day_conflicting_actions",
            "today_buy_marked_sellable",
            "missing_data_as_signal",
            "correlated_indicator_double_count",
            "condition_overload_no_signal",
            "stale_narrative_vs_price",
        }
    )


# ---------------------------------------------------------------------------
# 规则 1：同一标的重复开平仓
# ---------------------------------------------------------------------------


def test_duplicate_round_trip_detected_on_buy_sell_rebuy() -> None:
    reports = [
        _report(
            "2026-10-10",
            actions=[
                _position_action(
                    "000426.SZ", trade_date="2026-10-10", action_type="open"
                )
            ],
        ),
        _report(
            "2026-10-11",
            actions=[
                _position_action(
                    "000426.SZ", trade_date="2026-10-11", action_type="exit"
                )
            ],
        ),
        _report(
            "2026-10-12",
            actions=[
                _position_action(
                    "000426.SZ", trade_date="2026-10-12", action_type="open"
                )
            ],
        ),
    ]
    result = detect_anomalies(reports)
    assert "000426.SZ" in _codes(result, "duplicate_round_trip")
    row = next(r for r in result["anomalies"] if r["rule_id"] == "duplicate_round_trip")
    assert row["observed_dates"] == ["2026-10-10", "2026-10-11", "2026-10-12"]


def test_single_round_trip_is_not_flagged() -> None:
    reports = [
        _report(
            "2026-10-10",
            actions=[
                _position_action(
                    "000426.SZ", trade_date="2026-10-10", action_type="open"
                )
            ],
        ),
        _report(
            "2026-10-11",
            actions=[
                _position_action(
                    "000426.SZ", trade_date="2026-10-11", action_type="exit"
                )
            ],
        ),
    ]
    result = detect_anomalies(reports)
    assert result["anomalies"] == []


# ---------------------------------------------------------------------------
# 规则 2：相邻日期状态抖动
# ---------------------------------------------------------------------------


def test_state_jitter_detected_on_a_b_a_alternation() -> None:
    reports = [
        _report(
            "2026-10-10",
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date="2026-10-10",
                    structure_stage="prelaunch_turn",
                    signal_stage="prelaunch_turn",
                )
            ],
        ),
        _report(
            "2026-10-11",
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date="2026-10-11",
                    structure_stage="breakdown",
                    signal_stage="breakdown",
                )
            ],
        ),
        _report(
            "2026-10-12",
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date="2026-10-12",
                    structure_stage="prelaunch_turn",
                    signal_stage="prelaunch_turn",
                )
            ],
        ),
    ]
    result = detect_anomalies(reports)
    assert "000426.SZ" in _codes(result, "state_jitter")


def test_monotonic_stage_progression_is_not_jitter() -> None:
    stages = ["prelaunch_turn", "trend_extension", "trend_extension"]
    reports = [
        _report(
            trade_date,
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date=trade_date,
                    structure_stage=stage,
                    signal_stage=stage,
                )
            ],
        )
        for trade_date, stage in zip(("2026-10-10", "2026-10-11", "2026-10-12"), stages)
    ]
    result = detect_anomalies(reports)
    assert _codes(result, "state_jitter") == set()


# ---------------------------------------------------------------------------
# 规则 3：同日互斥动作
# ---------------------------------------------------------------------------


def test_same_day_conflicting_actions_detected() -> None:
    reports = [
        _report(
            "2026-10-12",
            actions=[
                _position_action(
                    "000426.SZ", trade_date="2026-10-12", action_type="open"
                ),
                _position_action(
                    "000426.SZ", trade_date="2026-10-12", action_type="exit"
                ),
            ],
        )
    ]
    result = detect_anomalies(reports)
    assert "000426.SZ" in _codes(result, "same_day_conflicting_actions")


def test_buy_and_sell_on_different_days_is_not_conflict() -> None:
    reports = [
        _report(
            "2026-10-10",
            actions=[
                _position_action(
                    "000426.SZ", trade_date="2026-10-10", action_type="open"
                )
            ],
        ),
        _report(
            "2026-10-11",
            actions=[
                _position_action(
                    "000426.SZ", trade_date="2026-10-11", action_type="exit"
                )
            ],
        ),
    ]
    result = detect_anomalies(reports)
    assert _codes(result, "same_day_conflicting_actions") == set()


# ---------------------------------------------------------------------------
# 规则 4：当日买入误作可卖
# ---------------------------------------------------------------------------


def test_today_buy_marked_sellable_detected_without_prior_lots() -> None:
    reports = [
        _report(
            "2026-10-12",
            actions=[
                _position_action(
                    "000426.SZ",
                    trade_date="2026-10-12",
                    action_type="open",
                    sellable_quantity=100.0,
                )
            ],
        )
    ]
    result = detect_anomalies(
        reports,
        lots_by_code={"000426.SZ": [{"trade_date": "2026-10-12", "quantity": 100.0}]},
    )
    assert "000426.SZ" in _codes(result, "today_buy_marked_sellable")


def test_sellable_backed_by_prior_lots_is_clean() -> None:
    reports = [
        _report(
            "2026-10-12",
            actions=[
                _position_action(
                    "000426.SZ",
                    trade_date="2026-10-12",
                    action_type="add",
                    sellable_quantity=100.0,
                )
            ],
        )
    ]
    result = detect_anomalies(
        reports,
        lots_by_code={"000426.SZ": [{"trade_date": "2026-10-09", "quantity": 100.0}]},
    )
    assert _codes(result, "today_buy_marked_sellable") == set()


def test_buy_with_sellable_but_missing_ledger_entry_is_flagged() -> None:
    reports = [
        _report(
            "2026-10-12",
            actions=[
                _position_action(
                    "000426.SZ",
                    trade_date="2026-10-12",
                    action_type="open",
                    sellable_quantity=100.0,
                )
            ],
        )
    ]
    result = detect_anomalies(reports, lots_by_code={})
    assert "000426.SZ" in _codes(result, "today_buy_marked_sellable")


# ---------------------------------------------------------------------------
# 规则 5：缺失数据被解释为利多/利空
# ---------------------------------------------------------------------------


def test_actionable_candidate_with_blocked_evidence_is_flagged() -> None:
    reports = [
        _report(
            "2026-10-12",
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date="2026-10-12",
                    classification="today_actionable",
                    evidence=[
                        _evidence("ev:000426.SZ:2026-10-12:structure", status="blocked")
                    ],
                )
            ],
        )
    ]
    result = detect_anomalies(reports)
    assert "000426.SZ" in _codes(result, "missing_data_as_signal")


def test_watch_only_candidate_with_blocked_evidence_is_clean() -> None:
    reports = [
        _report(
            "2026-10-12",
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date="2026-10-12",
                    classification="watch_only",
                    evidence=[
                        _evidence("ev:000426.SZ:2026-10-12:structure", status="blocked")
                    ],
                )
            ],
        )
    ]
    result = detect_anomalies(reports)
    assert _codes(result, "missing_data_as_signal") == set()


# ---------------------------------------------------------------------------
# 规则 6：相关指标重复计入
# ---------------------------------------------------------------------------


def test_duplicate_kind_source_pair_is_double_count() -> None:
    reports = [
        _report(
            "2026-10-12",
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date="2026-10-12",
                    evidence=[
                        _evidence(
                            "ev:000426.SZ:2026-10-12:structure",
                            refs=("fact:000426.SZ:2026-10-12",),
                        ),
                        _evidence(
                            "ev:000426.SZ:2026-10-12:structure-b",
                            refs=("fact:000426.SZ:2026-10-11",),
                        ),
                    ],
                )
            ],
        )
    ]
    result = detect_anomalies(reports)
    assert "000426.SZ" in _codes(result, "correlated_indicator_double_count")


def test_provenance_sharing_across_kinds_is_clean() -> None:
    """真实工件形态：不同 kind 的证据共享溯源引用是设计使然，不算重复计入。"""
    shared = ("fact:000426.SZ:2026-10-12", "probe:sha256:abc")
    reports = [
        _report(
            "2026-10-12",
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date="2026-10-12",
                    evidence=[
                        _evidence("ev:000426.SZ:2026-10-12:structure", refs=shared),
                        _evidence(
                            "ev:000426.SZ:2026-10-12:volatility",
                            kind="volatility",
                            refs=shared,
                        ),
                    ],
                )
            ],
        )
    ]
    result = detect_anomalies(reports)
    assert _codes(result, "correlated_indicator_double_count") == set()


# ---------------------------------------------------------------------------
# 规则 7：条件过多导致长期无信号
# ---------------------------------------------------------------------------


def _no_signal_report(trade_date: str, failed: int) -> dict[str, Any]:
    reasons = [f"condition_failed:cond_{i}" for i in range(failed)]
    return _report(
        trade_date,
        candidates=[
            _candidate(
                "000426.SZ",
                trade_date=trade_date,
                classification="watch_only",
                reason_codes=reasons,
            )
        ],
    )


def test_condition_overload_detected_after_threshold_days() -> None:
    dates = ["2026-10-09", "2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"]
    reports = [_no_signal_report(d, failed=5) for d in dates]
    result = detect_anomalies(reports, no_signal_min_days=5)
    assert _codes(result, "condition_overload_no_signal") == {"000426.SZ"}


def test_few_failed_conditions_or_short_streak_is_clean() -> None:
    dates = ["2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15", "2026-10-16"]
    reports = [_no_signal_report(d, failed=2) for d in dates]
    result = detect_anomalies(reports, no_signal_min_days=5)
    assert result["anomalies"] == []


# ---------------------------------------------------------------------------
# 规则 8：价格失效但叙事维持旧阶段
# ---------------------------------------------------------------------------


def test_stale_narrative_detected_when_price_below_invalidation() -> None:
    reports = [
        _report(
            trade_date,
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date=trade_date,
                    structure_stage="prelaunch_turn",
                    signal_stage="prelaunch_turn",
                    current_price=8.5,
                    invalidation_price=9.0,
                )
            ],
        )
        for trade_date in ("2026-10-12", "2026-10-13")
    ]
    result = detect_anomalies(reports, stale_narrative_days=2)
    assert "000426.SZ" in _codes(result, "stale_narrative_vs_price")


def test_price_below_invalidation_with_breakdown_stage_is_consistent() -> None:
    reports = [
        _report(
            trade_date,
            candidates=[
                _candidate(
                    "000426.SZ",
                    trade_date=trade_date,
                    structure_stage="breakdown",
                    signal_stage="breakdown",
                    current_price=8.5,
                    invalidation_price=9.0,
                )
            ],
        )
        for trade_date in ("2026-10-12", "2026-10-13")
    ]
    result = detect_anomalies(reports, stale_narrative_days=2)
    assert result["anomalies"] == []


# ---------------------------------------------------------------------------
# 真实形状冒烟：观测到的真实工件最小形状不应崩溃、不应误报
# ---------------------------------------------------------------------------


def test_real_shape_smoke_from_2026_10_13_close() -> None:
    """10-13 真实收盘：8 个 watch_only 候选、no_action 动作——不应产生任何异常。"""
    import json

    report = json.load(
        open(
            "data/reports/v2/2026-10-13-close-20261013T093203000000Z/report.json",
            encoding="utf-8",
        )
    )
    result = detect_anomalies([report])
    assert result["reports_scanned"] == 1
    assert result["research_only"] is True
    # 单日报告无法构成跨日异常（抖动/重复开平仓/长期无信号都需要 >= 2 日窗口）
    assert result["anomalies"] == []
