"""PT-2: the plan -> paper order projection.

What this pins:

- an order is a *claim* that can be refused, so every way a plan can fail to
  become an order produces a reason code rather than silence;
- cash and risk are spent cumulatively across a batch -- two individually
  affordable orders are not affordable together;
- the order id is content-addressed and excludes ``created_at``, so replaying a
  session does not double the book;
- a paper order cannot be constructed that pretends to be a real one
  (``research_only``).

Monetary expectations are recomputed here from the same published formula the
production code claims to use, not copied out of it.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest

from panfeng.execution.orders import (
    LOT_SIZE,
    OrderRejection,
    PaperAccountState,
    PaperOrder,
    PaperOrderBatch,
    PositionState,
    build_paper_orders,
)
from panfeng.portfolio.budget import BudgetPolicy

TRADE_DATE = "2026-10-16"
SESSION = "close"
CREATED_AT = "2026-10-16T15:05:00+08:00"
REPORT_ID = "2026-10-16-close-demo"

BUY_FEE_RATE = Decimal("0.00026")
BUY_FEE_MINIMUM = Decimal("5")
SELL_FEE_RATE = Decimal("0.0005")
SLIPPAGE_RATE = Decimal("0.001")


def _policy() -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal("20000"),
        strategy_cap=Decimal("40000"),
        sector_cap=Decimal("40000"),
        correlation_cap=Decimal("20000"),
        hard_risk_cash_reserve=Decimal("10000"),
        buy_fee_rate=BUY_FEE_RATE,
        buy_fee_minimum=BUY_FEE_MINIMUM,
        sell_fee_rate=SELL_FEE_RATE,
        slippage_rate=SLIPPAGE_RATE,
    )


def _account(
    *,
    cash_available: str = "100000",
    cash_reserved: str = "10000",
    risk_budget: str = "2000",
    used_risk_budget: str = "0",
    max_positions: int = 3,
    positions: tuple[PositionState, ...] = (),
) -> PaperAccountState:
    return PaperAccountState(
        account_id="paper-account-001",
        cash_available=Decimal(cash_available),
        cash_reserved=Decimal(cash_reserved),
        risk_budget=Decimal(risk_budget),
        used_risk_budget=Decimal(used_risk_budget),
        max_positions=max_positions,
        positions={position.symbol: position for position in positions},
    )


def _plan(
    symbol: str,
    *,
    action_type: str = "open",
    executable: bool = True,
    size: int = 500,
    entry_band: tuple[float, float] | None = (10.0, 10.5),
    invalidation: float | None = 9.5,
    trigger_price: float | None = 10.2,
    sellable_quantity: int = 0,
    reason_codes: tuple[str, ...] = (),
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "plan": {
            "action_type": action_type,
            "order_side": "buy" if action_type in {"open", "add"} else "sell",
            "executable": executable,
            "size": size,
            "entry_band": None if entry_band is None else list(entry_band),
            "invalidation": invalidation,
            "trigger_price": trigger_price,
            "sellable_quantity": sellable_quantity,
            "reason_codes": list(reason_codes),
            "research_only": True,
        },
    }


def _budget(
    symbol: str, quantity: int = 500, *, status: str = "proposed", **extra: Any
) -> dict[str, Any]:
    decision = {
        "symbol": symbol,
        "status": status,
        "proposed_quantity": quantity,
        "reason_codes": [],
    }
    decision.update(extra)
    return decision


def _candidate(symbol: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "candidate_id": f"{symbol}:{TRADE_DATE}:demo",
        "role": "trading",
        "strategy_id": "ma5_pullback_right_side",
    }


def _report(
    *plans: dict[str, Any],
    budgets: list[dict[str, Any]] | None = None,
    candidates: list[dict[str, Any]] | None = None,
    cash_available: str = "100000",
    cash_reserved: str = "10000",
    risk_budget: str = "2000",
    positions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    symbols = [plan["symbol"] for plan in plans if isinstance(plan, dict)]
    return {
        "report_id": REPORT_ID,
        "execution_plans": list(plans),
        "strategy_candidates": (
            candidates
            if candidates is not None
            else [_candidate(symbol) for symbol in symbols]
        ),
        "account_constraints": {
            "budget_decisions": (
                budgets
                if budgets is not None
                else [_budget(symbol) for symbol in symbols]
            ),
            "cash_available": cash_available,
            "cash_reserved": cash_reserved,
            "risk_budget": risk_budget,
            "positions": positions if positions is not None else [],
        },
    }


def _reference_buy_cost(quantity: int, price: Decimal, policy: BudgetPolicy) -> Decimal:
    """The published formula, recomputed independently of the module."""

    notional = Decimal(quantity) * price
    fee = max(policy.buy_fee_minimum, notional * policy.buy_fee_rate)
    return notional * (Decimal("1") + policy.slippage_rate) + fee


def _reference_sell_proceeds(
    quantity: int, price: Decimal, policy: BudgetPolicy
) -> Decimal:
    notional = Decimal(quantity) * price
    return notional * (Decimal("1") - policy.sell_fee_rate - policy.slippage_rate)


def _build(
    report: dict[str, Any],
    *,
    account: PaperAccountState | None = None,
    policy: BudgetPolicy | None = None,
    **overrides: Any,
) -> PaperOrderBatch:
    return build_paper_orders(
        report,
        account=account or _account(),
        policy=policy or _policy(),
        trade_date=TRADE_DATE,
        session=SESSION,
        created_at=CREATED_AT,
        **overrides,
    )


# --------------------------------------------------------------------------- #
# happy path
# --------------------------------------------------------------------------- #


def test_executable_buy_becomes_one_round_lotted_order() -> None:
    # Budget and plan both agree on 560, so the only thing that can reduce it is
    # the round lot -- that is the behaviour under test here.
    batch = _build(
        _report(_plan("000426.SZ", size=560), budgets=[_budget("000426.SZ", 560)])
    )

    assert len(batch.orders) == 1
    assert not batch.rejections
    order = batch.orders[0]
    assert order.symbol == "000426.SZ"
    assert order.side == "buy"
    assert order.intent == "open"
    assert order.quantity == 500
    assert order.quantity % LOT_SIZE == 0
    assert order.limit_low == Decimal("10.0")
    assert order.limit_high == Decimal("10.5")


def test_buy_quantity_is_the_smaller_of_plan_and_budget() -> None:
    # The plan asks for 800, the budget only clears 620: the account agreed to
    # 620, and the plan's preference does not override it.
    batch = _build(
        _report(_plan("000426.SZ", size=800), budgets=[_budget("000426.SZ", 620)])
    )

    assert batch.orders[0].quantity == 600


def test_buy_carries_the_risk_it_commits_and_the_cash_it_spends() -> None:
    policy = _policy()
    batch = _build(_report(_plan("000426.SZ", size=500)), policy=policy)

    order = batch.orders[0]
    # entry at the top of the band, stop at invalidation -- worst case.
    assert order.risk_amount == Decimal("500")  # 500 x (10.5 - 9.5)
    expected_cost = _reference_buy_cost(500, Decimal("10.5"), policy)
    assert order.cash_impact == -expected_cost
    assert order.cash_impact is not None and order.cash_impact < 0


def test_sell_is_capped_by_what_is_sellable() -> None:
    plan = _plan("000426.SZ", action_type="exit", size=800, sellable_quantity=350)
    batch = _build(_report(plan))

    assert len(batch.orders) == 1
    order = batch.orders[0]
    assert order.side == "sell"
    # 350 is the sellable base, and only 300 of it is a whole lot.
    assert order.quantity == 300
    assert order.cash_impact == _reference_sell_proceeds(
        300, Decimal("10.0"), _policy()
    )


def test_sell_falls_back_to_the_account_position_when_the_plan_omits_it() -> None:
    plan = _plan("000426.SZ", action_type="reduce", size=500)
    plan["plan"].pop("sellable_quantity")
    account = _account(
        positions=(
            PositionState(
                symbol="000426.SZ", total_quantity=1000, sellable_quantity=400
            ),
        )
    )
    batch = _build(_report(plan), account=account)

    assert len(batch.orders) == 1
    assert batch.orders[0].quantity == 400


def test_order_id_is_content_addressed_and_ignores_the_clock() -> None:
    report = _report(_plan("000426.SZ"))
    first = _build(report)
    second = _build(
        report,
    )
    third = build_paper_orders(
        report,
        account=_account(),
        policy=_policy(),
        trade_date=TRADE_DATE,
        session=SESSION,
        created_at="2026-10-16T23:59:59+08:00",
    )

    assert first.orders[0].order_id == second.orders[0].order_id
    # A re-run at a different second is the same order, not a second order.
    assert first.orders[0].order_id == third.orders[0].order_id
    assert first.orders[0].order_id.startswith("po-")


def test_order_id_tracks_the_content_it_claims() -> None:
    report = _report(_plan("000426.SZ"))
    batch = _build(report)
    other = _build(_report(_plan("000426.SZ", size=400)))

    assert batch.orders[0].order_id != other.orders[0].order_id


def test_round_trip_and_json_safety() -> None:
    batch = _build(
        _report(
            _plan("000426.SZ"),
            _plan("002185.SZ", action_type="exit", sellable_quantity=200, size=200),
        )
    )

    payload = batch.to_dict()
    json.dumps(payload, ensure_ascii=False, allow_nan=False)
    assert len(payload["orders"]) == 2
    for raw in payload["orders"]:
        restored = PaperOrder.from_dict(raw)
        assert restored.to_dict() == raw


def test_batch_reports_every_rejection() -> None:
    report = _report(
        _plan(
            "000426.SZ",
            executable=False,
            reason_codes=("candidate_not_today_actionable",),
        ),
    )
    batch = _build(report)

    assert not batch.orders
    assert [item.reason_code for item in batch.rejections] == ["plan_not_executable"]
    assert batch.rejections[0].propagated_reason_codes == (
        "candidate_not_today_actionable",
    )


# --------------------------------------------------------------------------- #
# refusals
# --------------------------------------------------------------------------- #


def test_plan_that_claims_nothing_owes_no_rejection() -> None:
    report = _report(_plan("000426.SZ", action_type="no_action", executable=False))
    batch = _build(report)

    assert batch.orders == ()
    assert batch.rejections == ()


def test_missing_plan_section_is_a_refusal_not_a_crash() -> None:
    report = _report({"symbol": "000426.SZ"})
    batch = _build(report)

    assert [item.reason_code for item in batch.rejections] == ["plan_missing"]


def test_budget_refusal_is_propagated() -> None:
    report = _report(
        _plan("000426.SZ"),
        budgets=[_budget("000426.SZ", status="rejected")],
    )
    batch = _build(report)

    assert [item.reason_code for item in batch.rejections] == ["budget_not_approved"]
    assert batch.rejections[0].detail["budget_status"] == "rejected"


def test_missing_budget_decision_refuses() -> None:
    batch = _build(_report(_plan("000426.SZ"), budgets=[]))

    assert [item.reason_code for item in batch.rejections] == [
        "budget_decision_missing"
    ]


def test_zero_size_refuses() -> None:
    batch = _build(
        _report(_plan("000426.SZ", size=0), budgets=[_budget("000426.SZ", 0)])
    )

    assert [item.reason_code for item in batch.rejections] == ["non_positive_size"]


def test_quantity_that_rounds_to_zero_refuses() -> None:
    batch = _build(
        _report(_plan("000426.SZ", size=80), budgets=[_budget("000426.SZ", 80)])
    )

    assert [item.reason_code for item in batch.rejections] == [
        "lot_rounding_zeroes_quantity"
    ]
    assert batch.rejections[0].requested_quantity == 80


def test_buy_without_entry_band_refuses() -> None:
    batch = _build(_report(_plan("000426.SZ", entry_band=None)))

    assert [item.reason_code for item in batch.rejections] == ["entry_band_missing"]


def test_buy_without_invalidation_refuses() -> None:
    batch = _build(_report(_plan("000426.SZ", invalidation=None)))

    assert [item.reason_code for item in batch.rejections] == ["invalidation_missing"]


def test_invalidation_above_the_band_refuses() -> None:
    batch = _build(_report(_plan("000426.SZ", invalidation=99.0)))

    assert [item.reason_code for item in batch.rejections] == ["invalid_invalidation"]


def test_inverted_band_refuses() -> None:
    batch = _build(_report(_plan("000426.SZ", entry_band=(10.5, 10.0))))

    assert [item.reason_code for item in batch.rejections] == ["invalid_entry_band"]


def test_risk_budget_is_checked_per_order() -> None:
    # 500 shares risking 1.00 each is 500 of risk; only 400 is left.
    account = _account(risk_budget="2000", used_risk_budget="1600")
    batch = _build(_report(_plan("000426.SZ", invalidation=9.5)), account=account)

    assert [item.reason_code for item in batch.rejections] == ["risk_budget_exceeded"]
    assert batch.rejections[0].detail["risk_amount"] == Decimal("500")
    assert batch.rejections[0].detail["risk_budget_remaining"] == Decimal("400")


def test_risk_budget_is_consumed_across_the_batch() -> None:
    # Each order risks 500 x (10.5 - 10.1) = 200; a 300 budget funds one of them.
    account = _account(risk_budget="300")
    report = _report(
        _plan("000426.SZ", invalidation=10.1),
        _plan("002185.SZ", invalidation=10.1),
    )
    batch = _build(report, account=account)

    assert len(batch.orders) == 1
    assert [item.reason_code for item in batch.rejections] == ["risk_budget_exceeded"]
    assert batch.rejections[0].symbol == "002185.SZ"


def test_cash_shortage_refuses() -> None:
    account = _account(cash_available="10000", cash_reserved="9000")
    batch = _build(_report(_plan("000426.SZ")), account=account)

    assert [item.reason_code for item in batch.rejections] == ["insufficient_cash"]


def test_cash_is_spent_cumulatively_not_per_order() -> None:
    # 6000 of spendable cash funds one 500-share buy at ~5.3k, not two.
    account = _account(cash_available="16000", cash_reserved="10000")
    report = _report(
        _plan("000426.SZ", entry_band=(10.0, 10.5)),
        _plan("002185.SZ", entry_band=(10.0, 10.5)),
    )
    batch = _build(report, account=account)

    assert len(batch.orders) == 1
    assert [item.reason_code for item in batch.rejections] == ["insufficient_cash"]
    assert batch.rejections[0].symbol == "002185.SZ"


def test_max_positions_blocks_a_new_symbol_when_the_book_is_full() -> None:
    # One slot, one name already held: open_slots is zero, so a *new* name has
    # nowhere to go. This is what pins open_slots to the holdings it counts.
    account = _account(
        max_positions=1,
        positions=(
            PositionState(
                symbol="000426.SZ", total_quantity=500, sellable_quantity=500
            ),
        ),
    )
    batch = _build(_report(_plan("002185.SZ")), account=account)

    assert batch.orders == ()
    assert [item.reason_code for item in batch.rejections] == ["max_positions_exceeded"]
    assert batch.rejections[0].detail["open_slots"] == 0


def test_max_positions_blocks_a_new_symbol_but_not_an_add() -> None:
    account = _account(
        max_positions=1,
        positions=(
            PositionState(
                symbol="000426.SZ", total_quantity=500, sellable_quantity=500
            ),
        ),
    )
    blocked = _build(_report(_plan("002185.SZ")), account=account)
    assert [item.reason_code for item in blocked.rejections] == [
        "max_positions_exceeded"
    ]

    added = _build(_report(_plan("000426.SZ", action_type="add")), account=account)
    assert len(added.orders) == 1
    assert not added.rejections


def test_max_positions_is_consumed_within_the_batch() -> None:
    account = _account(max_positions=1)
    report = _report(_plan("000426.SZ"), _plan("002185.SZ"))
    batch = _build(report, account=account)

    assert len(batch.orders) == 1
    assert [item.reason_code for item in batch.rejections] == ["max_positions_exceeded"]
    assert batch.rejections[0].symbol == "002185.SZ"


def test_t_action_is_refused_rather_than_halved() -> None:
    batch = _build(_report(_plan("000426.SZ", action_type="positive_t")))

    assert not batch.orders
    assert [item.reason_code for item in batch.rejections] == [
        "t_legs_require_leg_expansion"
    ]


def test_second_plan_for_the_same_symbol_refuses() -> None:
    report = _report(_plan("000426.SZ"), _plan("000426.SZ", action_type="add"))
    batch = _build(report)

    assert len(batch.orders) == 1
    assert [item.reason_code for item in batch.rejections] == ["duplicate_symbol"]


def test_nothing_sellable_refuses() -> None:
    batch = _build(_report(_plan("000426.SZ", action_type="exit", sellable_quantity=0)))

    assert [item.reason_code for item in batch.rejections] == ["nothing_sellable"]


def test_sellable_quantity_unknown_refuses_when_neither_side_knows() -> None:
    plan = _plan("000426.SZ", action_type="exit")
    plan["plan"].pop("sellable_quantity")
    batch = _build(_report(plan))

    assert [item.reason_code for item in batch.rejections] == [
        "sellable_quantity_unknown"
    ]


def test_sell_without_any_price_refuses() -> None:
    batch = _build(
        _report(
            _plan(
                "000426.SZ",
                action_type="exit",
                entry_band=None,
                trigger_price=None,
                sellable_quantity=300,
            )
        )
    )

    assert [item.reason_code for item in batch.rejections] == [
        "reference_price_missing"
    ]


# --------------------------------------------------------------------------- #
# object invariants
# --------------------------------------------------------------------------- #


def test_a_paper_order_cannot_pretend_to_be_real() -> None:
    order = _build(_report(_plan("000426.SZ"))).orders[0]

    with pytest.raises(ValueError, match="research_only"):
        order.__class__(**{**order.__dict__, "research_only": False})


def test_quantity_must_be_a_whole_number_of_lots() -> None:
    order = _build(_report(_plan("000426.SZ"))).orders[0]

    with pytest.raises(ValueError, match="multiple of"):
        order.__class__(**{**order.__dict__, "quantity": 150})


def test_intent_must_agree_with_side() -> None:
    order = _build(_report(_plan("000426.SZ"))).orders[0]

    with pytest.raises(ValueError, match="intent must agree"):
        order.__class__(**{**order.__dict__, "side": "sell"})


def test_account_state_needs_its_ceilings_stated() -> None:
    with pytest.raises(ValueError, match="max_positions"):
        PaperAccountState(
            account_id="paper-account-001",
            cash_available=Decimal("100000"),
            cash_reserved=Decimal("0"),
            risk_budget=Decimal("2000"),
            used_risk_budget=Decimal("0"),
            max_positions=0,
        )


def test_rejection_is_json_safe() -> None:
    batch = _build(_report(_plan("000426.SZ", invalidation=None)))
    payload = batch.rejections[0].to_dict()

    json.dumps(payload, ensure_ascii=False, allow_nan=False)
    restored = OrderRejection(**{**payload, "detail": dict(payload["detail"])})
    assert restored.reason_code == payload["reason_code"]


# --------------------------------------------------------------------------- #
# account readers
# --------------------------------------------------------------------------- #


def test_account_state_from_report_reads_the_live_shape() -> None:
    report = _report(
        _plan("000426.SZ"),
        cash_available="100000.000000",
        cash_reserved="10000",
        risk_budget="2000.000000",
        positions=[
            {
                "symbol": "000426.SZ",
                "total_quantity": 0,
                "sellable_quantity": 0,
                "locked_quantity": 0,
            }
        ],
    )
    account = PaperAccountState.from_report(
        report,
        account_id="paper-account-001",
        max_positions=3,
        used_risk_budget=Decimal("250"),
    )

    assert account.cash_available == Decimal("100000")
    assert account.spendable_cash == Decimal("90000")
    assert account.remaining_risk_budget == Decimal("1750")
    assert account.open_slots == 3
    assert account.to_dict()["positions"][0]["symbol"] == "000426.SZ"


def test_account_state_from_report_refuses_a_missing_ceiling() -> None:
    with pytest.raises(ValueError, match="risk_budget"):
        PaperAccountState.from_report(
            {"account_constraints": {"cash_available": "1"}},
            account_id="paper-account-001",
            max_positions=3,
            used_risk_budget=Decimal("0"),
        )


def test_account_state_from_account_row() -> None:
    account = PaperAccountState.from_account_row(
        {
            "account_id": "paper-account-001",
            "cash_available": "100000.000000",
            "cash_reserved": "10000",
            "risk_budget": "2000.000000",
            "used_risk_budget": "500",
        },
        max_positions=3,
    )

    assert account.remaining_risk_budget == Decimal("1500")
    assert account.held_symbols == frozenset()


def test_account_row_without_used_risk_budget_refuses() -> None:
    with pytest.raises(ValueError, match="used_risk_budget"):
        PaperAccountState.from_account_row(
            {
                "account_id": "paper-account-001",
                "cash_available": "100000",
                "cash_reserved": "0",
                "risk_budget": "2000",
            },
            max_positions=3,
        )


# --------------------------------------------------------------------------- #
# input contract
# --------------------------------------------------------------------------- #


def test_report_without_execution_plans_is_an_input_error() -> None:
    with pytest.raises(ValueError, match="execution_plans"):
        _build({"report_id": REPORT_ID})


def test_shape_is_reported_before_identity() -> None:
    # A report with neither plans nor an id is a shape problem first: telling the
    # caller to fix the id on an artifact that cannot be projected at all sends
    # them at the wrong thing.
    with pytest.raises(ValueError, match="execution_plans"):
        _build({"report_id": "  "})


def test_report_without_an_id_is_an_input_error() -> None:
    with pytest.raises(ValueError, match="report_id"):
        _build({"report_id": "  ", "execution_plans": []})


def test_non_iso_trade_date_is_an_input_error() -> None:
    with pytest.raises(ValueError, match="ISO date"):
        build_paper_orders(
            _report(_plan("000426.SZ")),
            account=_account(),
            policy=_policy(),
            trade_date="16/10/2026",
            session=SESSION,
            created_at=CREATED_AT,
        )


def test_policy_must_be_the_portfolio_policy() -> None:
    with pytest.raises(ValueError, match="BudgetPolicy"):
        build_paper_orders(
            _report(_plan("000426.SZ")),
            account=_account(),
            policy={},  # type: ignore[arg-type]
            trade_date=TRADE_DATE,
            session=SESSION,
            created_at=CREATED_AT,
        )


def test_a_report_where_nothing_is_tradable_yields_an_empty_batch() -> None:
    batch = _build(
        _report(_plan("000426.SZ", action_type="no_action", executable=False))
    )

    assert batch.orders == ()
    assert batch.rejections == ()
    json.dumps(batch.to_dict(), ensure_ascii=False, allow_nan=False)


def test_slots_reserved_by_an_earlier_batch_are_not_reopened() -> None:
    """同轮多批次（补扫各日 pending / preopen+intraday）共用一个持仓数上限。

    2026-12-24 补扫 12-17 三笔 + 12-21 一笔：每笔各自按空槽计算，落账后
    模拟盘出现 4 只持仓而 max_positions=3。前一批新开仓的 symbol 必须占住
    槽位，即使它还没有真实持仓数量（撮合尚未发生）。
    """
    from panfeng.execution.round import _state_after_reservations

    account = _account(max_positions=3)
    first = _build(
        _report(
            _plan("600018.SH"),
            _plan("601000.SH"),
            _plan("601225.SH"),
        ),
        account=account,
    )
    assert len(first.orders) == 3

    rolled = _state_after_reservations(account, first.orders)
    assert rolled.open_slots == 0

    second = _build(_report(_plan("601919.SH")), account=rolled)
    assert second.orders == ()
    assert [item.reason_code for item in second.rejections] == [
        "max_positions_exceeded"
    ]


def test_single_trade_cap_is_distinct_from_total_risk_cap() -> None:
    """两层预算：单笔 1000（权益×1%）、总帽 3000（权益×3%）。

    单笔最坏亏损 1050 > 1000 → 拒 ``risk_budget_exceeded``，即使总帽余量 3000 还很宽。
    """
    account = PaperAccountState(
        account_id="paper-account-001",
        cash_available=Decimal("100000"),
        cash_reserved=Decimal("10000"),
        risk_budget=Decimal("1000"),
        total_risk_budget=Decimal("3000"),
        used_risk_budget=Decimal("0"),
        max_positions=3,
    )
    batch = _build(_report(_plan("000426.SZ", invalidation=8.4)), account=account)

    assert batch.orders == ()
    assert [item.reason_code for item in batch.rejections] == ["risk_budget_exceeded"]
    detail = batch.rejections[0].detail
    assert detail["risk_amount"] == Decimal("1050.0")
    assert detail["single_trade_remaining"] == Decimal("1000")
    assert detail["total_risk_remaining"] == Decimal("3000")


def test_total_risk_cap_refuses_even_when_each_trade_fits_single_cap() -> None:
    """总在场风险帽跨单累计：每笔 500 都 ≤ 单笔 1000，但总帽余量只剩 700 时第二笔被拒。"""
    account = PaperAccountState(
        account_id="paper-account-001",
        cash_available=Decimal("100000"),
        cash_reserved=Decimal("10000"),
        risk_budget=Decimal("1000"),
        total_risk_budget=Decimal("3000"),
        used_risk_budget=Decimal("2300"),
        max_positions=3,
    )
    # 每笔 500 股 × (10.5 - 9.5) = 500 风险；总帽余量 700 → 第一笔后剩 200
    report = _report(
        _plan("000426.SZ", invalidation=9.5),
        _plan("002185.SZ", invalidation=9.5),
    )
    batch = _build(report, account=account)

    assert len(batch.orders) == 1
    assert batch.orders[0].symbol == "000426.SZ"
    assert [item.reason_code for item in batch.rejections] == ["risk_budget_exceeded"]
    detail = batch.rejections[0].detail
    assert detail["risk_amount"] == Decimal("500.0")
    assert detail["single_trade_remaining"] == Decimal("1000")
    assert detail["total_risk_remaining"] == Decimal("200")


def test_drawdown_halt_refuses_buys_but_not_sells() -> None:
    """回撤熔断触发时：买单被拒（drawdown_circuit_breaker），卖单/减仓照常出单。"""
    account = PaperAccountState(
        account_id="paper-account-001",
        cash_available=Decimal("100000"),
        cash_reserved=Decimal("10000"),
        risk_budget=Decimal("1000"),
        total_risk_budget=Decimal("3000"),
        used_risk_budget=Decimal("0"),
        max_positions=3,
        positions={"600000.SH": PositionState("600000.SH", 500, 500, 0)},
        buy_halted=True,
    )
    report = _report(
        _plan("000426.SZ", invalidation=9.5),
        _plan("600000.SH", action_type="exit", entry_band=None, sellable_quantity=500),
    )
    batch = _build(report, account=account)

    assert [order.symbol for order in batch.orders] == ["600000.SH"]
    assert batch.orders[0].side == "sell"
    assert [item.reason_code for item in batch.rejections] == [
        "drawdown_circuit_breaker"
    ]
    assert batch.rejections[0].symbol == "000426.SZ"
    assert batch.rejections[0].detail == {"drawdown_halt": True}


def test_total_risk_budget_defaults_to_single_cap_when_absent() -> None:
    """旧语义 fail-closed：未给总帽时不凭空放大成 3 倍，回退为单笔预算。"""
    state = PaperAccountState(
        account_id="paper-account-001",
        cash_available=Decimal("100000"),
        cash_reserved=Decimal("10000"),
        risk_budget=Decimal("1000"),
        used_risk_budget=Decimal("0"),
        max_positions=3,
    )
    assert state.total_risk_budget == Decimal("1000")
    assert state.remaining_risk_budget == Decimal("1000")
    assert state.single_trade_risk_cap == Decimal("1000")
