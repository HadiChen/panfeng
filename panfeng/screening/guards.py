"""Shared research-only artifact guards (pool / factor rank / sector strength).

对抗性不变量：研究工件不得携带买点/仓位/止损/任何账户动作字段。所有
research-only 工件（候选池、因子排名、行业强弱）共用同一个 forbidden 集合与
递归走树检查，避免三份清单漂移。
"""

from __future__ import annotations

from collections.abc import Mapping

FORBIDDEN_ACTION_FIELDS = frozenset(
    {
        "action_type",
        "position_size",
        "stop_loss",
        "invalidation",
        "entry_band",
        "buy",
        "sell",
        "order",
        "final_actions",
        "position_actions",
        "execution_plan",
    }
)


class ObservationOnlyViolation(RuntimeError):
    """Raised when a research artifact carries an action-like field."""


def validate_observation_only(payload: Mapping[str, object]) -> None:
    """对抗性不变量：工件任意层级出现动作字段即拒绝。"""

    def _walk(node: object, depth: int = 0) -> None:
        if depth > 6:
            return
        if isinstance(node, Mapping):
            for key in node:
                if str(key).lower() in FORBIDDEN_ACTION_FIELDS:
                    raise ObservationOnlyViolation(
                        f"research artifact carries action-like field: {key}"
                    )
            for value in node.values():
                _walk(value, depth + 1)
        elif isinstance(node, (list, tuple)):
            for item in node:
                _walk(item, depth + 1)

    _walk(payload)
