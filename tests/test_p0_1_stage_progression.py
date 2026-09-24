"""P0-1：运行时状态机必须真的走完，而不是停在半路或凭空快进。

钉住 TODO.md:76（运行时状态机覆盖 created -> ... -> review_pending）和
TODO.md:77（partial 不得伪造被阻断阶段）这两条的实际行为。

背景：``run_minimal_v2_pipeline`` 的阶段推进曾经是这样的——

    stage = _advance(..., "risk_covered", ...)
    if portfolio_snapshot is not None:
        stage = _advance(..., "portfolio_resolved", ...)   # 到此为止，再也不动
    elif 全部动作都是 no_action:
        一口气快进到 review_pending

后果是双向失真：
- 绑了账户（也就是真实运行的唯一形态）时，``plan_published`` 和
  ``review_pending`` **永远不可达**，可真实工件
  ``data/reports/v2/2026-09-23-close-20260923T100557000000Z`` 正是如此；
- 没绑账户时又反过来凭空快进，把没做的工作记成已完成。

而 ``plan_published`` / ``review_pending`` 对应的产物（execution_plan、t1_plan、
review_hooks）在风险层之后是**无条件**生成的，所以这两个阶段本来就应当推进。
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction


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


def _snapshot_with_position():
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=_calendar())
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-seed-1",
            symbol=SYMBOL,
            side="buy",
            quantity=300,
            price=Decimal("10"),
            executed_at=datetime(2026, 9, 21, 10, tzinfo=TZ),
            role="trading",
            strategy_id="breakout_follow",
            reconciliation_source="broker_import",
            account_id="paper-account-001",
            holding_horizon="swing_position",
            source_action_id=None,
            fee=Decimal("0"),
        )
    )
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


def _run(tmp_path: Path, *, snapshot=None, candidates=()) -> Any:
    kwargs: dict[str, Any] = dict(
        run_id=f"{TRADE_DATE}-close-stage-progression",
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
    return run_minimal_v2_pipeline(**kwargs)


def test_bound_account_reaches_plan_published_and_review_pending(tmp_path: Path):
    """钉住真实运行形态：绑了账户也必须走完 plan_published -> review_pending。

    这是本文件最重要的一条。绑账户是生产唯一形态，若它永远停在
    portfolio_resolved，则 TODO.md:76 声称的状态机覆盖在生产里是不成立的。
    """
    result = _run(
        tmp_path / "bound",
        snapshot=_snapshot_without_position(),
        candidates=(_candidate(),),
    )
    reached = [
        item["to"] for item in result.bundle.to_dict()["payload"]["transition_history"]
    ]

    assert result.stage == "review_pending"
    assert "plan_published" in reached
    assert "review_pending" in reached


def test_bound_account_with_existing_position_also_completes(tmp_path: Path):
    """钉住持仓管理路径：有持仓时同样必须走完（这条路径会走 position gate）。"""
    result = _run(
        tmp_path / "held",
        snapshot=_snapshot_with_position(),
        candidates=(_candidate(),),
    )

    assert result.stage == "review_pending"


def test_unbound_account_with_real_action_does_not_stall(tmp_path: Path):
    """钉住反向失真：没绑账户但确实产出了动作时，不得停在 risk_covered。

    旧逻辑只在「没绑账户且全是 no_action」时才快进，导致有真实动作反而
    阶段更少——这会让阶段历史无法解释产物为什么存在。
    """
    result = _run(tmp_path / "unbound", candidates=(_candidate(),))

    assert result.stage == "review_pending"


def test_unbound_account_does_not_claim_portfolio_resolved(tmp_path: Path):
    """钉住反向的另一半：没绑账户时不得凭空声称 portfolio_resolved。

    修复「停在半路」很容易滑向另一个极端——无条件推进所有阶段。组合层没有
    输入就没有产出，声称解析过就是伪造被跳过的阶段，违反 TODO.md:77。
    """
    result = _run(tmp_path / "unbound-claim", candidates=(_candidate(),))
    reached = [
        item["to"] for item in result.bundle.to_dict()["payload"]["transition_history"]
    ]

    assert "portfolio_resolved" not in reached
    # 没有账户输入时给出的是零值约束，不是伪造出来的额度。
    assert (
        result.bundle.to_dict()["payload"]["account_constraints"]["cash_available"] == 0
    )


def test_bound_account_claims_portfolio_resolved_exactly_once(tmp_path: Path):
    """钉住正向：绑了账户就必须真的解析过组合层，且只记一次。"""
    result = _run(
        tmp_path / "bound-once",
        snapshot=_snapshot_without_position(),
        candidates=(_candidate(),),
    )
    reached = [
        item["to"] for item in result.bundle.to_dict()["payload"]["transition_history"]
    ]

    assert reached.count("portfolio_resolved") == 1
    assert "account_constraints" in result.bundle.to_dict()["payload"]


def test_failed_stage_still_does_not_forge_later_stages(tmp_path: Path):
    """钉住 TODO.md:77：阶段失败不得伪造后续阶段（回归保护）。

    这条在修复前后都必须成立，用来保证上面的修复不是靠「无条件全部推进」
    实现的——失败路径仍然必须停在失败处。
    """

    def boom() -> tuple[object, ...]:
        raise RuntimeError("candidate producer failed")

    kwargs: dict[str, Any] = dict(
        run_id=f"{TRADE_DATE}-close-stage-failure",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash=MANIFEST,
        source_gate=_gate(),
        output_dir=tmp_path / "failed",
        candidate_provider=boom,
    )
    result = run_minimal_v2_pipeline(**kwargs)
    reached = [
        item["to"] for item in result.bundle.to_dict()["payload"]["transition_history"]
    ]

    assert result.stage == "features_ready"
    assert result.bundle.status == "partial"
    assert "candidates_generated" not in reached
    assert "plan_published" not in reached
    assert "review_pending" not in reached


def test_unexpected_exception_in_coverage_degrades_instead_of_discarding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """钉住 TODO.md:77：非 TypeError/ValueError 的异常也必须降级，不能整轮报废。

    风险/组合/预算层原先只捕获 (TypeError, ValueError)。一个 AttributeError
    （比如 sizing 读到了形状不对的输入）会一路穿透到心跳层，把当天已经产出
    的候选、证据引用和阶段历史**全部丢掉**，只剩一个 failed。
    """
    import importlib

    def boom(**_: Any) -> Any:
        raise AttributeError("sizing input is missing an attribute")

    module = importlib.import_module("panfeng.automation.v2_pipeline")
    monkeypatch.setattr(module, "_cover_and_resolve_candidates", boom)

    result = _run(tmp_path / "coverage-boom", candidates=(_candidate(),))
    payload = result.bundle.to_dict()["payload"]

    assert result.bundle.status == "partial"
    assert payload["data_integrity"]["reason_codes"] == ["risk_resolution_failed"]
    assert payload["data_integrity"]["failed_stage"] == "risk_coverage"
    # 已完成的事实必须留下：候选、证据引用、阶段历史
    assert payload["strategy_candidates"]
    assert payload["evidence_refs"]
    assert [item["to"] for item in payload["transition_history"]][-1] == (
        "candidates_generated"
    )
    # 被阻断的阶段不得被伪造：没有推进到 risk_covered 之后
    assert result.stage == "candidates_generated"


def test_failure_position_is_recorded_not_implied(tmp_path: Path):
    """钉住 TODO.md:77 的「失败位置」：明确记录哪个阶段失败。

    pipeline_stage 只说明停在哪，failed_stage 说明是谁失败。源闸门阻断时
    两者都是 data_checked，但语义不同，必须显式写出。
    """
    from panfeng.contracts import SourceGate

    blocked = SourceGate(
        gate_id="source-gate:blocked",
        status=EvidenceStatus.UNAVAILABLE,
        reason="required source is unavailable",
        evidence_refs=(f"fact:{TRADE_DATE}",),
    )
    result = run_minimal_v2_pipeline(
        run_id=f"{TRADE_DATE}-close-blocked",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash=MANIFEST,
        source_gate=blocked,
        output_dir=tmp_path / "blocked",
        candidate_provider=lambda: (),
    )
    payload = result.bundle.to_dict()["payload"]

    assert payload["data_integrity"]["failed_stage"] == "data_checked"


def test_successful_run_records_no_failure_position(tmp_path: Path):
    """钉住反向：成功运行不得留下 failed_stage，否则诊断信号会被污染。"""
    result = _run(
        tmp_path / "clean",
        snapshot=_snapshot_without_position(),
        candidates=(_candidate(),),
    )
    payload = result.bundle.to_dict()["payload"]

    assert result.bundle.status == "ready"
    assert "failed_stage" not in payload["data_integrity"]


@pytest.mark.parametrize("candidates", [(), (_candidate(),)])
def test_completed_stages_always_include_the_products_they_claim(
    tmp_path: Path, candidates: tuple[dict[str, Any], ...]
):
    """钉住阶段与产物的一致性：声称 published 就必须真的有 execution_plan。

    阶段推进不是记账游戏——推进到 plan_published 却拿不出 execution_plan、
    推进到 review_pending 却拿不出 review_hooks，就是伪推进。
    """
    result = _run(tmp_path / f"products-{len(candidates)}", candidates=candidates)
    payload = result.bundle.to_dict()["payload"]

    assert result.stage == "review_pending"
    assert "execution_plan" in payload
    assert "t1_plan" in payload
    assert payload["review_hooks"]
