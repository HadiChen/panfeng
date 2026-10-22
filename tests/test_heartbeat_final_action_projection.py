"""``final_actions`` 是"这次运行想干什么"，不是"报告里列了多少个标的"。

v2 对每个候选各产出一条 ``position_action``，包括 ``action_type=no_action``
的观察行。心跳信封的 ``final_actions`` 受 ``MAX_ACTIONS=3`` 约束，语义是"最终
动作"。把 ``no_action`` 观察行算进去，会让"今天什么也不做"变成 8 个动作，
从而被信封的 bounded limit 拒绝发布 —— 真正有 8 个买入意图的日子反而和
"什么都不干"的日子无法区分。

这组测试钉住投影规则：只放行非 ``no_action`` 的意图行；无法分类的行一律
拒绝（fail-closed），不猜。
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

NO_ACTION = ActionType.NO_ACTION.value


def _row(action_type: str, *, symbol: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "action_type": action_type,
        "executable": action_type != NO_ACTION,
        "classification": "watch_only",
    }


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
    rows = [_row("starter_entry", symbol=f"60000{i}.SH") for i in range(3)]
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
