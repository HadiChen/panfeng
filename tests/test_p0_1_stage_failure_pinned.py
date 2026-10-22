"""P0-1 验收 #85：注入任意阶段异常后，状态停留在正确阶段，后续阶段不得被伪造为成功。

补 TODO.md:85 标注的「组合/预算/T+1/报告层零覆盖」。候选层与风险层已有注入测试
（``tests/test_v2_minimal_pipeline.py::test_candidate_stage_failure_persists_partial_without_later_transitions``
与 ``tests/test_p0_1_stage_progression.py::test_unexpected_exception_in_coverage_degrades_instead_of_discarding``）；
本文件覆盖其余四层，并钉死不变量：

* 注入异常后 ``status`` 必须为 ``partial``（不能是 ``ready``——后续阶段未被伪造成功）；
* ``failed_stage`` 必须被显式记录（TODO.md:77 的「失败位置」要求）；
* ``transition_history`` 不得推进到被阻断阶段之后（``risk_covered`` 不容许出现）；
* 已完成事实（候选 / 证据引用 / 阶段历史）必须保留，不能整轮报废。

实现要点：组合、冲突裁决、预算、T+1 的真实计算都内联在 ``_cover_and_resolve_candidates``
里，因此这些子阶段的异常会向上穿透、被 risk_coverage 的 ``except`` 捕获并降级为
``failed_stage="risk_coverage"``；报告/发布阶段（``write_decision_bundle``）原先在 risk 的
try/except 之外、失败会整轮崩溃——``test_report_stage_failure_degrades`` 钉住其已降级为
PARTIAL（见 ``panfeng/automation/v2_pipeline.py`` 报告阶段 try/except，#85/#77 最小修复）。
"""

from __future__ import annotations

import importlib
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.portfolio.ledger import LotLedger

TZ = timezone.utc
GENERATED_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)
TRADE_DATE = "2026-09-22"
SYMBOL = "600000.SH"
MANIFEST = "sha256:" + "c" * 64


def _calendar():
    from panfeng.data.time_context import TradingCalendar

    return TradingCalendar(
        {
            "2026-09-21": ("close",),
            "2026-09-22": ("preopen", "intraday", "close"),
            "2026-09-23": ("preopen", "intraday", "close"),
        }
    )


def _gate() -> SourceGate:
    return SourceGate(
        gate_id=f"source-gate:{TRADE_DATE}",
        status=EvidenceStatus.AVAILABLE,
        reason="required sources are available",
        evidence_refs=(f"fact:{TRADE_DATE}",),
    )


def _snapshot_without_position():
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=_calendar())
    return ledger.snapshot_at(GENERATED_AT)


def _candidate(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "candidate_id": f"{SYMBOL}:2026-09-22:breakout_follow",
        "code": SYMBOL,
        "structure_stage": "trend_extension",
        "setup_type": "breakout_follow",
        "setup_status": "signal",
        "classification": "confirmed_entry",
        "action_type": "open",
        "entry_band": [10.0, 10.5],
        "pressure": 11.5,
        "invalidation": 9.0,
        "current_price": 10.0,
        "role": "trading",
        "strategy_id": "breakout_follow",
        "evidence_refs": ["evidence:test"],
        "has_position": False,
    }
    base.update(overrides)
    return base


def _budget(snapshot) -> tuple[BudgetContext, BudgetPolicy]:
    return (
        BudgetContext(as_of=GENERATED_AT, available_cash=snapshot.cash_balance),
        BudgetPolicy(
            symbol_cap=Decimal("50000"),
            strategy_cap=Decimal("50000"),
            sector_cap=Decimal("50000"),
            correlation_cap=Decimal("50000"),
            hard_risk_cash_reserve=Decimal("1000"),
        ),
    )


def _run(tmp_path: Path, *, snapshot=None, candidates=(), **overrides: Any) -> Any:
    kwargs: dict[str, Any] = dict(
        run_id=f"{TRADE_DATE}-close-stage-pinned",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash=MANIFEST,
        source_gate=_gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: tuple(candidates),
    )
    if snapshot is not None:
        context, policy = _budget(snapshot)
        kwargs["portfolio_snapshot"] = snapshot
        kwargs["budget_context"] = context
        kwargs["budget_policy"] = policy
        kwargs["risk_budget"] = Decimal("50000")
    kwargs.update(overrides)
    return run_minimal_v2_pipeline(**kwargs)


def _assert_degraded(result, *, reached_not_stage: str) -> dict:
    payload = result.bundle.to_dict()["payload"]
    transitions = [item["to"] for item in payload["transition_history"]]
    assert result.bundle.status == "partial", payload["data_integrity"]
    assert payload["data_integrity"]["failed_stage"] == "risk_coverage"
    # 被阻断阶段之后不得推进：risk_coverage 之后的阶段不能出现在历史里
    assert reached_not_stage not in transitions, transitions
    # 已完成事实保留
    assert payload["strategy_candidates"]
    assert payload["evidence_refs"]
    return payload


def test_conflict_resolution_substage_failure_degrades_without_later_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """组合/冲突裁决子阶段（``resolve_conflicts``）异常 -> 降级，不伪造后续阶段。"""
    module = importlib.import_module("panfeng.automation.v2_pipeline")

    def boom(*args, **kwargs):
        raise RuntimeError("conflict resolution exploded")

    monkeypatch.setattr(module, "resolve_conflicts", boom)

    result = _run(
        tmp_path / "conflict-boom",
        snapshot=_snapshot_without_position(),
        candidates=(_candidate(),),
    )
    _assert_degraded(result, reached_not_stage="risk_covered")


def test_budget_substage_failure_degrades_without_later_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """预算子阶段（``_size_candidate``，消费 budget_context.available_cash）异常 -> 降级。"""
    module = importlib.import_module("panfeng.automation.v2_pipeline")

    def boom(*args, **kwargs):
        raise RuntimeError("budget sizing exploded")

    monkeypatch.setattr(module, "_size_candidate", boom)

    result = _run(
        tmp_path / "budget-boom",
        snapshot=_snapshot_without_position(),
        candidates=(_candidate(),),
    )
    _assert_degraded(result, reached_not_stage="risk_covered")


def test_t1_execution_risk_substage_failure_degrades_without_later_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """T+1 / 执行风险评估子阶段（``_record_execution_risk``）异常 -> 降级。

    该子函数只在 ``_size_candidate`` 实际完成规模计算后才会被调用，因此候选须带
    ``invalidation_price`` 让规模计算推进到 T+1 评估。
    """
    module = importlib.import_module("panfeng.automation.v2_pipeline")

    def boom(*args, **kwargs):
        raise RuntimeError("execution risk assessment exploded")

    monkeypatch.setattr(module, "_record_execution_risk", boom)

    result = _run(
        tmp_path / "t1-boom",
        snapshot=_snapshot_without_position(),
        candidates=(_candidate(invalidation_price=9.0),),
    )
    _assert_degraded(result, reached_not_stage="risk_covered")


def test_report_stage_failure_degrades_to_partial_with_failure_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """报告/发布阶段（``write_decision_bundle``）失败必须降级为 PARTIAL，不得整轮崩溃。"""
    module = importlib.import_module("panfeng.automation.v2_pipeline")
    real_write = module.write_decision_bundle
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("disk full while publishing report")
        return real_write(*args, **kwargs)

    monkeypatch.setattr(module, "write_decision_bundle", flaky)

    result = _run(
        tmp_path / "report-boom",
        snapshot=_snapshot_without_position(),
        candidates=(_candidate(),),
    )
    payload = result.bundle.to_dict()["payload"]

    # 报告阶段失败：状态为 partial（未被伪造成功），失败位置被记录
    assert result.bundle.status == "partial"
    assert "report_stage_failed" in payload["data_integrity"]["reason_codes"]
    assert payload["data_integrity"]["failed_stage"] is not None
    # 降级后仍能写出可诊断的工件（不崩溃、不丢历史）
    assert result.json_path.exists()
    assert payload["strategy_candidates"]
    assert payload["evidence_refs"]
