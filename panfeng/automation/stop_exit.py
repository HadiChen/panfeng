"""Synthesize v2 exit items from position-stop ``exit_available`` rulings.

The position stop state machine (``panfeng.stop``) decides at lot/role level
whether a position must exit; this module projects that ruling into the v2
candidate/action-plan vocabulary so the unified budget and execution-plan
chain can publish an automatic sell order.  It performs no I/O and never
places orders itself.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

from panfeng.contracts import (
    CANONICAL_OBJECT_TYPES,
    ActionType,
    CandidateClassification,
    Classification,
    ConflictClassification,
    DecisionStatus,
    RiskOverlay,
    SetupType,
    SourceGate,
    StructureStage,
)
from panfeng.portfolio.ledger import PortfolioSnapshot, canonical_position_role
from panfeng.risk.conflicts import ProposedAction, resolve_conflicts
from panfeng.stop.actions import LOT_SIZE, compute_dynamic_reduce_quantity


def build_stop_exit_items(
    *,
    stop_rulings: Mapping[str, Mapping[str, Any]],
    portfolio_snapshot: PortfolioSnapshot,
    source_gate: SourceGate,
    generated_at: datetime,
    run_id: str,
    trade_date: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """把止损状态机的 ``exit_available`` 裁决合成 v2 的退出项与候选。

    只对同时满足以下条件的标的生产可执行退出：裁决为 ``exit_available``、
    未报账本冲突、有单一 ``(role, strategy_id)`` 组且可卖量 ≥ 1 手、价格可信
    为正。任一不满足就不合成（fail-closed，持仓报告仍会展示被阻断原因）。
    """
    items: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for symbol in sorted(stop_rulings):
        ruling = stop_rulings[symbol]
        if not isinstance(ruling, Mapping):
            continue
        if ruling.get("position_action") != "exit_available":
            continue
        if ruling.get("ledger_conflict") is True:
            continue
        role_raw = ruling.get("role")
        strategy_raw = ruling.get("strategy_id")
        if not isinstance(role_raw, str) or not role_raw.strip():
            continue
        if not isinstance(strategy_raw, str) or not strategy_raw.strip():
            continue
        role = canonical_position_role(role_raw.strip())
        strategy_id = strategy_raw.strip()
        position = portfolio_snapshot.position(symbol)
        if position is None:
            continue
        executable_raw = ruling.get("executable_quantity")
        if isinstance(executable_raw, bool) or not isinstance(executable_raw, int):
            continue
        price_raw = ruling.get("current_price")
        if (
            isinstance(price_raw, bool)
            or not isinstance(price_raw, (int, float))
            or float(price_raw) <= 0
        ):
            continue
        price = float(price_raw)
        sellable_quantity = position.sellable_quantity_for(
            role=role, strategy_id=strategy_id
        )
        locked_quantity = position.locked_quantity_for(
            role=role, strategy_id=strategy_id
        )
        quantity = min(executable_raw, sellable_quantity)
        quantity = (quantity // 100) * 100
        if quantity <= 0:
            continue
        state = str(ruling.get("position_stop_state") or "unknown")
        stop_policy_id = str(
            ruling.get("stop_policy_id") or f"heartbeat:{trade_date}:{symbol}"
        )
        trailing_raised = bool(ruling.get("stop_raised_from_initial"))
        reason_codes_list = ["position_stop_exit", f"position_stop_state_{state}"]
        if trailing_raised:
            reason_codes_list.append("trailing_stop_raise")
        reason_codes = tuple(reason_codes_list)
        evidence_refs = (f"position_stop:{stop_policy_id}",)
        group_lots = [
            lot
            for lot in position.lots
            if lot.role == role and lot.strategy_id == strategy_id
        ]
        holding_horizon = next(
            (
                str(getattr(lot, "holding_horizon", "") or "")
                for lot in group_lots
                if getattr(lot, "holding_horizon", "")
            ),
            "swing_position",
        )
        candidate_id = f"{run_id}:{symbol}:stop-exit-candidate"
        candidate: dict[str, Any] = {
            "object_type": CANONICAL_OBJECT_TYPES["strategy_candidate"],
            "candidate_id": candidate_id,
            "symbol": symbol,
            "code": symbol,
            "name": symbol,
            "strategy_id": strategy_id,
            "strategy_version": "position_stop_v1",
            "signal_stage": StructureStage.BREAKDOWN.value,
            "candidate_classification": (
                CandidateClassification.TODAY_ACTIONABLE.value
            ),
            "setup": {"setup_type": SetupType.WATCH_OR_REJECT.value},
            "setup_type": SetupType.WATCH_OR_REJECT.value,
            "structure_stage": StructureStage.BREAKDOWN.value,
            "classification": Classification.TEMPORARY_EXIT_WATCH.value,
            "evidence_refs": list(evidence_refs),
            "trade_date": trade_date,
            "generated_at": generated_at.isoformat(),
            "role": role,
            "holding_horizon": holding_horizon,
            "has_position": True,
            "has_fresh_setup": False,
            "current_price": price,
            "desired_quantity": quantity,
            "invalidation_price": None,
            "reason_codes": list(reason_codes),
            "action_source": "position_stop_exit",
            "trailing_stop_raised": trailing_raised,
            "position_stop_state": state,
            "stop_policy_id": stop_policy_id,
            "requested_exit_quantity": ruling.get("requested_exit_quantity"),
            "blocked_quantity": ruling.get("blocked_quantity"),
        }
        plan_arguments: dict[str, Any] = {
            "action_plan_id": f"{run_id}:{symbol}:stop-exit",
            "candidate_id": candidate_id,
            "action": ActionType.EXIT.value,
            "classification": Classification.TEMPORARY_EXIT_WATCH.value,
            "decision_status": DecisionStatus.READY,
            "structure_stage": StructureStage.BREAKDOWN,
            "setup_type": SetupType.WATCH_OR_REJECT,
            "risk_overlay": RiskOverlay.NONE,
            "evidence_status": source_gate.status,
            "generated_at": generated_at,
            "as_of": generated_at,
            "source": "position_stop_exit",
            "data_date": trade_date,
            "candidate_classification": (
                CandidateClassification.TODAY_ACTIONABLE.value
            ),
            "confidence": 1.0,
            "is_hard_constraint": True,
            "entry_band": None,
            "no_chase": False,
            "current_price": price,
            "chase_forbidden_above": None,
            "pressure": None,
            "invalidation": None,
            "position_precondition": "existing_position",
            "sellable_quantity": sellable_quantity,
            "locked_quantity": locked_quantity,
            "evidence_refs": evidence_refs,
            "source_gate": source_gate,
            "t1_plan": None,
        }
        decision = resolve_conflicts(
            (
                ProposedAction(
                    symbol=symbol,
                    action=ActionType.EXIT,
                    classification=ConflictClassification.EXIT,
                    reason_codes=reason_codes,
                    evidence_refs=evidence_refs,
                ),
            )
        )
        items.append(
            {
                "symbol": symbol,
                "candidate": candidate,
                "position_state": None,
                "decision": decision,
                "assessment": None,
                "action": ActionType.EXIT,
                "role": role,
                "strategy_id": strategy_id,
                "position": position,
                "sellable_quantity": sellable_quantity,
                "locked_quantity": locked_quantity,
                "plan_arguments": plan_arguments,
                "base_blocking_reasons": (),
                "scenarios": None,
                "t_plan": None,
            }
        )
        candidates.append(candidate)
    return items, candidates


def build_stop_reduce_items(
    *,
    stop_rulings: Mapping[str, Mapping[str, Any]],
    portfolio_snapshot: PortfolioSnapshot,
    source_gate: SourceGate,
    generated_at: datetime,
    run_id: str,
    trade_date: str,
    risk_budget: Decimal | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Synthesize v2 dynamic REDUCE items from ``prepare_reduce_trading`` rulings.

    Only single ``(trading_position, strategy_id)`` holdings with at least one
    sellable lot and a positive price produce an automatic reduce order; every
    other shape fails closed so multi-group positions remain a human decision.
    """
    items: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for symbol in sorted(stop_rulings):
        ruling = stop_rulings[symbol]
        if not isinstance(ruling, Mapping):
            continue
        if ruling.get("position_action") != "prepare_reduce_trading":
            continue
        if ruling.get("ledger_conflict") is True:
            continue
        role_raw = ruling.get("role")
        strategy_raw = ruling.get("strategy_id")
        if not isinstance(role_raw, str) or not role_raw.strip():
            continue
        if not isinstance(strategy_raw, str) or not strategy_raw.strip():
            continue
        role = canonical_position_role(role_raw.strip())
        if role != "trading_position":
            continue
        strategy_id = strategy_raw.strip()
        position = portfolio_snapshot.position(symbol)
        if position is None:
            continue
        trading_groups = sorted(
            {
                (lot.role, lot.strategy_id)
                for lot in position.lots
                if lot.role == "trading_position"
            }
        )
        if len(trading_groups) != 1 or trading_groups[0] != (role, strategy_id):
            continue
        price_raw = ruling.get("current_price")
        if (
            isinstance(price_raw, bool)
            or not isinstance(price_raw, (int, float))
            or float(price_raw) <= 0
        ):
            continue
        price = float(price_raw)
        sellable_quantity = position.sellable_quantity_for(
            role=role, strategy_id=strategy_id
        )
        locked_quantity = position.locked_quantity_for(
            role=role, strategy_id=strategy_id
        )
        if sellable_quantity < LOT_SIZE:
            continue

        structural_raw = ruling.get("structural_stop")
        disaster_raw = ruling.get("disaster_stop")
        sizing_dict: dict[str, Any] | None = None
        if (
            not isinstance(structural_raw, bool)
            and isinstance(structural_raw, (int, float))
            and not isinstance(disaster_raw, bool)
            and isinstance(disaster_raw, (int, float))
            and float(structural_raw) > float(disaster_raw) > 0
        ):
            sizing = compute_dynamic_reduce_quantity(
                sellable_quantity=sellable_quantity,
                current_price=Decimal(str(price)),
                structural_stop=Decimal(str(structural_raw)),
                disaster_stop=Decimal(str(disaster_raw)),
                risk_budget=risk_budget,
            )
            quantity = sizing.quantity
            sizing_dict = sizing.to_dict()
        else:
            executable_raw = ruling.get("executable_quantity")
            if isinstance(executable_raw, bool) or not isinstance(executable_raw, int):
                continue
            quantity = min(executable_raw, sellable_quantity)
            quantity = (quantity // LOT_SIZE) * LOT_SIZE
            if quantity == 0 and (sellable_quantity // LOT_SIZE) == 1:
                quantity = LOT_SIZE
        if quantity < LOT_SIZE:
            continue

        state = str(ruling.get("position_stop_state") or "unknown")
        stop_policy_id = str(
            ruling.get("stop_policy_id") or f"heartbeat:{trade_date}:{symbol}"
        )
        trailing_raised = bool(ruling.get("stop_raised_from_initial"))
        reason_codes_list = ["position_stop_reduce", f"position_stop_state_{state}"]
        if trailing_raised:
            reason_codes_list.append("trailing_stop_raise")
        reason_codes = tuple(reason_codes_list)
        evidence_refs = (f"position_stop:{stop_policy_id}",)
        group_lots = [
            lot
            for lot in position.lots
            if lot.role == role and lot.strategy_id == strategy_id
        ]
        holding_horizon = next(
            (
                str(getattr(lot, "holding_horizon", "") or "")
                for lot in group_lots
                if getattr(lot, "holding_horizon", "")
            ),
            "swing_position",
        )
        candidate_id = f"{run_id}:{symbol}:stop-reduce-candidate"
        candidate: dict[str, Any] = {
            "object_type": CANONICAL_OBJECT_TYPES["strategy_candidate"],
            "candidate_id": candidate_id,
            "symbol": symbol,
            "code": symbol,
            "name": symbol,
            "strategy_id": strategy_id,
            "strategy_version": "position_stop_v1",
            "signal_stage": StructureStage.BREAKDOWN.value,
            "candidate_classification": (
                CandidateClassification.TODAY_ACTIONABLE.value
            ),
            "setup": {"setup_type": SetupType.WATCH_OR_REJECT.value},
            "setup_type": SetupType.WATCH_OR_REJECT.value,
            "structure_stage": StructureStage.BREAKDOWN.value,
            "classification": Classification.TEMPORARY_EXIT_WATCH.value,
            "evidence_refs": list(evidence_refs),
            "trade_date": trade_date,
            "generated_at": generated_at.isoformat(),
            "role": role,
            "holding_horizon": holding_horizon,
            "has_position": True,
            "has_fresh_setup": False,
            "current_price": price,
            "desired_quantity": quantity,
            "invalidation_price": None,
            "reason_codes": list(reason_codes),
            "action_source": "position_stop_reduce",
            "trailing_stop_raised": trailing_raised,
            "reduce_sizing": sizing_dict,
            "position_stop_state": state,
            "stop_policy_id": stop_policy_id,
            "requested_exit_quantity": quantity,
            "blocked_quantity": ruling.get("blocked_quantity"),
        }
        plan_arguments: dict[str, Any] = {
            "action_plan_id": f"{run_id}:{symbol}:stop-reduce",
            "candidate_id": candidate_id,
            "action": ActionType.REDUCE.value,
            "classification": Classification.TEMPORARY_EXIT_WATCH.value,
            "decision_status": DecisionStatus.READY,
            "structure_stage": StructureStage.BREAKDOWN,
            "setup_type": SetupType.WATCH_OR_REJECT,
            "risk_overlay": RiskOverlay.NONE,
            "evidence_status": source_gate.status,
            "generated_at": generated_at,
            "as_of": generated_at,
            "source": "position_stop_reduce",
            "data_date": trade_date,
            "candidate_classification": (
                CandidateClassification.TODAY_ACTIONABLE.value
            ),
            "confidence": 1.0,
            "is_hard_constraint": True,
            "entry_band": None,
            "no_chase": False,
            "current_price": price,
            "chase_forbidden_above": None,
            "pressure": None,
            "invalidation": None,
            "position_precondition": "existing_position",
            "sellable_quantity": sellable_quantity,
            "locked_quantity": locked_quantity,
            "evidence_refs": evidence_refs,
            "source_gate": source_gate,
            "t1_plan": None,
        }
        decision = resolve_conflicts(
            (
                ProposedAction(
                    symbol=symbol,
                    action=ActionType.REDUCE,
                    classification=ConflictClassification.EXIT,
                    reason_codes=reason_codes,
                    evidence_refs=evidence_refs,
                ),
            )
        )
        items.append(
            {
                "symbol": symbol,
                "candidate": candidate,
                "position_state": None,
                "decision": decision,
                "assessment": None,
                "action": ActionType.REDUCE,
                "role": role,
                "strategy_id": strategy_id,
                "position": position,
                "sellable_quantity": sellable_quantity,
                "locked_quantity": locked_quantity,
                "plan_arguments": plan_arguments,
                "base_blocking_reasons": (),
                "scenarios": None,
                "t_plan": None,
            }
        )
        candidates.append(candidate)
    return items, candidates
