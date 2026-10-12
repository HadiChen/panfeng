"""signal-scan / opportunity_pool 候选的声明式只读视图（P0-3 批次②）。

键级消费点此前各自 ``candidate.get("classification")`` 手解 dict——字段名拼错
静默走默认、词表漂移无从发现（三处各抄一份 classification 词表）。本模块是
唯一的解析点：

- 词表常量（时效分类闭合集合、非行动集合、动作映射）只在这里定义一次；
- ``SignalScanCandidate.from_mapping`` 是**宽松（total）解析**：从不抛错，
  缺键给空值，形状异常降级为 unknown——供容错型消费方使用。需要 fail-closed
  逐键校验的消费方（``reports/review.py``）维持自身严格读取并复用本模块的
  词表，不经过本视图。

透传层（render / dashboard / artifacts）不经过本模块，保持 dict 原样。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

#: signal 候选时效分类的闭合词表（TODO.md:95：与账户动作分类不得混装）。
SIGNAL_CLASSIFICATIONS: frozenset[str] = frozenset(
    {"today_actionable", "tomorrow_confirm", "watch_only", "reject"}
)

#: 不产生账户动作的时效分类（复盘按反事实处理）。
NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS: frozenset[str] = frozenset(
    {"tomorrow_confirm", "watch_only", "reject"}
)

#: classification → daily 报告动作标签。
SIGNAL_ACTION_TYPES: dict[str, str] = {
    "today_actionable": "actionable",
    "tomorrow_confirm": "confirm",
    "watch_only": "watch",
}


@dataclass(frozen=True)
class SignalScanCandidate:
    """signal-scan 候选的键级判断视图（宽松解析，从不抛错）。"""

    code: str
    classification: str
    reason_codes: tuple[str, ...]
    #: 仅在 ``source_status.intraday`` 可解析时有定义；``None`` = 缺失或形状
    #: 异常（未知，不伪装成允许，也不伪装成禁止）。
    intraday_allowed: bool | None
    #: ``source_status.intraday`` 这个 gate 本身是否存在（消费方据此区分
    #: "gate 存在但未放行"与"根本没有 gate"——两者的处置不同，见
    #: heartbeat.select_probe_candidates 的延后语义）。
    intraday_gate_present: bool = False

    @classmethod
    def from_mapping(cls, candidate: Mapping[str, Any]) -> "SignalScanCandidate":
        code = candidate.get("code")
        classification = candidate.get("classification")
        raw_reasons = candidate.get("reason_codes", ())
        reasons = (
            tuple(reason for reason in raw_reasons if isinstance(reason, str))
            if isinstance(raw_reasons, (list, tuple))
            else ()
        )
        source_status = candidate.get("source_status")
        intraday = (
            source_status.get("intraday")
            if isinstance(source_status, Mapping)
            else None
        )
        gate_present = isinstance(intraday, Mapping)
        allowed = (
            intraday.get("allowed") if gate_present and intraday is not None else None
        )
        return cls(
            code=code if isinstance(code, str) else "",
            classification=(classification if isinstance(classification, str) else ""),
            reason_codes=reasons,
            intraday_allowed=allowed if isinstance(allowed, bool) else None,
            intraday_gate_present=gate_present,
        )


__all__ = [
    "NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS",
    "SIGNAL_ACTION_TYPES",
    "SIGNAL_CLASSIFICATIONS",
    "SignalScanCandidate",
]
