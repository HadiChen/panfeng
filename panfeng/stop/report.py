"""User output contract renderer (design §13).

The standard block answers "状态 -> 动作 -> 风险线 -> 证据 -> 可执行 ->
确认期限 -> T+1 -> 数据完整性" in that order.  State and action come first;
indicator narration (MACD/均线读数等) belongs in evidence, never as the
headline.  An exit ruling that renders "退出 N 股" while ``exited`` is False
would claim a fill the market never gave, so the renderer refuses it.

This module formats facts only.  It never turns a stop ruling into a buy
point, an add, or a positive-T suggestion (§2.2/§10).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


_STATE_LABELS = {
    "normal": "正常",
    "warning": "预警",
    "suspected_breakdown": "疑似破位",
    "false_break_reclaimed": "假跌破收回",
    "confirmed_breakdown": "确认破位",
    "disaster_stop": "灾难止损",
    "data_insufficient": "数据不足",
}

_ACTION_LABELS = {
    "hold_manage": "持有 / 停止加仓",
    "prepare_reduce_trading": "减机动仓",
    "exit_available": "退出可卖仓",
    "blocked_no_action": "暂时撤离（数据不足，暂停新动作）",
}

_ROLE_LABELS = {
    "core_position": "核心仓",
    "trading_position": "机动仓",
}


class StopReportError(RuntimeError):
    """The report inputs cannot support an honest §13 block."""


@dataclass(frozen=True)
class DataIntegrity:
    """§13 数据完整性行：来源、时间、冲突与缺失必须显式可见。"""

    source: str
    as_of: str
    conflict: str | None = None
    missing: str | None = None


def _fmt_price(value: Decimal) -> str:
    if not isinstance(value, Decimal):
        raise StopReportError(f"价格必须是 Decimal: {value!r}")
    return f"{value:.2f}"


def render_stop_report(
    *,
    symbol: str,
    name: str,
    role: str,
    structure_stage: str,
    risk_overlay: str,
    action_state: str,
    stop_state: str,
    position_action: str,
    warning_price: Decimal,
    structural_stop: Decimal,
    disaster_stop: Decimal,
    evidence: tuple[str, ...],
    sellable_quantity: int,
    locked_quantity: int,
    confirmation_deadline: str,
    t1_scenarios: tuple[str, ...],
    data_integrity: DataIntegrity,
    ledger_conflict: bool = False,
    exited: bool | None = None,
) -> str:
    """Render the §13 standard output block.

    Hard rules:
    - 证据最多三条（取传入顺序的前三条，调用方负责挑选最重要事实）。
    - 退出类动作必须给出 ``exited``；``exited=False``（跌停/锁定/账本冲突）
      时在动作行如实标注“未完成”，绝不渲染成已成交。
    - 任何标注之外的状态或动作直接拒绝：不允许把未知状态翻译成措辞。
    """
    if stop_state not in _STATE_LABELS:
        raise StopReportError(f"未知止损状态，拒绝渲染: {stop_state!r}")
    if position_action not in _ACTION_LABELS:
        raise StopReportError(f"未知持仓动作，拒绝渲染: {position_action!r}")
    if not evidence:
        raise StopReportError("证据不能为空：§13 要求给出事实而非裸结论")
    if not confirmation_deadline.strip():
        raise StopReportError("确认期限不能为空（§8.4：确认窗口必须有限）")
    if len(t1_scenarios) != 3 or any(not s.strip() for s in t1_scenarios):
        raise StopReportError("T+1 次日情景必须齐三档（高开/平开/低开）")
    if position_action == "exit_available" and exited is None:
        raise StopReportError("退出类动作必须显式给出 exited，拒绝默认当成已成交")

    lines = [
        "【持仓止损】",
        f"标的：{symbol} {name}",
        f"持仓角色：{_ROLE_LABELS.get(role, role)}",
        f"标的结构：{structure_stage}、{risk_overlay}、{action_state}",
        f"止损状态：{_STATE_LABELS[stop_state]}",
    ]

    action_line = f"动作：{_ACTION_LABELS[position_action]}"
    if position_action == "exit_available" and exited is False:
        action_line += "（未完成：可卖数量未全部退出，继续按 blocked_quantity 报告）"
    if ledger_conflict:
        action_line += "（账本冲突：可执行数量 unknown）"
    lines.append(action_line)

    lines.append(
        "风险线：预警价 "
        f"{_fmt_price(warning_price)} / 结构失效价 {_fmt_price(structural_stop)}"
        f" / 灾难止损价 {_fmt_price(disaster_stop)}"
    )
    lines.append("当前证据：" + "；".join(evidence[:3]))
    lines.append(
        f"可执行：今日可卖 {sellable_quantity} 股 / 今日锁定 {locked_quantity} 股"
    )
    lines.append(f"确认期限：{confirmation_deadline}")
    lines.append("T+1：" + "；".join(t1_scenarios))

    integrity = (
        f"数据完整性：来源 {data_integrity.source} / 时间 {data_integrity.as_of}"
    )
    if data_integrity.conflict:
        integrity += f" / 冲突 {data_integrity.conflict}"
    if data_integrity.missing:
        integrity += f" / 缺失 {data_integrity.missing}"
    lines.append(integrity)

    return "\n".join(lines)
