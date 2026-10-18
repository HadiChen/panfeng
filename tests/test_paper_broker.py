"""PT-3: matching paper orders against a session bar.

What this pins:

- no bar, no fill -- and the refusal is recorded, because a session that could
  not be matched must never be written down as one that was;
- a decision taken after the close cannot be filled at that close.  This is the
  rule that separates a simulation that earns its returns from one that
  manufactures them, so it is enforced in code rather than in a runbook;
- the band is a "do not chase" constraint: a better price still fills, a worse
  one does not;
- T+1 is enforced against what the book can actually sell;
- the same order filled twice is one fill, not two;
- money is stated in cents, and the ledger-facing numbers are recomputed here
  from the published formula rather than copied out of the module.
"""

from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest

from panfeng.execution.broker import (
    FILL_BASIS_CLOSE,
    FILL_BASIS_NEXT_OPEN,
    Fill,
    FillBatch,
    SessionBar,
    match_orders,
)
from panfeng.execution.orders import PaperAccountState, PaperOrder, PositionState
from panfeng.portfolio.budget import BudgetPolicy, buy_cost, sell_proceeds
from panfeng.portfolio.tradability import TradabilityEvidence

TRADE_DATE = "2026-10-16"
NEXT_DATE = "2026-10-19"
SYMBOL = "000426.SZ"

SLIPPAGE = Decimal("0.001")
BUY_RATE = Decimal("0.00026")
BUY_MIN = Decimal("5")
SELL_RATE = Decimal("0.0005")


def _policy() -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal("20000"),
        strategy_cap=Decimal("40000"),
        sector_cap=Decimal("40000"),
        correlation_cap=Decimal("20000"),
        buy_fee_rate=BUY_RATE,
        buy_fee_minimum=BUY_MIN,
        sell_fee_rate=SELL_RATE,
        slippage_rate=SLIPPAGE,
    )


def _account(
    *,
    cash_available: str = "100000",
    cash_reserved: str = "10000",
    positions: tuple[PositionState, ...] = (),
) -> PaperAccountState:
    return PaperAccountState(
        account_id="paper-account-001",
        cash_available=Decimal(cash_available),
        cash_reserved=Decimal(cash_reserved),
        risk_budget=Decimal("2000"),
        used_risk_budget=Decimal("0"),
        max_positions=3,
        positions={position.symbol: position for position in positions},
    )


def _order(
    *,
    side: str = "buy",
    intent: str = "open",
    quantity: int = 500,
    limit_low: str | None = "10.00",
    limit_high: str | None = "10.50",
    trade_date: str = TRADE_DATE,
    session: str = "intraday",
    order_id: str = "po-fixed-000426-buy",
    symbol: str = SYMBOL,
) -> PaperOrder:
    return PaperOrder(
        order_id=order_id,
        account_id="paper-account-001",
        symbol=symbol,
        side=side,
        intent=intent,
        quantity=quantity,
        trade_date=trade_date,
        session=session,
        created_at=f"{TRADE_DATE}T14:35:00+08:00",
        report_id="2026-10-16-intraday-demo",
        limit_low=None if limit_low is None else Decimal(limit_low),
        limit_high=None if limit_high is None else Decimal(limit_high),
        reference_price=Decimal("10.20"),
        invalidation=None if side == "sell" else Decimal("9.50"),
        candidate_id=f"{symbol}:{TRADE_DATE}:demo",
        role="trading",
        strategy_id="ma5_pullback_right_side",
    )


def _bar(
    *,
    close: str = "10.30",
    open: str | None = "10.05",
    trade_date: str = TRADE_DATE,
    symbol: str = SYMBOL,
) -> SessionBar:
    return SessionBar(
        symbol=symbol,
        trade_date=trade_date,
        open=None if open is None else Decimal(open),
        high=Decimal("10.60"),
        low=Decimal("9.90"),
        close=Decimal(close),
        prev_close=Decimal("10.00"),
    )


def _cent(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _ref_buy(
    quantity: int, market_price: Decimal, policy: BudgetPolicy
) -> dict[str, Decimal]:
    """The published buy formula, recomputed independently."""

    notional = Decimal(quantity) * market_price
    price = market_price * (Decimal("1") + policy.slippage_rate)
    gross = _cent(Decimal(quantity) * price)
    fee = _cent(max(policy.buy_fee_minimum, notional * policy.buy_fee_rate))
    turnover = notional * (Decimal("1") + policy.slippage_rate)
    cash = _cent(turnover + max(policy.buy_fee_minimum, notional * policy.buy_fee_rate))
    return {"price": price, "gross": gross, "fee": fee, "cash": -cash}


def _ref_sell(
    quantity: int, market_price: Decimal, policy: BudgetPolicy
) -> dict[str, Decimal]:
    notional = Decimal(quantity) * market_price
    price = market_price * (Decimal("1") - policy.slippage_rate)
    gross = _cent(Decimal(quantity) * price)
    fee = _cent(notional * policy.sell_fee_rate)
    cash = _cent(
        notional * (Decimal("1") - policy.sell_fee_rate - policy.slippage_rate)
    )
    return {"price": price, "gross": gross, "fee": fee, "cash": cash}


def _match(
    orders: tuple[PaperOrder, ...],
    *,
    bars: dict[str, SessionBar] | None = None,
    account: PaperAccountState | None = None,
    policy: BudgetPolicy | None = None,
    fill_basis: str = FILL_BASIS_CLOSE,
    trade_date: str = TRADE_DATE,
    **overrides: Any,
) -> FillBatch:
    return match_orders(
        list(orders),
        account=account or _account(),
        policy=policy or _policy(),
        bars=bars if bars is not None else {SYMBOL: _bar()},
        trade_date=trade_date,
        fill_basis=fill_basis,
        **overrides,
    )


# --------------------------------------------------------------------------- #
# fills
# --------------------------------------------------------------------------- #


def test_buy_fills_at_the_session_close_with_slippage_and_fee() -> None:
    policy = _policy()
    batch = _match((_order(),), policy=policy)

    assert len(batch.fills) == 1
    assert not batch.rejections
    fill = batch.fills[0]
    expected = _ref_buy(500, Decimal("10.30"), policy)

    assert fill.market_price == Decimal("10.30")
    assert fill.price == expected["price"]
    assert fill.gross == expected["gross"]
    assert fill.fee == expected["fee"]
    assert fill.cash_impact == expected["cash"]
    assert fill.cash_impact < 0


def test_money_that_moves_is_stated_in_cents() -> None:
    batch = _match((_order(),))
    fill = batch.fills[0]

    # price is deliberately left at full precision; everything the ledger books
    # is rounded once, at the total.
    for value in (fill.gross, fill.fee, fill.cash_impact):
        assert value == value.quantize(Decimal("0.01"))


def test_executed_at_is_derived_from_the_basis() -> None:
    close_batch = _match((_order(),), fill_basis=FILL_BASIS_CLOSE)
    open_batch = _match(
        (_order(),), fill_basis=FILL_BASIS_NEXT_OPEN, trade_date=NEXT_DATE
    )

    assert close_batch.executed_at == f"{TRADE_DATE}T14:57:00+08:00"
    assert open_batch.executed_at == f"{NEXT_DATE}T09:30:00+08:00"
    assert close_batch.fills[0].executed_at == close_batch.executed_at


def test_next_open_uses_the_open_price() -> None:
    policy = _policy()
    batch = _match(
        (_order(limit_low="10.00", limit_high="10.50"),),
        fill_basis=FILL_BASIS_NEXT_OPEN,
        trade_date=NEXT_DATE,
        bars={SYMBOL: _bar(open="10.05", close="11.00", trade_date=NEXT_DATE)},
        policy=policy,
    )

    fill = batch.fills[0]
    expected = _ref_buy(500, Decimal("10.05"), policy)
    assert fill.market_price == Decimal("10.05")
    assert fill.price == expected["price"]


def test_sell_fills_and_returns_cash() -> None:
    policy = _policy()
    account = _account(
        positions=(
            PositionState(symbol=SYMBOL, total_quantity=800, sellable_quantity=500),
        )
    )
    batch = _match(
        (_order(side="sell", intent="exit", order_id="po-fixed-000426-sell"),),
        account=account,
        policy=policy,
    )

    fill = batch.fills[0]
    expected = _ref_sell(500, Decimal("10.30"), policy)
    assert fill.side == "sell"
    assert fill.price == expected["price"]
    assert fill.fee == expected["fee"]
    assert fill.cash_impact == expected["cash"]
    assert fill.cash_impact > 0


# --------------------------------------------------------------------------- #
# refusals
# --------------------------------------------------------------------------- #


def test_no_bar_means_no_fill() -> None:
    batch = _match((_order(),), bars={})

    assert batch.fills == ()
    assert [item.reason_code for item in batch.rejections] == ["session_bar_missing"]


def test_bar_for_another_session_means_no_fill() -> None:
    batch = _match((_order(),), bars={SYMBOL: _bar(trade_date=NEXT_DATE)})

    assert batch.fills == ()
    assert [item.reason_code for item in batch.rejections] == ["session_bar_missing"]
    assert batch.rejections[0].detail["bar_trade_date"] == NEXT_DATE


def test_next_open_without_an_open_price_refuses() -> None:
    batch = _match(
        (_order(),),
        fill_basis=FILL_BASIS_NEXT_OPEN,
        trade_date=NEXT_DATE,
        bars={SYMBOL: _bar(open=None, trade_date=NEXT_DATE)},
    )

    assert batch.fills == ()
    assert batch.rejections[0].reason_code == "session_bar_missing"
    assert batch.rejections[0].detail["missing_field"] == FILL_BASIS_NEXT_OPEN


def test_a_decision_taken_after_the_close_cannot_buy_that_close() -> None:
    batch = _match((_order(session="close"),))

    assert batch.fills == ()
    assert [item.reason_code for item in batch.rejections] == ["decision_after_close"]
    assert batch.rejections[0].detail["session"] == "close"


def test_preopen_and_intraday_may_fill_the_same_close() -> None:
    for session in ("preopen", "intraday"):
        batch = _match((_order(session=session),))
        assert len(batch.fills) == 1, session


def test_close_basis_refuses_an_order_from_another_day() -> None:
    batch = _match((_order(trade_date=NEXT_DATE),))

    assert batch.fills == ()
    assert [item.reason_code for item in batch.rejections] == ["order_not_for_session"]


def test_next_open_refuses_an_order_from_the_fill_day_or_later() -> None:
    batch = _match(
        (_order(trade_date=NEXT_DATE),),
        fill_basis=FILL_BASIS_NEXT_OPEN,
        trade_date=NEXT_DATE,
        bars={SYMBOL: _bar(trade_date=NEXT_DATE)},
    )

    assert batch.fills == ()
    assert [item.reason_code for item in batch.rejections] == ["order_not_for_session"]


def test_buy_above_the_band_is_refused() -> None:
    batch = _match((_order(limit_high="10.20"),), bars={SYMBOL: _bar(close="10.30")})

    assert batch.fills == ()
    assert [item.reason_code for item in batch.rejections] == ["price_above_entry_band"]
    assert batch.rejections[0].detail["market_price"] == Decimal("10.30")


def test_buy_below_the_band_still_fills() -> None:
    batch = _match(
        (_order(limit_low="10.00", limit_high="10.50"),),
        bars={SYMBOL: _bar(close="10.10")},
    )

    assert len(batch.fills) == 1
    assert batch.fills[0].market_price == Decimal("10.10")


def test_sell_below_the_band_is_refused() -> None:
    account = _account(
        positions=(
            PositionState(symbol=SYMBOL, total_quantity=800, sellable_quantity=500),
        )
    )
    batch = _match(
        (
            _order(
                side="sell",
                intent="exit",
                limit_low="10.50",
                limit_high="11.00",
                order_id="po-s-1",
            ),
        ),
        account=account,
        bars={SYMBOL: _bar(close="10.30")},
    )

    assert batch.fills == ()
    assert [item.reason_code for item in batch.rejections] == ["price_below_exit_band"]


def test_sell_above_the_band_still_fills() -> None:
    account = _account(
        positions=(
            PositionState(symbol=SYMBOL, total_quantity=800, sellable_quantity=500),
        )
    )
    batch = _match(
        (
            _order(
                side="sell",
                intent="exit",
                limit_low="9.50",
                limit_high="10.20",
                order_id="po-s-1",
            ),
        ),
        account=account,
    )

    assert len(batch.fills) == 1


def test_t1_blocks_a_sell_beyond_what_is_sellable() -> None:
    account = _account(
        positions=(
            PositionState(symbol=SYMBOL, total_quantity=800, sellable_quantity=200),
        )
    )
    batch = _match(
        (
            _order(
                side="sell",
                intent="exit",
                quantity=500,
                limit_low="9.00",
                order_id="po-s-1",
            ),
        ),
        account=account,
    )

    assert batch.fills == ()
    assert [item.reason_code for item in batch.rejections] == ["t1_not_sellable"]
    assert batch.rejections[0].detail["sellable_quantity"] == 200


def test_sell_with_no_position_at_all_is_refused() -> None:
    batch = _match(
        (
            _order(
                side="sell",
                intent="exit",
                quantity=500,
                limit_low="9.00",
                order_id="po-s-1",
            ),
        ),
        account=_account(),
    )

    assert [item.reason_code for item in batch.rejections] == ["t1_not_sellable"]
    assert batch.rejections[0].detail["sellable_quantity"] == 0


def test_tradability_refusals_come_from_the_production_gate() -> None:
    account = _account(
        positions=(
            PositionState(symbol=SYMBOL, total_quantity=800, sellable_quantity=500),
        )
    )
    buy = _match(
        (_order(),),
        tradability={SYMBOL: TradabilityEvidence(limit_up=True)},
    )
    assert [item.reason_code for item in buy.rejections] == ["limit_up_buy_refused"]

    sell = _match(
        (_order(side="sell", intent="exit", limit_low="9.00", order_id="po-s-1"),),
        account=account,
        tradability={SYMBOL: TradabilityEvidence(limit_down=True)},
    )
    assert [item.reason_code for item in sell.rejections] == ["limit_down_sell_refused"]

    halted = _match(
        (_order(),),
        tradability={SYMBOL: TradabilityEvidence(suspended=True)},
    )
    assert [item.reason_code for item in halted.rejections] == ["symbol_suspended"]


def test_unknown_tradability_does_not_block_a_fill() -> None:
    # Three-valued on purpose: nobody looking is not the same as being cleared,
    # and the production gate records rather than assumes.
    batch = _match((_order(),), tradability={})

    assert len(batch.fills) == 1


def test_insufficient_cash_at_fill_time_refuses() -> None:
    account = _account(cash_available="10000", cash_reserved="9500")
    batch = _match((_order(),), account=account)

    assert batch.fills == ()
    assert [item.reason_code for item in batch.rejections] == ["insufficient_cash"]


def test_cash_is_spent_cumulatively_across_the_batch() -> None:
    # 6000 of spendable cash funds one ~5.3k buy, not two.
    account = _account(cash_available="16000", cash_reserved="10000")
    other = "002185.SZ"
    batch = _match(
        (
            _order(symbol=SYMBOL, order_id="po-a"),
            _order(symbol=other, order_id="po-b"),
        ),
        account=account,
        bars={
            SYMBOL: _bar(symbol=SYMBOL),
            other: _bar(symbol=other, close="10.30", open="10.05"),
        },
    )

    assert len(batch.fills) == 1
    assert [item.reason_code for item in batch.rejections] == ["insufficient_cash"]
    assert batch.rejections[0].symbol == other


# --------------------------------------------------------------------------- #
# idempotency
# --------------------------------------------------------------------------- #


def test_the_same_order_twice_produces_one_fill() -> None:
    order = _order()
    batch = _match((order, order))

    assert len(batch.fills) == 1
    assert [item.reason_code for item in batch.rejections] == ["already_filled"]


def test_an_order_the_book_already_has_is_not_filled_again() -> None:
    order = _order()
    first = _match((order,))
    second = _match((order,), already_filled=frozenset({order.order_id}))

    assert len(first.fills) == 1
    assert second.fills == ()
    assert [item.reason_code for item in second.rejections] == ["already_filled"]


def test_fill_id_is_stable_and_content_bound() -> None:
    policy = _policy()
    first = _match((_order(),), policy=policy)
    again = _match((_order(),), policy=policy)
    different = _match((_order(quantity=400),), policy=policy)

    assert first.fills[0].fill_id == again.fills[0].fill_id
    assert first.fills[0].fill_id != different.fills[0].fill_id
    assert first.fills[0].fill_id.startswith("pf-")


def test_replaying_a_whole_session_produces_identical_fills() -> None:
    # This is the property the ledger depends on: same order in, same fill out,
    # so a re-run is detectable as a duplicate rather than a second trade.
    first = _match((_order(),))
    second = _match((_order(),))

    assert [fill.to_dict() for fill in first.fills] == [
        fill.to_dict() for fill in second.fills
    ]


# --------------------------------------------------------------------------- #
# object invariants and serialisation
# --------------------------------------------------------------------------- #


def test_a_paper_fill_cannot_pretend_to_be_real() -> None:
    fill = _match((_order(),)).fills[0]

    with pytest.raises(ValueError, match="research_only"):
        fill.__class__(**{**fill.__dict__, "research_only": False})


def test_fill_must_be_whole_lots() -> None:
    fill = _match((_order(),)).fills[0]

    with pytest.raises(ValueError, match="multiple of"):
        fill.__class__(**{**fill.__dict__, "quantity": 150})


def test_fill_money_must_be_in_cents() -> None:
    fill = _match((_order(),)).fills[0]

    with pytest.raises(ValueError, match="cents"):
        fill.__class__(**{**fill.__dict__, "fee": Decimal("5.005")})


def test_fill_round_trip_and_json_safety() -> None:
    batch = _match(
        (_order(), _order(symbol="002185.SZ", order_id="po-b")),
        bars={SYMBOL: _bar(symbol=SYMBOL)},
    )
    payload = batch.to_dict()

    json.dumps(payload, ensure_ascii=False, allow_nan=False)
    assert len(payload["fills"]) == 1
    for raw in payload["fills"]:
        assert Fill.from_dict(raw).to_dict() == raw
    # the unmatched symbol owes a refusal, and that has to survive too
    assert len(payload["rejections"]) == 1
    json.dumps(payload["rejections"][0], ensure_ascii=False, allow_nan=False)


def test_empty_batch_is_json_safe() -> None:
    batch = _match((), bars={})

    assert batch.fills == ()
    assert batch.rejections == ()
    json.dumps(batch.to_dict(), ensure_ascii=False, allow_nan=False)


def test_session_bar_rejects_a_non_positive_price() -> None:
    with pytest.raises(ValueError, match="positive Decimal"):
        _bar(close="0")


def test_session_bar_rejects_a_bad_date() -> None:
    with pytest.raises(ValueError, match="ISO date"):
        _bar(trade_date="16-10-2026")


def test_fill_basis_must_be_one_of_two() -> None:
    with pytest.raises(ValueError, match="fill_basis"):
        _match((_order(),), fill_basis="vwap")


def test_policy_must_be_the_portfolio_policy() -> None:
    with pytest.raises(ValueError, match="BudgetPolicy"):
        match_orders(
            [_order()],
            account=_account(),
            policy={},  # type: ignore[arg-type]
            bars={SYMBOL: _bar()},
            trade_date=TRADE_DATE,
            fill_basis=FILL_BASIS_CLOSE,
        )


def test_orders_must_be_paper_orders() -> None:
    with pytest.raises(ValueError, match="PaperOrder"):
        match_orders(
            [{"order_id": "x"}],  # type: ignore[list-item]
            account=_account(),
            policy=_policy(),
            bars={SYMBOL: _bar()},
            trade_date=TRADE_DATE,
            fill_basis=FILL_BASIS_CLOSE,
        )


# --------------------------------------------------------------------------- #
# the order -> fill handover
# --------------------------------------------------------------------------- #


def test_cash_impact_is_the_booked_number_not_a_recomputation() -> None:
    """The fill's cash is the same expression the order sized itself with.

    ``gross`` and ``fee`` are that number's rounded components, so their sum can
    sit a cent away from it; the ledger books ``cash_impact``, not the sum of the
    parts.
    """

    policy = _policy()
    fill = _match((_order(),), policy=policy).fills[0]

    assert fill.cash_impact == -_cent(
        buy_cost(fill.quantity, fill.market_price, policy)
    )
    assert abs(abs(fill.cash_impact) - (fill.gross + fill.fee)) <= Decimal("0.01")


def test_sell_cash_impact_uses_the_same_caliber() -> None:
    policy = _policy()
    account = _account(
        positions=(
            PositionState(symbol=SYMBOL, total_quantity=800, sellable_quantity=500),
        )
    )
    fill = _match(
        (_order(side="sell", intent="exit", limit_low="9.00", order_id="po-s-1"),),
        account=account,
        policy=policy,
    ).fills[0]

    assert fill.cash_impact == _cent(
        sell_proceeds(fill.quantity, fill.market_price, policy)
    )


def _policy_without_minimum_commission() -> BudgetPolicy:
    """Same caliber, no 5-yuan floor, so the fee itself is fractional."""

    return BudgetPolicy(
        symbol_cap=Decimal("20000"),
        strategy_cap=Decimal("40000"),
        sector_cap=Decimal("40000"),
        correlation_cap=Decimal("20000"),
        buy_fee_rate=BUY_RATE,
        buy_fee_minimum=Decimal("0"),
        sell_fee_rate=SELL_RATE,
        slippage_rate=SLIPPAGE,
    )


def test_cash_impact_rounds_the_total_not_the_parts() -> None:
    """A rounding boundary where adding up the parts gives the wrong answer.

    turnover 305.305 and fee 0.0793 each round **up** (305.31 + 0.08 = 305.39),
    but their sum 305.3843 rounds to 305.38.  The ledger books the amount once,
    with the same ``buy_cost`` the order was sized with -- so the reservation and
    the booking cannot drift apart by a cent.
    """

    policy = _policy_without_minimum_commission()
    market_price = Decimal("3.05")
    order = _order(quantity=100, limit_low="3.00", limit_high="3.10")
    fill = _match((order,), policy=policy, bars={SYMBOL: _bar(close="3.05")}).fills[0]

    turnover = Decimal(100) * market_price * (Decimal("1") + SLIPPAGE)
    fee = Decimal(100) * market_price * BUY_RATE
    assert turnover == Decimal("305.305")

    assert fill.cash_impact == -_cent(buy_cost(100, market_price, policy))
    # and this is the exact drift the caliber prevents
    assert -fill.cash_impact == Decimal("305.38")
    assert _cent(turnover) + _cent(fee) == Decimal("305.39")


def test_a_fill_never_costs_more_than_the_order_reserved() -> None:
    """PT-2 sizes a buy at the top of its band -- the worst price allowed.

    Whatever the market then prints inside that band, the fill has to come in at
    or under that reservation.  A fill that exceeded it would mean the book spent
    cash the account never agreed to spend.
    """

    policy = _policy()
    order = _order(quantity=300, limit_low="28.00", limit_high="28.80")
    # what PT-2 reserved: the cost at the top of the band, the worst price allowed
    reserved = _cent(buy_cost(300, Decimal("28.80"), policy))

    for close in ("28.00", "28.36", "28.72", "28.80"):
        fill = _match((order,), policy=policy, bars={SYMBOL: _bar(close=close)}).fills[
            0
        ]
        assert abs(fill.cash_impact) <= reserved, close
        assert fill.market_price <= Decimal("28.80")

    # and when the market prints the band top, the reservation is met exactly
    at_top = _match((order,), policy=policy, bars={SYMBOL: _bar(close="28.80")}).fills[
        0
    ]
    assert abs(at_top.cash_impact) == reserved


def test_a_fill_carries_the_order_identity_through() -> None:
    order = _order()
    fill = _match((order,)).fills[0]

    assert fill.order_id == order.order_id
    assert fill.report_id == order.report_id
    assert fill.session == order.session
    assert fill.candidate_id == order.candidate_id
    assert fill.role == order.role
    assert fill.strategy_id == order.strategy_id


def test_fill_cash_matches_the_order_estimate_when_the_close_is_the_band_top() -> None:
    """The reconciliation PT-5 depends on.

    PT-2 sizes a buy at the top of its band through ``buy_cost``; if the market
    prints that exact price, the fill's cash impact has to be the same number,
    cent for cent.  Any drift here is a silent difference between what the
    system said it would spend and what the book recorded.
    """

    from panfeng.execution.orders import build_paper_orders
    from panfeng.portfolio.budget import buy_cost

    policy = _policy()
    report = {
        "report_id": "demo-report",
        "execution_plans": [
            {
                "symbol": SYMBOL,
                "plan": {
                    "action_type": "open",
                    "executable": True,
                    "size": 500,
                    "entry_band": [10.0, 10.5],
                    "invalidation": 9.5,
                    "trigger_price": 10.2,
                    "reason_codes": [],
                    "research_only": True,
                },
            }
        ],
        "strategy_candidates": [
            {"symbol": SYMBOL, "candidate_id": f"{SYMBOL}:demo", "role": "trading"}
        ],
        "account_constraints": {
            "budget_decisions": [
                {
                    "symbol": SYMBOL,
                    "status": "proposed",
                    "proposed_quantity": 500,
                    "reason_codes": [],
                }
            ],
            "cash_available": "100000",
            "cash_reserved": "10000",
            "risk_budget": "2000",
            "positions": [],
        },
    }
    orders = build_paper_orders(
        report,
        account=_account(),
        policy=policy,
        trade_date=TRADE_DATE,
        session="intraday",
        created_at=f"{TRADE_DATE}T14:35:00+08:00",
    ).orders
    assert len(orders) == 1

    fill = _match(
        tuple(orders), policy=policy, bars={SYMBOL: _bar(close="10.50")}
    ).fills[0]
    estimate = buy_cost(fill.quantity, Decimal("10.50"), policy)
    assert fill.cash_impact == -_cent(estimate)


def test_a_fill_direction_and_its_cash_sign_must_agree():
    """A buy takes money out, a sell brings it in; a deserialized fill whose
    sign says the opposite of its side is a corrupt book, not a rounding."""

    def _payload(**overrides):
        base = dict(
            fill_id="f1",
            order_id="o1",
            account_id="paper-account-001",
            symbol=SYMBOL,
            side="buy",
            intent="open",
            quantity=500,
            market_price=Decimal("10.40"),
            price=Decimal("10.4104"),
            gross=Decimal("5205.20"),
            fee=Decimal("5.00"),
            cash_impact=Decimal("-5210.20"),
            trade_date=TRADE_DATE,
            executed_at="2026-10-20T14:57:00+08:00",
            fill_basis="close",
            session="preopen",
            report_id="r1",
        )
        base.update(overrides)
        return base

    fill = Fill.from_dict(_payload())
    assert fill.cash_impact == Decimal("-5210.20")
    with pytest.raises(ValueError, match="positive cash_impact"):
        Fill.from_dict(_payload(cash_impact=Decimal("5210.20")))
    sell = Fill.from_dict(
        _payload(side="sell", intent="exit", cash_impact=Decimal("5205.20"))
    )
    assert sell.side == "sell"
    with pytest.raises(ValueError, match="negative cash_impact"):
        Fill.from_dict(
            _payload(side="sell", intent="exit", cash_impact=Decimal("-5205.20"))
        )
    with pytest.raises(ValueError, match="not a number"):
        Fill.from_dict(_payload(gross="not-a-number"))
    missing = _payload()
    del missing["quantity"]
    with pytest.raises(ValueError, match="quantity"):
        Fill.from_dict(missing)
