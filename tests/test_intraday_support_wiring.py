"""P0-5 验收（TODO.md:191）：日内支撑分层的生产链接线。

模块层语义由 ``tests/test_intraday_support.py`` 钉住；本文件钉住两半生产链：

1. **窗口 VWAP 投影**——probe 工件的 30m 窗口 VWAP（``windows.30m.vwap``）与
   ``last_above_window_vwap`` 经双源一致后落进 signal-input 行的
   ``window_vwap`` / ``last_above_window_vwap`` 键；不一致或旧工件缺摘要时
   键不出现（日内支撑的窗口层届时缺席，不伪造）；
2. **候选投影**——行内 ``intraday_support``（五层三态 + 证据族）随候选进
   bundle 工件的 ``auxiliary_evidence``（只展示约定），绝不进
   ``_RISK_INPUT_FIELDS``。
"""

from __future__ import annotations

import ast
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from panfeng.automation.signal_input import _intraday_features_from_artifacts
from panfeng.automation.v2_pipeline import (
    _AUXILIARY_EVIDENCE_FIELDS,
    _RISK_INPUT_FIELDS,
    build_v2_candidates_from_signal_input,
)

TRADE_DATE = date(2026, 9, 15)
THSCODE = "000603.SZ"


def _source(
    *,
    vwap: float,
    window_vwap: object,
    above_window_vwap: object,
    made_new_low_30m: bool = False,
) -> dict[str, Any]:
    return {
        "source": "tencent" if vwap == 10.0 else "akshare",
        "date": "20260915",
        "last": 10.0,
        "high": 10.1,
        "low": 9.9,
        "vwap": vwap,
        "last_above_vwap": True,
        "windows": {
            "15m": {
                "available": True,
                "points": 15,
                "start_time": "143100",
                "end_time": "150000",
                "made_new_low": False,
                "vwap": 10.0,
                "last_above_window_vwap": True,
            },
            "30m": {
                "available": True,
                "points": 30,
                "start_time": "130000",
                "end_time": "150000",
                "made_new_low": made_new_low_30m,
                "vwap": window_vwap,
                "last_above_window_vwap": above_window_vwap,
            },
        },
    }


def _artifact(
    *,
    tencent_window_vwap: object = 10.0,
    akshare_window_vwap: object = 10.0,
    tencent_above_window: object = True,
    akshare_above_window: object = True,
) -> SimpleNamespace:
    """双源 probe 工件：validation 四字段全 available，窗口终点一致。"""

    content: dict[str, Any] = {
        "thscode": THSCODE,
        "trade_date": "20260915",
        "validation": {
            "status": "available",
            "allowed_for_signal": True,
            "field_status": {
                "vwap": "available",
                "last_above_vwap": "available",
                "new_low_15m": "available",
                "new_low_30m": "available",
            },
        },
        "sources": [
            _source(
                vwap=10.0,
                window_vwap=tencent_window_vwap,
                above_window_vwap=tencent_above_window,
            ),
            _source(
                vwap=10.0,
                window_vwap=akshare_window_vwap,
                above_window_vwap=akshare_above_window,
            ),
        ],
        "raw_provenance": {
            "tencent": {"sha256": "a" * 64},
            "akshare": {"sha256": "b" * 64},
        },
    }
    return SimpleNamespace(
        schema_version=2,
        audit_capability="complete",
        sha256="c" * 64,
        content=content,
    )


# ---- 窗口 VWAP 投影（signal_input 行内证据） -------------------------------


def test_window_vwap_projected_when_sources_agree() -> None:
    features = _intraday_features_from_artifacts(
        THSCODE, TRADE_DATE, [_artifact(akshare_window_vwap=10.001)]
    )
    # 双源一致（10.0 / 10.001，相对差 0.01% ≤ 0.15%）取均值。
    assert features["window_vwap"] == pytest.approx(10.0005)
    assert features["last_above_window_vwap"] is True


def test_window_vwap_absent_when_sources_disagree() -> None:
    # 双源窗口 VWAP 相对差 0.6% > 0.15% 容差：不一致即无证据，键不出现。
    features = _intraday_features_from_artifacts(
        THSCODE, TRADE_DATE, [_artifact(akshare_window_vwap=10.06)]
    )
    assert "window_vwap" not in features


def test_window_vwap_absent_on_old_artifact_without_window_summary() -> None:
    # 旧工件窗口无 vwap/位置摘要：缺证据不伪造，两个键都不出现。
    features = _intraday_features_from_artifacts(
        THSCODE,
        TRADE_DATE,
        [
            _artifact(
                tencent_window_vwap=None,
                akshare_window_vwap=None,
                tencent_above_window=None,
                akshare_above_window=None,
            )
        ],
    )
    assert "window_vwap" not in features
    assert "last_above_window_vwap" not in features


def test_last_above_window_vwap_absent_when_booleans_disagree() -> None:
    features = _intraday_features_from_artifacts(
        THSCODE, TRADE_DATE, [_artifact(akshare_above_window=False)]
    )
    assert "last_above_window_vwap" not in features


def test_window_vwap_tolerance_is_relative_not_absolute() -> None:
    # 价位型证据用相对容差：同 0.1% 口径差在 100 元与 10 元价位的绝对差
    # 差 10 倍。10.00 vs 10.01（0.1%）必须一致；10.00 vs 10.02（0.2%）不一致。
    agreed = _intraday_features_from_artifacts(
        THSCODE, TRADE_DATE, [_artifact(akshare_window_vwap=10.01)]
    )
    assert agreed["window_vwap"] == pytest.approx(10.005)
    disagreed = _intraday_features_from_artifacts(
        THSCODE, TRADE_DATE, [_artifact(akshare_window_vwap=10.02)]
    )
    assert "window_vwap" not in disagreed


# ---- 候选投影（v2 bundle 辅助证据） ----------------------------------------


def _row(**overrides: object) -> dict[str, Any]:
    # 结构分类为 trend_reclaim（同 test_p0_6_sector_sync_wiring 的行形状），
    # 使候选能走到投影；本测试盯的是 intraday_support 随工件落盘。
    row: dict[str, Any] = {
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
        "intraday_support": {
            "status": "assessed",
            "price": 106.0,
            "evidence_families": ["deceleration", "vwap", "volume"],
            "levels": [
                {
                    "name": "vwap",
                    "state": "confirmed",
                    "reference": 104.0,
                    "distance_pct": 1.92,
                    "reason_codes": ["price_above_reference", "deceleration_confirmed"],
                }
            ],
        },
    }
    row.update(overrides)
    return row


def _auxiliary(candidate: dict[str, object]) -> dict[str, Any]:
    auxiliary = candidate["auxiliary_evidence"]
    assert isinstance(auxiliary, dict)
    return cast(dict[str, Any], auxiliary)


def test_candidate_carries_intraday_support_assessment() -> None:
    candidates = build_v2_candidates_from_signal_input(
        {"mode": "intraday", "rows": [_row()]}
    )
    assert len(candidates) == 1
    auxiliary = _auxiliary(candidates[0])
    assert auxiliary["intraday_support"]["status"] == "assessed"
    vwap_level = auxiliary["intraday_support"]["levels"][0]
    assert vwap_level["name"] == "vwap"
    assert vwap_level["state"] == "confirmed"


def test_row_without_intraday_support_leaves_key_absent() -> None:
    # 缺评估（如 preopen 无盘中证据）不伪造：候选不得补 default 分层。
    row = _row()
    del row["intraday_support"]
    candidates = build_v2_candidates_from_signal_input(
        {"mode": "preopen", "rows": [row]}
    )
    assert "intraday_support" not in _auxiliary(candidates[0])


def test_intraday_support_is_display_only_not_risk_input() -> None:
    # 约定：分层只进 auxiliary_evidence，绝不进 _RISK_INPUT_FIELDS——
    # 展示支撑状态不得绕过 setup 必需条件直接改硬动作。
    assert "intraday_support" not in _RISK_INPUT_FIELDS
    assert "intraday_support" in _AUXILIARY_EVIDENCE_FIELDS


# ---- 行组装调用点（AST 钉，防生产链悄悄摘掉评估） --------------------------


def test_signal_input_row_build_calls_assess_intraday_support() -> None:
    """signal_input 每行必须调用 assess_intraday_support 并写进 latest_row。

    投影链最后一环在行组装后处理处（``latest_row["intraday_support"] =
    assess_intraday_support(...).to_dict()``）：缺了它，模块与候选投影都
    是对的，但生产行永远不带分层——工件里什么都看不到。AST 钉住调用点，
    与 test_p1_5_execution_order.py 同一模式。
    """

    source = (
        Path(__file__).parent.parent / "panfeng" / "automation" / "signal_input.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(source)
    assignments = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Subscript)
            and isinstance(target.value, ast.Name)
            and target.value.id == "latest_row"
            and isinstance(target.slice, ast.Constant)
            and target.slice.value == "intraday_support"
            for target in node.targets
        )
    ]
    assert len(assignments) == 1, "latest_row['intraday_support'] assignment missing"
    call = assignments[0].value
    assert isinstance(call, ast.Call)
    assert isinstance(call.func, ast.Attribute)
    assert call.func.attr == "to_dict"
    assert isinstance(call.func.value, ast.Call)
    assert isinstance(call.func.value.func, ast.Name)
    assert call.func.value.func.id == "assess_intraday_support"
    # 调用必须传 price/vwap/new_low 等关键参数（缺 price 全行 unknown）。
    keywords = {kw.arg for kw in call.func.value.keywords}
    assert {"price", "vwap", "new_low_15m", "new_low_30m"} <= keywords
