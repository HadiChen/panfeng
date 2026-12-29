"""Profitable pullback ADD candidate synthesis (v2.1 Phase 4 / G4).

Only activates on an existing single ``(role, strategy_id)`` holding with:

- ``confirmed_entry`` classification,
- floating profit (``current_price > average_cost``),
- pullback + reclaim structural evidence,
- coherent buy levels (``entry_band``, ``pressure``, ``invalidation < band_high``),
- stop state allowing adds (``stop_ruling["add_allowed"] is not False``) and no
  risk hard veto,
- untradable gate passing (not halted or sealed at limit up).

Default mode is **observation-only** (``allow_live_execution=False``): the
plan is sized through the regular ``add`` budget branch (so risk budget and
symbol/strategy/sector/correlation caps are recorded and counted) but carries
``position_add_observation_only`` so it is never auto-executed until approved.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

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
from panfeng.portfolio.t1 import build_next_day_scenarios
from panfeng.portfolio.tradability import TradabilityEvidence, refuse_untradable
from panfeng.risk.conflicts import ProposedAction, resolve_conflicts

_PULLBACK_STAGES = frozenset({"trend_pullback", "trend_reclaim"})
_PULLBACK_SETUPS = frozenset(
    {
        "ma_pullback_confirm",
        "ma20_support_reclaim",
        "trend_reclaim_vwap",
        "range_pullback",
    }
)


@dataclass(frozen=True)
class AddVerdict:
    """Evaluation verdict for one held symbol's ADD candidate."""

    triggered: bool
    blocked_reason: str | None = None
    role: str | None = None
    strategy_id: str | None = None
    holding_horizon: str = "swing_position"
    average_cost: Decimal | None = None
    current_price: Decimal | None = None
    pullback_reasons: tuple[str, ...] = ()
    reclaim_reasons: tuple[str, ...] = ()
    observation_only: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": "position_add_pullback",
            "observation_only": self.observation_only,
            "role": self.role,
            "strategy_id": self.strategy_id,
            "holding_horizon": self.holding_horizon,
            "average_cost": (
                float(self.average_cost) if self.average_cost is not None else None
            ),
            "current_price": (
                float(self.current_price) if self.current_price is not None else None
            ),
            "pullback_reasons": list(self.pullback_reasons),
            "reclaim_reasons": list(self.reclaim_reasons),
        }


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return dec if dec.is_finite() else None


def _valid_buy_levels(candidate: Mapping[str, Any]) -> bool:
    raw_band = candidate.get("entry_band")
    if not isinstance(raw_band, (list, tuple)) or len(raw_band) != 2:
        return False
    low = _to_decimal(raw_band[0])
    high = _to_decimal(raw_band[1])
    pressure = _to_decimal(candidate.get("pressure"))
    invalidation = _to_decimal(
        candidate.get("invalidation", candidate.get("invalidation_price"))
    )
    if low is None or high is None or pressure is None or invalidation is None:
        return False
    if low <= 0 or high < low or pressure <= 0 or invalidation <= 0:
        return False
    return invalidation < high


def _coerce_enum_text(raw: Any) -> str:
    if hasattr(raw, "value"):
        return str(raw.value)
    return str(raw or "").strip()


def evaluate_position_add(
    candidate: Mapping[str, Any],
    *,
    position: Position,
    stop_ruling: Mapping[str, Any] | None = None,
    assessment: Any = None,
    observation_only: bool = True,
) -> AddVerdict:
    """Evaluate whether a profitable held position qualifies for a pullback ADD."""
    groups = sorted({(lot.role, lot.strategy_id) for lot in position.lots})
    if len(groups) != 1:
        return AddVerdict(
            triggered=False,
            blocked_reason="mixed_role_strategy_position",
            observation_only=observation_only,
        )
    role, strategy_id = groups[0]
    holding_horizon = next(
        (
            str(getattr(lot, "holding_horizon", "") or "")
            for lot in position.lots
            if getattr(lot, "holding_horizon", "")
        ),
        "swing_position",
    )
    classification = _coerce_enum_text(candidate.get("classification"))
    if classification != Classification.CONFIRMED_ENTRY.value:
        return AddVerdict(
            triggered=False,
            blocked_reason="add_requires_confirmed_entry",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            observation_only=observation_only,
        )
    if isinstance(stop_ruling, Mapping) and stop_ruling.get("add_allowed") is False:
        return AddVerdict(
            triggered=False,
            blocked_reason="stop_state_forbids_add",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            observation_only=observation_only,
        )
    if assessment is not None and bool(getattr(assessment, "hard_veto", False)):
        return AddVerdict(
            triggered=False,
            blocked_reason="risk_hard_veto_forbids_add",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            observation_only=observation_only,
        )

    total_qty = sum(lot.quantity for lot in position.lots)
    average_cost: Decimal | None = (
        sum(
            (Decimal(str(lot.price)) * lot.quantity for lot in position.lots),
            Decimal("0"),
        )
        / total_qty
        if total_qty > 0
        else None
    )
    current_price = _to_decimal(candidate.get("current_price"))
    if (
        average_cost is None
        or average_cost <= 0
        or current_price is None
        or current_price <= average_cost
    ):
        return AddVerdict(
            triggered=False,
            blocked_reason="not_in_floating_profit",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            average_cost=average_cost,
            current_price=current_price,
            observation_only=observation_only,
        )

    stage = _coerce_enum_text(candidate.get("structure_stage"))
    setup = _coerce_enum_text(candidate.get("setup_type"))
    pullback_reasons: list[str] = []
    if stage in _PULLBACK_STAGES:
        pullback_reasons.append(f"stage_{stage}")
    if setup in _PULLBACK_SETUPS:
        pullback_reasons.append(f"setup_{setup}")
    if not pullback_reasons:
        return AddVerdict(
            triggered=False,
            blocked_reason="add_pullback_evidence_missing",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            average_cost=average_cost,
            current_price=current_price,
            observation_only=observation_only,
        )

    reclaim_reasons: list[str] = []
    if candidate.get("last_above_vwap") is True:
        reclaim_reasons.append("last_above_vwap")
    ma20 = _to_decimal(candidate.get("ma20"))
    if ma20 is not None and ma20 > 0 and current_price >= ma20:
        reclaim_reasons.append("price_above_ma20")
    if candidate.get("close_above_ma") is True:
        reclaim_reasons.append("close_above_ma")
    if not reclaim_reasons:
        return AddVerdict(
            triggered=False,
            blocked_reason="add_reclaim_evidence_missing",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            average_cost=average_cost,
            current_price=current_price,
            pullback_reasons=tuple(pullback_reasons),
            observation_only=observation_only,
        )

    if not _valid_buy_levels(candidate):
        return AddVerdict(
            triggered=False,
            blocked_reason="required_action_levels_missing",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            average_cost=average_cost,
            current_price=current_price,
            pullback_reasons=tuple(pullback_reasons),
            reclaim_reasons=tuple(reclaim_reasons),
            observation_only=observation_only,
        )

    return AddVerdict(
        triggered=True,
        role=role,
        strategy_id=strategy_id,
        holding_horizon=holding_horizon,
        average_cost=average_cost,
        current_price=current_price,
        pullback_reasons=tuple(pullback_reasons),
        reclaim_reasons=tuple(reclaim_reasons),
        observation_only=observation_only,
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


def _coerce_band(raw: Any) -> tuple[float, float] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        return None
    low = _to_decimal(raw[0])
    high = _to_decimal(raw[1])
    if low is None or high is None:
        return None
    return (float(low), float(high))


def build_position_add_items(
    *,
    resolved_items: Sequence[Mapping[str, Any]],
    portfolio_snapshot: PortfolioSnapshot,
    source_gate: SourceGate,
    generated_at: datetime,
    run_id: str,
    trade_date: str,
    stop_rulings: Mapping[str, Mapping[str, Any]] | None = None,
    tradability: Mapping[str, TradabilityEvidence] | None = None,
    allow_live_execution: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Synthesize v2 ``ADD`` items for profitable pullback-reclaim holdings."""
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
            ActionType.TEMPORARY_EXIT_WATCH,
        }:
            continue
        position = portfolio_snapshot.position(symbol)
        if position is None:
            continue
        raw_candidate = item.get("candidate")
        if not isinstance(raw_candidate, Mapping):
            continue
        verdict = evaluate_position_add(
            raw_candidate,
            position=position,
            stop_ruling=(stop_rulings or {}).get(symbol),
            assessment=item.get("assessment"),
            observation_only=not allow_live_execution,
        )
        if not verdict.triggered or verdict.role is None or verdict.strategy_id is None:
            continue
        if refuse_untradable(ActionType.ADD, (tradability or {}).get(symbol)):
            continue

        role = verdict.role
        strategy_id = verdict.strategy_id
        sellable_quantity = position.sellable_quantity_for(
            role=role, strategy_id=strategy_id
        )
        locked_quantity = position.locked_quantity_for(
            role=role, strategy_id=strategy_id
        )
        band = _coerce_band(raw_candidate.get("entry_band"))
        pressure_dec = _to_decimal(raw_candidate.get("pressure"))
        inv_dec = _to_decimal(
            raw_candidate.get("invalidation", raw_candidate.get("invalidation_price"))
        )
        price_val = (
            float(verdict.current_price) if verdict.current_price is not None else None
        )
        pressure_val = float(pressure_dec) if pressure_dec is not None else None
        inv_val = float(inv_dec) if inv_dec is not None else None

        existing_refs = raw_candidate.get("evidence_refs")
        base_refs = (
            tuple(r for r in existing_refs if isinstance(r, str) and r.strip())
            if isinstance(existing_refs, (list, tuple))
            else ()
        )
        evidence_refs = tuple(
            dict.fromkeys((*base_refs, f"position_add:{trade_date}:{symbol}"))
        )
        reason_codes = (
            "position_add",
            *verdict.pullback_reasons,
            *verdict.reclaim_reasons,
            *(("position_add_observation_only",) if not allow_live_execution else ()),
        )
        candidate_id = f"{run_id}:{symbol}:position-add-candidate"
        candidate = dict(raw_candidate)
        candidate.update(
            {
                "candidate_id": candidate_id,
                "symbol": symbol,
                "code": symbol,
                "strategy_id": strategy_id,
                "role": role,
                "holding_horizon": verdict.holding_horizon,
                "has_position": True,
                "has_fresh_setup": True,
                "classification": Classification.CONFIRMED_ENTRY.value,
                "candidate_classification": (
                    CandidateClassification.TODAY_ACTIONABLE.value
                ),
                "current_price": price_val,
                "entry_band": list(band) if band is not None else None,
                "pressure": pressure_val,
                "invalidation_price": inv_val,
                "reason_codes": list(reason_codes),
                "evidence_refs": list(evidence_refs),
                "action_source": "position_add",
                "add_detail": verdict.to_dict(),
            }
        )
        plan_arguments: dict[str, Any] = {
            "action_plan_id": f"{run_id}:{symbol}:position-add",
            "candidate_id": candidate_id,
            "action": ActionType.ADD.value,
            "classification": Classification.CONFIRMED_ENTRY.value,
            "decision_status": DecisionStatus.READY,
            "structure_stage": _coerce_stage(raw_candidate.get("structure_stage")),
            "setup_type": _coerce_setup(raw_candidate.get("setup_type")),
            "risk_overlay": RiskOverlay.NONE,
            "evidence_status": source_gate.status,
            "generated_at": generated_at,
            "as_of": generated_at,
            "source": "position_add",
            "data_date": trade_date,
            "candidate_classification": (
                CandidateClassification.TODAY_ACTIONABLE.value
            ),
            "confidence": 1.0,
            "is_hard_constraint": True,
            "entry_band": band,
            "no_chase": False,
            "current_price": price_val,
            "chase_forbidden_above": None,
            "pressure": pressure_val,
            "invalidation": inv_val,
            "position_precondition": "existing_position",
            "sellable_quantity": sellable_quantity,
            "locked_quantity": locked_quantity,
            "evidence_refs": evidence_refs,
            "source_gate": source_gate,
            "t1_plan": None,
        }
        proposed = ProposedAction(
            symbol=symbol,
            action=ActionType.ADD,
            classification=ConflictClassification.CONFIRMED_ENTRY,
            reason_codes=reason_codes,
            evidence_refs=evidence_refs,
        )
        competing = item.get("decision")
        actions: list[ProposedAction] = [proposed]
        if competing is not None and getattr(competing, "action", None) is not None:
            if competing.action != proposed:
                actions.append(competing.action)
        decision = resolve_conflicts(tuple(actions))
        blocking = () if allow_live_execution else ("position_add_observation_only",)
        scenarios = item.get("scenarios")
        if (
            scenarios is None
            and band is not None
            and pressure_dec is not None
            and inv_dec is not None
        ):
            try:
                scenarios = build_next_day_scenarios(
                    entry_band=(Decimal(str(band[0])), Decimal(str(band[1]))),
                    pressure=pressure_dec,
                    invalidation=inv_dec,
                )
            except (ArithmeticError, ValueError):
                scenarios = None
        items.append(
            {
                "symbol": symbol,
                "candidate": candidate,
                "position_state": item.get("position_state"),
                "decision": decision,
                "assessment": item.get("assessment"),
                "action": ActionType.ADD,
                "role": role,
                "strategy_id": strategy_id,
                "position": position,
                "sellable_quantity": sellable_quantity,
                "locked_quantity": locked_quantity,
                "plan_arguments": plan_arguments,
                "base_blocking_reasons": blocking,
                "scenarios": scenarios,
                "t_plan": None,
            }
        )
        candidates.append(candidate)
    return items, candidates
