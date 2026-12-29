"""High-level weakening profit-taking reduce (v2.1 Phase 3 / G2b).

Combines existing divergence, volume/price, intraday VWAP, acceleration,
capital-escape, and sector-weakening signals into four independent evidence
families so correlated flags (for example ``top_structure`` and
``high_volume_stalling``) are never double-counted.  Pure, zero-I/O,
fail-closed:

- Never touches ``core_position`` (§5.2).
- Never auto-splits mixed ``(trading_position, strategy_id)`` holdings.
- Never triggers underwater, without high-level context, or on fewer than two
  independent weakening families.
- Sizes in A-share 100-share whole lots scaling dynamically with the number of
  matched weakening families (single sellable lot clears 100 shares).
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
from panfeng.portfolio.tradability import TradabilityEvidence, refuse_untradable
from panfeng.risk.conflicts import ProposedAction, resolve_conflicts

LOT_SIZE = 100
MIN_WEAKENING_FAMILIES = 2
TOTAL_WEAKENING_FAMILIES = 4


@dataclass(frozen=True)
class ProfitReduceSizing:
    """Dynamic whole-lot sizing audit payload for a profit-reduce plan."""

    sellable_quantity: int
    total_lots: int
    family_count: int
    reduce_lots: int
    quantity: int
    single_lot_exit: bool
    matched_families: tuple[str, ...]
    matched_signals: tuple[str, ...]
    high_level_reasons: tuple[str, ...]
    current_price: Decimal | None
    average_cost: Decimal | None
    pressure: Decimal | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": "profit_reduce_dynamic_lots",
            "sellable_quantity": self.sellable_quantity,
            "total_lots": self.total_lots,
            "family_count": self.family_count,
            "reduce_lots": self.reduce_lots,
            "quantity": self.quantity,
            "single_lot_exit": self.single_lot_exit,
            "matched_families": list(self.matched_families),
            "matched_signals": list(self.matched_signals),
            "high_level_reasons": list(self.high_level_reasons),
            "current_price": (
                float(self.current_price) if self.current_price is not None else None
            ),
            "average_cost": (
                float(self.average_cost) if self.average_cost is not None else None
            ),
            "pressure": float(self.pressure) if self.pressure is not None else None,
        }


@dataclass(frozen=True)
class ProfitReduceVerdict:
    """Evaluation verdict for one held symbol."""

    triggered: bool
    blocked_reason: str | None = None
    role: str | None = None
    strategy_id: str | None = None
    holding_horizon: str = "swing_position"
    sellable_quantity: int = 0
    locked_quantity: int = 0
    sizing: ProfitReduceSizing | None = None


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return dec if dec.is_finite() else None


def compute_profit_reduce_quantity(
    *,
    sellable_quantity: int,
    matched_families: tuple[str, ...],
    matched_signals: tuple[str, ...],
    high_level_reasons: tuple[str, ...],
    current_price: Decimal | None,
    average_cost: Decimal | None,
    pressure: Decimal | None,
) -> ProfitReduceSizing:
    """Compute whole-lot reduce quantity scaled by independent weakening families."""
    total_lots = max(0, sellable_quantity) // LOT_SIZE
    family_count = len(matched_families)
    single_lot_exit = False
    if total_lots <= 0 or family_count < MIN_WEAKENING_FAMILIES:
        reduce_lots = 0
        quantity = 0
    elif total_lots == 1:
        reduce_lots = 1
        quantity = LOT_SIZE
        single_lot_exit = True
    else:
        tier = min(family_count - 1, TOTAL_WEAKENING_FAMILIES - 1)
        reduce_lots = min(total_lots, max(1, (total_lots * tier + 2) // 3))
        quantity = reduce_lots * LOT_SIZE
    return ProfitReduceSizing(
        sellable_quantity=sellable_quantity,
        total_lots=total_lots,
        family_count=family_count,
        reduce_lots=reduce_lots,
        quantity=quantity,
        single_lot_exit=single_lot_exit,
        matched_families=matched_families,
        matched_signals=matched_signals,
        high_level_reasons=high_level_reasons,
        current_price=current_price,
        average_cost=average_cost,
        pressure=pressure,
    )


def _high_level_context(
    candidate: Mapping[str, Any],
    *,
    current_price: Decimal,
    pressure: Decimal | None,
) -> tuple[str, ...]:
    reasons: list[str] = []
    if pressure is not None and pressure > 0:
        day_high = _to_decimal(candidate.get("day_high"))
        if day_high is None:
            day_high = _to_decimal(candidate.get("high"))
        if current_price >= pressure:
            reasons.append("pressure_touched_close")
        elif day_high is not None and day_high >= pressure:
            reasons.append("pressure_touched_high")
    if candidate.get("acceleration_risk") in {"suspected", "confirmed"}:
        reasons.append(f"acceleration_risk_{candidate['acceleration_risk']}")
    if candidate.get("top_structure") is True:
        reasons.append("top_structure")
    if candidate.get("high_position") is True:
        reasons.append("high_position")
    return tuple(reasons)


def _weakening_evidence(
    candidate: Mapping[str, Any],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Collect independent weakening evidence families (anti-double-counting)."""
    families: list[str] = []
    signals: list[str] = []

    def _record(family: str, *found: str) -> None:
        if found:
            families.append(family)
            signals.extend(found)

    # Family 1: momentum / divergence
    mom: list[str] = []
    if candidate.get("bearish_divergence") is True:
        mom.append("bearish_divergence")
    div_grade = candidate.get("divergence_grade")
    if div_grade in {"tactical_downgrade", "risk_veto"}:
        mom.append(f"divergence_{div_grade}")
    if candidate.get("momentum_failure") is True:
        mom.append("momentum_failure")
    _record("momentum", *mom)

    # Family 2: volume/price (top_structure & high_volume_stalling share one family)
    vp: list[str] = []
    if candidate.get("high_volume_stalling") is True:
        vp.append("high_volume_stalling")
    if candidate.get("top_structure") is True:
        vp.append("top_structure")
    if candidate.get("volume_price_failure") is True:
        vp.append("volume_price_failure")
    _record("volume_price", *vp)

    # Family 3: intraday / VWAP weakness
    intraday: list[str] = []
    for key in (
        "vwap_lost",
        "vwap_reclaim_failed",
        "closed_below_vwap",
        "intraday_weakness",
    ):
        if candidate.get(key) is True:
            intraday.append(key)
    _record("intraday", *intraday)

    # Family 4: acceleration overheating / capital escape / sector weakening
    risk_sec: list[str] = []
    if candidate.get("acceleration_risk") == "confirmed":
        risk_sec.append("acceleration_risk_confirmed")
    cap_escape = candidate.get("capital_escape_state")
    if cap_escape in {"confirmed_intraday", "confirmed_swing"}:
        risk_sec.append(f"capital_escape_{cap_escape}")
    for key in (
        "confirmed_intraday_escape",
        "sector_retreat",
        "relative_sector_weakness",
        "failed_breakout",
    ):
        if candidate.get(key) is True:
            risk_sec.append(key)
    _record("risk_or_sector", *risk_sec)

    return tuple(families), tuple(dict.fromkeys(signals))


def evaluate_profit_reduce(
    candidate: Mapping[str, Any],
    *,
    position: Position,
    now: datetime,
) -> ProfitReduceVerdict:
    """Evaluate whether a profitable trading position should reduce on weakening."""
    _ = now
    trading_lots = [lot for lot in position.lots if lot.role == "trading_position"]
    if not trading_lots:
        return ProfitReduceVerdict(
            triggered=False,
            blocked_reason="profit_reduce_core_only_untouched",
        )
    groups = sorted({(lot.role, lot.strategy_id) for lot in trading_lots})
    if len(groups) != 1:
        return ProfitReduceVerdict(
            triggered=False,
            blocked_reason="mixed_role_strategy_position",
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
        return ProfitReduceVerdict(
            triggered=False,
            blocked_reason="insufficient_sellable_quantity",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )

    total_qty = sum(lot.quantity for lot in trading_lots)
    average_cost: Decimal | None = (
        sum(
            (Decimal(str(lot.price)) * lot.quantity for lot in trading_lots),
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
        return ProfitReduceVerdict(
            triggered=False,
            blocked_reason="not_in_floating_profit",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )

    pressure = _to_decimal(candidate.get("pressure"))
    high_reasons = _high_level_context(
        candidate, current_price=current_price, pressure=pressure
    )
    if not high_reasons:
        return ProfitReduceVerdict(
            triggered=False,
            blocked_reason="high_level_context_missing",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )

    matched_families, matched_signals = _weakening_evidence(candidate)
    if len(matched_families) < MIN_WEAKENING_FAMILIES:
        return ProfitReduceVerdict(
            triggered=False,
            blocked_reason="insufficient_weakening_families",
            role=role,
            strategy_id=strategy_id,
            holding_horizon=holding_horizon,
            sellable_quantity=sellable_quantity,
            locked_quantity=locked_quantity,
        )

    sizing = compute_profit_reduce_quantity(
        sellable_quantity=sellable_quantity,
        matched_families=matched_families,
        matched_signals=matched_signals,
        high_level_reasons=high_reasons,
        current_price=current_price,
        average_cost=average_cost,
        pressure=pressure,
    )
    return ProfitReduceVerdict(
        triggered=sizing.quantity >= LOT_SIZE,
        blocked_reason=None
        if sizing.quantity >= LOT_SIZE
        else "insufficient_sellable_quantity",
        role=role,
        strategy_id=strategy_id,
        holding_horizon=holding_horizon,
        sellable_quantity=sellable_quantity,
        locked_quantity=locked_quantity,
        sizing=sizing,
    )


def _coerce_structure_stage(raw: Any) -> StructureStage:
    if isinstance(raw, StructureStage):
        return raw
    if isinstance(raw, str):
        try:
            return StructureStage(raw)
        except ValueError:
            return StructureStage.UNKNOWN
    return StructureStage.UNKNOWN


def _coerce_setup_type(raw: Any) -> SetupType:
    if isinstance(raw, SetupType):
        return raw
    if isinstance(raw, str):
        try:
            return SetupType(raw)
        except ValueError:
            return SetupType.WATCH_OR_REJECT
    return SetupType.WATCH_OR_REJECT


def build_profit_reduce_items(
    *,
    resolved_items: Sequence[Mapping[str, Any]],
    portfolio_snapshot: PortfolioSnapshot,
    source_gate: SourceGate,
    generated_at: datetime,
    run_id: str,
    trade_date: str,
    tradability: Mapping[str, TradabilityEvidence] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Synthesize v2 ``REDUCE`` items for high-level weakening profit-taking."""
    if source_gate.status is not EvidenceStatus.AVAILABLE:
        return [], []

    items: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for item in resolved_items:
        symbol = str(item.get("symbol") or "").strip()
        if not symbol:
            continue
        # Strict precedence: stop_exit / stop_reduce / TEMPORARY_EXIT already win.
        if item.get("action") in {ActionType.EXIT, ActionType.REDUCE}:
            continue
        position = portfolio_snapshot.position(symbol)
        if position is None:
            continue
        raw_candidate = item.get("candidate")
        if not isinstance(raw_candidate, Mapping):
            continue
        verdict = evaluate_profit_reduce(
            raw_candidate, position=position, now=generated_at
        )
        if not verdict.triggered or verdict.sizing is None:
            continue
        if verdict.role is None or verdict.strategy_id is None:
            continue
        # Respect halted / limit-down tradability gates (fail-closed).
        evidence = (tradability or {}).get(symbol)
        if refuse_untradable(ActionType.REDUCE, evidence):
            continue

        sizing = verdict.sizing
        role = verdict.role
        strategy_id = verdict.strategy_id
        existing_refs = raw_candidate.get("evidence_refs")
        base_refs = (
            tuple(r for r in existing_refs if isinstance(r, str) and r.strip())
            if isinstance(existing_refs, (list, tuple))
            else ()
        )
        evidence_refs = tuple(
            dict.fromkeys((*base_refs, f"profit_reduce:{trade_date}:{symbol}"))
        )
        reason_codes = (
            "profit_reduce",
            *(f"profit_reduce_family_{fam}" for fam in sizing.matched_families),
            *sizing.matched_signals,
        )
        overlay = (
            RiskOverlay.DISTRIBUTION_WARNING
            if any(
                fam in {"volume_price", "risk_or_sector"}
                for fam in sizing.matched_families
            )
            else RiskOverlay.DIVERGENCE_WARNING
        )
        structure_stage = _coerce_structure_stage(raw_candidate.get("structure_stage"))
        setup_type = _coerce_setup_type(raw_candidate.get("setup_type"))
        price_val = (
            float(sizing.current_price) if sizing.current_price is not None else None
        )
        pressure_val = float(sizing.pressure) if sizing.pressure is not None else None
        candidate_id = f"{run_id}:{symbol}:profit-reduce-candidate"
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
                "classification": Classification.HOLD_MANAGE.value,
                "candidate_classification": (
                    CandidateClassification.TODAY_ACTIONABLE.value
                ),
                "desired_quantity": sizing.quantity,
                "current_price": price_val,
                "pressure": pressure_val,
                "reason_codes": list(reason_codes),
                "evidence_refs": list(evidence_refs),
                "action_source": "profit_reduce",
                "reduce_sizing": sizing.to_dict(),
                "requested_exit_quantity": sizing.quantity,
                "blocked_quantity": 0,
            }
        )
        plan_arguments: dict[str, Any] = {
            "action_plan_id": f"{run_id}:{symbol}:profit-reduce",
            "candidate_id": candidate_id,
            "action": ActionType.REDUCE.value,
            "classification": Classification.HOLD_MANAGE.value,
            "decision_status": DecisionStatus.READY,
            "structure_stage": structure_stage,
            "setup_type": setup_type,
            "risk_overlay": overlay,
            "evidence_status": source_gate.status,
            "generated_at": generated_at,
            "as_of": generated_at,
            "source": "profit_reduce",
            "data_date": trade_date,
            "candidate_classification": (
                CandidateClassification.TODAY_ACTIONABLE.value
            ),
            "confidence": 1.0,
            "is_hard_constraint": True,
            "entry_band": None,
            "no_chase": False,
            "current_price": price_val,
            "chase_forbidden_above": None,
            "pressure": pressure_val,
            "invalidation": None,
            "position_precondition": "existing_position",
            "sellable_quantity": verdict.sellable_quantity,
            "locked_quantity": verdict.locked_quantity,
            "evidence_refs": evidence_refs,
            "source_gate": source_gate,
            "t1_plan": None,
        }
        proposed = ProposedAction(
            symbol=symbol,
            action=ActionType.REDUCE,
            classification=ConflictClassification.EXIT,
            reason_codes=reason_codes,
            evidence_refs=evidence_refs,
        )
        competing = item.get("decision")
        actions: list[ProposedAction] = [proposed]
        if competing is not None and getattr(competing, "action", None) is not None:
            prior_action = competing.action
            if prior_action != proposed:
                actions.append(prior_action)
        decision = resolve_conflicts(tuple(actions))
        items.append(
            {
                "symbol": symbol,
                "candidate": candidate,
                "position_state": item.get("position_state"),
                "decision": decision,
                "assessment": item.get("assessment"),
                "action": ActionType.REDUCE,
                "role": role,
                "strategy_id": strategy_id,
                "position": position,
                "sellable_quantity": verdict.sellable_quantity,
                "locked_quantity": verdict.locked_quantity,
                "plan_arguments": plan_arguments,
                "base_blocking_reasons": (),
                "scenarios": item.get("scenarios"),
                "t_plan": None,
            }
        )
        candidates.append(candidate)
    return items, candidates
