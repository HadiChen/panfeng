"""PT-5: the paper execution round, end to end on a real DuckDB store.

The round is where the four layers meet, so the tests run the whole chain on
a tmp store: frozen reports -> orders -> matching against bars read from
``daily_bars`` -> settlement -> P&L replay -> reconciliation.  Money
expectations are recomputed here from the published caliber.  The timing
rules are pinned too: yesterday's close decisions fill at today's *open*,
today's preopen decisions fill at today's *close* only off a bar ingested
after 15:05, and a same-day close report is never consumed by its own day's
round.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
import hashlib
import json
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.execution.round import PaperRoundError, run_paper_round
from panfeng.execution.settlement import SettlementError
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy, buy_cost
from panfeng.storage.duckdb_store import DuckDBStore

BEIJING = ZoneInfo("Asia/Shanghai")
CENT = Decimal("0.01")
PAPER = "paper-account-001"
SYMBOL = "000426.SZ"
PREV_DAY = "2026-10-19"
DAY = "2026-10-20"
OPEN_PRICE = Decimal("10.30")
CLOSE_PRICE = Decimal("10.80")


def _policy() -> BudgetPolicy:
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


def _calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            PREV_DAY: ("preopen", "intraday", "close"),
            DAY: ("preopen", "intraday", "close"),
        }
    )


def _bootstrap(
    store: DuckDBStore,
    *,
    snapshot_at: str = "2026-10-19T15:30:00+08:00",
    risk_budget: str = "2000",
) -> None:
    payload = {
        "account": {
            "account_id": PAPER,
            "starting_cash": "100000",
            "cash_available": "100000",
            "cash_reserved": "10000",
            "total_equity": "100000",
            "risk_budget": risk_budget,
            "used_risk_budget": "0",
            "snapshot_at": snapshot_at,
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [],
    }
    PortfolioRepository(store).save(
        import_account_snapshot(payload, calendar=_calendar())
    )


def _insert_bars(
    store: DuckDBStore,
    *,
    trade_date: str,
    open_: str,
    close: str,
    ingested_at: str,
    adjust: str = "forward",
    symbol: str = SYMBOL,
    source: str = "hithink",
) -> None:
    store.connection.execute(
        """
        INSERT INTO daily_bars (thscode, trade_date, open, high, low, close,
                                volume, turnover, source, adjust, timestamp,
                                ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, 1, 1, ?, ?, 0, ?)
        """,
        [
            symbol,
            date.fromisoformat(trade_date),
            float(open_),
            float(close),
            float(close),
            float(close),
            source,
            adjust,
            datetime.fromisoformat(ingested_at),
        ],
    )


def _budget(symbol: str, quantity: int = 500) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "status": "proposed",
        "proposed_quantity": quantity,
        "reason_codes": [],
    }


def _candidate(symbol: str, report_id: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "candidate_id": f"{symbol}:{report_id}:demo",
        "role": "trading",
        "strategy_id": "ma5_pullback_right_side",
    }


def _plan(
    symbol: str = SYMBOL, *, size: int = 500, invalidation: float = 9.5
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "plan": {
            "action_type": "open",
            "order_side": "buy",
            "executable": True,
            "size": size,
            "entry_band": [10.0, 10.5],
            "invalidation": invalidation,
            "trigger_price": 10.2,
            "sellable_quantity": 0,
            "reason_codes": [],
        },
    }


def _report(report_id: str, *plans: dict[str, Any]) -> dict[str, Any]:
    symbols = [plan["symbol"] for plan in plans]
    return {
        "report_id": report_id,
        "execution_plans": list(plans),
        "strategy_candidates": [_candidate(symbol, report_id) for symbol in symbols],
        "account_constraints": {
            "budget_decisions": [_budget(symbol) for symbol in symbols],
            "cash_available": "100000",
            "cash_reserved": "10000",
            "risk_budget": "2000",
            "positions": [],
        },
    }


def test_a_pending_execution_plan_is_fillable_but_other_blocks_are_not() -> None:
    """Decision reports say ``execution_plan_pending``; this layer executes it.

    The decision layer approves a buy ("proposed" budget) but marks the plan
    non-executable with ``execution_plan_pending`` until it is actually placed.
    Placing it is this layer's job, so a plan pending only on that reason must
    fill; a plan carrying any other blocking reason stays refused.
    """
    from panfeng.execution.orders import PaperAccountState, build_paper_orders

    def pending_plan(*, reasons: tuple[str, ...]) -> dict[str, Any]:
        return {
            "symbol": SYMBOL,
            "plan": {
                "action_type": "open",
                "order_side": "buy",
                "executable": False,
                "size": 500,
                "entry_band": [10.0, 10.5],
                "invalidation": 9.5,
                "trigger_price": 10.2,
                "sellable_quantity": 0,
                "reason_codes": list(reasons),
            },
        }

    state = PaperAccountState(
        account_id=PAPER,
        cash_available=Decimal("100000"),
        cash_reserved=Decimal("10000"),
        risk_budget=Decimal("2000"),
        used_risk_budget=Decimal("0"),
        max_positions=8,
    )
    created_at = "2026-10-19T15:30:00+08:00"

    fillable = _report(
        f"{PREV_DAY}-close-pending", pending_plan(reasons=("execution_plan_pending",))
    )
    batch = build_paper_orders(
        fillable,
        account=state,
        policy=_policy(),
        trade_date=PREV_DAY,
        session="close",
        created_at=created_at,
    )
    assert len(batch.orders) == 1
    assert batch.orders[0].symbol == SYMBOL
    assert batch.orders[0].quantity == 500

    blocked = _report(
        f"{PREV_DAY}-close-blocked",
        pending_plan(reasons=("execution_plan_pending", "non_positive_size")),
    )
    refused = build_paper_orders(
        blocked,
        account=state,
        policy=_policy(),
        trade_date=PREV_DAY,
        session="close",
        created_at=created_at,
    )
    assert not refused.orders
    assert [item.reason_code for item in refused.rejections] == ["plan_not_executable"]


def _reference_buy_cash(quantity: int, price: Decimal) -> Decimal:
    """The published formula, recomputed independently of the module."""
    return -(buy_cost(quantity, price, _policy())).quantize(
        CENT, rounding=ROUND_HALF_UP
    )


def test_yesterdays_close_decision_fills_at_todays_open(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        fills = result.fills
        assert len(fills) == 1
        fill = fills[0]
        assert fill.fill_basis == "next_open"
        assert fill.session == "close"
        assert fill.market_price == OPEN_PRICE
        assert fill.cash_impact == _reference_buy_cash(500, OPEN_PRICE)
        assert result.receipt.new_transactions == 1
        assert result.reconciliation.consistent
        assert result.reconciliation.counts["executed"] == 1
        assert result.reconciliation.counts["violations"] == 0
        # The P&L replay sees exactly one open position and no closed trades.
        assert result.pnl is not None
        assert len(result.pnl.open_positions) == 1
        assert result.pnl.realized_pnl == Decimal("0.00")
        # Cash moved by what the fill said, and nothing else.
        account = PortfolioRepository(store).load(PAPER, calendar=_calendar()).account
        assert account.cash_available == Decimal("100000") + fill.cash_impact
        # The risk the position consumes is stated by its plan: modelled fill
        # price 10.30 * 1.001 = 10.31030, invalidation 9.5 -> 0.81030/share.
        assert account.used_risk_budget == Decimal("0.81030") * Decimal(500)


def test_todays_preopen_decision_fills_at_todays_close_off_a_fresh_bar(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            # Inside the plan's entry band [10.0, 10.5]: the band is "do not
            # chase", so the close has to be under its top for a fill.
            close="10.40",
            ingested_at="2026-10-20T17:31:00",
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x", _plan())},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        fills = result.fills
        assert len(fills) == 1
        assert fills[0].fill_basis == "close"
        assert fills[0].market_price == Decimal("10.40")
        assert fills[0].cash_impact == _reference_buy_cash(500, Decimal("10.40"))
        assert result.reconciliation.consistent


def test_a_stale_bar_refuses_the_close_fill_instead_of_using_it(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T12:00:00",
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x", _plan())},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert result.fills == []
        assert any(
            item["reason_code"] == "session_bar_missing"
            for item in result.reconciliation.refused
        )
        assert result.reconciliation.consistent
        # The stale bar is named, not swallowed.
        assert any("15:05" in warning for warning in result.warnings)


def test_an_account_state_mismatch_blocks_the_report(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        # The report believes the account holds 90k; the ledger says 100k.
        stale = _report(f"{DAY}-preopen-x", _plan())
        stale["account_constraints"]["cash_available"] = "90000"
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": stale},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(result.state_mismatches) == 1
        assert result.order_batches == ()
        assert result.fills == []
        assert result.receipt is None
        assert result.pnl is None


def test_a_same_day_close_report_is_left_for_tomorrow(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={
                "preopen": _report(f"{DAY}-preopen-x"),
                # Executable plans that must NOT be consumed today.
                "close": _report(f"{DAY}-close-x", _plan()),
            },
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert result.fills == []
        assert result.reconciliation.counts["plans_actionable"] == 0
        assert result.reconciliation.consistent


def test_a_held_position_without_any_stated_stop_refuses_the_round(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        # Day 1: buy at the open via yesterday's close decision.
        first = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(first.fills) == 1
        # Day 2: the position is held, has no plan today and no profile --
        # the stop distance cannot be stated, so settlement must refuse
        # rather than read the whole budget as free.
        next_day = "2026-10-21"
        _insert_bars(
            store,
            trade_date=next_day,
            open_="10.9",
            close="11.0",
            ingested_at=f"{next_day}T17:31:00",
        )
        with pytest.raises(Exception, match="risk-per-share|no risk"):
            run_paper_round(
                store=store,
                calendar=TradingCalendar(
                    {
                        PREV_DAY: ("close",),
                        DAY: ("close",),
                        next_day: ("preopen", "close"),
                    }
                ),
                trade_date=next_day,
                reports={"preopen": _report(f"{next_day}-preopen-x")},
                previous_close=None,
                policy=_policy(),
                max_positions=3,
                now=datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING),
            )


def test_a_position_below_its_stated_stop_is_a_warning_and_zero_risk(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        first = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(first.fills) == 1
        next_day = "2026-10-21"
        _insert_bars(
            store,
            trade_date=next_day,
            open_="10.9",
            close="11.0",
            ingested_at=f"{next_day}T17:31:00",
        )
        result = run_paper_round(
            store=store,
            calendar=TradingCalendar(
                {PREV_DAY: ("close",), DAY: ("close",), next_day: ("preopen", "close")}
            ),
            trade_date=next_day,
            reports={"preopen": _report(f"{next_day}-preopen-x")},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING),
            # The thesis died above the cost basis: the profile says the stop
            # is 12.0 while the fill cost is 10.31030.
            position_profiles={SYMBOL: {"planned_invalidation": "12.0"}},
        )
        assert result.fills == []
        assert any(
            "at/below its effective stop" in warning for warning in result.warnings
        )
        # Cost at-or-below the stop is already lost, not reserved: the budget
        # reads zero, and the warning above is what keeps that honest.
        assert result.receipt is not None
        assert result.receipt.used_risk_budget == Decimal("0")


def test_replaying_the_same_round_refills_nothing(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.40",
            ingested_at="2026-10-20T17:31:00",
        )
        kwargs: dict[str, Any] = dict(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
            # The second run restates the held position's risk, so the stop
            # must be stated for both -- exactly as a real retry would.
            position_profiles={SYMBOL: {"planned_invalidation": "9.5"}},
        )
        first = run_paper_round(**kwargs)
        assert len(first.fills) == 1
        second = run_paper_round(**kwargs)
        assert second.fills == []
        assert any(
            item["reason_code"] == "already_filled"
            for item in second.reconciliation.refused
        )
        assert second.receipt is not None
        assert second.receipt.new_transactions == 0
        assert second.reconciliation.consistent
        # And the account is where the first round left it.
        account = PortfolioRepository(store).load(PAPER, calendar=_calendar()).account
        assert account.cash_available == Decimal("100000") + first.fills[0].cash_impact


def test_a_position_profile_supplies_the_held_symbols_stop(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        first = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(first.fills) == 1
        next_day = "2026-10-21"
        _insert_bars(
            store,
            trade_date=next_day,
            open_="10.9",
            close="11.0",
            ingested_at=f"{next_day}T17:31:00",
        )
        result = run_paper_round(
            store=store,
            calendar=TradingCalendar(
                {PREV_DAY: ("close",), DAY: ("close",), next_day: ("preopen", "close")}
            ),
            trade_date=next_day,
            reports={"preopen": _report(f"{next_day}-preopen-x")},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING),
            # The position file states where the thesis dies.
            position_profiles={SYMBOL: {"planned_invalidation": "9.5"}},
        )
        assert result.fills == []
        assert result.receipt is not None
        # The capital at risk is anchored to cost, not to the day's mark:
        # 500 * (10.31030 - 9.5) = 405.15 on both days.  A rising mark is
        # unrealised profit, not risk already taken, so day 2 must not inflate
        # the number (it used to restate to 500 * (11.00 - 9.5) = 750).
        assert result.receipt.used_risk_budget == Decimal("405.15")
        assert result.reconciliation.consistent


def test_the_intraday_batch_is_sized_against_what_preopen_reserved(tmp_path):
    """Two same-day batches must not each see the full risk budget.

    The preopen order reserves 500 x (10.5 band top - 9.5 invalidation) = 500
    of the 900 budget.  The intraday order needs the same 500; sized against
    the untouched snapshot it would sail through and the account would end
    the day having spent 1000 of a 900 budget with nothing refusing it.
    """

    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store, risk_budget="900")
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.40",
            ingested_at="2026-10-20T17:31:00",
        )
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.40",
            ingested_at="2026-10-20T17:31:00",
            symbol="000603.SZ",
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={
                "preopen": _report(f"{DAY}-preopen-x", _plan()),
                "intraday": _report(f"{DAY}-intraday-x", _plan(symbol="000603.SZ")),
            },
            previous_close=None,
            policy=_policy(),
            max_positions=2,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(result.fills) == 1
        assert result.fills[0].symbol == SYMBOL
        rejections = [r for b in result.order_batches for r in b.rejections]
        assert [r.reason_code for r in rejections] == ["risk_budget_exceeded"]
        assert result.receipt is not None
        # The booked risk is what the fill actually stated: fill price
        # 10.40 x 1.001 = 10.4104, distance 0.9104/share.
        assert result.receipt.used_risk_budget == Decimal("455.20")


def test_when_a_symbol_has_several_bars_the_latest_ingested_one_prices(tmp_path):
    """Multi-source rows for one bar must not price by accident of ordering."""

    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.30",
            ingested_at="2026-10-20T18:00:00",
            source="tencent",
        )
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.40",
            ingested_at="2026-10-20T17:31:00",
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x", _plan())},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(result.fills) == 1
        assert result.fills[0].market_price == Decimal("10.30")


def test_a_stale_settlement_mark_is_stated_not_silent(tmp_path):
    """Marks may fall back to a stale bar (settlement needs every held symbol
    marked), but the round must say so -- a half-day close must not
    masquerade as the close."""

    day2 = "2026-10-21"
    calendar = TradingCalendar(
        {
            PREV_DAY: ("preopen", "intraday", "close"),
            DAY: ("preopen", "intraday", "close"),
            day2: ("preopen", "intraday", "close"),
        }
    )
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.40",
            ingested_at="2026-10-20T17:31:00",
        )
        run_paper_round(
            store=store,
            calendar=calendar,
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x", _plan())},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        _insert_bars(
            store,
            trade_date=day2,
            open_="10.30",
            close="10.40",
            ingested_at="2026-10-21T12:00:00",
        )
        result = run_paper_round(
            store=store,
            calendar=calendar,
            trade_date=day2,
            reports={},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.5"}},
        )
        assert result.receipt is not None
        assert any("settlement marks" in warning for warning in result.warnings)


def test_a_report_without_its_sidecar_is_accepted_but_flagged(tmp_path):
    """A frozen report missing its sha256 sidecar cannot silently pass as
    verified: the round runs, but the warning says the hash check did not
    happen."""

    from tools.paper_round import _frozen_report

    run_root = tmp_path / "v2"
    run_root.mkdir()
    (run_root / f"{DAY}-preopen-x").mkdir()
    (run_root / f"{DAY}-preopen-x" / "report.json").write_text(
        json.dumps({"report_id": f"{DAY}-preopen-x"}), encoding="utf-8"
    )
    report, warning = _frozen_report(run_root, DAY, "preopen")
    assert report == {"report_id": f"{DAY}-preopen-x"}
    assert warning is not None and "no sha256 sidecar" in warning

    raw = (run_root / f"{DAY}-preopen-x" / "report.json").read_bytes()
    (run_root / f"{DAY}-preopen-x" / "report.json.sha256").write_text(
        hashlib.sha256(raw).hexdigest(), encoding="utf-8"
    )
    report, warning = _frozen_report(run_root, DAY, "preopen")
    assert report is not None and warning is None

    (run_root / f"{DAY}-preopen-x" / "report.json.sha256").write_text(
        "0" * 64, encoding="utf-8"
    )
    with pytest.raises(PaperRoundError, match="sha256 sidecar"):
        _frozen_report(run_root, DAY, "preopen")


def test_a_replayed_sell_fill_is_counted_as_replayed_not_executed(tmp_path):
    """A sell order's id does not live in the ledger (the ledger reads
    source_action_id as an opening action), so a replayed sell reaches the
    broker again.  Its fill is content-addressed and already a ledger
    transaction; the round must report it as replayed, not execute it twice."""

    calendar = TradingCalendar(
        {
            PREV_DAY: ("preopen", "intraday", "close"),
            DAY: ("preopen", "intraday", "close"),
        }
    )
    buy_report = _report(f"{PREV_DAY}-close-x", _plan())
    # Sell 200 of the 500: on replay the remaining 300 still cover the
    # order, so the broker reaches the fill again and the replayed bucket --
    # not an empty book refusal -- is what keeps the round honest.
    exit_plan = {
        "symbol": SYMBOL,
        "plan": {
            "action_type": "exit",
            "order_side": "sell",
            "executable": True,
            "size": 200,
            "sellable_quantity": 200,
            "entry_band": [9.0, 11.0],
            "invalidation": 12.0,
            "trigger_price": 10.5,
            "reason_codes": [],
        },
    }
    sell_report = _report(f"{PREV_DAY}-close-x", exit_plan)

    def _day2_run() -> Any:
        return run_paper_round(
            store=store,
            calendar=calendar,
            trade_date=DAY,
            reports={},
            previous_close=(PREV_DAY, sell_report),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.5"}},
        )

    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=PREV_DAY,
            open_="10.30",
            close="10.40",
            ingested_at=f"{PREV_DAY}T17:31:00",
        )
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.40",
            ingested_at=f"{DAY}T17:31:00",
        )
        # Day 1: the buy fills at the close and settles.
        run_paper_round(
            store=store,
            calendar=calendar,
            trade_date=PREV_DAY,
            reports={"preopen": buy_report},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 19, 17, 35, tzinfo=BEIJING),
        )
        # Day 2: yesterday's exit decision sells the lot at today's open.
        first = _day2_run()
        assert first.reconciliation.counts["executed"] == 1
        assert first.reconciliation.counts["replayed"] == 0
        sell_fill = [f for f in first.fills if f.side == "sell"]
        assert len(sell_fill) == 1

        # Replay the same day: the sell reaches the broker again, produces the
        # same fill id, and the round counts it as replayed -- once executed,
        # never re-executed.
        second = _day2_run()
        counts = second.reconciliation.counts
        assert counts["replayed"] == 1
        assert counts["executed"] == 0
        assert counts["violations"] == 0
        assert second.reconciliation.consistent
        # And the ledger did not book the sell twice: one buy, one sell.
        row = store.connection.execute(
            "SELECT COUNT(*) FROM portfolio_transactions WHERE account_id = ?",
            [PAPER],
        ).fetchone()
        assert row is not None and row[0] == 2


def test_frozen_report_expands_payload_only_shape(tmp_path):
    """The 7c5c765 storage shape writes a single ``payload`` envelope.

    The paper round's dual-read must restore top-level sections (in memory)
    before the execution chain reads ``account_constraints`` /
    ``strategy_candidates`` / ``execution_plans`` off the top level.  Otherwise
    a well-formed frozen close report is rejected as "no account_constraints".
    """
    from tools.paper_round import _frozen_report

    run_root = tmp_path / "v2"
    run_dir = run_root / "2026-11-30-close-20261130T093128000000Z"
    run_dir.mkdir(parents=True)
    payload = {
        "account_constraints": {
            "cash_available": "100000",
            "cash_reserved": "10000",
            "risk_budget": "2000",
        },
        "strategy_candidates": [],
        "execution_plans": [],
        "market_state": "weak",
    }
    report = {
        "report_id": "2026-11-30-close-20261130T093128000000Z",
        "schema_version": 1,
        "status": "ready",
        "research_only": True,
        "offline": True,
        "payload": payload,
    }
    raw = json.dumps(report, ensure_ascii=False).encode("utf-8")
    (run_dir / "report.json").write_bytes(raw)
    (run_dir / "report.json.sha256").write_text(
        hashlib.sha256(raw).hexdigest(), encoding="utf-8"
    )

    expanded, warning = _frozen_report(run_root, "2026-11-30", "close")
    assert warning is None
    assert expanded is not None
    assert expanded["account_constraints"] == payload["account_constraints"]
    assert expanded["strategy_candidates"] == []
    assert expanded["execution_plans"] == []
    assert expanded["payload"] == payload


def test_paper_round_cli_default_max_positions_is_six() -> None:
    """2026-12-24 授权：默认最大持仓数 3 → 6（保留 4 只持仓 + 2 个空槽）。"""
    from tools.paper_round import parse_args

    assert parse_args(["--date", "2026-12-24"]).max_positions == 6


def test_drawdown_circuit_breaker_halts_buys_and_flag_off_allows_them(tmp_path):
    """可选回撤熔断：峰值 100000 → 权益 85000（-15%≥10%）时开关打开拒买，关闭照常。

    走完整 run_paper_round 链路验证 ``drawdown_circuit_breaker`` 参数从
    账户峰值/权益算出 ``buy_halted`` 并传到订单层。
    """
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        payload = {
            "account": {
                "account_id": PAPER,
                "starting_cash": "85000",
                "cash_available": "85000",
                "cash_reserved": "10000",
                "total_equity": "85000",
                "risk_budget": "850",
                "total_risk_budget": "2550",
                "used_risk_budget": "0",
                "peak_equity": "100000",
                "snapshot_at": "2026-10-19T15:30:00+08:00",
                "version": 1,
                "reconciliation_status": "reconciled",
            },
            "transactions": [],
        }
        PortfolioRepository(store).save(
            import_account_snapshot(payload, calendar=_calendar())
        )
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.40",
            ingested_at="2026-10-20T17:31:00",
        )
        report = _report(f"{DAY}-preopen-x", _plan())
        report["account_constraints"]["cash_available"] = "85000"
        kwargs: dict[str, Any] = dict(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": report},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        halted = run_paper_round(**kwargs, drawdown_circuit_breaker=True)
        assert halted.fills == []
        assert [
            rejection.reason_code
            for batch in halted.order_batches
            for rejection in batch.rejections
        ] == ["drawdown_circuit_breaker"]

        allowed = run_paper_round(**kwargs, drawdown_circuit_breaker=False)
        assert len(allowed.fills) == 1


def test_blocked_round_writes_a_durable_report(tmp_path):
    """结算/撮合失败时落盘 blocked 报告：stderr 只活一次，文件才是证据。"""
    from tools.paper_round import _write_blocked_report

    run_root = tmp_path / "reports" / "v2"
    day = date(2026, 12, 25)
    exc = SettlementError("no mark-to-market price for held symbol 000426.SZ")
    path = _write_blocked_report(run_root, day, ["intraday", "preopen"], 2, exc)

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["trade_date"] == "2026-12-25"
    assert payload["sessions"] == ["intraday", "preopen"]
    assert payload["carryover_reports"] == 2
    assert payload["error_type"] == "SettlementError"
    assert "000426.SZ" in payload["reason"]
    assert path.parent.name == "2026-12-25-paper"
    # 幂等：同轮重试再失败覆盖同一文件，不堆积多份。
    path2 = _write_blocked_report(run_root, day, ["intraday"], 2, exc)
    assert path2 == path


def test_blocked_report_does_not_shadow_a_successful_round(tmp_path):
    """blocked 文件名独立于 paper_round.json，成功轮的产物不被遮蔽。"""
    from tools.paper_round import _write_blocked_report

    run_root = tmp_path / "reports" / "v2"
    path = _write_blocked_report(
        run_root,
        date(2026, 12, 25),
        ["preopen"],
        0,
        PaperRoundError("boom"),
    )
    assert path.name == "paper_round_blocked.json"
    assert not (path.parent / "paper_round.json").exists()


def _bootstrap_with_lot(
    store: DuckDBStore,
    *,
    cash_available: str,
    snapshot_at: str = "2026-10-19T15:30:00+08:00",
) -> None:
    """账户带一手 PREV_DAY 买入的持仓，现金按用例需要收紧。"""
    lot_cost = Decimal("1000") * Decimal("10.00") + Decimal("5")
    starting = Decimal(cash_available) + lot_cost
    payload = {
        "account": {
            "account_id": PAPER,
            "starting_cash": str(starting),
            "cash_available": cash_available,
            "cash_reserved": "0",
            "total_equity": str(starting),
            "risk_budget": "2000",
            "total_risk_budget": "6000",
            "used_risk_budget": "0",
            "snapshot_at": snapshot_at,
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [
            {
                "transaction_id": "tx-lot-1",
                "symbol": SYMBOL,
                "side": "buy",
                "quantity": 1000,
                "price": "10.00",
                "fee": "5",
                "executed_at": "2026-10-19T14:57:00+08:00",
                "role": "trading_position",
                "holding_horizon": "swing_position",
                "strategy_id": "range_pullback",
                "reconciliation_source": "paper_simulation",
                "source_action_id": "act-lot-1",
            }
        ],
    }
    PortfolioRepository(store).save(
        import_account_snapshot(payload, calendar=_calendar())
    )


def _inverse_t_report(
    report_id: str, *, cash_available: str = "3300"
) -> dict[str, Any]:
    """一条 intraday 反 T 计划：买腿在前，卖腿携带买回承诺。"""
    return {
        "report_id": report_id,
        "execution_plans": [
            {
                "symbol": SYMBOL,
                "plan": {
                    "action_type": "inverse_t",
                    "order_side": "sell",
                    "executable": True,
                    "size": 300,
                    "entry_band": [9.5, 10.5],
                    "invalidation": 9.5,
                    "trigger_price": 10.0,
                    "sellable_quantity": 1000,
                    "reason_codes": [],
                },
            }
        ],
        "strategy_candidates": [
            {
                "symbol": SYMBOL,
                "candidate_id": f"{SYMBOL}:{report_id}:inv-t",
                "role": "trading_position",
                "strategy_id": "range_pullback",
                "holding_horizon": "swing_position",
                "t_legs": [
                    {"side": "buy", "quantity": 300},
                    {"side": "sell", "quantity": 300},
                ],
                "buyback_commitment": {
                    "quantity": 300,
                    "window": "same_day",
                    "deadline": "2026-10-20T14:57:00+08:00",
                    "reason": "overextended_reversal",
                },
            }
        ],
        "account_constraints": {
            "budget_decisions": [_budget(SYMBOL, quantity=300)],
            "cash_available": cash_available,
            "cash_reserved": "0",
            "risk_budget": "2000",
            "positions": [],
        },
    }


def _run_inverse_t_round(
    tmp_path,
    *,
    cash_available: str,
    expand_t_legs: bool = True,
) -> Any:
    store_path = tmp_path / "paper.duckdb"
    with DuckDBStore(store_path) as store:
        _bootstrap_with_lot(store, cash_available=cash_available)
        # 收盘价 12.00 远高于参考价 10.00：买腿按市价重算的成本超过现金
        # （3300 < 3608.6）被拒，卖腿正常成交——正好构造「只卖未买回」。
        _insert_bars(
            store,
            trade_date=DAY,
            open_="12.00",
            close="12.00",
            ingested_at="2026-10-20T15:40:00+08:00",
        )
        return run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={
                "intraday": _inverse_t_report(
                    "rep-inv-t", cash_available=cash_available
                )
            },
            previous_close=None,
            policy=_policy(),
            max_positions=6,
            now=datetime(2026, 10, 20, 15, 40, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.50"}},
            expand_t_legs=expand_t_legs,
        )


def test_unfulfilled_buyback_commitment_is_flagged_in_the_round_report(tmp_path):
    """反 T 卖腿成交而买腿被拒 → round 报告出现 unfulfilled_buyback_commitment。"""
    result = _run_inverse_t_round(tmp_path, cash_available="3300")

    review = result.swing_t_review
    assert len(review["buyback_anomalies"]) == 1
    anomaly = review["buyback_anomalies"][0]
    assert anomaly["rule_id"] == "unfulfilled_buyback_commitment"
    assert anomaly["symbol"] == SYMBOL
    assert anomaly["sold_quantity"] == 300
    assert anomaly["bought_back_quantity"] == 0
    assert anomaly["shortfall_quantity"] == 300
    assert anomaly["commitment"]["quantity"] == 300
    # 本轮没有探针撮合，披露为空但不缺位。
    assert review["probe_slippage_disclosures"] == []
    # 异常进 warnings（可见、可审计），但不进 violations——当日未买回
    # 不一定是流程断裂，承诺时限未到之前它是待办而非事故。
    assert any(
        "unfulfilled buyback commitment" in warning for warning in result.warnings
    )
    assert not result.reconciliation.violations
    assert result.to_dict()["swing_t_review"]["buyback_anomalies"]


def test_a_self_paired_t_round_reports_no_buyback_anomaly(tmp_path):
    """双腿都成交（自配对）→ 复盘无异常，净持仓不变。"""
    result = _run_inverse_t_round(tmp_path, cash_available="33000")

    review = result.swing_t_review
    assert review["buyback_anomalies"] == []
    assert review["probe_slippage_disclosures"] == []
    assert {fill.intent for fill in result.fills} == {"t_buy", "t_sell"}
    sold = sum(f.quantity for f in result.fills if f.intent == "t_sell")
    bought = sum(f.quantity for f in result.fills if f.intent == "t_buy")
    assert sold == bought == 300
    assert not result.warnings or all(
        "unfulfilled buyback commitment" not in w for w in result.warnings
    )


def _insert_minute_bars(
    store: DuckDBStore,
    *,
    trade_date: str,
    symbol: str = SYMBOL,
    prices: dict[str, str],
    source: str = "tencent",
) -> None:
    """写探针槽位的分钟点（minute_bars 的 close 即探针时点价）。"""
    for hhmm, price in prices.items():
        store.connection.execute(
            """
            INSERT INTO minute_bars (thscode, timestamp, open, high, low, close,
                                     volume, turnover, source, ingested_at)
            VALUES (?, ?, NULL, NULL, NULL, ?, 1, 1.0, ?, ?)
            """,
            [
                symbol,
                datetime.fromisoformat(f"{trade_date}T{hhmm}:00"),
                float(price),
                source,
                datetime.fromisoformat(f"{trade_date}T15:40:00"),
            ],
        )


def test_probe_drift_disclosure_covers_held_symbols(tmp_path):
    """观察模式的成本代理：持仓票的探针槽位价 vs 当日收盘，逐时点披露。"""
    store_path = tmp_path / "paper.duckdb"
    with DuckDBStore(store_path) as store:
        _bootstrap_with_lot(store, cash_available="33000")
        _insert_bars(
            store,
            trade_date=DAY,
            open_="12.00",
            close="12.00",
            ingested_at="2026-10-20T15:40:00+08:00",
        )
        _insert_minute_bars(
            store,
            trade_date=DAY,
            prices={
                "09:35": "11.90",
                "10:30": "12.10",
                "13:30": "12.00",
                "14:30": "11.80",
            },
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={},
            previous_close=None,
            policy=_policy(),
            max_positions=6,
            now=datetime(2026, 10, 20, 15, 40, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.50"}},
        )

    review = result.swing_t_review
    drift = review["probe_drift_disclosures"]
    assert len(drift) == 4
    assert [row["probe_at"] for row in drift] == ["09:35", "10:30", "13:30", "14:30"]
    first = drift[0]
    assert first["symbol"] == SYMBOL
    assert Decimal(first["probe_price"]) == Decimal("11.90")
    assert Decimal(first["close_price"]) == Decimal("12.00")
    assert Decimal(first["diff"]) == Decimal("-0.10")
    assert first["diff_pct"] == f"{Decimal('-0.10') / Decimal('12.00') * 100:.4f}"
    assert result.to_dict()["swing_t_review"]["probe_drift_disclosures"] == drift


def test_probe_drift_absent_minute_bars_are_visible_not_silent(tmp_path):
    """持仓票当天没有分钟线 → 披露为空但 warning 点名缺席，不静默装在轨。"""
    store_path = tmp_path / "paper.duckdb"
    with DuckDBStore(store_path) as store:
        _bootstrap_with_lot(store, cash_available="33000")
        _insert_bars(
            store,
            trade_date=DAY,
            open_="12.00",
            close="12.00",
            ingested_at="2026-10-20T15:40:00+08:00",
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={},
            previous_close=None,
            policy=_policy(),
            max_positions=6,
            now=datetime(2026, 10, 20, 15, 40, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.50"}},
        )

    assert result.swing_t_review["probe_drift_disclosures"] == []
    assert any(
        "probe drift unavailable" in warning and SYMBOL in warning
        for warning in result.warnings
    )


def test_round_refuses_t_legs_by_default_until_probe_matching_enabled(tmp_path):
    """默认安全阀：round 未接探针撮合前默认拒绝展开 T 腿，避免同收盘价零价差白亏手续费。"""
    result = _run_inverse_t_round(tmp_path, cash_available="33000", expand_t_legs=False)

    assert result.fills == []
    assert not result.reconciliation.violations
    reasons = [
        rejection.reason_code
        for batch in result.order_batches
        for rejection in batch.rejections
    ]
    assert reasons == ["t_legs_require_leg_expansion"]


def test_probe_drift_prefers_raw_minute_close_over_forward_daily_close(tmp_path):
    """有分钟线原始收盘价时优先同口径比价，不被除权后的历史 forward 收盘价扭曲。"""
    store_path = tmp_path / "paper.duckdb"
    with DuckDBStore(store_path) as store:
        _bootstrap_with_lot(store, cash_available="33000")
        # 模拟后续除权导致历史 forward 收盘价下移到 10.00，而分钟线仍是原始价 ~12 元。
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.00",
            close="10.00",
            ingested_at="2026-10-20T15:40:00+08:00",
        )
        _insert_bars(
            store,
            trade_date="2026-10-21",
            open_="10.10",
            close="10.10",
            ingested_at="2026-10-21T15:40:00+08:00",
        )
        _insert_minute_bars(
            store,
            trade_date=DAY,
            prices={
                "09:35": "11.90",
                "10:30": "12.10",
                "13:30": "12.00",
                "14:30": "11.80",
                "15:00": "12.20",
            },
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={},
            previous_close=None,
            policy=_policy(),
            max_positions=6,
            now=datetime(2026, 10, 20, 15, 40, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.50"}},
        )

    drift = result.swing_t_review["probe_drift_disclosures"]
    assert len(drift) == 4
    assert all(row["close_caliber"] == "minute_raw_close" for row in drift)
    assert all(Decimal(row["close_price"]) == Decimal("12.20") for row in drift)
    assert Decimal(drift[0]["diff"]) == Decimal("-0.30")


def test_probe_drift_skips_historical_forward_close_without_raw_close(tmp_path):
    """回放历史日期且缺原始收盘价时 fail-closed 跳过披露，拒绝跨口径误比 forward 价。"""
    store_path = tmp_path / "paper.duckdb"
    with DuckDBStore(store_path) as store:
        _bootstrap_with_lot(store, cash_available="33000")
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.00",
            close="10.00",
            ingested_at="2026-10-20T15:40:00+08:00",
        )
        _insert_bars(
            store,
            trade_date="2026-10-21",
            open_="10.10",
            close="10.10",
            ingested_at="2026-10-21T15:40:00+08:00",
        )
        # 无 14:57-15:00 原始收盘分钟 bar，也无 adjust='none' 日线。
        _insert_minute_bars(
            store,
            trade_date=DAY,
            prices={
                "09:35": "11.90",
                "10:30": "12.10",
                "13:30": "12.00",
                "14:30": "11.80",
            },
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={},
            previous_close=None,
            policy=_policy(),
            max_positions=6,
            now=datetime(2026, 10, 20, 15, 40, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.50"}},
        )

    assert result.swing_t_review["probe_drift_disclosures"] == []
    assert any(
        "probe drift skipped" in warning and SYMBOL in warning
        for warning in result.warnings
    )


def test_a_raised_structural_stop_releases_capital_at_risk(tmp_path):
    """2026-12-30 口径：止损上移后，成本线以上的移动止损释放本金在险。

    day1 以 10.31030 成交 500 股、失效位 9.5 → 本金在险 405.15；随后结构止损
    上移到 10.5（高于成本 10.31030）→ 本金在险归零，且不随市价重估。
    """

    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        first = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(first.fills) == 1
        assert first.receipt is not None
        assert first.receipt.used_risk_budget == Decimal("405.15")
        role_row = store.connection.execute(
            "SELECT DISTINCT role FROM position_lots WHERE account_id = ?", [PAPER]
        ).fetchone()
        assert role_row is not None
        role = role_row[0]
        next_day = "2026-10-21"
        _insert_bars(
            store,
            trade_date=next_day,
            open_="10.9",
            close="11.0",
            ingested_at=f"{next_day}T17:31:00",
        )
        store.connection.execute(
            """INSERT INTO stop_policy_adjustments
               (adjustment_id, account_id, symbol, position_role, stop_policy_id,
                field, previous_value, new_value, reason, adjusted_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                "adj-1",
                PAPER,
                SYMBOL,
                role,
                f"heartbeat:{DAY}:{SYMBOL}",
                "structural_stop",
                "9.5",
                "10.5",
                "trailing_stop_raise:ma20 (trade_date=2026-10-20)",
                datetime(2026, 10, 20, 18, 0, tzinfo=BEIJING),
            ],
        )
        result = run_paper_round(
            store=store,
            calendar=TradingCalendar(
                {PREV_DAY: ("close",), DAY: ("close",), next_day: ("preopen", "close")}
            ),
            trade_date=next_day,
            reports={"preopen": _report(f"{next_day}-preopen-x")},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.5"}},
        )
        assert result.fills == []
        assert result.receipt is not None
        # 10.5 > 成本 10.31030：本金在险为 0，止损上移真正释放了额度。
        assert result.receipt.used_risk_budget == Decimal("0")
        # 盈利上移锁利属正常状态，不得再刷 "at/below its effective stop" 告警。
        assert not any(
            "at/below its effective stop" in warning for warning in result.warnings
        )


def test_add_fill_on_held_position_does_not_overwrite_existing_lot_risk(tmp_path):
    """加仓时老仓与新仓各自按本 lot 风险计，不得用新买单覆盖整仓。"""

    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        first = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(first.fills) == 1
        role_row = store.connection.execute(
            "SELECT DISTINCT role FROM position_lots WHERE account_id = ?", [PAPER]
        ).fetchone()
        assert role_row is not None
        role = role_row[0]
        next_day = "2026-10-21"
        _insert_bars(
            store,
            trade_date=next_day,
            open_="12.00",
            close="12.00",
            ingested_at=f"{next_day}T17:31:00",
        )
        store.connection.execute(
            """INSERT INTO stop_policy_adjustments
               (adjustment_id, account_id, symbol, position_role, stop_policy_id,
                field, previous_value, new_value, reason, adjusted_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                "adj-add-1",
                PAPER,
                SYMBOL,
                role,
                f"heartbeat:{DAY}:{SYMBOL}",
                "structural_stop",
                "9.5",
                "10.5",
                "trailing_stop_raise:ma20",
                datetime(2026, 10, 20, 18, 0, tzinfo=BEIJING),
            ],
        )
        add_plan = {
            "symbol": SYMBOL,
            "plan": {
                "action_type": "add",
                "order_side": "buy",
                "executable": True,
                "size": 300,
                "entry_band": [11.5, 12.5],
                "invalidation": 11.0,
                "trigger_price": 12.0,
                "sellable_quantity": 500,
                "reason_codes": [],
            },
        }
        add_report = _report(f"{next_day}-preopen-add", add_plan)
        add_report["account_constraints"]["cash_available"] = str(
            Decimal("100000") + first.fills[0].cash_impact
        )
        add_report["account_constraints"]["budget_decisions"] = [_budget(SYMBOL, 300)]
        result = run_paper_round(
            store=store,
            calendar=TradingCalendar(
                {PREV_DAY: ("close",), DAY: ("close",), next_day: ("preopen", "close")}
            ),
            trade_date=next_day,
            reports={"preopen": add_report},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.5"}},
        )
        assert len(result.fills) == 1
        assert result.receipt is not None
        # 老仓 500 股（止损 10.5 > 成本 10.31030）在险 0；
        # 新加仓 300 股（成交价 12.012，失效位 11.0）在险 300 * 1.012 = 303.60。
        assert result.receipt.used_risk_budget == Decimal("303.60")
        assert not any(
            "at/below its effective stop" in warning for warning in result.warnings
        )


def test_partial_sell_uses_post_fifo_remaining_lot_cost(tmp_path):
    """部分卖出当日按 FIFO 消耗后的剩余 lot 成本计在险，不用卖出前均价。"""

    day3 = "2026-10-21"
    cal = TradingCalendar(
        {
            PREV_DAY: ("preopen", "intraday", "close"),
            DAY: ("preopen", "intraday", "close"),
            day3: ("preopen", "intraday", "close"),
        }
    )
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        payload = {
            "account": {
                "account_id": PAPER,
                "starting_cash": "100000",
                "cash_available": "88990",
                "cash_reserved": "10000",
                "total_equity": "100990",
                "risk_budget": "2000",
                "used_risk_budget": "0",
                "snapshot_at": f"{DAY}T15:30:00+08:00",
                "version": 1,
                "reconciliation_status": "reconciled",
            },
            "transactions": [
                {
                    "transaction_id": "tx-lot-1",
                    "symbol": SYMBOL,
                    "side": "buy",
                    "quantity": 500,
                    "price": "10.00",
                    "fee": "5",
                    "executed_at": f"{PREV_DAY}T14:57:00+08:00",
                    "role": "trading_position",
                    "strategy_id": "ma5_pullback_right_side",
                    "reconciliation_source": "paper_simulation",
                    "holding_horizon": "swing_position",
                },
                {
                    "transaction_id": "tx-lot-2",
                    "symbol": SYMBOL,
                    "side": "buy",
                    "quantity": 500,
                    "price": "12.00",
                    "fee": "5",
                    "executed_at": f"{DAY}T14:57:00+08:00",
                    "role": "trading_position",
                    "strategy_id": "ma5_pullback_right_side",
                    "reconciliation_source": "paper_simulation",
                    "holding_horizon": "swing_position",
                },
            ],
        }
        PortfolioRepository(store).save(import_account_snapshot(payload, calendar=cal))
        _insert_bars(
            store,
            trade_date=day3,
            open_="12.00",
            close="12.00",
            ingested_at=f"{day3}T17:31:00",
        )
        sell_plan = {
            "symbol": SYMBOL,
            "plan": {
                "action_type": "reduce",
                "order_side": "sell",
                "executable": True,
                "size": 500,
                "entry_band": [11.5, 12.5],
                "invalidation": 9.5,
                "trigger_price": 12.0,
                "sellable_quantity": 1000,
                "reason_codes": [],
            },
        }
        sell_report = _report(f"{day3}-preopen-sell", sell_plan)
        sell_report["account_constraints"]["cash_available"] = "88990"
        result = run_paper_round(
            store=store,
            calendar=cal,
            trade_date=day3,
            reports={"preopen": sell_report},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.5"}},
        )
        assert len(result.fills) == 1
        assert result.receipt is not None
        # FIFO 卖掉 10.00 的 lot-1，剩 500 股 12.00 的 lot-2；
        # 500 * (12.00 - 9.5) = 1250.00（而非卖出前均价 11.00 算出的 750.00）。
        assert result.receipt.used_risk_budget == Decimal("1250.00")


def test_mixed_role_trailing_stop_does_not_reduce_core_lot_risk(tmp_path):
    """混仓时机动仓的移动止损不得覆盖核心仓的失效位。"""

    day3 = "2026-10-21"
    cal = TradingCalendar(
        {
            PREV_DAY: ("preopen", "intraday", "close"),
            DAY: ("preopen", "intraday", "close"),
            day3: ("preopen", "intraday", "close"),
        }
    )
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        payload = {
            "account": {
                "account_id": PAPER,
                "starting_cash": "100000",
                "cash_available": "89990",
                "cash_reserved": "10000",
                "total_equity": "99990",
                "risk_budget": "2000",
                "used_risk_budget": "0",
                "snapshot_at": f"{DAY}T15:30:00+08:00",
                "version": 1,
                "reconciliation_status": "reconciled",
            },
            "transactions": [
                {
                    "transaction_id": "tx-core",
                    "symbol": SYMBOL,
                    "side": "buy",
                    "quantity": 500,
                    "price": "10.00",
                    "fee": "5",
                    "executed_at": f"{PREV_DAY}T14:57:00+08:00",
                    "role": "core_position",
                    "strategy_id": "cycle_allocation",
                    "reconciliation_source": "paper_simulation",
                    "holding_horizon": "cycle_position",
                },
                {
                    "transaction_id": "tx-trade",
                    "symbol": SYMBOL,
                    "side": "buy",
                    "quantity": 500,
                    "price": "10.00",
                    "fee": "5",
                    "executed_at": f"{DAY}T14:57:00+08:00",
                    "role": "trading_position",
                    "strategy_id": "ma5_pullback_right_side",
                    "reconciliation_source": "paper_simulation",
                    "holding_horizon": "swing_position",
                },
            ],
        }
        PortfolioRepository(store).save(import_account_snapshot(payload, calendar=cal))
        _insert_bars(
            store,
            trade_date=day3,
            open_="11.00",
            close="11.00",
            ingested_at=f"{day3}T17:31:00",
        )
        store.connection.execute(
            """INSERT INTO stop_policy_adjustments
               (adjustment_id, account_id, symbol, position_role, stop_policy_id,
                field, previous_value, new_value, reason, adjusted_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                "adj-trade-only",
                PAPER,
                SYMBOL,
                "trading_position",
                f"heartbeat:{DAY}:{SYMBOL}",
                "structural_stop",
                "9.5",
                "10.5",
                "trailing_stop_raise:ma20",
                datetime(2026, 10, 20, 18, 0, tzinfo=BEIJING),
            ],
        )
        result = run_paper_round(
            store=store,
            calendar=cal,
            trade_date=day3,
            reports={"preopen": _report(f"{day3}-preopen-x")},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING),
            position_profiles={SYMBOL: {"planned_invalidation": "9.5"}},
        )
        assert result.fills == []
        assert result.receipt is not None
        # 核心仓 500 * (10.00 - 9.5) = 250.00；机动仓 0。
        assert result.receipt.used_risk_budget == Decimal("250.00")
        assert not any(
            "at/below its effective stop" in warning for warning in result.warnings
        )


def test_future_stop_adjustment_does_not_leak_into_earlier_round(tmp_path):
    """历史回放不得读取 now 之后才上移过的止损记录。"""

    from panfeng.stop.persistence import latest_policy_lines

    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        first = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(first.fills) == 1
        role_row = store.connection.execute(
            "SELECT DISTINCT role FROM position_lots WHERE account_id = ?", [PAPER]
        ).fetchone()
        assert role_row is not None
        role = role_row[0]
        next_day = "2026-10-21"
        _insert_bars(
            store,
            trade_date=next_day,
            open_="10.9",
            close="11.0",
            ingested_at=f"{next_day}T17:31:00",
        )
        store.connection.execute(
            """INSERT INTO stop_policy_adjustments
               (adjustment_id, account_id, symbol, position_role, stop_policy_id,
                field, previous_value, new_value, reason, adjusted_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                "adj-future",
                PAPER,
                SYMBOL,
                role,
                "heartbeat:2026-10-25:" + SYMBOL,
                "structural_stop",
                "9.5",
                "10.5",
                "trailing_stop_raise:ma20",
                datetime(2026, 10, 25, 18, 0, tzinfo=BEIJING),
            ],
        )
        cutoff = datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING)
        assert (
            latest_policy_lines(
                store.connection,
                account_id=PAPER,
                symbol=SYMBOL,
                position_role=role,
                since=datetime(2026, 10, 20, 0, 0, tzinfo=BEIJING),
                until=cutoff,
            )
            == {}
        )
        assert latest_policy_lines(
            store.connection,
            account_id=PAPER,
            symbol=SYMBOL,
            position_role=role,
            since=datetime(2026, 10, 20, 0, 0, tzinfo=BEIJING),
            until=datetime(2026, 10, 26, 0, 0, tzinfo=BEIJING),
        ) == {"structural_stop": Decimal("10.5")}

        result = run_paper_round(
            store=store,
            calendar=TradingCalendar(
                {PREV_DAY: ("close",), DAY: ("close",), next_day: ("preopen", "close")}
            ),
            trade_date=next_day,
            reports={"preopen": _report(f"{next_day}-preopen-x")},
            previous_close=None,
            policy=_policy(),
            max_positions=3,
            now=cutoff,
            position_profiles={SYMBOL: {"planned_invalidation": "9.5"}},
        )
        assert result.receipt is not None
        assert result.receipt.used_risk_budget == Decimal("405.15")


def test_blank_planned_invalidation_does_not_crash_with_invalid_operation(tmp_path):
    """空字符串失效位按缺失处理，由结算层报 SettlementError 而非 InvalidOperation。"""

    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=_policy(),
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        next_day = "2026-10-21"
        _insert_bars(
            store,
            trade_date=next_day,
            open_="10.9",
            close="11.0",
            ingested_at=f"{next_day}T17:31:00",
        )
        with pytest.raises(SettlementError, match="risk-per-share"):
            run_paper_round(
                store=store,
                calendar=TradingCalendar(
                    {
                        PREV_DAY: ("close",),
                        DAY: ("close",),
                        next_day: ("preopen", "close"),
                    }
                ),
                trade_date=next_day,
                reports={"preopen": _report(f"{next_day}-preopen-x")},
                previous_close=None,
                policy=_policy(),
                max_positions=3,
                now=datetime(2026, 10, 21, 17, 35, tzinfo=BEIJING),
                position_profiles={SYMBOL: {"planned_invalidation": ""}},
            )


def test_run_paper_round_accepts_ratio_policy_and_scales_it(tmp_path):
    """比例口径的 BudgetPolicy 传入 run_paper_round 时按账户权益自动缩放。"""

    from panfeng.portfolio.resolution import _parse_policy

    ratio_policy = _parse_policy(
        {
            "symbol_cap_ratio": "0.20",
            "strategy_cap_ratio": "0.80",
            "sector_cap_ratio": "0.40",
            "correlation_cap_ratio": "0.20",
            "hard_risk_cash_reserve": "10000",
            "buy_fee_rate": "0.00026",
            "buy_fee_minimum": "5",
            "sell_fee_rate": "0.0005",
            "slippage_rate": "0.001",
        }
    )
    assert ratio_policy.requires_equity_scaling is True
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store)
        _insert_bars(
            store,
            trade_date=DAY,
            open_="10.30",
            close="10.80",
            ingested_at="2026-10-20T17:31:00",
        )
        result = run_paper_round(
            store=store,
            calendar=_calendar(),
            trade_date=DAY,
            reports={"preopen": _report(f"{DAY}-preopen-x")},
            previous_close=(PREV_DAY, _report(f"{PREV_DAY}-close-x", _plan())),
            policy=ratio_policy,
            max_positions=3,
            now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        )
        assert len(result.fills) == 1
        assert result.reconciliation.consistent
