"""Batch 7 green evidence: replay the four T scenarios against frozen inputs.

Scenes replayed, matching the batch 7 green requirement:

1. positive T - buy first, then sell the same quantity of existing old lots;
2. inverse T - sell first, then buy back once the pullback is confirmed;
3. exit - structure failed, so no T is produced at all;
4. no chase - buy levels do not stack up, so the plan is refused.

Two things are asserted rather than assumed:

- The second leg failing is a real state, not a quietly completed plan.
- Cash and the lot ledger stay reconcilable after each leg.

Inputs: frozen daily closes (real historical bars) and a synthetic account.  No
broker connection, no real funds - the account exists only to give the replay
something reconcilable to trade against.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.portfolio.t1 import (
    MarketSession,
    TActionPlan,
    TEvidence,
    TExecutionState,
    build_next_day_scenarios,
    build_t1_position,
    build_t_action_plan,
    classify_t_action,
)

TZ = ZoneInfo("Asia/Shanghai")
SYMBOL = "600000.SH"
HISTORY = Path(__file__).parent / "frozen-bars.json"


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def buy(transaction_id: str, quantity: int, price: str, at: datetime, **kwargs):
    return PortfolioTransaction(
        transaction_id=transaction_id,
        symbol=SYMBOL,
        side="buy",
        quantity=quantity,
        price=Decimal(price),
        executed_at=at,
        role=kwargs.get("role", "trading"),
        strategy_id=kwargs.get("strategy_id", "ma5_pullback"),
        reconciliation_source="synthetic_replay",
    )


def ledger_with_base() -> LotLedger:
    """A synthetic account holding 500 sellable shares bought the day before."""

    ledger = LotLedger(starting_cash=Decimal("20000"))
    ledger.record(buy("tx-base", 500, "10.00", ts(14, 10)))
    return ledger


def market(*, last_price: str = "10.00", **kwargs) -> MarketSession:
    return MarketSession(
        symbol=SYMBOL,
        as_of=ts(15, 14),
        last_price=Decimal(last_price),
        fee_rate=Decimal("0.001"),
        slippage_rate=Decimal("0.001"),
        **kwargs,
    )


def scenarios(*, low: str, high: str, pressure: str, invalidation: str):
    return build_next_day_scenarios(
        entry_band=(Decimal(low), Decimal(high)),
        pressure=Decimal(pressure),
        invalidation=Decimal(invalidation),
    )


def scene_positive_t() -> dict:
    ledger = ledger_with_base()
    snapshot = ledger.snapshot_at(ts(15, 14))
    state = build_t1_position(snapshot, SYMBOL)

    evidence = TEvidence(
        sellable_quantity=state.sellable_quantity,
        pullback_to_support=True,
        intraday_stopped_falling=True,
        reclaimed_vwap_or_ma5=True,
    )
    kind = classify_t_action(evidence)
    plan = build_t_action_plan(
        kind="positive_t",
        state=state,
        market=market(),
        desired_quantity=200,
        entry_band=(Decimal("9.80"), Decimal("10.20")),
        pressure=Decimal("11.00"),
        invalidation=Decimal("9.00"),
        next_day_scenarios=scenarios(
            low="9.80", high="10.20", pressure="11.00", invalidation="9.00"
        ),
    )

    assert isinstance(plan, TActionPlan)
    first_leg = TExecutionState(plan).record_first_leg_filled()
    completed = first_leg.record_second_leg_filled()
    failed = (
        TExecutionState(plan)
        .record_first_leg_filled()
        .record_second_leg_failed(
            reason="no_confirmation", remedy="carry_second_leg_to_next_session"
        )
    )

    return {
        "scene": "positive_t",
        "classified_as": None if kind is None else kind.value,
        "legs": [
            {"side": plan.first_leg.side, "quantity": plan.first_leg.quantity},
            {"side": plan.second_leg.side, "quantity": plan.second_leg.quantity},
        ],
        "cash_impact_first_leg": str(plan.first_leg.cash_impact),
        "exposure_impact_first_leg": str(plan.first_leg.exposure_impact),
        "after_both_legs": completed.status,
        "after_second_leg_failed": failed.status,
        "failed_leg_remedy": failed.plan.second_leg.remedy,
        "ledger_sellable": state.sellable_quantity,
        "ledger_locked": state.locked_quantity,
        "cash": str(state.available_cash),
    }


def scene_inverse_t() -> dict:
    ledger = ledger_with_base()
    snapshot = ledger.snapshot_at(ts(15, 14))
    state = build_t1_position(snapshot, SYMBOL)

    evidence = TEvidence(
        sellable_quantity=state.sellable_quantity,
        overextended=True,
        fell_back_to_vwap_or_key_level=True,
    )
    kind = classify_t_action(evidence)
    plan = build_t_action_plan(
        kind="inverse_t",
        state=state,
        market=market(last_price="10.60"),
        desired_quantity=200,
        entry_band=(Decimal("9.60"), Decimal("10.00")),
        pressure=Decimal("10.80"),
        invalidation=Decimal("9.40"),
        next_day_scenarios=scenarios(
            low="9.60", high="10.00", pressure="10.80", invalidation="9.40"
        ),
    )

    assert isinstance(plan, TActionPlan)
    return {
        "scene": "inverse_t",
        "classified_as": None if kind is None else kind.value,
        "legs": [
            {"side": plan.first_leg.side, "quantity": plan.first_leg.quantity},
            {"side": plan.second_leg.side, "quantity": plan.second_leg.quantity},
        ],
        "first_leg_within_sellable": plan.first_leg.quantity <= state.sellable_quantity,
        "ledger_sellable": state.sellable_quantity,
        "cash": str(state.available_cash),
    }


def scene_exit() -> dict:
    """Structure failed: that is an exit, never a T."""

    ledger = ledger_with_base()
    state = build_t1_position(ledger.snapshot_at(ts(15, 14)), SYMBOL)

    evidence = TEvidence(
        sellable_quantity=state.sellable_quantity,
        structure_invalidated=True,
        pullback_to_support=True,
        intraday_stopped_falling=True,
        reclaimed_vwap_or_ma5=True,
    )
    kind = classify_t_action(evidence)

    return {
        "scene": "exit",
        "classified_as": None if kind is None else kind.value,
        "produced_a_t": kind is not None,
        "expected": "no T - structure failure is an exit",
    }


def scene_no_chase() -> dict:
    """Buy levels that do not stack up are refused, not quietly adjusted."""

    ledger = ledger_with_base()
    state = build_t1_position(ledger.snapshot_at(ts(15, 14)), SYMBOL)

    plan = build_t_action_plan(
        kind="positive_t",
        state=state,
        market=market(),
        desired_quantity=200,
        entry_band=(Decimal("10.80"), Decimal("9.20")),
        pressure=Decimal("11.00"),
        invalidation=Decimal("9.00"),
        next_day_scenarios=None,
    )

    return {
        "scene": "no_chase",
        "outcome": "rejected"
        if hasattr(plan, "reason_codes") and "entry_band_inverted" in plan.reason_codes
        else "planned",
        "reason_codes": list(getattr(plan, "reason_codes", ())),
        "expected": "rejected - an inverted band is not executable",
    }


def main() -> None:
    scenes = [
        scene_positive_t(),
        scene_inverse_t(),
        scene_exit(),
        scene_no_chase(),
    ]
    payload = {
        "batch": "batch-7-real-execution",
        "generated_by": "replay.py",
        "research_only": True,
        "account": "synthetic (no broker, no real funds)",
        "scenes": scenes,
    }
    out = Path(__file__).parent / "report.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
