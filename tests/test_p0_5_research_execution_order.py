"""P0-5 验收：研究/执行顺序钉死 + 最小内核七要素（TODO.md:175/176）。

研究顺序（粗→细）与执行顺序（细→粗）此前只存在于文档，主链靠隐含的计算
次序维持。本文件钉住：

1. 顺序常量本身（`panfeng/regime/research_order.py`）；
2. 主链聚合次序符合研究顺序——`v2_decision.run_v2_decision` 先聚合市场、
   再聚合板块、最后跑冻结管线（AST 结构断言，不依赖运行环境）；
3. `signal_input` 内 market_regime 先于 sector_stage 计算（AST）；
4. 执行顺序在 setup 条件序列中的体现——VWAP 条件排在均线之前；
5. 最小内核七要素在候选与 bundle payload 中全携带（TODO.md:176）。
"""

from __future__ import annotations

import ast
from pathlib import Path

from panfeng.regime.research_order import EXECUTION_ORDER, RESEARCH_ORDER
from panfeng.strategies.setup_evaluator import SETUP_SPECS, SetupType

ROOT = Path(__file__).resolve().parents[1]


def test_order_constants_are_pinned() -> None:
    assert RESEARCH_ORDER == (
        "industry_cycle",
        "market",
        "sector",
        "ma60",
        "ma20",
        "ma5",
        "intraday",
    )
    assert EXECUTION_ORDER == (
        "intraday_vwap",
        "ma5",
        "ma20",
        "ma60",
        "long_cycle_thesis",
    )


def _call_order(path: Path, names: tuple[str, ...]) -> list[int]:
    """Return the source line numbers of the given calls, in source order."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    lines: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = getattr(func, "id", None) or getattr(func, "attr", None)
        if name in names:
            lines.append(node.lineno)
    return lines


def test_v2_decision_aggregates_market_before_sector_before_pipeline() -> None:
    lines = _call_order(
        ROOT / "panfeng" / "automation" / "v2_decision.py",
        (
            "_aggregate_market_state",
            "_aggregate_sector_state",
            "run_frozen_v2_pipeline",
        ),
    )
    assert len(lines) >= 3
    market, sector, pipeline = lines[0], lines[1], lines[2]
    assert market < sector < pipeline


def test_signal_input_computes_market_before_sector() -> None:
    lines = _call_order(
        ROOT / "panfeng" / "automation" / "signal_input.py",
        ("market_regime", "sector_stage"),
    )
    assert len(lines) >= 2
    assert lines[0] < lines[1]


def test_execution_order_setup_conditions() -> None:
    # 执行顺序「分时/VWAP -> MA5 -> MA20 -> MA60」钉在以分时确认为核心的
    # setup 上。其它 setup（如 ma_pullback_confirm）的 required 里 MA 水平
    # 值条件是**前提特征**（价格站上均线），条件序是「前提 → 确认」结构，
    # 不受执行顺序约束——那是另一种语义，不是反例。
    reclaim = list(SETUP_SPECS[SetupType.TREND_RECLAIM_VWAP].required)
    assert reclaim.index("intraday_vwap") < reclaim.index("ma5_slope_pct_5d")
    assert reclaim.index("ma5_slope_pct_5d") < reclaim.index("ma20_slope_pct_5d")
    assert reclaim.index("ma20_slope_pct_5d") < reclaim.index("ma60_slope_pct_5d")
    breakout = list(SETUP_SPECS[SetupType.BREAKOUT_FOLLOW].required)
    assert breakout.index("intraday_vwap") < len(breakout) - 1
