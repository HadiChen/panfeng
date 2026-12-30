from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from panfeng.contracts import (
    ActionDirective,
    ActionType,
    Classification,
    DecisionStatus,
    EvidenceStatus,
    RiskOverlay,
    SetupType,
    StructureStage,
)
from panfeng.portfolio.budget import (
    BudgetContext,
    BudgetPolicy,
    BudgetRequest,
    allocate_budget,
    propose_budget,
)
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction


TZ = ZoneInfo("Asia/Shanghai")


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def action_plan(
    *,
    action_type: ActionType,
    classification: Classification,
    executable: bool = True,
) -> ActionDirective:
    buy_action = action_type in {ActionType.OPEN, ActionType.ADD}
    return ActionDirective(
        action_type=action_type,
        classification=classification,
        decision_status=DecisionStatus.READY,
        structure_stage=StructureStage.TREND_RECLAIM,
        setup_type=SetupType.MA_PULLBACK_CONFIRM,
        risk_overlay=RiskOverlay.NONE,
        evidence_status=EvidenceStatus.AVAILABLE,
        generated_at=ts(2, 15),
        as_of=ts(2, 14, 55),
        source="hithink",
        data_date="2026-09-02",
        confidence=0.8,
        is_hard_constraint=True,
        evidence_refs=("evidence:entry-1",),
        executable=executable,
        action_plan_id=f"action:{action_type.value}:{classification.value}",
        entry_band=(10.0, 10.5) if buy_action else None,
        pressure=11.0 if buy_action else None,
        invalidation=9.5 if buy_action else None,
        position_precondition="flat" if buy_action else "long",
    )


def request(
    *,
    symbol: str = "600000.SH",
    action_type: ActionType = ActionType.OPEN,
    classification: Classification = Classification.CONFIRMED_ENTRY,
    desired_quantity: int = 500,
    price: str = "10",
    role: str = "trading",
    strategy_id: str = "trend_follow",
    sector_id: str = "semiconductor",
    correlation_id: str = "ai_compute",
    has_fresh_setup: bool = True,
    core_maintenance: bool = False,
    position=None,
) -> BudgetRequest:
    return BudgetRequest(
        symbol=symbol,
        action_plan=action_plan(
            action_type=action_type,
            classification=classification,
        ),
        desired_quantity=desired_quantity,
        price=Decimal(price),
        role=role,
        strategy_id=strategy_id,
        sector_id=sector_id,
        correlation_id=correlation_id,
        has_fresh_setup=has_fresh_setup,
        core_maintenance=core_maintenance,
        position=position,
    )


def test_budget_caps_size_by_the_tightest_exposure_bucket():
    decision = propose_budget(
        request(desired_quantity=600, price="10"),
        BudgetContext(
            as_of=ts(2, 15),
            available_cash=Decimal("10000"),
            symbol_exposure={"600000.SH": Decimal("1000")},
            strategy_exposure={"trend_follow": Decimal("500")},
            sector_exposure={"semiconductor": Decimal("2000")},
            correlation_exposure={"ai_compute": Decimal("1500")},
        ),
        BudgetPolicy(
            symbol_cap=Decimal("4000"),
            strategy_cap=Decimal("5000"),
            sector_cap=Decimal("5000"),
            correlation_cap=Decimal("3500"),
        ),
    )

    assert decision.status == "proposed"
    assert decision.proposed_quantity == 200
    assert decision.binding_cap == "correlation"
    assert "capped_by_correlation_exposure" in decision.reason_codes


def test_budget_prioritizes_core_maintenance_before_confirmed_and_starter_requests():
    starter_request = request(
        symbol="600001.SH",
        classification=Classification.STARTER_ONLY,
        desired_quantity=300,
        role="trading",
        strategy_id="starter",
        sector_id="robotics",
        correlation_id="robotics_chain",
    )
    confirmed_request = request(
        symbol="600002.SH",
        desired_quantity=500,
        role="trading",
        strategy_id="confirmed",
        sector_id="robotics",
        correlation_id="robotics_chain",
    )
    core_request = request(
        symbol="600003.SH",
        action_type=ActionType.ADD,
        desired_quantity=400,
        role="core",
        strategy_id="core_add",
        sector_id="infrastructure",
        correlation_id="domestic_demand",
        core_maintenance=True,
    )

    starter, confirmed, core = allocate_budget(
        (starter_request, confirmed_request, core_request),
        BudgetContext(as_of=ts(2, 15), available_cash=Decimal("10000")),
        BudgetPolicy(
            symbol_cap=Decimal("20000"),
            strategy_cap=Decimal("20000"),
            sector_cap=Decimal("20000"),
            correlation_cap=Decimal("20000"),
            hard_risk_cash_reserve=Decimal("2000"),
        ),
    )

    assert core.proposed_quantity == 400
    assert confirmed.proposed_quantity == 400
    assert starter.status == "rejected"
    assert starter.proposed_quantity == 0
    assert "available_cash_cap" in starter.reason_codes


def test_losing_position_cost_basis_does_not_grant_add_budget_without_fresh_setup():
    ledger = LotLedger(starting_cash=Decimal("20000"))
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-open",
            symbol="600000.SH",
            side="buy",
            quantity=500,
            price=Decimal("12"),
            executed_at=ts(1, 10),
            role="trading",
            strategy_id="trend_follow",
            reconciliation_source="broker_import",
        )
    )
    position = ledger.snapshot_at(ts(2, 15)).position("600000.SH")

    decision = propose_budget(
        request(
            action_type=ActionType.ADD,
            desired_quantity=300,
            price="10",
            has_fresh_setup=False,
            position=position,
        ),
        BudgetContext(as_of=ts(2, 15), available_cash=Decimal("10000")),
        BudgetPolicy(
            symbol_cap=Decimal("20000"),
            strategy_cap=Decimal("20000"),
            sector_cap=Decimal("20000"),
            correlation_cap=Decimal("20000"),
        ),
    )

    assert decision.status == "rejected"
    assert decision.proposed_quantity == 0
    assert "loss_without_fresh_setup" in decision.reason_codes


def test_allocate_budget_accumulates_exposure_across_same_batch():
    first = request(symbol="600010.SH", desired_quantity=300)
    second = request(symbol="600010.SH", desired_quantity=300)
    decisions = allocate_budget(
        (first, second),
        BudgetContext(as_of=ts(2, 15), available_cash=Decimal("10000")),
        BudgetPolicy(
            symbol_cap=Decimal("3000"),
            strategy_cap=Decimal("20000"),
            sector_cap=Decimal("20000"),
            correlation_cap=Decimal("20000"),
        ),
    )
    assert decisions[0].proposed_quantity == 300
    assert decisions[1].proposed_quantity == 0
    assert decisions[1].binding_cap == "symbol"
    assert "capped_by_symbol_exposure" in decisions[1].reason_codes


def test_budget_rejects_invalid_request_quantities_and_prices():
    with pytest.raises(ValueError, match="positive integer"):
        propose_budget(
            request(desired_quantity=-100),
            BudgetContext(as_of=ts(2, 15), available_cash=Decimal("10000")),
            BudgetPolicy(
                symbol_cap=Decimal("20000"),
                strategy_cap=Decimal("20000"),
                sector_cap=Decimal("20000"),
                correlation_cap=Decimal("20000"),
            ),
        )
    with pytest.raises(ValueError, match="price must be positive"):
        propose_budget(
            request(price="0"),
            BudgetContext(as_of=ts(2, 15), available_cash=Decimal("10000")),
            BudgetPolicy(
                symbol_cap=Decimal("20000"),
                strategy_cap=Decimal("20000"),
                sector_cap=Decimal("20000"),
                correlation_cap=Decimal("20000"),
            ),
        )


def test_budget_does_not_allocate_to_a_blocked_action_plan():
    blocked = request(desired_quantity=300)
    blocked = replace(
        blocked, action_plan=replace(blocked.action_plan, executable=False)
    )
    decision = propose_budget(
        blocked,
        BudgetContext(as_of=ts(2, 15), available_cash=Decimal("10000")),
        BudgetPolicy(
            symbol_cap=Decimal("20000"),
            strategy_cap=Decimal("20000"),
            sector_cap=Decimal("20000"),
            correlation_cap=Decimal("20000"),
        ),
    )
    assert decision.status == "rejected"
    assert decision.proposed_quantity == 0
    assert decision.reason_codes == ("action_plan_blocked",)


def test_sell_budget_rejects_stale_plan_sellability_against_live_position():
    ledger = LotLedger(starting_cash=Decimal("10000"))
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-today-only",
            symbol="600000.SH",
            side="buy",
            quantity=100,
            price=Decimal("10"),
            executed_at=ts(2, 10),
            role="trading",
            strategy_id="trend_follow",
            reconciliation_source="broker_import",
        )
    )
    position = ledger.snapshot_at(ts(2, 14)).position("600000.SH")
    assert position is not None
    stale_plan = replace(
        action_plan(
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
        ),
        sellable_quantity=100,
    )
    budget_request = replace(
        request(
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
            desired_quantity=100,
            position=position,
        ),
        action_plan=stale_plan,
    )

    decision = propose_budget(
        budget_request,
        BudgetContext(as_of=ts(2, 14), available_cash=Decimal("0")),
        BudgetPolicy(
            symbol_cap=Decimal("10000"),
            strategy_cap=Decimal("10000"),
            sector_cap=Decimal("10000"),
            correlation_cap=Decimal("10000"),
        ),
    )

    assert decision.status == "rejected"
    assert decision.reason_codes == ("sellable_quantity_mismatch",)


def test_sell_budget_rejects_position_for_a_different_symbol():
    ledger = LotLedger(starting_cash=Decimal("10000"))
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-other-symbol",
            symbol="600001.SH",
            side="buy",
            quantity=100,
            price=Decimal("10"),
            executed_at=ts(1, 10),
            role="trading",
            strategy_id="trend_follow",
            reconciliation_source="broker_import",
        )
    )
    position = ledger.snapshot_at(ts(2, 14)).position("600001.SH")
    assert position is not None
    sell_plan = replace(
        action_plan(
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
        ),
        sellable_quantity=100,
    )
    budget_request = replace(
        request(
            symbol="600000.SH",
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
            desired_quantity=100,
            position=position,
        ),
        action_plan=sell_plan,
    )

    decision = propose_budget(
        budget_request,
        BudgetContext(as_of=ts(2, 14), available_cash=Decimal("0")),
        BudgetPolicy(
            symbol_cap=Decimal("10000"),
            strategy_cap=Decimal("10000"),
            sector_cap=Decimal("10000"),
            correlation_cap=Decimal("10000"),
        ),
    )

    assert decision.status == "rejected"
    assert decision.reason_codes == ("position_symbol_mismatch",)


def test_sell_budget_with_zero_sellable_quantity_is_explicitly_rejected():
    sell_plan = replace(
        action_plan(
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
        ),
        sellable_quantity=0,
    )
    budget_request = replace(
        request(
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
            desired_quantity=100,
        ),
        action_plan=sell_plan,
    )

    decision = propose_budget(
        budget_request,
        BudgetContext(as_of=ts(2, 14), available_cash=Decimal("0")),
        BudgetPolicy(
            symbol_cap=Decimal("10000"),
            strategy_cap=Decimal("10000"),
            sector_cap=Decimal("10000"),
            correlation_cap=Decimal("10000"),
        ),
    )

    assert decision.status == "rejected"
    assert decision.proposed_quantity == 0
    assert decision.reason_codes == ("insufficient_sellable_quantity",)


def test_sell_budget_only_uses_matching_role_and_strategy_sellability():
    ledger = LotLedger(starting_cash=Decimal("20000"))
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-core",
            symbol="600000.SH",
            side="buy",
            quantity=500,
            price=Decimal("10"),
            executed_at=ts(1, 10),
            role="core",
            strategy_id="trend_core",
            reconciliation_source="broker_import",
        )
    )
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-trading",
            symbol="600000.SH",
            side="buy",
            quantity=100,
            price=Decimal("11"),
            executed_at=ts(1, 11),
            role="trading",
            strategy_id="swing_trade",
            reconciliation_source="broker_import",
        )
    )
    position = ledger.snapshot_at(ts(2, 14)).position("600000.SH")
    assert position is not None
    sell_plan = replace(
        action_plan(
            action_type=ActionType.REDUCE,
            classification=Classification.TEMPORARY_EXIT_WATCH,
        ),
        sellable_quantity=100,
    )
    budget_request = replace(
        request(
            action_type=ActionType.REDUCE,
            classification=Classification.TEMPORARY_EXIT_WATCH,
            desired_quantity=200,
            price="11",
            role="trading",
            strategy_id="swing_trade",
            position=position,
        ),
        action_plan=sell_plan,
    )

    decision = propose_budget(
        budget_request,
        BudgetContext(as_of=ts(2, 14), available_cash=Decimal("0")),
        BudgetPolicy(
            symbol_cap=Decimal("10000"),
            strategy_cap=Decimal("10000"),
            sector_cap=Decimal("10000"),
            correlation_cap=Decimal("10000"),
        ),
    )

    assert decision.status == "proposed"
    assert decision.proposed_quantity == 100
    assert decision.cash_delta == Decimal("1100")
    assert decision.exposure_delta == Decimal("-1100")
    assert decision.reason_codes == ("capped_by_sellable_quantity",)


def test_batch_budget_allocation_is_independent_of_request_input_order():
    first = request(
        symbol="600010.SH",
        desired_quantity=300,
        strategy_id="strategy_a",
    )
    second = request(
        symbol="600020.SH",
        desired_quantity=300,
        strategy_id="strategy_b",
    )
    context = BudgetContext(as_of=ts(2, 15), available_cash=Decimal("3000"))
    policy = BudgetPolicy(
        symbol_cap=Decimal("10000"),
        strategy_cap=Decimal("10000"),
        sector_cap=Decimal("10000"),
        correlation_cap=Decimal("10000"),
    )

    forward = allocate_budget((first, second), context, policy)
    reverse = allocate_budget((second, first), context, policy)

    forward_by_symbol = {
        item.symbol: decision.proposed_quantity
        for item, decision in zip((first, second), forward, strict=True)
    }
    reverse_by_symbol = {
        item.symbol: decision.proposed_quantity
        for item, decision in zip((second, first), reverse, strict=True)
    }
    assert forward_by_symbol == reverse_by_symbol


def test_batch_budget_processes_hard_risk_sell_before_core_and_new_buys():
    core = request(
        symbol="600010.SH",
        action_type=ActionType.ADD,
        desired_quantity=300,
        role="core",
        strategy_id="core_add",
        core_maintenance=True,
    )
    confirmed = request(
        symbol="600020.SH",
        desired_quantity=300,
        strategy_id="confirmed",
    )
    sell_plan = replace(
        action_plan(
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
        ),
        sellable_quantity=300,
    )
    exit_request = replace(
        request(
            symbol="600030.SH",
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
            desired_quantity=300,
            strategy_id="de_risk",
        ),
        action_plan=sell_plan,
    )

    decisions = allocate_budget(
        (core, confirmed, exit_request),
        BudgetContext(as_of=ts(2, 15), available_cash=Decimal("0")),
        BudgetPolicy(
            symbol_cap=Decimal("10000"),
            strategy_cap=Decimal("10000"),
            sector_cap=Decimal("10000"),
            correlation_cap=Decimal("10000"),
        ),
    )

    assert decisions[2].status == "proposed"
    assert decisions[2].cash_delta == Decimal("3000")
    assert decisions[0].status == "proposed"
    assert decisions[0].proposed_quantity == 300
    assert decisions[1].status == "rejected"


def test_sell_cannot_create_negative_exposure_that_inflates_later_budget():
    sell_plan = replace(
        action_plan(
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
        ),
        sellable_quantity=300,
    )
    exit_request = replace(
        request(
            symbol="600030.SH",
            action_type=ActionType.EXIT,
            classification=Classification.TEMPORARY_EXIT_WATCH,
            desired_quantity=300,
            strategy_id="de_risk",
        ),
        action_plan=sell_plan,
    )
    buy_request = request(
        symbol="600010.SH",
        desired_quantity=300,
        strategy_id="new_entry",
    )

    decisions = allocate_budget(
        (buy_request, exit_request),
        BudgetContext(as_of=ts(2, 15), available_cash=Decimal("0")),
        BudgetPolicy(
            symbol_cap=Decimal("10000"),
            strategy_cap=Decimal("10000"),
            sector_cap=Decimal("1000"),
            correlation_cap=Decimal("1000"),
        ),
    )

    assert decisions[1].status == "proposed"
    assert decisions[0].status == "proposed"
    assert decisions[0].proposed_quantity == 100
    assert decisions[0].binding_cap in {"symbol", "strategy", "sector", "correlation"}


def test_unscaled_ratio_policy_is_rejected_explicitly():
    policy = BudgetPolicy(
        symbol_cap=Decimal("0"),
        strategy_cap=Decimal("0"),
        sector_cap=Decimal("0"),
        correlation_cap=Decimal("0"),
        symbol_cap_ratio=Decimal("0.20"),
        strategy_cap_ratio=Decimal("0.80"),
        sector_cap_ratio=Decimal("0.40"),
        correlation_cap_ratio=Decimal("0.20"),
    )
    assert policy.requires_equity_scaling is True
    with pytest.raises(ValueError, match="scaled_to_equity"):
        propose_budget(
            request(desired_quantity=100, price="10"),
            BudgetContext(as_of=ts(2, 15), available_cash=Decimal("10000")),
            policy,
        )


def test_scaled_to_zero_equity_rejects_by_cap_not_unscaled_error():
    policy = BudgetPolicy(
        symbol_cap=Decimal("0"),
        strategy_cap=Decimal("0"),
        sector_cap=Decimal("0"),
        correlation_cap=Decimal("0"),
        symbol_cap_ratio=Decimal("0.20"),
        strategy_cap_ratio=Decimal("0.80"),
        sector_cap_ratio=Decimal("0.40"),
        correlation_cap_ratio=Decimal("0.20"),
    ).scaled_to_equity(Decimal("0"))
    assert policy.requires_equity_scaling is False
    decision = propose_budget(
        request(desired_quantity=100, price="10"),
        BudgetContext(as_of=ts(2, 15), available_cash=Decimal("10000")),
        policy,
    )
    assert decision.status == "rejected"
    assert decision.binding_cap in {"correlation", "sector", "strategy", "symbol"}


@pytest.mark.parametrize(
    "overrides",
    [
        {"symbol_cap_ratio": Decimal("0.20")},
        {
            "symbol_cap_ratio": Decimal("0"),
            "strategy_cap_ratio": Decimal("0.80"),
            "sector_cap_ratio": Decimal("0.40"),
            "correlation_cap_ratio": Decimal("0.20"),
        },
        {
            "symbol_cap_ratio": Decimal("-0.10"),
            "strategy_cap_ratio": Decimal("0.80"),
            "sector_cap_ratio": Decimal("0.40"),
            "correlation_cap_ratio": Decimal("0.20"),
        },
        {
            "symbol_cap_ratio": Decimal("1.50"),
            "strategy_cap_ratio": Decimal("0.80"),
            "sector_cap_ratio": Decimal("0.40"),
            "correlation_cap_ratio": Decimal("0.20"),
        },
    ],
)
def test_budget_policy_rejects_partial_or_out_of_range_ratios(overrides):
    with pytest.raises(ValueError, match="exposure cap ratios"):
        BudgetPolicy(
            symbol_cap=Decimal("0"),
            strategy_cap=Decimal("0"),
            sector_cap=Decimal("0"),
            correlation_cap=Decimal("0"),
            **overrides,
        )
