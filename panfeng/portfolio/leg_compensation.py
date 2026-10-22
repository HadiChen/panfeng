"""失败腿补偿核算（TODO 338 行，属 P2-7 复盘计量）。

正 T 固定先买后卖、反 T 固定先卖后买。第二腿未满足时**不得伪造完成**
（批次 7 语义），本模块回答三件事：

1. 已成交腿**照常入账**：持仓按普通持仓记账，T+1 可卖规则不豁免；
2. 现金以已成交腿实际结算为准，**不虚拟补偿**；
3. 未对冲部分记为 ``unhedged_exposure`` 事件，供次日风险覆盖与复盘读取。

fail-closed：腿状态只接受 ``filled`` / ``unfilled`` 两个闭合值，缺失或未知
状态一律拒绝；费用语义（含费成本、部分成交费用摊销）是既有未决策项，
本模块**不引入**费用字段——需要时由调用侧在成交价之外另行传入并显式核算。

纯函数、只读：不做任何 I/O，不修改账户状态，只产出复盘计量工件。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any
from panfeng.contracts import Side

LEG_STATUSES: frozenset[str] = frozenset({"filled", "unfilled"})
LEG_ROLES: frozenset[str] = frozenset({"first_leg", "second_leg"})
T_KINDS: frozenset[str] = frozenset({"positive_t", "inverse_t"})

SECOND_LEG_UNFILLED_EVENT = "SECOND_LEG_UNFILLED"


def compute_leg_compensation(
    *,
    t_kind: str,
    code: str,
    trade_date: str,
    first_leg: Mapping[str, Any],
    second_leg: Mapping[str, Any],
) -> dict[str, Any]:
    """核算两腿计划完成/失败后的现金、持仓与未对冲暴露。

    ``first_leg`` / ``second_leg`` 形状：``{"status": "filled"|"unfilled",
    "side": "buy"|"sell", "quantity": >0, "price": >0, "leg_role":
    "first_leg"|"second_leg"}``（``unfilled`` 腿的 quantity/price 可省略）。
    """
    if t_kind not in T_KINDS:
        raise ValueError("t_kind must be positive_t or inverse_t")
    if not isinstance(code, str) or not code.strip():
        raise ValueError("code must be a non-empty string")
    if not isinstance(trade_date, str) or not trade_date.strip():
        raise ValueError("trade_date must be an ISO date string")
    parsed = date.fromisoformat(trade_date)
    if parsed.isoformat() != trade_date:
        raise ValueError("trade_date must be an ISO date")
    first = _validated_leg(first_leg, field="first_leg")
    second = _validated_leg(second_leg, field="second_leg")
    if first["leg_role"] != "first_leg" or second["leg_role"] != "second_leg":
        raise ValueError("leg_role must match first_leg/second_leg")

    events: list[str] = []
    if first["status"] == "filled" and second["status"] == "filled":
        # 两腿完成：方向相反、同尺寸、净暴露为零（批次 7 语义）。
        net_exposure = 0.0
        unhedged = 0.0
        hedged = True
    elif first["status"] == "filled" and second["status"] == "unfilled":
        # 第一腿已成交、第二腿未成交：持仓照常入账，未对冲暴露如实记录。
        events.append(SECOND_LEG_UNFILLED_EVENT)
        signed = _signed_quantity(first)
        # 暴露方向：第一腿买入 → 净多头暴露；第一腿卖出 → 净空头（对旧仓的减仓未完成回补）。
        net_exposure = signed
        unhedged = abs(signed)
        hedged = False
    elif first["status"] == "unfilled":
        # 第一腿未成交：计划整体未启动，第二腿不得单独执行（禁伪造）。
        if second["status"] == "filled":
            raise ValueError(
                "second leg must not be filled when the first leg is unfilled"
            )
        net_exposure = 0.0
        unhedged = 0.0
        hedged = True
    else:  # pragma: no cover - 两个闭合状态已穷举
        raise ValueError("unreachable leg status")

    result: dict[str, Any] = {
        "schema_version": 1,
        "report_type": "leg_compensation",
        "research_only": True,
        "t_kind": t_kind,
        "code": code,
        "trade_date": trade_date,
        "legs_complete": hedged and first["status"] == "filled",
        "net_exposure_quantity": net_exposure,
        "unhedged_exposure_quantity": unhedged,
        "events": events,
        "booked_legs": [
            {
                "leg_role": leg["leg_role"],
                "status": leg["status"],
                "side": leg["side"],
                "quantity": leg.get("quantity"),
                "price": leg.get("price"),
            }
            for leg in (first, second)
        ],
    }
    if unhedged > 0:
        result["next_day_review_note"] = (
            "第一腿已成交持仓照常入账，T+1 可卖规则不豁免；"
            "现金以已成交腿实际结算为准，不虚拟补偿。"
        )
    return result


def _validated_leg(leg: Mapping[str, Any], *, field: str) -> dict[str, Any]:
    if not isinstance(leg, Mapping):
        raise ValueError(f"{field} must be a mapping")
    status = leg.get("status")
    if status not in LEG_STATUSES:
        raise ValueError(f"{field} status must be filled or unfilled")
    side = leg.get("side")
    if side not in frozenset(Side):
        raise ValueError(f"{field} side must be buy or sell")
    leg_role = leg.get("leg_role")
    if leg_role not in LEG_ROLES:
        raise ValueError(f"{field} leg_role must be first_leg or second_leg")
    normalized: dict[str, Any] = {
        **leg,
        "status": status,
        "side": side,
        "leg_role": leg_role,
    }
    if status == "filled":
        for key in ("quantity", "price"):
            value = leg.get(key)
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or value <= 0
            ):
                raise ValueError(f"{field} {key} must be a positive number when filled")
            normalized[key] = float(value)
    return normalized


def _signed_quantity(leg: Mapping[str, Any]) -> float:
    quantity = leg.get("quantity")
    if (
        not isinstance(quantity, (int, float))
        or isinstance(quantity, bool)
        or quantity <= 0
    ):
        raise ValueError("filled leg quantity must be a positive number")
    return float(quantity) if leg["side"] == "buy" else -float(quantity)


__all__ = ["SECOND_LEG_UNFILLED_EVENT", "compute_leg_compensation"]
