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
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.execution.round import run_paper_round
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
    store: DuckDBStore, *, snapshot_at: str = "2026-10-19T15:30:00+08:00"
) -> None:
    payload = {
        "account": {
            "account_id": PAPER,
            "starting_cash": "100000",
            "cash_available": "100000",
            "cash_reserved": "10000",
            "total_equity": "100000",
            "risk_budget": "2000",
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
) -> None:
    store.connection.execute(
        """
        INSERT INTO daily_bars (thscode, trade_date, open, high, low, close,
                                volume, turnover, source, adjust, timestamp,
                                ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, 1, 1, 'hithink', ?, 0, ?)
        """,
        [
            symbol,
            date.fromisoformat(trade_date),
            float(open_),
            float(close),
            float(close),
            float(close),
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
            # The thesis died above the market: the profile says the stop is
            # 12.0 while the mark is 11.0.
            position_profiles={SYMBOL: {"planned_invalidation": "12.0"}},
        )
        assert result.fills == []
        assert any(
            "at/below its invalidation" in warning for warning in result.warnings
        )
        # Risk at-or-below the stop is already lost, not reserved: the budget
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
        # The stop distance is restated every round at the current mark:
        # 500 * (11.00 - 9.5) = 750 on day 2.  The round does not inherit
        # day 1's number (500 * (10.80 - 9.5) = 650); it recomputes it.
        assert result.receipt.used_risk_budget == Decimal("750.00")
        assert result.reconciliation.consistent
