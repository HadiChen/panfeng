"""PT-5: the three-way reconciliation names every process break.

"说了没做" and "做了没说" are the two shapes the acceptance bar names.  These
tests pin each one, and equally pin that refusals with stated reasons are NOT
violations -- a quiet market should produce refusals, and a reconciliation
that cried wolf on them would be ignored by the time it mattered.
"""

from __future__ import annotations

from decimal import Decimal
import json

import pytest

from panfeng.execution.broker import Fill, FillBatch, FillRejection
from panfeng.execution.orders import OrderRejection, PaperOrder, PaperOrderBatch
from panfeng.execution.reconcile import (
    ReconciliationError,
    reconcile_account_state,
    reconcile_round,
)

REPORT_ID = "2026-10-20-preopen-x"
SYMBOL = "000426.SZ"


def _report(*plans: dict, report_id: str = REPORT_ID) -> dict:
    return {
        "report_id": report_id,
        "account_constraints": {"cash_available": "100000", "cash_reserved": "10000"},
        "execution_plans": list(plans),
    }


def _plan(symbol: str = SYMBOL, action: str = "open", executable: bool = True) -> dict:
    return {
        "symbol": symbol,
        "plan": {
            "action_type": action,
            "executable": executable,
            "size": 500,
            "entry_band": [10.0, 10.5],
            "invalidation": 9.5,
        },
    }


def _order(
    order_id: str = "ord-1",
    report_id: str = REPORT_ID,
    symbol: str = SYMBOL,
    intent: str = "open",
) -> PaperOrder:
    return PaperOrder(
        order_id=order_id,
        account_id="paper-account-001",
        symbol=symbol,
        side="buy",
        intent=intent,
        quantity=500,
        trade_date="2026-10-20",
        session="preopen",
        created_at="2026-10-20T01:20:00+00:00",
        report_id=report_id,
        limit_low=Decimal("10.0"),
        limit_high=Decimal("10.5"),
        invalidation=Decimal("9.5"),
    )


def _rejection(
    symbol: str = SYMBOL,
    intent: str = "open",
    reason: str = "cash_short",
    report_id: str = REPORT_ID,
) -> OrderRejection:
    return OrderRejection(
        symbol=symbol,
        intent=intent,
        side="buy",
        reason_code=reason,
        trade_date="2026-10-20",
        session="preopen",
        report_id=report_id,
    )


def _fill(order_id: str = "ord-1", fill_id: str = "fil-1") -> Fill:
    return Fill(
        fill_id=fill_id,
        order_id=order_id,
        account_id="paper-account-001",
        symbol=SYMBOL,
        side="buy",
        intent="open",
        quantity=500,
        market_price=Decimal("10.5"),
        price=Decimal("10.5105"),
        gross=Decimal("5255.25"),
        fee=Decimal("1.37"),
        cash_impact=Decimal("-5256.62"),
        trade_date="2026-10-20",
        executed_at="2026-10-20T14:57:00+08:00",
        fill_basis="close",
        session="preopen",
        report_id=REPORT_ID,
    )


def _order_batch(
    orders=(), rejections=(), report_id: str = REPORT_ID
) -> PaperOrderBatch:
    return PaperOrderBatch(
        account_id="paper-account-001",
        trade_date="2026-10-20",
        session="preopen",
        report_id=report_id,
        orders=tuple(orders),
        rejections=tuple(rejections),
    )


def _fill_batch(fills=(), rejections=()) -> FillBatch:
    return FillBatch(
        account_id="paper-account-001",
        trade_date="2026-10-20",
        fill_basis="close",
        executed_at="2026-10-20T14:57:00+08:00",
        fills=tuple(fills),
        rejections=tuple(rejections),
    )


def _fill_rejection(
    order_id: str = "ord-1", reason: str = "bar_missing"
) -> FillRejection:
    return FillRejection(
        order_id=order_id,
        symbol=SYMBOL,
        side="buy",
        reason_code=reason,
        trade_date="2026-10-20",
        fill_basis="close",
        executed_at="2026-10-20T14:57:00+08:00",
    )


def test_an_executed_plan_round_trips():
    report = _report(_plan())
    result = reconcile_round(
        [report],
        [_order_batch(orders=(_order(),))],
        [_fill_batch(fills=(_fill(),))],
    )
    assert result.consistent
    assert result.counts["executed"] == 1
    assert result.executed[0]["fill_id"] == "fil-1"
    assert result.executed[0]["cash_impact"] == "-5256.62"


def test_a_refused_plan_is_not_a_violation():
    report = _report(_plan())
    result = reconcile_round(
        [report],
        [_order_batch(rejections=(_rejection(reason="cash_short"),))],
        [],
    )
    assert result.consistent
    assert result.counts["refused"] == 1
    assert result.refused[0]["stage"] == "order"
    assert result.refused[0]["reason_code"] == "cash_short"


def test_a_match_refusal_is_refused_not_lost():
    report = _report(_plan())
    result = reconcile_round(
        [report],
        [_order_batch(orders=(_order(),))],
        [_fill_batch(rejections=(_fill_rejection(reason="bar_missing"),))],
    )
    assert result.consistent
    assert result.refused[0]["stage"] == "match"
    assert result.refused[0]["reason_code"] == "bar_missing"


def test_an_actionable_plan_without_any_order_is_named():
    report = _report(_plan())
    result = reconcile_round([report], [], [])
    assert not result.consistent
    kinds = {item["kind"] for item in result.violations}
    assert kinds == {"signal_without_order"}


def test_a_fill_that_traces_to_no_signal_is_named():
    report = _report(_plan(executable=False))
    result = reconcile_round(
        [report],
        [_order_batch()],
        [_fill_batch(fills=(_fill(order_id="ghost-order"),))],
    )
    assert not result.consistent
    kinds = {item["kind"] for item in result.violations}
    assert kinds == {"fill_without_signal"}


def test_an_order_that_never_heard_back_is_named():
    report = _report(_plan())
    result = reconcile_round(
        [report],
        [_order_batch(orders=(_order(),))],
        [],
    )
    assert not result.consistent
    kinds = {item["kind"] for item in result.violations}
    assert kinds == {"order_without_fill_outcome"}


def test_an_order_citing_a_plan_that_does_not_exist_is_named():
    report = _report(_plan(symbol="000603.SZ"))
    result = reconcile_round(
        [report],
        [_order_batch(orders=(_order(symbol="000426.SZ"),))],
        [],
    )
    assert not result.consistent
    kinds = {item["kind"] for item in result.violations}
    # Both sides of the break are named: the plan nobody ordered, and the
    # order nobody planned.
    assert kinds == {"order_without_signal", "signal_without_order"}


def test_a_non_executable_plan_owes_nothing():
    report = _report(_plan(executable=False))
    result = reconcile_round([report], [_order_batch()], [])
    assert result.consistent
    assert result.counts["plans_actionable"] == 0


def test_a_real_close_report_full_of_no_action_reconciles_clean():
    # Real close-session reports carry one ``no_action`` plan per watchlist
    # symbol, all non-executable.  A reconciliation that rejected the shape
    # would refuse every quiet day, which is most days.
    plans = [
        {
            "symbol": symbol,
            "plan": {
                "action_type": "no_action",
                "order_side": "none",
                "executable": False,
                "entry_band": None,
                "invalidation": 27.89,
            },
        }
        for symbol in ("000426.SZ", "000603.SZ")
    ]
    report = {
        "report_id": REPORT_ID,
        "account_constraints": {"cash_available": "100000", "cash_reserved": "10000"},
        "execution_plans": plans,
    }
    result = reconcile_round([report], [], [])
    assert result.consistent
    assert result.counts["plans_actionable"] == 0


def test_a_batch_citing_an_unknown_report_is_rejected():
    with pytest.raises(ReconciliationError, match="not one of the reports"):
        reconcile_round(
            [_report(_plan())],
            [_order_batch(orders=(_order(),), report_id="some-other-report")],
            [],
        )


def test_a_duplicated_order_id_is_rejected():
    report = _report(_plan())
    with pytest.raises(ReconciliationError, match="two batches"):
        reconcile_round(
            [report],
            [
                _order_batch(orders=(_order(),)),
                _order_batch(orders=(_order(),)),
            ],
            [],
        )


def test_an_account_state_gap_is_flagged():
    report = _report(_plan())
    mismatch = reconcile_account_state(
        report,
        cash_available=Decimal("90000"),
        cash_reserved=Decimal("10000"),
    )
    assert mismatch is not None
    assert mismatch["kind"] == "account_state_mismatch"
    assert any("cash_available" in problem for problem in mismatch["problems"])
    # Half a yuan is not rounding: the report was sized on a different
    # account, and that must be named even though it is "small".
    assert (
        reconcile_account_state(
            report, cash_available=Decimal("100000.50"), cash_reserved=Decimal("10000")
        )
        is not None
    )
    # Within a cent it is rounding, not fiction.
    assert (
        reconcile_account_state(
            report, cash_available=Decimal("100000.01"), cash_reserved=Decimal("10000")
        )
        is None
    )


def test_the_report_survives_json():
    result = reconcile_round([_report(_plan(executable=False))], [], [])
    payload = json.dumps(result.to_dict(), allow_nan=False)
    assert json.loads(payload)["consistent"] is True


def test_hold_and_temporary_exit_plans_are_read_not_fatal():
    """`contracts.ActionType` allows these; the reconciliation must too."""

    report = _report(
        _plan(action="hold", executable=False),
        _plan(symbol="000603.SZ", action="temporary_exit_watch", executable=False),
    )
    result = reconcile_round([report], [], [])
    assert result.consistent
    assert result.counts["plans_actionable"] == 0


def test_an_executable_hold_plan_is_still_named():
    """The order layer skips these plans silently; a reconciliation that
    stayed silent too would bury a decision layer that marks "hold" as
    executable."""

    report = _report(_plan(action="hold", executable=True))
    result = reconcile_round([report], [], [])
    assert not result.consistent
    assert result.violations[0]["kind"] == "signal_without_order"
    assert result.violations[0]["action_type"] == "hold"


def test_a_fill_already_in_the_ledger_is_replayed_not_recounted():
    """A scheduler retry reproduces the same content-addressed fill.  It is
    already a ledger transaction; counting it as newly executed would
    double-count a trade the account booked once."""

    fill = _fill()
    result = reconcile_round(
        [_report(_plan())],
        [_order_batch(orders=(_order(),))],
        [_fill_batch(fills=(fill,))],
        known_transaction_ids=frozenset({fill.fill_id}),
    )
    assert result.consistent
    assert result.counts["executed"] == 0
    assert result.counts["replayed"] == 1
    assert result.replayed[0]["fill_id"] == fill.fill_id
    # Without the known ids the same round counts it as executed, as before.
    fresh = reconcile_round(
        [_report(_plan())],
        [_order_batch(orders=(_order(),))],
        [_fill_batch(fills=(fill,))],
    )
    assert fresh.counts["executed"] == 1
    assert fresh.counts["replayed"] == 0
