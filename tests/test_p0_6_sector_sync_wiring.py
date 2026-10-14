"""P0-6 验收（TODO.md:235）：sector_sync 生产链接线。

`evaluate_sector_sync`（`panfeng/regime/sector_sync.py`）已实现全部
fail-closed 语义（缺 sector/core probe、日期不符、窗口不一致、非双源、
板块退潮 → unknown/not_synchronized），`signal_input` 每行也已调用并把
`sector_sync` / `sector_sync_status` / `sector_sync_reason_codes` /
`sector_sync_evidence_refs` 写进行内。本文件钉住剩下的两半：

1. **候选投影**——行内的同步状态明细必须随候选进 bundle 工件
   （`auxiliary_evidence`，只展示不改动作的约定字段），缺失即缺席不伪造；
2. **求值消费**——`trend_reclaim_vwap` 的 required 条件 `sector_sync`
   读的是行内真值：False → 条件 failed（不是 unknown），缺失 → unknown，
   两者都不得让 setup 成为 signal。
"""

from __future__ import annotations

from typing import Any, cast

from panfeng.automation.v2_pipeline import (
    _AUXILIARY_EVIDENCE_FIELDS,
    _RISK_INPUT_FIELDS,
    build_v2_candidates_from_signal_input,
)
from panfeng.strategies.setup_evaluator import SetupType, evaluate_setup


def _row(**overrides: object) -> dict[str, Any]:
    # 结构分类为 trend_reclaim：close>=ma60、ma5>ma20、ma5/ma20 斜率 up、
    # ma60 斜率 flat/down。该阶段路由到 trend_reclaim_vwap，其 required 含
    # sector_sync——本测试要盯的就是这条链。
    row = {
        "code": "000603.SZ",
        "name": "sample",
        "trade_date": "2026-09-10",
        "close": 106.0,
        "ma5": 102.0,
        "ma20": 100.0,
        "ma60": 101.0,
        "ma5_slope_pct_5d": 0.3,
        "ma20_slope_pct_5d": 0.1,
        "ma60_slope_pct_5d": -0.05,
        "ma_convergence_score": 2.0,
        "prior_high_20": 103.0,
        "volume_ratio_5": 1.1,
        "structure_trigger_price": 101.0,
        "invalidation_price": 95.0,
        "market_regime": "trend",
        "sector_stage": "leading",
        "sector_code": "882001.WI",
        "intraday_vwap": 104.0,
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "structure_provenance": ["fact:000603.SZ:2026-09-10"],
        "sector_sync": True,
        "sector_sync_status": "synchronized",
        "sector_sync_reason_codes": ["sector_and_core_vwap_path_confirmed"],
        "sector_sync_evidence_refs": ["probe:sha256:" + "a" * 64],
    }
    row.update(overrides)
    return row


# ---- 候选投影：同步状态明细必须随工件落盘 -------------------------------


def _auxiliary_evidence(candidate: dict[str, object]) -> dict[str, object]:
    auxiliary = candidate["auxiliary_evidence"]
    assert isinstance(auxiliary, dict)
    return cast(dict[str, object], auxiliary)


def test_candidate_carries_sector_sync_evidence_from_row() -> None:
    candidates = build_v2_candidates_from_signal_input(
        {"mode": "intraday", "rows": [_row()]}
    )
    assert len(candidates) == 1
    auxiliary = _auxiliary_evidence(candidates[0])
    assert auxiliary["sector_sync_status"] == "synchronized"
    assert auxiliary["sector_sync_reason_codes"] == [
        "sector_and_core_vwap_path_confirmed"
    ]
    assert auxiliary["sector_sync_evidence_refs"] == ["probe:sha256:" + "a" * 64]


def test_row_without_sector_sync_leaves_candidate_keys_absent() -> None:
    # 缺证据不伪造：行内没有同步状态时，候选不得补 default 值。
    row = _row()
    for key in (
        "sector_sync",
        "sector_sync_status",
        "sector_sync_reason_codes",
        "sector_sync_evidence_refs",
    ):
        del row[key]
    candidates = build_v2_candidates_from_signal_input(
        {"mode": "intraday", "rows": [row]}
    )
    auxiliary = _auxiliary_evidence(candidates[0])
    for key in (
        "sector_sync_status",
        "sector_sync_reason_codes",
        "sector_sync_evidence_refs",
    ):
        assert key not in auxiliary


def test_sector_sync_detail_is_display_only_not_risk_input() -> None:
    # 约定：明细只进 auxiliary_evidence，绝不进 _RISK_INPUT_FIELDS——
    # 展示同步状态不得绕过 setup required 条件直接改硬动作。
    for field in (
        "sector_sync",
        "sector_sync_status",
        "sector_sync_reason_codes",
        "sector_sync_evidence_refs",
    ):
        assert field not in _RISK_INPUT_FIELDS
    assert "sector_sync_status" in _AUXILIARY_EVIDENCE_FIELDS
    assert "sector_sync_reason_codes" in _AUXILIARY_EVIDENCE_FIELDS
    assert "sector_sync_evidence_refs" in _AUXILIARY_EVIDENCE_FIELDS


# ---- 求值消费：required 条件读行内真值 ------------------------------------


def _sector_sync_condition(features: dict[str, Any]) -> dict[str, Any]:
    evaluation = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        features,
        t1_context={"sellable_quantity": 0},
    )
    payload = evaluation.to_dict()
    raw_conditions = payload.get("conditions", [])
    assert isinstance(raw_conditions, list)
    conditions: dict[str, Any] = {
        cast(dict[str, Any], item)["name"]: item for item in raw_conditions
    }
    assert "sector_sync" in conditions, payload
    return cast(dict[str, Any], conditions["sector_sync"])


def test_sector_sync_false_fails_required_condition_not_unknown() -> None:
    condition = _sector_sync_condition(_row(sector_sync=False))
    assert condition["state"] == "failed"


def test_sector_sync_missing_is_unknown_condition() -> None:
    row = _row()
    del row["sector_sync"]
    condition = _sector_sync_condition(row)
    assert condition["state"] == "unknown"


def test_sector_sync_false_blocks_signal_in_full_candidate_path() -> None:
    # 端到端半链：行内 sector_sync=False 时，trend_reclaim_vwap 的求值不得
    # 到达 signal——required 失败即阻断，而不是留着让下游救。
    candidates = build_v2_candidates_from_signal_input(
        {"mode": "intraday", "rows": [_row(sector_sync=False)]}
    )
    candidate = candidates[0]
    assert candidate["setup_type"] == SetupType.TREND_RECLAIM_VWAP.value
    evaluation = candidate["setup_evaluation"]
    assert isinstance(evaluation, dict)
    assert evaluation["status"] != "signal"
    raw_conditions = evaluation["conditions"]
    assert isinstance(raw_conditions, list)
    condition = {cast(dict[str, Any], item)["name"]: item for item in raw_conditions}[
        "sector_sync"
    ]
    assert cast(dict[str, Any], condition)["state"] == "failed"
