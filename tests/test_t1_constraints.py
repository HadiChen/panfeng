from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from panfeng.contracts import ActionType
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.portfolio.t1 import (
    MarketSession,
    build_t1_position,
    propose_trade,
    validate_t_action,
)


TZ = ZoneInfo("Asia/Shanghai")


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def trade(
    transaction_id: str,
    *,
    side: str,
    quantity: int,
    price: str,
    executed_at: datetime,
) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=transaction_id,
        symbol="600000.SH",
        side=side,
        quantity=quantity,
        price=Decimal(price),
        executed_at=executed_at,
        role="trading",
        strategy_id="ma5_pullback",
        reconciliation_source="broker_import",
    )


def test_t1_position_reports_sellable_and_locked_quantities_from_lot_history():
    ledger = LotLedger(starting_cash=Decimal("20000"))
    ledger.record(
        trade(
            "tx-old",
            side="buy",
            quantity=500,
            price="10",
            executed_at=ts(1, 10),
        )
    )
    ledger.record(
        trade(
            "tx-today",
            side="buy",
            quantity=500,
            price="10",
            executed_at=ts(2, 10),
        )
    )

    state = build_t1_position(ledger.snapshot_at(ts(2, 14)), "600000.SH")

    assert state.sellable_quantity == 500
    assert state.locked_quantity == 500
    assert state.available_cash == Decimal("10000")


def test_t1_sell_proposal_cannot_exceed_sellable_lots():
    ledger = LotLedger(starting_cash=Decimal("20000"))
    ledger.record(
        trade(
            "tx-old",
            side="buy",
            quantity=500,
            price="10",
            executed_at=ts(1, 10),
        )
    )
    ledger.record(
        trade(
            "tx-today",
            side="buy",
            quantity=500,
            price="10",
            executed_at=ts(2, 10),
        )
    )
    state = build_t1_position(ledger.snapshot_at(ts(2, 14)), "600000.SH")

    decision = propose_trade(
        state,
        MarketSession(symbol="600000.SH", as_of=ts(2, 14), last_price=Decimal("10")),
        side="sell",
        desired_quantity=700,
    )

    assert decision.status == "proposed"
    assert decision.approved_quantity == 500
    assert "sellable_quantity_cap" in decision.reason_codes


def test_t1_sell_proposal_rejects_when_no_quantity_is_sellable():
    ledger = LotLedger(starting_cash=Decimal("10000"))
    ledger.record(
        trade(
            "tx-today",
            side="buy",
            quantity=500,
            price="10",
            executed_at=ts(2, 10),
        )
    )
    state = build_t1_position(ledger.snapshot_at(ts(2, 14)), "600000.SH")

    decision = propose_trade(
        state,
        MarketSession(symbol="600000.SH", as_of=ts(2, 14), last_price=Decimal("10")),
        side="sell",
        desired_quantity=500,
    )

    assert decision.status == "rejected"
    assert decision.approved_quantity == 0
    assert decision.reason_codes == ("insufficient_sellable_quantity",)


def test_t1_buy_proposal_rounds_down_by_cash_after_fees_and_slippage():
    state = build_t1_position(
        LotLedger(starting_cash=Decimal("4510")).snapshot_at(ts(2, 9, 35)), "600000.SH"
    )

    decision = propose_trade(
        state,
        MarketSession(
            symbol="600000.SH",
            as_of=ts(2, 9, 35),
            last_price=Decimal("10"),
            fee_rate=Decimal("0.001"),
            slippage_rate=Decimal("0.001"),
        ),
        side="buy",
        desired_quantity=700,
    )

    assert decision.status == "proposed"
    assert decision.approved_quantity == 400
    assert "available_cash_cap" in decision.reason_codes


def test_t1_buy_proposal_obeys_liquidity_caps():
    state = build_t1_position(
        LotLedger(starting_cash=Decimal("10000")).snapshot_at(ts(2, 9, 35)), "600000.SH"
    )

    decision = propose_trade(
        state,
        MarketSession(
            symbol="600000.SH",
            as_of=ts(2, 9, 35),
            last_price=Decimal("10"),
            max_liquidity_shares=400,
        ),
        side="buy",
        desired_quantity=700,
    )

    assert decision.status == "proposed"
    assert decision.approved_quantity == 400
    assert "liquidity_cap" in decision.reason_codes


def test_t1_market_gates_fail_closed_for_suspension_and_limit_locks():
    state = build_t1_position(
        LotLedger(starting_cash=Decimal("10000")).snapshot_at(ts(2, 9, 35)), "600000.SH"
    )

    suspended = propose_trade(
        state,
        MarketSession(
            symbol="600000.SH",
            as_of=ts(2, 9, 35),
            last_price=Decimal("10"),
            suspended=True,
        ),
        side="buy",
        desired_quantity=300,
    )
    limit_up = propose_trade(
        state,
        MarketSession(
            symbol="600000.SH",
            as_of=ts(2, 9, 35),
            last_price=Decimal("10"),
            price_limit="up",
        ),
        side="buy",
        desired_quantity=300,
    )
    limit_down = propose_trade(
        state,
        MarketSession(
            symbol="600000.SH",
            as_of=ts(2, 9, 35),
            last_price=Decimal("10"),
            price_limit="down",
        ),
        side="sell",
        desired_quantity=300,
    )

    assert suspended.status == "rejected"
    assert suspended.reason_codes == ("suspended",)
    assert limit_up.reason_codes == ("limit_up_buy_blocked",)
    assert limit_down.reason_codes == ("limit_down_sell_blocked",)


def test_positive_and_inverse_t_require_a_sellable_base_position():
    ledger = LotLedger(starting_cash=Decimal("10000"))
    ledger.record(
        trade(
            "tx-today",
            side="buy",
            quantity=500,
            price="10",
            executed_at=ts(2, 10),
        )
    )
    state = build_t1_position(ledger.snapshot_at(ts(2, 14)), "600000.SH")

    positive = validate_t_action(
        ActionType.POSITIVE_T, state=state, desired_quantity=200
    )
    inverse = validate_t_action(ActionType.INVERSE_T, state=state, desired_quantity=200)

    assert positive.status == "rejected"
    assert positive.reason_codes == ("missing_sellable_base",)
    assert inverse.status == "rejected"
    assert inverse.reason_codes == ("missing_sellable_base",)


def test_sell_liquidity_and_t_actions_use_round_lots():
    ledger = LotLedger(starting_cash=Decimal("20000"))
    ledger.record(
        trade("tx-old", side="buy", quantity=500, price="10", executed_at=ts(1, 10))
    )
    state = build_t1_position(ledger.snapshot_at(ts(2, 14)), "600000.SH")
    decision = propose_trade(
        state,
        MarketSession(
            symbol="600000.SH",
            as_of=ts(2, 14),
            last_price=Decimal("10"),
            max_liquidity_shares=250,
        ),
        side="sell",
        desired_quantity=500,
    )
    assert decision.approved_quantity == 200
    positive = validate_t_action(
        ActionType.POSITIVE_T, state=state, desired_quantity=250
    )
    assert positive.approved_quantity == 200


def test_t1_proposals_reject_sub_lot_and_invalid_quantities():
    state = build_t1_position(
        LotLedger(starting_cash=Decimal("10000")).snapshot_at(ts(2, 9, 35)),
        "600000.SH",
    )
    buy = propose_trade(
        state,
        MarketSession("600000.SH", ts(2, 9, 35), Decimal("10")),
        side="buy",
        desired_quantity=50,
    )
    assert buy.status == "rejected"
    assert buy.approved_quantity == 0
    assert buy.reason_codes == ("below_round_lot",)
    with pytest.raises(ValueError, match="positive integer"):
        validate_t_action(ActionType.POSITIVE_T, state=state, desired_quantity=-50)
    with pytest.raises(ValueError, match="side must be"):
        propose_trade(
            state,
            MarketSession("600000.SH", ts(2, 9, 35), Decimal("10")),
            side="short",
            desired_quantity=100,
        )
