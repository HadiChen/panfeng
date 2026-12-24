"""``final_actions`` 是"这次运行想干什么"，不是"报告里列了多少个标的"。

v2 对每个候选各产出一条 ``position_action``，包括 ``action_type=no_action``
的观察行。心跳信封的 ``final_actions`` 受 ``MAX_ACTIONS=3`` 约束，语义是"最终
动作"。把 ``no_action`` 观察行算进去，会让"今天什么也不做"变成 8 个动作，
从而被信封的 bounded limit 拒绝发布 —— 真正有 8 个买入意图的日子反而和
"什么都不干"的日子无法区分。

这组测试钉住投影规则：只放行"要执行的意图"——``executable=True`` 的行，
以及唯一阻塞原因是 ``execution_plan_pending`` 的行（等待 paper_round 执行）；
被 gate/风控拦下的 blocked 行不是本轮会执行的动作，不进信封；``no_action``
观察行与无法分类的行一样处理（blocked / 拒绝），不猜（fail-closed）。

实证背景（2026-12-18 / 12-21）：扩池后 range_pullback 首批信号里 6 条
``action_type=open`` 全部 executable=False（acceleration/budget 拦截），旧口径
把它们塞进信封 → 打爆 MAX_ACTIONS=3 → 心跳拒发（RC=2）→ close automation
中断 → 当晚 paper_round 没跑 → 已获预算批准的 pending 委托永久失效。blocked
行从来不会变成委托，让它们杀死信封纯属误伤。
"""

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

import pytest

from panfeng.automation.heartbeat import (
    MAX_ACTIONS,
    _final_actions,
    make_heartbeat_result,
    validate_heartbeat_result,
)
from panfeng.contracts import ActionType
from panfeng.portfolio.budget import DEFAULT_MAX_POSITIONS

NO_ACTION = ActionType.NO_ACTION.value


def _row(
    action_type: str,
    *,
    symbol: str,
    executable: bool | None = None,
    reasons: list[str] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "symbol": symbol,
        "action_type": action_type,
        "executable": action_type != NO_ACTION if executable is None else executable,
        "classification": "watch_only",
    }
    if reasons is not None:
        row["reason_codes"] = reasons
    return row


def _envelope(actions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return make_heartbeat_result(
        trade_date="2026-08-27",
        session="close",
        run_id="2026-08-27-close-20260827T030000000000Z",
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        status="completed",
        decision_status="ready",
        final_actions=actions,
    )


def test_a_quiet_day_projects_to_no_final_actions():
    """8 个候选全部 no_action：信封里应当一个动作都没有，且能通过校验。"""
    rows = [_row(NO_ACTION, symbol=f"60000{i}.SH") for i in range(8)]

    projected = _final_actions(rows)

    assert projected == []
    assert validate_heartbeat_result(_envelope(projected))["final_actions"] == []


def test_only_intended_actions_reach_the_envelope():
    rows = [_row("starter_entry", symbol=f"60000{i}.SH") for i in range(MAX_ACTIONS)]
    rows += [_row(NO_ACTION, symbol=f"60010{i}.SH") for i in range(5)]

    projected = _final_actions(rows)

    assert len(projected) == MAX_ACTIONS
    assert all(row["action_type"] == "starter_entry" for row in projected)


def test_the_envelope_still_bounds_real_intent():
    """放宽的是"观察行"，不是意图行 —— 4 个真实意图依然被 MAX_ACTIONS 拒绝。"""
    rows = [
        _row("starter_entry", symbol=f"60000{i}.SH") for i in range(MAX_ACTIONS + 1)
    ]

    with pytest.raises(ValueError, match="bounded limit"):
        validate_heartbeat_result(_envelope(_final_actions(rows)))


def test_unclassifiable_rows_are_rejected():
    with pytest.raises(ValueError, match="v2 position action"):
        _final_actions([{"symbol": "600000.SH"}])

    with pytest.raises(ValueError, match="v2 position action"):
        _final_actions(["not-an-object"])


def test_blocked_open_rows_do_not_kill_the_envelope():
    """12-18/12-21 实证：blocked open（executable=False，被拦）不进信封。

    它们在执行链里永远不会变成委托（plan_not_executable），塞进信封只会
    打爆 MAX_ACTIONS 并连坐当晚 paper_round。
    """
    rows = [
        _row(
            "open",
            symbol=f"6010{i}0.SH",
            executable=False,
            reasons=["acceleration_risk_suspected"],
        )
        for i in range(6)
    ]

    projected = _final_actions(rows)

    assert projected == []
    assert validate_heartbeat_result(_envelope(projected))["final_actions"] == []


def test_execution_pending_rows_still_reach_the_envelope():
    """execution_plan_pending 是"等待执行的意图"，paper_round 会消费，必须保留。"""
    rows = [
        _row(
            "open",
            symbol="601225.SH",
            executable=False,
            reasons=["execution_plan_pending"],
        ),
        _row(
            "open",
            symbol="601919.SH",
            executable=False,
            reasons=["execution_plan_pending"],
        ),
    ] + [
        _row(
            "open",
            symbol=f"6010{i}0.SH",
            executable=False,
            reasons=["budget_rejected"],
        )
        for i in range(4)
    ]

    projected = _final_actions(rows)

    assert [row["symbol"] for row in projected] == ["601225.SH", "601919.SH"]
    assert validate_heartbeat_result(_envelope(projected))["final_actions"] == projected


def test_pending_mixed_with_executable_stays_bounded():
    """executable 与 pending 同为真意图：合计仍受 MAX_ACTIONS 约束。"""
    rows = [_row("open", symbol=f"60000{i}.SH") for i in range(MAX_ACTIONS)]
    rows.append(
        _row(
            "open",
            symbol="601225.SH",
            executable=False,
            reasons=["execution_plan_pending"],
        )
    )

    with pytest.raises(ValueError, match="bounded limit"):
        validate_heartbeat_result(_envelope(_final_actions(rows)))


def test_max_actions_is_derived_from_position_limit():
    """6 笔退出 + 6 笔开/加仓意图同时出现也不能打爆信封。"""

    assert MAX_ACTIONS == 2 * DEFAULT_MAX_POSITIONS
