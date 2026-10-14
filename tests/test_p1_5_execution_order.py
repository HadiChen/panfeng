"""P1-5 验收：执行顺序钉死（TODO.md:420）。

TODO 要求的固定顺序：结构阶段 -> 交易设定 -> 风险覆盖 -> 持仓和可卖批次
-> 分时路径 -> 订单计划。生产链 ``v2_pipeline`` 以直线代码维持该顺序，
本文件用 AST 调用点行号断言把它钉住（与
``test_p0_5_research_execution_order.py`` 同一模式：顺序即源码次序，
不依赖运行环境）。

两处有据的扩充（不是走样）：
- 风险覆盖与持仓之间插入 ``resolve_conflicts``（P0-7 多策略冲突裁决）；
- 持仓状态机之后、预算之前插入 ``refuse_untradable``（批次 28：市场接不接
  单先于风控允不允许，代码注释明确记录该决策）。

「分时路径」不作为独立链级：日内证据（VWAP、15/30 分钟路径）是交易设定
required 条件的输入，其内部次序由
``test_p0_5_research_execution_order.py::test_execution_order_setup_conditions``
钉住（分时/VWAP 条件排在均线之前）。
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "panfeng" / "automation" / "v2_pipeline.py"


def _call_order(path: Path, names: tuple[str, ...]) -> dict[str, int]:
    """Return the first source line of each named call, keyed by name."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: dict[str, int] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = getattr(func, "id", None) or getattr(func, "attr", None)
        if name in names and name not in found:
            found[name] = node.lineno
    return found


def test_execution_order_is_pinned_in_pipeline_source() -> None:
    order = _call_order(
        PIPELINE,
        (
            "classify_structure",  # 结构阶段
            "_setup_for_stage",  # 交易设定
            "apply_risk_overlay",  # 风险覆盖
            "resolve_conflicts",  # 多策略冲突裁决（P0-7）
            "sellable_quantity_for",  # 持仓和可卖批次
            "gate_position_action",  # 持仓状态机（只能收紧）
            "refuse_untradable",  # 可交易性（先于预算）
            "_size_candidate",  # 定仓
            "_budget_request_or_decision",  # 组合预算
            "allocate_budget",  # 预算分配
            "project_execution_plan",  # 订单计划
        ),
    )

    expected_sequence = (
        "classify_structure",
        "_setup_for_stage",
        "apply_risk_overlay",
        "resolve_conflicts",
        "sellable_quantity_for",
        "gate_position_action",
        "refuse_untradable",
        "_size_candidate",
        "_budget_request_or_decision",
        "allocate_budget",
        "project_execution_plan",
    )
    missing = [name for name in expected_sequence if name not in order]
    assert not missing, f"pipeline no longer calls: {missing}"

    lines = [order[name] for name in expected_sequence]
    assert lines == sorted(lines), "execution order drifted: " + ", ".join(
        f"{name}@{order[name]}" for name in expected_sequence
    )


def test_risk_overlay_runs_before_position_gate_can_tighten() -> None:
    """持仓状态机只能收紧风险/冲突已定的动作——顺序反了就等于让它先裁决。

    行为级佐证（与上面的源码级断言互补）：被风险层 veto 的候选即使带持仓，
    也不会留下持仓状态机才产出的 ``position_state`` 痕迹之外的收紧空间——
    这里直接钉住调用次序本身：``gate_position_action`` 在
    ``apply_risk_overlay`` 之后。
    """
    order = _call_order(PIPELINE, ("apply_risk_overlay", "gate_position_action"))
    assert order["apply_risk_overlay"] < order["gate_position_action"]
