"""Paper execution: turn a decision into fills the paper ledger can absorb.

Why this exists: the decision chain only *proposes*.  In live use the loop is
closed by a human placing an order and exporting a broker statement; in paper
trading nobody places that order, so the account stays empty forever and every
day's decision is made against an empty book.  This module is that missing step.

What it pins:

- Fills come from **next-session open**, not the decision-day close.  The decision
  is produced after the close, so filling at that close assumes you can transact
  at a price that was only knowable once trading ended.
- Only `executable` actions with a positive budgeted quantity produce fills;
  hold / no_action / watch are not trades.
- Missing next-open data is an error, not an excuse to invent a price.
- Sell legs cannot exceed what is sellable — the ledger is the authority here.
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import paper_execute  # noqa: E402

Fill = paper_execute.Fill
plan_fills = paper_execute.plan_fills


FILL_DATE = "2026-09-25"


def _action(
    *,
    action_type: str,
    symbol: str,
    executable: bool = True,
    sellable: int = 0,
    role: str = "trading_position",
    strategy_id: str = "medium_term_swing",
    horizon: str = "swing_position",
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "action": {
            "action_type": action_type,
            "executable": executable,
            "sellable_quantity": sellable,
            "current_price": 10.0,
            "candidate_id": f"cand-{symbol}",
        },
        "role": role,
        "strategy_id": strategy_id,
        "holding_horizon": horizon,
    }


def _report(*rows: dict[str, Any], budget: list[dict[str, Any]] | None = None) -> dict:
    return {
        "rows": list(rows),
        "account_constraints": {
            "budget_decisions": budget
            if budget is not None
            else [
                {
                    "symbol": row["symbol"],
                    "proposed_quantity": 500,
                    "status": "approved",
                }
                for row in rows
            ]
        },
    }


def test_open_action_becomes_a_buy_at_next_open() -> None:
    report = _report(_action(action_type="open", symbol="002185.SZ"))

    fills = plan_fills(
        report,
        opening_prices={"002185.SZ": Decimal("18.42")},
        fill_date=FILL_DATE,
    )

    assert len(fills) == 1
    fill = fills[0]
    assert isinstance(fill, Fill)
    assert fill.symbol == "002185.SZ"
    assert fill.side == "buy"
    assert fill.quantity == 500
    assert fill.price == Decimal("18.42")
    assert fill.executed_at.startswith(FILL_DATE)


def test_reduce_action_becomes_a_sell() -> None:
    report = _report(_action(action_type="reduce", symbol="600183.SH", sellable=300))

    fills = plan_fills(
        report,
        opening_prices={"600183.SH": Decimal("144.10")},
        fill_date=FILL_DATE,
    )

    assert [f.side for f in fills] == ["sell"]
    assert fills[0].quantity == 300


def test_non_executable_actions_produce_no_fill() -> None:
    report = _report(_action(action_type="open", symbol="002185.SZ", executable=False))

    fills = plan_fills(
        report,
        opening_prices={"002185.SZ": Decimal("18.42")},
        fill_date=FILL_DATE,
    )

    assert fills == ()


def test_hold_and_no_action_are_not_trades() -> None:
    report = _report(
        _action(action_type="hold", symbol="002185.SZ"),
        _action(action_type="no_action", symbol="600183.SH"),
    )

    fills = plan_fills(
        report,
        opening_prices={"002185.SZ": Decimal("18.42"), "600183.SH": Decimal("144.10")},
        fill_date=FILL_DATE,
    )

    assert fills == ()


def test_zero_budgeted_quantity_produces_no_fill() -> None:
    report = _report(
        _action(action_type="open", symbol="002185.SZ"),
        budget=[{"symbol": "002185.SZ", "proposed_quantity": 0, "status": "rejected"}],
    )

    fills = plan_fills(
        report,
        opening_prices={"002185.SZ": Decimal("18.42")},
        fill_date=FILL_DATE,
    )

    assert fills == ()


def test_missing_next_open_price_fails_closed() -> None:
    report = _report(_action(action_type="open", symbol="002185.SZ"))

    with pytest.raises(ValueError, match="next open"):
        plan_fills(report, opening_prices={}, fill_date=FILL_DATE)


def test_sell_quantity_is_capped_by_sellable() -> None:
    """The ledger decides what can be sold; a plan may not over-sell."""

    report = _report(
        _action(action_type="exit", symbol="600183.SH", sellable=200),
        budget=[
            {"symbol": "600183.SH", "proposed_quantity": 900, "status": "approved"}
        ],
    )

    fills = plan_fills(
        report,
        opening_prices={"600183.SH": Decimal("144.10")},
        fill_date=FILL_DATE,
    )

    assert fills[0].quantity == 200


def test_identity_is_carried_into_the_fill() -> None:
    report = _report(
        _action(
            action_type="open",
            symbol="002185.SZ",
            role="core_position",
            strategy_id="cycle_allocation",
            horizon="cycle_position",
        )
    )

    fills = plan_fills(
        report,
        opening_prices={"002185.SZ": Decimal("18.42")},
        fill_date=FILL_DATE,
    )

    assert fills[0].role == "core_position"
    assert fills[0].strategy_id == "cycle_allocation"
    assert fills[0].holding_horizon == "cycle_position"
    assert fills[0].candidate_id == "cand-002185.SZ"


def test_quantity_is_rounded_down_to_a_lot() -> None:
    report = _report(
        _action(action_type="open", symbol="002185.SZ"),
        budget=[
            {"symbol": "002185.SZ", "proposed_quantity": 550, "status": "approved"}
        ],
    )

    fills = plan_fills(
        report,
        opening_prices={"002185.SZ": Decimal("18.42")},
        fill_date=FILL_DATE,
    )

    assert fills[0].quantity == 500
    assert fills[0].quantity % 100 == 0


def _fill(**overrides: Any) -> "paper_execute.Fill":
    payload: dict[str, Any] = dict(
        symbol="002185.SZ",
        side="buy",
        quantity=500,
        price=Decimal("18.42"),
        executed_at="2026-09-25T09:30:00+08:00",
        role="trading_position",
        strategy_id="medium_term_swing",
        holding_horizon="swing_position",
        fee=Decimal("5.00"),
        candidate_id="cand-002185.SZ",
    )
    payload.update(overrides)
    return Fill(**payload)


def _ledger(*transactions: dict[str, Any]) -> dict[str, Any]:
    return {
        "account": {
            "account_id": "paper-account-001",
            "starting_cash": "100000",
            "cash_available": "100000",
            "cash_reserved": "0",
            "total_equity": "100000",
            "risk_budget": "2000",
            "used_risk_budget": "0",
            "snapshot_at": "2026-09-24T15:00:00+08:00",
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": list(transactions),
    }


def test_fills_append_to_an_empty_ledger() -> None:
    ledger = paper_execute.append_fills(_ledger(), (_fill(),), fill_date=FILL_DATE)

    assert len(ledger["transactions"]) == 1
    entry = ledger["transactions"][0]
    assert entry["symbol"] == "002185.SZ"
    assert entry["side"] == "buy"
    assert entry["quantity"] == 500
    assert entry["price"] == "18.42"
    # 金额按账本惯例去掉尾随零（与 import_account 的 _money 一致）。
    assert Decimal(entry["fee"]) == Decimal("5.00")
    assert entry["executed_at"].startswith(FILL_DATE)


def test_fills_accumulate_on_top_of_existing_history() -> None:
    existing = {"transaction_id": "old-1", "symbol": "600183.SH", "side": "buy"}
    ledger = paper_execute.append_fills(
        _ledger(existing), (_fill(), _fill(symbol="600183.SH")), fill_date=FILL_DATE
    )

    assert len(ledger["transactions"]) == 3
    assert ledger["transactions"][0]["transaction_id"] == "old-1"


def test_transaction_ids_are_unique_and_deterministic() -> None:
    first = paper_execute.append_fills(_ledger(), (_fill(),), fill_date=FILL_DATE)
    second = paper_execute.append_fills(_ledger(), (_fill(),), fill_date=FILL_DATE)

    ids_first = [t["transaction_id"] for t in first["transactions"]]
    ids_second = [t["transaction_id"] for t in second["transactions"]]

    assert len(set(ids_first)) == 1
    # Same inputs must reproduce the same id — the ledger has to be replayable.
    assert ids_first == ids_second


def test_transaction_carries_the_source_action_identity() -> None:
    ledger = paper_execute.append_fills(_ledger(), (_fill(),), fill_date=FILL_DATE)

    entry = ledger["transactions"][0]
    assert entry["role"] == "trading_position"
    assert entry["strategy_id"] == "medium_term_swing"
    assert entry["holding_horizon"] == "swing_position"
    assert entry["source_action_id"] == "cand-002185.SZ"


def test_mark_to_market_updates_equity_from_prices() -> None:
    """Equity must follow prices, or risk_budget percentages drift silently."""

    ledger = paper_execute.append_fills(
        _ledger(), (_fill(quantity=500, price=Decimal("18.42")),), fill_date=FILL_DATE
    )
    ledger = paper_execute.mark_to_market(
        ledger, prices={"002185.SZ": Decimal("20.00")}, as_of=FILL_DATE
    )

    # cash    = 100000 - (500*18.42 + 5 fee) = 90,785
    # equity  = 90,785 + (500 * 20.00)       = 100,785
    assert Decimal(ledger["account"]["cash_available"]) == Decimal("90785")
    assert Decimal(ledger["account"]["total_equity"]) == Decimal("100785")
