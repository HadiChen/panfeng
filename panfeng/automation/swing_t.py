"""Explicit swing T candidate synthesis (v2.1 Phase 5 / G3).

Only trades against a single sellable ``(trading_position, strategy_id)`` base
when the stop state machine permits T (``t_allowed`` / ``positive_t_allowed`` /
``reverse_t_allowed``):

- ``positive_t`` (正 T): observation-zone touch (MA5/MA20) + intraday
  stabilization (above VWAP or stopped falling) + coherent buy levels.
- ``inverse_t`` (反 T): high-level weakening evidence (overextended +
  divergence + VWAP loss, or >=2 weakening families) + coherent buyback levels;
  mandatory ``buyback_commitment`` rides on the plan.

Default mode is **observation-only** (``allow_live_execution=False``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from panfeng.automation.profit_reduce import _weakening_evidence
from panfeng.contracts import (
    ActionType,
    CandidateClassification,
    Classification,
    ConflictClassification,
    DecisionStatus,
    EvidenceStatus,
    RiskOverlay,
    SetupType,
    SourceGate,
    StructureStage,
)
from panfeng.portfolio.ledger import PortfolioSnapshot, Position
from panfeng.portfolio.t1 import (
    MarketSession,
    TRejection,
    build_next_day_scenarios,
    build_t1_position,
    build_t_action_plan,
)
from panfeng.portfolio.tradability import TradabilityEvidence, refuse_untradable
from panfeng.risk.conflicts import ProposedAction, resolve_conflicts

LOT_SIZE = 100


@dataclass(frozen=True)
class SwingTVerdict:
    """Evaluation verdict for one held symbol's T candidate."""

    triggered: bool
    action: ActionType | None = None
    blocked_reason: str | None = None
    role: str | None = None
    strategy_id: str | None = None
    holding_horizon: str = "swing_position"
    quantity: int = 0
    sellable_quantity: int = 0
    locked_quantity: int = 0
    evidence_tags: tuple[str, ...] = ()


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return dec if dec.is_finite() else None


def _coerce_band(raw: Any) -> tuple[Decimal, Decimal] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        return None
    low = _to_decimal(raw[0])
    high = _to_decimal(raw[1])
    if low is None or high is None or low <= 0 or high < low:
        return None
    return (low, high)


def evaluate_swing_t(
    candidate: Mapping[str, Any],
    *,
    position: Position,
    now: datetime,
    stop_ruling: Mapping[str, Any] | None = None,
) -> SwingTVerdict:
    """Evaluate whether a trading position qualifies for positive or inverse T."""
    _ = now
    trading_lots = [lot for lot in position.lots if lot.role == "trading_position"]
    if not trading_lots:
        return SwingTVerdict(
            triggered=False, blocked_reason="swing_t_core_only_untouched"
        )
    groups = sorted({(lot.role, lot.strategy_id) for lot in trading_lots})
    if len(groups) != 1:
        return SwingTVerdict(
            triggered=False, blocked_reason="mixed_role_strategy_position"
        )
    role, strategy_id = groups[0]
    sellable_quantity = position.sellable_quantity_for(
        role=role, strategy_id=strategy_id
    )
    locked_quantity = position.locked_quantity_for(role=role, strategy_id=strategy_id)
    holding_horizon = next(
        (
            str(getattr(lot, "holding_horizon", "") or "")
            for lot in trading_lots
            if getattr(lot, "holding_horizon", "")
        ),
        "swing_position",
    )
    if sellable_quantity < LOT_SIZE:
        return SwingTVerdict(
            triggered=False,
            blocked_reason="missing_sellable_base",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )
    if isinstance(stop_ruling, Mapping) and stop_ruling.get("t_allowed") is False:
        return SwingTVerdict(
            triggered=False,
            blocked_reason="stop_state_forbids_t",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )

    stage = str(candidate.get("structure_stage") or "")
    if stage == StructureStage.BREAKDOWN.value:
        return SwingTVerdict(
            triggered=False,
            blocked_reason="structure_invalidated_no_t",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )

    # Check inverse T evidence first (high-level weakening).
    weak_families, weak_signals = _weakening_evidence(candidate)
    inv_ok = (
        candidate.get("overextended") is True
        and candidate.get("bearish_divergence") is True
        and (
            candidate.get("vwap_lost") is True
            or candidate.get("closed_below_vwap") is True
        )
    ) or len(weak_families) >= 2
    rev_allowed = not (
        isinstance(stop_ruling, Mapping)
        and stop_ruling.get("reverse_t_allowed") is False
    )

    # Check positive T evidence (observation-zone MA5/MA20 touch + intraday stabilize).
    day_low = _to_decimal(candidate.get("day_low", candidate.get("low")))
    ma5 = _to_decimal(candidate.get("ma5"))
    ma20 = _to_decimal(candidate.get("ma20"))
    touched_ma = (
        candidate.get("observation_zone_touched") is True
        or (day_low is not None and ma5 is not None and ma5 > 0 and day_low <= ma5)
        or (day_low is not None and ma20 is not None and ma20 > 0 and day_low <= ma20)
    )
    stabilized = (
        candidate.get("last_above_vwap") is True
        or candidate.get("intraday_stopped_falling") is True
    )
    pos_ok = touched_ma and stabilized
    pos_allowed = not (
        isinstance(stop_ruling, Mapping)
        and stop_ruling.get("positive_t_allowed") is False
    )

    action: ActionType | None = None
    tags: tuple[str, ...] = ()
    if inv_ok and rev_allowed and not pos_ok:
        action = ActionType.INVERSE_T
        tags = tuple(dict.fromkeys(("swing_t_inverse", *weak_signals)))
    elif pos_ok and pos_allowed and not inv_ok:
        action = ActionType.POSITIVE_T
        tags = ("observation_zone_t", "intraday_stabilized")
    else:
        return SwingTVerdict(
            triggered=False,
            blocked_reason="swing_t_evidence_ambiguous_or_missing",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )

    band = _coerce_band(candidate.get("entry_band"))
    pressure = _to_decimal(candidate.get("pressure"))
    invalidation = _to_decimal(
        candidate.get("invalidation", candidate.get("invalidation_price"))
    )
    current_price = _to_decimal(candidate.get("current_price"))
    if (
        band is None
        or pressure is None
        or invalidation is None
        or current_price is None
        or current_price <= 0
    ):
        return SwingTVerdict(
            triggered=False,
            blocked_reason="required_action_levels_missing",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )

    desired_raw = candidate.get("desired_quantity")
    desired = (
        desired_raw
        if isinstance(desired_raw, int)
        and not isinstance(desired_raw, bool)
        and desired_raw >= LOT_SIZE
        else sellable_quantity
    )
    capped_qty = (min(desired, sellable_quantity) // LOT_SIZE) * LOT_SIZE
    if capped_qty < LOT_SIZE:
        return SwingTVerdict(
            triggered=False,
            blocked_reason="missing_sellable_base",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )

    return SwingTVerdict(
        triggered=True,
        action=action,
        role=role,
        strategy_id=strategy_id,
        holding_horizon=holding_horizon,
        quantity=capped_qty,
        sellable_quantity=sellable_quantity,
        locked_quantity=locked_quantity,
        evidence_tags=tags,
    )


def _coerce_stage(raw: Any) -> StructureStage:
    if isinstance(raw, StructureStage):
        return raw
    try:
        return StructureStage(str(raw))
    except ValueError:
        return StructureStage.UNKNOWN


def _coerce_setup(raw: Any) -> SetupType:
    if isinstance(raw, SetupType):
        return raw
    try:
        return SetupType(str(raw))
    except ValueError:
        return SetupType.MA_PULLBACK_CONFIRM


def build_swing_t_items(
    *,
    resolved_items: Sequence[Mapping[str, Any]],
    portfolio_snapshot: PortfolioSnapshot,
    source_gate: SourceGate,
    generated_at: datetime,
    run_id: str,
    trade_date: str,
    budget_policy: Any = None,
    stop_rulings: Mapping[str, Mapping[str, Any]] | None = None,
    tradability: Mapping[str, TradabilityEvidence] | None = None,
    allow_live_execution: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Synthesize explicit two-leg ``POSITIVE_T`` / ``INVERSE_T`` items."""
    if source_gate.status is not EvidenceStatus.AVAILABLE:
        return [], []

    items: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for item in resolved_items:
        symbol = str(item.get("symbol") or "").strip()
        if not symbol:
            continue
        if item.get("action") in {
            ActionType.EXIT,
            ActionType.REDUCE,
            ActionType.ADD,
        }:
            continue
        position = portfolio_snapshot.position(symbol)
        if position is None:
            continue
        raw_candidate = item.get("candidate")
        if not isinstance(raw_candidate, Mapping):
            continue
        verdict = evaluate_swing_t(
            raw_candidate,
            position=position,
            now=generated_at,
            stop_ruling=(stop_rulings or {}).get(symbol),
        )
        if (
            not verdict.triggered
            or verdict.action is None
            or verdict.role is None
            or verdict.strategy_id is None
        ):
            continue
        if refuse_untradable(verdict.action, (tradability or {}).get(symbol)):
            continue

        band = _coerce_band(raw_candidate.get("entry_band"))
        pressure_dec = _to_decimal(raw_candidate.get("pressure"))
        inv_dec = _to_decimal(
            raw_candidate.get("invalidation", raw_candidate.get("invalidation_price"))
        )
        price_dec = _to_decimal(raw_candidate.get("current_price"))
        if band is None or pressure_dec is None or inv_dec is None or price_dec is None:
            continue

        scenarios = build_next_day_scenarios(
            entry_band=band, pressure=pressure_dec, invalidation=inv_dec
        )
        t_plan = build_t_action_plan(
            kind=verdict.action.value,
            state=build_t1_position(portfolio_snapshot, symbol),
            market=MarketSession(
                symbol=symbol,
                as_of=generated_at,
                last_price=price_dec,
                fee_rate=(
                    budget_policy.buy_fee_rate
                    if budget_policy is not None
                    else Decimal("0")
                ),
                sell_fee_rate=(
                    budget_policy.sell_fee_rate if budget_policy is not None else None
                ),
                slippage_rate=(
                    budget_policy.slippage_rate
                    if budget_policy is not None
                    else Decimal("0")
                ),
            ),
            desired_quantity=verdict.quantity,
            sellable_core=position.sellable_quantity_for(role="core_position"),
            entry_band=band,
            pressure=pressure_dec,
            invalidation=inv_dec,
            next_day_scenarios=scenarios,
        )
        if isinstance(t_plan, TRejection):
            continue

        buy_leg = (
            t_plan.first_leg
            if verdict.action is ActionType.POSITIVE_T
            else t_plan.second_leg
        )
        action_source = (
            "observation_zone_t"
            if verdict.action is ActionType.POSITIVE_T
            else "swing_t_inverse"
        )
        t_detail: dict[str, Any] = {
            "mode": action_source,
            "kind": verdict.action.value,
            "observation_only": not allow_live_execution,
            "first_leg": {
                "side": t_plan.first_leg.side,
                "quantity": t_plan.first_leg.quantity,
            },
            "second_leg": {
                "side": t_plan.second_leg.side,
                "quantity": t_plan.second_leg.quantity,
            },
            "buyback_commitment": (
                t_plan.buyback_commitment.to_dict()
                if t_plan.buyback_commitment is not None
                else None
            ),
        }
        existing_refs = raw_candidate.get("evidence_refs")
        base_refs = (
            tuple(r for r in existing_refs if isinstance(r, str) and r.strip())
            if isinstance(existing_refs, (list, tuple))
            else ()
        )
        evidence_refs = tuple(
            dict.fromkeys((*base_refs, f"{action_source}:{trade_date}:{symbol}"))
        )
        reason_codes = (
            action_source,
            *verdict.evidence_tags,
            *(("swing_t_observation_only",) if not allow_live_execution else ()),
        )
        candidate_id = f"{run_id}:{symbol}:swing-t-candidate"
        candidate = dict(raw_candidate)
        candidate.update(
            {
                "candidate_id": candidate_id,
                "symbol": symbol,
                "code": symbol,
                "strategy_id": verdict.strategy_id,
                "role": verdict.role,
                "holding_horizon": verdict.holding_horizon,
                "has_position": True,
                "classification": Classification.HOLD_MANAGE.value,
                "candidate_classification": (
                    CandidateClassification.TODAY_ACTIONABLE.value
                ),
                "current_price": float(price_dec),
                "entry_band": [float(band[0]), float(band[1])],
                "pressure": float(pressure_dec),
                "invalidation_price": float(inv_dec),
                "desired_quantity": buy_leg.quantity,
                "t_buy_leg_quantity": buy_leg.quantity,
                "t_legs": (
                    {
                        "side": t_plan.first_leg.side,
                        "quantity": t_plan.first_leg.quantity,
                        "cash_impact": str(t_plan.first_leg.cash_impact),
                        "exposure_impact": str(t_plan.first_leg.exposure_impact),
                    },
                    {
                        "side": t_plan.second_leg.side,
                        "quantity": t_plan.second_leg.quantity,
                        "cash_impact": str(t_plan.second_leg.cash_impact),
                        "exposure_impact": str(t_plan.second_leg.exposure_impact),
                    },
                ),
                "buyback_commitment": (
                    t_plan.buyback_commitment.to_dict()
                    if t_plan.buyback_commitment is not None
                    else None
                ),
                "reason_codes": list(reason_codes),
                "evidence_refs": list(evidence_refs),
                "action_source": action_source,
                "t_detail": t_detail,
            }
        )
        plan_arguments: dict[str, Any] = {
            "action_plan_id": f"{run_id}:{symbol}:swing-t",
            "candidate_id": candidate_id,
            "action": verdict.action.value,
            "classification": Classification.HOLD_MANAGE.value,
            "decision_status": DecisionStatus.READY,
            "structure_stage": _coerce_stage(raw_candidate.get("structure_stage")),
            "setup_type": _coerce_setup(raw_candidate.get("setup_type")),
            "risk_overlay": (
                RiskOverlay.DIVERGENCE_WARNING
                if verdict.action is ActionType.INVERSE_T
                else RiskOverlay.NONE
            ),
            "evidence_status": source_gate.status,
            "generated_at": generated_at,
            "as_of": generated_at,
            "source": action_source,
            "data_date": trade_date,
            "candidate_classification": (
                CandidateClassification.TODAY_ACTIONABLE.value
            ),
            "confidence": 1.0,
            "is_hard_constraint": True,
            "entry_band": (float(band[0]), float(band[1])),
            "no_chase": False,
            "current_price": float(price_dec),
            "chase_forbidden_above": None,
            "pressure": float(pressure_dec),
            "invalidation": float(inv_dec),
            "position_precondition": "existing_position",
            "sellable_quantity": verdict.sellable_quantity,
            "locked_quantity": verdict.locked_quantity,
            "evidence_refs": evidence_refs,
            "source_gate": source_gate,
            "t1_plan": None,
        }
        proposed = ProposedAction(
            symbol=symbol,
            action=verdict.action,
            classification=ConflictClassification.HOLD_MANAGE,
            reason_codes=reason_codes,
            evidence_refs=evidence_refs,
        )
        competing = item.get("decision")
        actions: list[ProposedAction] = [proposed]
        if competing is not None and getattr(competing, "action", None) is not None:
            if competing.action != proposed:
                actions.append(competing.action)
        decision = resolve_conflicts(tuple(actions))
        blocking = () if allow_live_execution else ("swing_t_observation_only",)
        items.append(
            {
                "symbol": symbol,
                "candidate": candidate,
                "position_state": item.get("position_state"),
                "decision": decision,
                "assessment": item.get("assessment"),
                "action": verdict.action,
                "role": verdict.role,
                "strategy_id": verdict.strategy_id,
                "position": position,
                "sellable_quantity": verdict.sellable_quantity,
                "locked_quantity": verdict.locked_quantity,
                "plan_arguments": plan_arguments,
                "base_blocking_reasons": blocking,
                "scenarios": scenarios,
                "t_plan": t_plan,
            }
        )
        candidates.append(candidate)
    return items, candidates
