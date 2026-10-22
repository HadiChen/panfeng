"""§13 user output contract: field completeness and honesty rules."""

from decimal import Decimal

import pytest

from panfeng.stop.report import (
    DataIntegrity,
    StopReportError,
    render_stop_report,
)

D = Decimal


def _kwargs(**overrides):
    base = dict(
        symbol="002185",
        name="华天科技",
        role="core_position",
        structure_stage="stage2_uptrend",
        risk_overlay="none",
        action_state="hold",
        stop_state="suspected_breakdown",
        position_action="prepare_reduce_trading",
        warning_price=D("10.50"),
        structural_stop=D("10.00"),
        disaster_stop=D("9.40"),
        evidence=("完成窗口收盘跌破结构失效价", "15 分钟未创新低", "VWAP 未修复"),
        sellable_quantity=1000,
        locked_quantity=500,
        confirmation_deadline="14:55 前收回 10.00 上方否则确认破位",
        t1_scenarios=("高开：开盘减仓", "平开：竞价观察", "低开：优先退出"),
        data_integrity=DataIntegrity(
            source="mcp-stock-market", as_of="2026-10-21 14:30"
        ),
    )
    base.update(overrides)
    return base


def test_block_contains_all_contract_fields_in_order():
    text = render_stop_report(**_kwargs())
    keys = [
        "【持仓止损】",
        "标的：002185 华天科技",
        "持仓角色：核心仓",
        "标的结构：",
        "止损状态：疑似破位",
        "动作：",
        "风险线：",
        "当前证据：",
        "可执行：",
        "确认期限：",
        "T+1：",
        "数据完整性：",
    ]
    positions = [text.index(k) for k in keys]
    assert positions == sorted(positions), "§13 字段必须按契约顺序出现"
    # 状态与动作先于解释性内容
    assert text.index("止损状态") < text.index("当前证据")
    assert text.index("动作") < text.index("当前证据")
    # v2 三维结构事实原样带出，不被止损状态覆盖
    assert "\u6807\u7684\u7ed3\u6784\uff1astage2_uptrend\u3001none\u3001hold" in text


def test_evidence_capped_at_three():
    text = render_stop_report(**_kwargs(evidence=("a", "b", "c", "d")))
    assert "d" not in text.split("当前证据：")[1].splitlines()[0]


def test_exit_action_requires_exited_flag():
    with pytest.raises(StopReportError, match="exited"):
        render_stop_report(**_kwargs(position_action="exit_available", exited=None))


def test_blocked_exit_is_rendered_as_unfinished_not_filled():
    text = render_stop_report(**_kwargs(position_action="exit_available", exited=False))
    assert "未完成" in text


def test_ledger_conflict_is_visible():
    text = render_stop_report(
        **_kwargs(position_action="exit_available", exited=False, ledger_conflict=True)
    )
    assert "账本冲突" in text and "unknown" in text


def test_unknown_state_rejected():
    with pytest.raises(StopReportError, match="未知止损状态"):
        render_stop_report(**_kwargs(stop_state="maybe_ok"))


def test_empty_evidence_rejected():
    with pytest.raises(StopReportError, match="证据不能为空"):
        render_stop_report(**_kwargs(evidence=()))


def test_confirmation_deadline_required():
    with pytest.raises(StopReportError, match="确认期限"):
        render_stop_report(**_kwargs(confirmation_deadline=""))


def test_t1_needs_all_three_scenarios():
    with pytest.raises(StopReportError, match="三档"):
        render_stop_report(**_kwargs(t1_scenarios=("高开：开盘减仓", "平开：观察")))


def test_data_integrity_conflict_and_missing_shown():
    text = render_stop_report(
        **_kwargs(
            data_integrity=DataIntegrity(
                source="mcp-stock-market",
                as_of="2026-10-21 14:30",
                conflict="分时与日线价格口径不一致",
                missing="缺少 13:20-13:25 分钟线",
            )
        )
    )
    assert "冲突" in text and "缺失" in text
