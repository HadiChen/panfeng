from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.reports.execution_plan import project_execution_plan
from panfeng.risk.action_plan import build_action_plan


TZ = ZoneInfo("Asia/Shanghai")


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def action_plan(*, executable: bool = True):
    return build_action_plan(
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.5),
        no_chase=False,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=("evidence:entry",),
        blocking_reasons=() if executable else ("risk_veto",),
    )


def portfolio_snapshot():
    ledger = LotLedger(starting_cash=Decimal("20000"))
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-old",
            symbol="600000.SH",
            side="buy",
            quantity=500,
            price=Decimal("10"),
            executed_at=ts(1, 10),
            role="trading",
            strategy_id="trend_follow",
            reconciliation_source="broker_import",
        )
    )
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-today",
            symbol="600000.SH",
            side="buy",
            quantity=500,
            price=Decimal("10"),
            executed_at=ts(2, 10),
            role="trading",
            strategy_id="trend_follow",
            reconciliation_source="broker_import",
        )
    )
    return ledger.snapshot_at(ts(2, 14))


def test_execution_projection_contains_action_and_t1_constraints():
    plan = project_execution_plan(
        action_plan(),
        portfolio_snapshot(),
        size=200,
        intraday_evidence_status="available",
        next_day_plan="high_open",
    )

    assert plan.action_type == "open"
    assert plan.trigger_price == 10.0
    assert plan.entry_band == (10.0, 10.5)
    assert plan.no_chase is False
    assert plan.pressure == 11.0
    assert plan.invalidation == 9.5
    assert plan.size == 200
    assert plan.sellable_quantity == 500
    assert plan.locked_quantity == 500
    assert plan.intraday_evidence_status == "available"
    assert plan.next_day_plan == "high_open"
    assert plan.executable is True
    assert plan.reason_codes == ()


def test_execution_projection_retains_blocking_reasons_and_disables_execution():
    plan = project_execution_plan(
        action_plan(executable=False),
        portfolio_snapshot(),
        size=200,
        intraday_evidence_status="diverged",
        next_day_plan="flat_open",
    )

    assert plan.executable is False
    assert "risk_veto" in plan.reason_codes
    assert "intraday_evidence_blocked" in plan.reason_codes


def test_execution_projection_rejects_unknown_next_day_plan():
    with pytest.raises(ValueError, match="next_day_plan must be one of"):
        project_execution_plan(
            action_plan(),
            portfolio_snapshot(),
            size=200,
            intraday_evidence_status="available",
            next_day_plan="tomorrow_up",
        )


def test_execution_projection_requires_action_levels_for_open_mapping():
    plan = project_execution_plan(
        {
            "action": "open",
            "entry_band": (10.0, 10.5),
            "no_chase": False,
            "executable": True,
            "reason_codes": (),
        },
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
    )
    assert plan.executable is False
    assert "required_action_levels_missing" in plan.reason_codes
