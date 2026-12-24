"""PT-4: writing paper fills back into the account the ledger owns.

What this pins:

- a fill becomes a lot and moves cash by exactly what the fill said, recomputed
  here from the published caliber rather than read out of the module;
- the broker's money and the book's money are reconciled before anything is
  written, and a gap wider than rounding refuses the settlement;
- T+1 is the ledger's to enforce: a lot bought today cannot be sold today;
- a held position without a stated stop is an error, not a zero;
- the real account's rows are counted before and after and come out equal;
- replaying a batch moves no money the second time.

Every expected amount below is recomputed here from ``buy_cost`` /
``sell_proceeds`` -- the same functions the broker used -- and the ledger side is
recomputed from ``price * quantity ± fee`` with the fee rounded on its own.  The
two rounding paths are deliberately allowed to differ by up to a cent per fill,
and the tests assert the size of that gap rather than assuming it away.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
import json
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.execution.broker import FILL_BASIS_CLOSE, Fill, SessionBar, match_orders
from panfeng.execution.orders import PaperAccountState, PaperOrder, PositionState
from panfeng.execution.settlement import (
    PAPER_ACCOUNT_ID,
    PAPER_RECONCILIATION_SOURCE,
    SettlementError,
    account_row_counts,
    apply_settlement,
    ensure_paper_account,
    fill_to_transaction,
    settle_fills,
    settle_into_store,
)
from panfeng.portfolio.account import (
    ImportedAccountSnapshot,
    PortfolioRepository,
    import_account_snapshot,
)
from panfeng.portfolio.budget import BudgetPolicy, buy_cost, buy_fee, sell_proceeds
from panfeng.portfolio.ledger import LotLedger
from panfeng.storage.duckdb_store import DuckDBStore

CENT = Decimal("0.01")
BEIJING = ZoneInfo("Asia/Shanghai")

PAPER = PAPER_ACCOUNT_ID
REAL = "real-ths-account-001"
SYMBOL = "000426.SZ"

BUY_DATE = "2026-10-19"
HOLD_DATE = "2026-10-20"
SELL_DATE = "2026-10-21"

BUY_CLOSE = Decimal("10.30")
SELL_CLOSE = Decimal("10.80")
QUANTITY = 500

#: the stop distance the account took the position with: 10.30 entry, 9.50 out
STOP = Decimal("0.80")

STARTING_CASH = Decimal("100000")
RISK_BUDGET = Decimal("2000")


def _at(trade_date: str) -> datetime:
    """15:30 Beijing on a session: after the 14:57 close-auction fill."""

    return datetime.fromisoformat(f"{trade_date}T15:30:00").replace(tzinfo=BEIJING)


BOOTSTRAP_AT = _at("2026-10-16")
BUY_SNAPSHOT_AT = _at(BUY_DATE)
HOLD_SNAPSHOT_AT = _at(HOLD_DATE)
SELL_SNAPSHOT_AT = _at(SELL_DATE)


def _calendar() -> TradingCalendar:
    """Real A-share sessions; 2026-10-19..21 are consecutive trading days."""

    return TradingCalendar(
        {
            "2026-10-16": ("close",),
            BUY_DATE: ("preopen", "intraday", "close"),
            HOLD_DATE: ("preopen", "intraday", "close"),
            SELL_DATE: ("preopen", "intraday", "close"),
        }
    )


def _policy() -> BudgetPolicy:
    """The paper caliber as bound on the account (configs/automation.local.yaml)."""

    return BudgetPolicy(
        symbol_cap=Decimal("20000"),
        strategy_cap=Decimal("40000"),
        sector_cap=Decimal("40000"),
        correlation_cap=Decimal("20000"),
        hard_risk_cash_reserve=Decimal("10000"),
        buy_fee_rate=Decimal("0.00026"),
        buy_fee_minimum=Decimal("5"),
        sell_fee_rate=Decimal("0.0005"),
        slippage_rate=Decimal("0.001"),
    )


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _order(
    *,
    side: str = "buy",
    intent: str = "open",
    quantity: int = QUANTITY,
    trade_date: str = BUY_DATE,
    close: Decimal = BUY_CLOSE,
) -> PaperOrder:
    return PaperOrder(
        order_id=f"po-{side}-{SYMBOL}-{trade_date}",
        account_id=PAPER,
        symbol=SYMBOL,
        side=side,
        intent=intent,
        quantity=quantity,
        trade_date=trade_date,
        session="intraday",
        created_at=f"{trade_date}T14:35:00+08:00",
        report_id=f"{trade_date}-intraday-demo",
        limit_low=Decimal("10.00") if side == "buy" else close - Decimal("0.50"),
        limit_high=close + Decimal("0.50"),
        reference_price=close,
        invalidation=None if side == "sell" else close - STOP,
        candidate_id=f"{SYMBOL}:{trade_date}:demo",
        role="trading",
        strategy_id="ma5_pullback",
    )


def _bar(*, trade_date: str, close: Decimal) -> SessionBar:
    return SessionBar(
        symbol=SYMBOL,
        trade_date=trade_date,
        open=close - Decimal("0.20"),
        high=close + Decimal("0.30"),
        low=close - Decimal("0.40"),
        close=close,
        prev_close=close - Decimal("0.10"),
    )


def _match(
    order: PaperOrder,
    *,
    close: Decimal,
    positions: tuple[PositionState, ...] = (),
) -> Fill:
    account = PaperAccountState(
        account_id=PAPER,
        cash_available=STARTING_CASH,
        cash_reserved=Decimal("10000"),
        risk_budget=RISK_BUDGET,
        used_risk_budget=Decimal("0"),
        max_positions=3,
        positions={item.symbol: item for item in positions},
    )
    batch = match_orders(
        (order,),
        account=account,
        policy=_policy(),
        bars={SYMBOL: _bar(trade_date=order.trade_date, close=close)},
        trade_date=order.trade_date,
        fill_basis=FILL_BASIS_CLOSE,
    )
    assert not batch.rejections, batch.rejections
    return batch.fills[0]


def _buy_fill(**kwargs: Any) -> Fill:
    return _match(
        _order(side="buy", intent="open", **kwargs),
        close=kwargs.get("close", BUY_CLOSE),
    )


def _sell_fill(**kwargs: Any) -> Fill:
    close = kwargs.get("close", SELL_CLOSE)
    return _match(
        _order(side="sell", intent="exit", **kwargs),
        close=close,
        positions=(
            PositionState(
                symbol=SYMBOL,
                total_quantity=QUANTITY,
                sellable_quantity=QUANTITY,
                locked_quantity=0,
            ),
        ),
    )


def _account_payload(
    *,
    account_id: str,
    starting_cash: str,
    cash_available: str,
    snapshot_at: str,
    transactions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "account": {
            "account_id": account_id,
            "starting_cash": starting_cash,
            "cash_available": cash_available,
            "cash_reserved": "10000",
            "total_equity": cash_available,
            "risk_budget": "2000",
            "used_risk_budget": "0",
            "snapshot_at": snapshot_at,
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": transactions or [],
    }


def _bootstrap(
    store: DuckDBStore,
    *,
    account_id: str = PAPER,
    starting_cash: str = "100000",
    transactions: list[dict[str, Any]] | None = None,
) -> None:
    spent = sum(
        (Decimal(item["price"]) * int(item["quantity"]) for item in transactions or []),
        Decimal("0"),
    )
    cash_available = str(Decimal(starting_cash) - spent)
    payload = _account_payload(
        account_id=account_id,
        starting_cash=starting_cash,
        cash_available=cash_available,
        snapshot_at=BOOTSTRAP_AT.isoformat(),
        transactions=transactions,
    )
    PortfolioRepository(store).save(
        import_account_snapshot(payload, calendar=_calendar())
    )


def _bootstrap_real_account(store: DuckDBStore) -> None:
    _bootstrap(
        store,
        account_id=REAL,
        starting_cash="20000",
        transactions=[
            {
                "transaction_id": "tx-real-0001",
                "symbol": "600000.SH",
                "side": "buy",
                "quantity": 500,
                "price": "10",
                "executed_at": "2026-10-16T10:00:00+08:00",
                "role": "core",
                "strategy_id": "trend_core",
                "reconciliation_source": "broker_import",
                "holding_horizon": "cycle_position",
                "source_action_id": "action:core-open",
            }
        ],
    )


def _reference_buy_cash(fill: Fill) -> Decimal:
    """What the broker says the fill cost, recomputed from the published formula."""

    return -_cents(buy_cost(fill.quantity, fill.market_price, _policy()))


def _reference_sell_cash(fill: Fill) -> Decimal:
    return _cents(sell_proceeds(fill.quantity, fill.market_price, _policy()))


def _reference_ledger_cash(fill: Fill) -> Decimal:
    """What the book books: turnover at the modelled price, fee rounded alone."""

    turnover = fill.price * fill.quantity
    if fill.side == "buy":
        return -(turnover + _cents(fill.fee))
    return turnover - _cents(fill.fee)


# --------------------------------------------------------------------------
# the fill -> transaction projection
# --------------------------------------------------------------------------


def test_a_fill_becomes_a_ledger_transaction_carrying_the_order_as_its_source():
    fill = _buy_fill()

    transaction = fill_to_transaction(fill)

    assert transaction.transaction_id == fill.fill_id
    assert transaction.account_id == PAPER
    assert transaction.side == "buy"
    assert transaction.quantity == QUANTITY
    assert transaction.price == fill.price
    assert transaction.fee == fill.fee
    assert transaction.source_action_id == fill.order_id
    assert transaction.reconciliation_source == PAPER_RECONCILIATION_SOURCE


def test_a_non_fill_is_not_projected():
    with pytest.raises(SettlementError, match="must be a Fill"):
        fill_to_transaction({"fill_id": "nope"})  # type: ignore[arg-type]


def test_a_history_of_something_other_than_transactions_is_refused():
    account = import_account_snapshot(
        _account_payload(
            account_id=PAPER,
            starting_cash="100000",
            cash_available="100000",
            snapshot_at=BOOTSTRAP_AT.isoformat(),
        ),
        calendar=_calendar(),
    ).account

    with pytest.raises(SettlementError, match="PortfolioTransaction objects"):
        settle_fills(
            account=account,
            existing_transactions=({"transaction_id": "nope"},),  # type: ignore[arg-type]
            fills=(),
            calendar=_calendar(),
            prices={},
            risk_per_share={},
            snapshot_at=BUY_SNAPSHOT_AT,
        )


def test_a_buy_claims_the_order_that_opened_its_lot():
    transaction = fill_to_transaction(_buy_fill())

    assert transaction.source_action_id == _buy_fill().order_id


def test_a_sell_does_not_claim_to_have_opened_the_lot_it_sells():
    """The ledger reads ``source_action_id`` as the action that *opened* a lot.

    Stamping a sell with the id of the order that placed it would make it match
    no lot at all, and the book would refuse every exit for the wrong reason.
    """

    transaction = fill_to_transaction(_sell_fill(trade_date=SELL_DATE))

    assert transaction.source_action_id is None


def test_an_exit_consumes_the_lot_a_different_order_opened(tmp_path):
    """The bug this pins: with the sell's own order id on it, this raised."""

    buy = _buy_fill()
    sell = _sell_fill(trade_date=SELL_DATE)

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        settle_into_store(
            store,
            account_id=PAPER,
            fills=(buy,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        settle_into_store(
            store,
            account_id=PAPER,
            fills=(sell,),
            calendar=_calendar(),
            prices={},
            risk_per_share={},
            snapshot_at=SELL_SNAPSHOT_AT,
        )
        restored = PortfolioRepository(store).load(PAPER, calendar=_calendar())

    assert restored.portfolio.positions == ()
    assert len(restored.portfolio.consumptions) == 1
    assert restored.portfolio.consumptions[0].lot_id == f"{buy.fill_id}:lot"


# --------------------------------------------------------------------------
# account scoping
# --------------------------------------------------------------------------


def test_only_a_paper_account_may_be_settled():
    assert ensure_paper_account(PAPER) == PAPER

    with pytest.raises(SettlementError, match="non-paper account"):
        ensure_paper_account(REAL)


def test_an_empty_account_id_is_refused():
    with pytest.raises(SettlementError, match="non-empty string"):
        ensure_paper_account("   ")


def test_a_fill_belonging_to_another_account_is_refused(tmp_path):
    fill = replace(_buy_fill(), account_id=REAL)

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        with pytest.raises(SettlementError, match="belongs to"):
            settle_into_store(
                store,
                account_id=PAPER,
                fills=(fill,),
                calendar=_calendar(),
                prices={SYMBOL: BUY_CLOSE},
                risk_per_share={SYMBOL: STOP},
                snapshot_at=BUY_SNAPSHOT_AT,
            )


# --------------------------------------------------------------------------
# money
# --------------------------------------------------------------------------


def test_a_buy_fill_spends_exactly_what_the_broker_said(tmp_path):
    fill = _buy_fill()
    expected = STARTING_CASH + _reference_buy_cash(fill)

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        receipt = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )

    assert receipt.cash_available == expected
    assert abs(receipt.cash_drift) <= CENT
    assert receipt.cash_drift == _reference_ledger_cash(fill) - _reference_buy_cash(
        fill
    )


def test_the_cash_gap_stays_inside_a_cent_per_fill(tmp_path):
    """A price whose turnover is not a whole number of cents.

    10.37 x 500 x 1.001 = 5190.185, so the two rounding paths genuinely part
    company: the broker rounds 5195.185 once, the book rounds the 5.00 minimum
    commission on its own and adds 5190.185 unrounded.  The gap is real, and it
    has to stay under one cent -- otherwise the simulation books one amount and
    the account holds another.
    """

    fill = _buy_fill(close=Decimal("10.37"))
    drift = _reference_ledger_cash(fill) - _reference_buy_cash(fill)

    assert drift != 0, "fixture no longer exercises the rounding gap"
    assert abs(drift) < CENT

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        receipt = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: Decimal("10.37")},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )

    assert receipt.cash_drift == drift


def test_a_fill_whose_money_does_not_reconcile_is_refused(tmp_path):
    fill = replace(_buy_fill(), cash_impact=_buy_fill().cash_impact + Decimal("1.00"))

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        with pytest.raises(SettlementError, match="does not reconcile"):
            settle_into_store(
                store,
                account_id=PAPER,
                fills=(fill,),
                calendar=_calendar(),
                prices={SYMBOL: BUY_CLOSE},
                risk_per_share={SYMBOL: STOP},
                snapshot_at=BUY_SNAPSHOT_AT,
            )


def test_a_refused_settlement_leaves_no_rows_behind(tmp_path):
    fill = replace(_buy_fill(), cash_impact=_buy_fill().cash_impact + Decimal("1.00"))

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        before = account_row_counts(store.connection)
        with pytest.raises(SettlementError):
            settle_into_store(
                store,
                account_id=PAPER,
                fills=(fill,),
                calendar=_calendar(),
                prices={SYMBOL: BUY_CLOSE},
                risk_per_share={SYMBOL: STOP},
                snapshot_at=BUY_SNAPSHOT_AT,
            )
        assert account_row_counts(store.connection) == before


# --------------------------------------------------------------------------
# lots and T+1
# --------------------------------------------------------------------------


def test_a_buy_fill_opens_a_lot_that_is_locked_until_the_next_session(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        restored = PortfolioRepository(store).load(PAPER, calendar=_calendar())

    position = restored.portfolio.position(SYMBOL)
    assert position is not None
    assert position.total_quantity == QUANTITY
    assert position.sellable_quantity == 0
    assert position.locked_quantity == QUANTITY
    # The lot keeps the modelled fill price at full precision; the position's
    # cost basis is that same price rounded for display.  Both are asserted
    # because a cost basis that drifted from the lot would be a second, quieter
    # bookkeeping of the same trade.
    assert position.lots[0].price == fill.price
    assert position.cost_basis == _cents(fill.price)
    assert restored.portfolio.consumptions == ()


def test_the_lot_is_sellable_from_the_next_session(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=HOLD_SNAPSHOT_AT,
        )
        restored = PortfolioRepository(store).load(PAPER, calendar=_calendar())

    position = restored.portfolio.position(SYMBOL)
    assert position is not None
    assert position.sellable_quantity == QUANTITY


# --------------------------------------------------------------------------
# the full round trip
# --------------------------------------------------------------------------


def test_a_full_round_trip_leaves_cash_and_positions_reconciled(tmp_path):
    buy = _buy_fill()
    sell = _sell_fill(trade_date=SELL_DATE, close=SELL_CLOSE)
    expected = STARTING_CASH + _reference_buy_cash(buy) + _reference_sell_cash(sell)

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        settle_into_store(
            store,
            account_id=PAPER,
            fills=(buy,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        receipt = settle_into_store(
            store,
            account_id=PAPER,
            fills=(sell,),
            calendar=_calendar(),
            prices={},
            risk_per_share={},
            snapshot_at=SELL_SNAPSHOT_AT,
        )
        restored = PortfolioRepository(store).load(PAPER, calendar=_calendar())

    assert receipt.cash_available == expected
    assert restored.account.cash_available == expected
    # A closed position is a position that is gone, not one holding zero shares.
    assert restored.portfolio.positions == ()
    assert receipt.open_positions == 0
    assert receipt.settled_account["position_lots"] == 0
    assert receipt.settled_account["lot_consumptions"] == 1
    assert len(restored.portfolio.consumptions) == 1
    assert restored.portfolio.consumptions[0].quantity == QUANTITY


def test_the_round_trip_cash_is_reproduced_by_a_bare_ledger(tmp_path):
    """The same two fills replayed through a bare ledger land on the same cash.

    Independent of the repository and the receipt: if the two paths diverge, the
    settlement is not describing what the book would have done on its own.
    """

    buy = _buy_fill()
    sell = _sell_fill(trade_date=SELL_DATE, close=SELL_CLOSE)

    ledger = LotLedger(starting_cash=STARTING_CASH, calendar=_calendar())
    for fill in (buy, sell):
        ledger.record(fill_to_transaction(fill))
    bare = ledger.snapshot_at(SELL_SNAPSHOT_AT)

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        settle_into_store(
            store,
            account_id=PAPER,
            fills=(buy, sell),
            calendar=_calendar(),
            prices={},
            risk_per_share={},
            snapshot_at=SELL_SNAPSHOT_AT,
        )
        restored = PortfolioRepository(store).load(PAPER, calendar=_calendar())

    assert restored.account.cash_available == bare.cash_balance
    assert restored.portfolio.positions == bare.positions


# --------------------------------------------------------------------------
# risk budget
# --------------------------------------------------------------------------


def test_used_risk_budget_comes_from_the_stated_stop(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        receipt = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )

    assert receipt.used_risk_budget == Decimal(QUANTITY) * STOP
    assert receipt.used_risk_budget <= RISK_BUDGET


def test_a_held_symbol_without_a_stated_stop_is_an_error(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        with pytest.raises(SettlementError, match="risk-per-share"):
            settle_into_store(
                store,
                account_id=PAPER,
                fills=(fill,),
                calendar=_calendar(),
                prices={SYMBOL: BUY_CLOSE},
                risk_per_share={},
                snapshot_at=BUY_SNAPSHOT_AT,
            )


def test_a_held_symbol_without_a_mark_price_is_an_error(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        with pytest.raises(SettlementError, match="mark-to-market price"):
            settle_into_store(
                store,
                account_id=PAPER,
                fills=(fill,),
                calendar=_calendar(),
                prices={},
                risk_per_share={SYMBOL: STOP},
                snapshot_at=BUY_SNAPSHOT_AT,
            )


def test_risk_is_released_when_the_position_is_closed(tmp_path):
    buy = _buy_fill()
    sell = _sell_fill(trade_date=SELL_DATE, close=SELL_CLOSE)

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        settle_into_store(
            store,
            account_id=PAPER,
            fills=(buy,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        receipt = settle_into_store(
            store,
            account_id=PAPER,
            fills=(sell,),
            calendar=_calendar(),
            prices={},
            risk_per_share={},
            snapshot_at=SELL_SNAPSHOT_AT,
        )

    assert receipt.used_risk_budget == Decimal("0")


# --------------------------------------------------------------------------
# ordering
# --------------------------------------------------------------------------


def test_a_fill_dated_after_the_snapshot_is_refused(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        with pytest.raises(SettlementError, match="after the account snapshot"):
            settle_into_store(
                store,
                account_id=PAPER,
                fills=(fill,),
                calendar=_calendar(),
                prices={SYMBOL: BUY_CLOSE},
                risk_per_share={SYMBOL: STOP},
                snapshot_at=BUY_SNAPSHOT_AT.replace(hour=9, minute=0),
            )


def test_a_snapshot_may_not_move_backwards(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        with pytest.raises(SettlementError, match="older than"):
            settle_into_store(
                store,
                account_id=PAPER,
                fills=(fill,),
                calendar=_calendar(),
                prices={SYMBOL: BUY_CLOSE},
                risk_per_share={SYMBOL: STOP},
                snapshot_at=BUY_SNAPSHOT_AT.replace(hour=9, minute=0),
            )


def test_the_same_fill_twice_in_one_batch_is_refused(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        with pytest.raises(SettlementError, match="appears twice"):
            settle_into_store(
                store,
                account_id=PAPER,
                fills=(fill, fill),
                calendar=_calendar(),
                prices={SYMBOL: BUY_CLOSE},
                risk_per_share={SYMBOL: STOP},
                snapshot_at=BUY_SNAPSHOT_AT,
            )


# --------------------------------------------------------------------------
# idempotency
# --------------------------------------------------------------------------


def test_replaying_a_batch_moves_no_money_the_second_time(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        first = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        second = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        restored = PortfolioRepository(store).load(PAPER, calendar=_calendar())

    assert first.new_transactions == 1
    assert second.new_transactions == 0
    assert second.cash_available == first.cash_available
    assert second.settled_account["portfolio_transactions"] == 1
    position = restored.portfolio.position(SYMBOL)
    assert position is not None
    assert position.total_quantity == QUANTITY


# --------------------------------------------------------------------------
# the real account
# --------------------------------------------------------------------------


def test_settling_paper_leaves_the_real_account_byte_identical(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        _bootstrap_real_account(store)
        repository = PortfolioRepository(store)
        before_digest = repository.digest(REAL)
        before_rows = repository.row_counts(REAL)

        receipt = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )

        assert repository.digest(REAL) == before_digest
        assert repository.row_counts(REAL) == before_rows

    assert receipt.untouched_accounts[REAL] == before_rows


def test_the_receipt_evidences_every_account_it_did_not_touch(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        _bootstrap_real_account(store)
        receipt = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )

    assert set(receipt.untouched_accounts) == {REAL}
    assert PAPER not in receipt.untouched_accounts
    assert receipt.settled_account["portfolio_transactions"] == 1


def test_a_write_that_reaches_the_real_account_is_refused(tmp_path, monkeypatch):
    """The guard, not just the outcome.

    Everything else here checks that the real account happened to be untouched.
    This one makes a write that *does* reach it, so that the check which refuses
    such a write is itself under test -- a guard nobody has seen fire is a guard
    nobody can trust.
    """

    fill = _buy_fill()
    original = PortfolioRepository.save

    def sabotage(self: PortfolioRepository, imported: ImportedAccountSnapshot) -> None:
        original(self, imported)
        self.store.connection.execute(
            "DELETE FROM position_lots WHERE account_id = ?", [REAL]
        )

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        _bootstrap_real_account(store)
        monkeypatch.setattr(PortfolioRepository, "save", sabotage)

        with pytest.raises(SettlementError, match="perturbed a non-paper account"):
            settle_into_store(
                store,
                account_id=PAPER,
                fills=(fill,),
                calendar=_calendar(),
                prices={SYMBOL: BUY_CLOSE},
                risk_per_share={SYMBOL: STOP},
                snapshot_at=BUY_SNAPSHOT_AT,
            )


def test_settling_a_real_account_is_refused_before_anything_is_written(tmp_path):
    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        _bootstrap_real_account(store)
        before = account_row_counts(store.connection)

        with pytest.raises(SettlementError, match="non-paper account"):
            settle_into_store(
                store,
                account_id=REAL,
                fills=(),
                calendar=_calendar(),
                prices={},
                risk_per_share={},
                snapshot_at=BUY_SNAPSHOT_AT,
            )

        assert account_row_counts(store.connection) == before


def test_the_allowlist_is_checked_before_the_store_is_read(tmp_path):
    """Refuse at the door, not one layer in.

    A read-only store cannot even build a repository, so this raises for one
    reason or the other and the reason says which check ran first: a
    ``SettlementError`` here is the allowlist, a ``ValueError`` is the repository
    having been constructed.  Letting the id through to the inner layer would
    still refuse, but only after the real account had been read.
    """

    path = tmp_path / "portfolio.duckdb"
    with DuckDBStore(path) as store:
        _bootstrap(store)
        _bootstrap_real_account(store)

    with DuckDBStore(path, read_only=True) as store:
        with pytest.raises(SettlementError, match="non-paper account"):
            settle_into_store(
                store,
                account_id=REAL,
                fills=(),
                calendar=_calendar(),
                prices={},
                risk_per_share={},
                snapshot_at=BUY_SNAPSHOT_AT,
            )


def test_a_read_only_store_is_refused(tmp_path):
    path = tmp_path / "portfolio.duckdb"
    with DuckDBStore(path) as store:
        _bootstrap(store)

    with DuckDBStore(path, read_only=True) as store:
        with pytest.raises(SettlementError, match="writable store"):
            apply_settlement(
                store,
                settle_fills(
                    account=import_account_snapshot(
                        _account_payload(
                            account_id=PAPER,
                            starting_cash="100000",
                            cash_available="100000",
                            snapshot_at=BOOTSTRAP_AT.isoformat(),
                        ),
                        calendar=_calendar(),
                    ).account,
                    existing_transactions=(),
                    fills=(),
                    calendar=_calendar(),
                    prices={},
                    risk_per_share={},
                    snapshot_at=BUY_SNAPSHOT_AT,
                ),
            )


# --------------------------------------------------------------------------
# the receipt
# --------------------------------------------------------------------------


def test_the_receipt_survives_json(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        _bootstrap_real_account(store)
        receipt = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )

    payload = json.loads(json.dumps(receipt.to_dict(), ensure_ascii=False))
    assert payload["account_id"] == PAPER
    assert payload["new_transactions"] == 1
    assert payload["cash_available"] == str(receipt.cash_available)
    assert payload["untouched_accounts"][REAL]["position_lots"] == 1


def test_the_version_advances_once_per_restatement(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        first = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        second = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: Decimal("10.40")},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT.replace(hour=16),
        )

    assert first.version == 2
    assert second.version == 3
    # Same money, re-marked: restating is not trading.
    assert second.cash_available == first.cash_available
    assert second.total_equity != first.total_equity


def test_total_equity_is_cash_plus_the_marked_positions(tmp_path):
    fill = _buy_fill()

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        receipt = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )

    assert (
        receipt.total_equity == receipt.cash_available + Decimal(QUANTITY) * BUY_CLOSE
    )


def test_the_fee_the_book_books_is_the_fee_the_broker_charged(tmp_path):
    """The caliber is one function, not two: budget, broker and book agree."""

    fill = _buy_fill()

    assert fill.fee == _cents(buy_fee(BUY_CLOSE * QUANTITY, _policy()))
    assert fill.cash_impact == -_cents(buy_cost(QUANTITY, BUY_CLOSE, _policy()))

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        restored = PortfolioRepository(store).load(PAPER, calendar=_calendar())

    assert restored.portfolio.transactions[0].fee == fill.fee


def test_settlement_restates_two_tier_caps_and_rolls_peak_equity(tmp_path):
    """2026-12-24 风险口径：结算按最新权益重定 1%/3% 预算，峰值权益只升不降。"""
    from decimal import ROUND_HALF_UP as _ROUND
    from decimal import Decimal as _Decimal

    fill = _buy_fill()
    quantum = _Decimal("0.000001")

    def caps(equity: _Decimal) -> tuple[_Decimal, _Decimal]:
        return (
            (equity * _Decimal("0.01")).quantize(quantum, rounding=_ROUND),
            (equity * _Decimal("0.03")).quantize(quantum, rounding=_ROUND),
        )

    with DuckDBStore(tmp_path / "portfolio.duckdb") as store:
        _bootstrap(store)
        # 首日：按 10.30 入账后按同价重述（权益 99989.85 < 起算峰值 100000）
        first = settle_into_store(
            store,
            account_id=PAPER,
            fills=(fill,),
            calendar=_calendar(),
            prices={SYMBOL: BUY_CLOSE},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=BUY_SNAPSHOT_AT,
        )
        first_account = (
            PortfolioRepository(store).load(PAPER, calendar=_calendar()).account
        )
        # 次日：价格涨到 10.80 → 权益创新高，峰值上移
        second = settle_into_store(
            store,
            account_id=PAPER,
            fills=(),
            calendar=_calendar(),
            prices={SYMBOL: Decimal("10.80")},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=HOLD_SNAPSHOT_AT,
        )
        second_account = (
            PortfolioRepository(store).load(PAPER, calendar=_calendar()).account
        )
        # 第三日：价格跌到 9.00 → 权益缩小，峰值停在第二日高点不动
        third = settle_into_store(
            store,
            account_id=PAPER,
            fills=(),
            calendar=_calendar(),
            prices={SYMBOL: Decimal("9.00")},
            risk_per_share={SYMBOL: STOP},
            snapshot_at=SELL_SNAPSHOT_AT,
        )
        third_account = (
            PortfolioRepository(store).load(PAPER, calendar=_calendar()).account
        )

    # 首日未创新高：峰值保持起算值，两层预算按当日权益派生。
    assert first.total_equity < Decimal("100000")
    assert first_account.peak_equity == Decimal("100000")
    assert first_account.risk_budget == caps(first.total_equity)[0]
    assert first_account.total_risk_budget == caps(first.total_equity)[1]

    # 第二日创新高：峰值上移到新权益，预算按新权益重定。
    assert second.total_equity > Decimal("100000")
    assert second_account.peak_equity == second.total_equity
    assert second_account.risk_budget == caps(second.total_equity)[0]
    assert second_account.total_risk_budget == caps(second.total_equity)[1]

    # 第三日回撤：预算随权益缩小，但峰值不回落。
    assert third.total_equity < second.total_equity
    assert third_account.peak_equity == second_account.peak_equity
    assert third_account.peak_equity > third_account.total_equity
    assert third_account.risk_budget == caps(third.total_equity)[0]
    assert third_account.total_risk_budget == caps(third.total_equity)[1]
