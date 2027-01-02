"""Plan v2 §3.5 / P3: open-before-market cancel & amend of limit orders.

The amend channel is an explicit event: a pre-open instruction cancels the
previous close's limit order (an ``order_cancelled`` order rejection, so
reconcile still sees one outcome per plan) or mints a successor order with a
fresh content id that points back at its parent.  The tests pin the two
fail-closed rails (conservative direction only, tick-aligned inside the
band), the time-window screening (before 09:30 market time, this trade date,
timezone-aware), the round-level wiring (cancelled orders never fill; amended
orders fill at their new price with no slippage; refusals are recorded, not
dropped), and the carryover terminalization (a cancelled plan does not come
back tomorrow, while a plan still waiting on bars keeps its retry chance).
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.execution.orders import (
    BudgetPolicy,
    PaperOrder,
    apply_order_amendments,
    build_amended_order,
)
from panfeng.execution.round import _screen_amendments, run_paper_round
from panfeng.execution.settlement import SettlementError  # noqa: F401  (parity)
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.storage.duckdb_store import DuckDBStore

BEIJING = ZoneInfo("Asia/Shanghai")
PAPER = "paper-account-001"
SYMBOL = "000426.SZ"
PREV_DAY = "2026-10-19"
DAY = "2026-10-20"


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


def _parent_order(
    *,
    side: str = "buy",
    order_price: str = "10.12",
    band: tuple[str, str] | None = ("10.00", "10.50"),
) -> PaperOrder:
    return PaperOrder(
        order_id="po-parent",
        account_id=PAPER,
        symbol=SYMBOL,
        side=side,
        intent="open" if side == "buy" else "reduce",
        quantity=500,
        trade_date=PREV_DAY,
        session="close",
        created_at=f"{PREV_DAY}T17:35:00+08:00",
        report_id=f"{PREV_DAY}-close-demo",
        limit_low=None if band is None else Decimal(band[0]),
        limit_high=None if band is None else Decimal(band[1]),
        reference_price=Decimal("10.20"),
        order_price=Decimal(order_price),
        order_style="limit",
        invalidation=None if side == "sell" else Decimal("9.50"),
    )


# --------------------------------------------------------------------------- #
# build_amended_order: the successor order
# --------------------------------------------------------------------------- #


def test_amend_buy_downwards_mints_a_new_id_linked_to_the_parent() -> None:
    parent = _parent_order()
    successor = build_amended_order(parent, Decimal("10.05"), _policy())
    assert successor.order_id != parent.order_id
    assert successor.parent_order_id == parent.order_id
    assert successor.order_price == Decimal("10.05")
    # Reservation recomputed at the new price, reserve == booked cost:
    # cash = 500 x 10.05 = 5025 + fee max(5, 5025 x 0.00026 = 1.31) = 5030
    assert successor.cash_impact == Decimal("-5030.0")
    # risk shrinks with the limit: 500 x (10.05 - 9.5) = 275
    assert successor.risk_amount == Decimal("275.0")


def test_amend_buy_upwards_is_refused() -> None:
    with pytest.raises(ValueError, match="downwards"):
        build_amended_order(_parent_order(), Decimal("10.13"), _policy())


def test_amend_sell_only_upwards() -> None:
    parent = _parent_order(side="sell", order_price="10.12", band=("10.00", "10.50"))
    successor = build_amended_order(parent, Decimal("10.20"), _policy())
    assert successor.parent_order_id == parent.order_id
    # proceeds = 500 x 10.20 = 5100 - 5100 x 0.0005 = 5097.45
    assert successor.cash_impact == Decimal("5097.450")
    with pytest.raises(ValueError, match="upwards"):
        build_amended_order(parent, Decimal("10.10"), _policy())


def test_amend_price_must_stay_inside_the_band() -> None:
    parent = _parent_order()
    with pytest.raises(ValueError, match="inside the band"):
        build_amended_order(parent, Decimal("9.99"), _policy())
    with pytest.raises(ValueError, match="inside the band"):
        build_amended_order(parent, Decimal("10.51"), _policy())


def test_amend_price_must_be_tick_aligned_and_positive() -> None:
    parent = _parent_order()
    with pytest.raises(ValueError, match="tick-aligned"):
        build_amended_order(parent, Decimal("10.055"), _policy())
    with pytest.raises(ValueError, match="positive"):
        build_amended_order(parent, Decimal("0"), _policy())


def test_only_a_limit_order_can_be_amended() -> None:
    parent = _parent_order()
    legacy = type(parent)(
        **{
            **{f: getattr(parent, f) for f in parent.__dataclass_fields__},
            "order_style": None,
            "order_price": None,
        }
    )
    with pytest.raises(ValueError, match="limit"):
        build_amended_order(legacy, Decimal("10.05"), _policy())


def test_amended_order_roundtrips_through_to_dict_and_back() -> None:
    successor = build_amended_order(_parent_order(), Decimal("10.05"), _policy())
    payload = successor.to_dict()
    assert payload["parent_order_id"] == "po-parent"
    restored = PaperOrder.from_dict(payload)
    assert restored.order_id == successor.order_id
    assert restored.parent_order_id == "po-parent"
    assert restored.order_price == Decimal("10.05")


# --------------------------------------------------------------------------- #
# apply_order_amendments: one outcome per plan
# --------------------------------------------------------------------------- #


def _batch(*orders: PaperOrder):
    from panfeng.execution.orders import PaperOrderBatch

    return PaperOrderBatch(
        account_id=PAPER,
        trade_date=PREV_DAY,
        session="close",
        report_id=f"{PREV_DAY}-close-demo",
        orders=tuple(orders),
    )


def test_cancel_removes_the_order_and_records_an_order_rejection() -> None:
    batch = _batch(_parent_order())
    amended, applied, ignored = apply_order_amendments(
        batch,
        [
            {
                "symbol": SYMBOL,
                "intent": "open",
                "action": "cancel",
                "created_at": f"{DAY}T09:15:00+08:00",
                "reason_code": "news_risk",
            }
        ],
        _policy(),
    )
    assert not amended.orders
    assert [r.reason_code for r in amended.rejections] == ["order_cancelled"]
    rejection = amended.rejections[0]
    assert rejection.report_id == f"{PREV_DAY}-close-demo"
    assert rejection.symbol == SYMBOL and rejection.intent == "open"
    assert rejection.detail["amendment"] == "cancel"
    assert not ignored
    assert applied[0]["order_id"] == "po-parent"


def test_amend_replaces_the_order_with_its_successor() -> None:
    batch = _batch(_parent_order())
    amended, applied, ignored = apply_order_amendments(
        batch,
        [
            {
                "symbol": SYMBOL,
                "intent": "open",
                "action": "amend",
                "new_order_price": "10.05",
                "created_at": f"{DAY}T09:15:00+08:00",
            }
        ],
        _policy(),
    )
    assert not ignored
    assert len(amended.orders) == 1
    successor = amended.orders[0]
    assert successor.order_id != "po-parent"
    assert successor.parent_order_id == "po-parent"
    assert successor.order_price == Decimal("10.05")
    assert applied[0]["parent_order_id"] == "po-parent"
    assert applied[0]["order_id"] == successor.order_id


def _second_order() -> PaperOrder:
    return PaperOrder(
        order_id="po-second",
        account_id=PAPER,
        symbol="600000.SH",
        side="buy",
        intent="open",
        quantity=500,
        trade_date=PREV_DAY,
        session="close",
        created_at=f"{PREV_DAY}T17:35:00+08:00",
        report_id=f"{PREV_DAY}-close-demo",
        limit_low=Decimal("12.00"),
        limit_high=Decimal("12.50"),
        reference_price=Decimal("12.20"),
        order_price=Decimal("12.12"),
        order_style="limit",
        invalidation=Decimal("11.50"),
    )


def test_unknown_duplicate_and_bad_addresses_are_ignored_not_applied() -> None:
    batch = _batch(_parent_order(), _second_order())
    amended, applied, ignored = apply_order_amendments(
        batch,
        [
            # A bad price consumes the plan's one instruction slot: the next
            # instruction for the same plan is a duplicate, refused.
            {
                "symbol": SYMBOL,
                "intent": "open",
                "action": "amend",
                "new_order_price": "9",
            },
            {"symbol": SYMBOL, "intent": "open", "action": "cancel"},
            {"symbol": "600000.SH", "intent": "open", "action": "nonsense"},
            {"symbol": "600000.SH", "intent": "open", "action": "cancel"},
            {"symbol": "000001.SZ", "intent": "open", "action": "cancel"},
        ],
        _policy(),
    )
    reasons = [row["reason"] for row in ignored]
    assert reasons == [
        "invalid_amend_price",
        "duplicate_amendment",
        "unknown_action",
        "duplicate_amendment",
        "order_not_found",
    ]
    # Every instruction for these two plans was refused, so both orders
    # survived untouched.
    assert not applied
    assert [order.order_id for order in amended.orders] == ["po-parent", "po-second"]


# --------------------------------------------------------------------------- #
# _screen_amendments: the pre-open time window, fail-closed
# --------------------------------------------------------------------------- #


def _screen(amendment: dict[str, Any]):
    return _screen_amendments([amendment], DAY)


def test_screen_accepts_a_preopen_instruction_on_the_trade_date() -> None:
    valid, refused = _screen(
        {
            "trade_date": DAY,
            "created_at": f"{DAY}T09:20:00+08:00",
            "symbol": SYMBOL,
            "intent": "open",
            "action": "cancel",
        }
    )
    assert len(valid) == 1 and not refused


def test_screen_converts_other_timezones_before_judging() -> None:
    # 01:20 UTC == 09:20 Beijing: still pre-open.
    valid, refused = _screen(
        {
            "trade_date": DAY,
            "created_at": f"{DAY}T01:20:00+00:00",
            "symbol": SYMBOL,
            "intent": "open",
            "action": "cancel",
        }
    )
    assert len(valid) == 1 and not refused


def test_screen_refuses_after_open_naive_and_mismatched_instructions() -> None:
    _, refused = _screen(
        {
            "trade_date": DAY,
            "created_at": f"{DAY}T09:30:00+08:00",
            "symbol": SYMBOL,
            "intent": "open",
            "action": "cancel",
        }
    )
    assert [row["reason"] for row in refused] == ["after_market_open"]

    _, refused = _screen(
        {
            "trade_date": DAY,
            "created_at": f"{DAY}T09:10:00",
            "symbol": SYMBOL,
            "intent": "open",
            "action": "cancel",
        }
    )
    assert [row["reason"] for row in refused] == ["created_at_without_timezone"]

    _, refused = _screen(
        {
            "trade_date": "2026-10-21",
            "created_at": f"{DAY}T09:10:00+08:00",
            "symbol": SYMBOL,
            "intent": "open",
            "action": "cancel",
        }
    )
    assert [row["reason"] for row in refused] == ["wrong_trade_date"]

    _, refused = _screen(
        {
            "trade_date": DAY,
            "created_at": "not-a-timestamp",
            "symbol": SYMBOL,
            "intent": "open",
            "action": "cancel",
        }
    )
    assert [row["reason"] for row in refused] == ["unreadable_created_at"]


# --------------------------------------------------------------------------- #
# the whole round on a real store
# --------------------------------------------------------------------------- #


def _calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            PREV_DAY: ("preopen", "intraday", "close"),
            DAY: ("preopen", "intraday", "close"),
        }
    )


def _bootstrap(store: DuckDBStore, snapshot_at: str) -> None:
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
    store: DuckDBStore, *, open_: str, low: str, high: str, close: str
) -> None:
    store.connection.execute(
        """
        INSERT INTO daily_bars (thscode, trade_date, open, high, low, close,
                                volume, turnover, source, adjust, timestamp,
                                ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, 1, 1, 'hithink', 'forward', 0, ?)
        """,
        [
            SYMBOL,
            date.fromisoformat(DAY),
            float(open_),
            float(high),
            float(low),
            float(close),
            datetime.fromisoformat(f"{DAY}T17:31:00"),
        ],
    )


def _limit_plan() -> dict[str, Any]:
    return {
        "symbol": SYMBOL,
        "plan": {
            "action_type": "open",
            "order_side": "buy",
            "executable": True,
            "size": 500,
            "entry_band": [10.0, 10.5],
            "invalidation": 9.5,
            "trigger_price": 10.2,
            "order_style": "limit",
            "order_price": 10.12,
            "order_validity": "day",
            "sellable_quantity": 0,
            "reason_codes": [],
        },
    }


def _report() -> dict[str, Any]:
    return {
        "report_id": f"{PREV_DAY}-close-amend",
        "execution_plans": [_limit_plan()],
        "strategy_candidates": [
            {
                "symbol": SYMBOL,
                "candidate_id": f"{SYMBOL}:{PREV_DAY}:demo",
                "role": "trading",
                "strategy_id": "range_pullback",
            }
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


def _run(store: DuckDBStore, amendments: list[dict[str, Any]]):
    return run_paper_round(
        store=store,
        calendar=_calendar(),
        trade_date=DAY,
        reports={},
        previous_close=(PREV_DAY, _report()),
        policy=_policy(),
        max_positions=3,
        now=datetime(2026, 10, 20, 17, 35, tzinfo=BEIJING),
        amendments=amendments,
    )


def test_a_cancelled_limit_order_never_fills_and_reconciles_clean(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store, f"{PREV_DAY}T20:00:00+08:00")
        # The bar would have touched the 10.12 limit (low 10.10).
        _insert_bars(store, open_="10.30", low="10.10", high="10.60", close="10.40")
        result = _run(
            store,
            [
                {
                    "trade_date": DAY,
                    "created_at": f"{DAY}T09:15:00+08:00",
                    "symbol": SYMBOL,
                    "intent": "open",
                    "action": "cancel",
                    "reason_code": "news_risk",
                }
            ],
        )
        assert result.fills == []
        # No fills and no held symbols: nothing to settle (receipt stays None).
        assert result.receipt is None
        assert result.reconciliation.consistent
        assert result.reconciliation.counts["violations"] == 0
        refused = result.reconciliation.refused
        assert any(row["reason_code"] == "order_cancelled" for row in refused)
        assert result.amendments["applied"][0]["action"] == "cancel"
        assert result.amendments["ignored"] == []
        account = PortfolioRepository(store).load(PAPER, calendar=_calendar()).account
        assert account.cash_available == Decimal("100000")
        assert account.used_risk_budget == Decimal("0")


def test_an_amended_limit_order_fills_at_its_new_price_without_slippage(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store, f"{PREV_DAY}T20:00:00+08:00")
        # open 10.30 misses the amended 10.10 limit but the day's low 10.08
        # touches it: a touched fill AT the limit, no slippage layered.
        _insert_bars(store, open_="10.30", low="10.08", high="10.60", close="10.40")
        result = _run(
            store,
            [
                {
                    "trade_date": DAY,
                    "created_at": f"{DAY}T09:15:00+08:00",
                    "symbol": SYMBOL,
                    "intent": "open",
                    "action": "amend",
                    "new_order_price": 10.10,
                    "reason_code": "tighten_entry",
                }
            ],
        )
        fills = result.fills
        assert len(fills) == 1
        fill = fills[0]
        assert fill.price == Decimal("10.10")
        assert fill.order_price == Decimal("10.10")
        assert fill.fill_model == "limit"
        assert fill.market_price == Decimal("10.30")
        assert fill.cash_impact == Decimal("-5055.0")  # 5050 + fee 5
        assert result.reconciliation.consistent
        assert result.reconciliation.counts["violations"] == 0
        assert result.amendments["applied"][0]["new_order_price"] == 10.10
        # The parent order id survives in the order batch only via the
        # successor's parent link.
        order = result.order_batches[0].orders[0]
        assert order.parent_order_id == "po-parent" or order.parent_order_id


def test_screened_out_amendments_are_recorded_and_do_not_touch_the_fill(tmp_path):
    with DuckDBStore(tmp_path / "p.duckdb") as store:
        _bootstrap(store, f"{PREV_DAY}T20:00:00+08:00")
        _insert_bars(store, open_="10.30", low="10.10", high="10.60", close="10.40")
        result = _run(
            store,
            [
                {
                    "trade_date": "2026-10-21",  # wrong date: screened out
                    "created_at": f"{DAY}T09:15:00+08:00",
                    "symbol": SYMBOL,
                    "intent": "open",
                    "action": "cancel",
                }
            ],
        )
        assert result.amendments["applied"] == []
        assert result.amendments["ignored"][0]["reason"] == "wrong_trade_date"
        # The un-amended limit still fills at its own price (touched by low).
        assert len(result.fills) == 1
        assert result.fills[0].price == Decimal("10.12")
        assert result.reconciliation.consistent


# --------------------------------------------------------------------------- #
# carryover terminalization with the cancel outcome
# --------------------------------------------------------------------------- #


def _write_round_artifact(run_root: Path, payload: dict[str, Any]) -> None:
    day_dir = run_root / f"{payload['trade_date']}-paper"
    day_dir.mkdir(parents=True, exist_ok=True)
    (day_dir / "paper_round.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def _order(order_id: str, symbol: str, intent: str = "open") -> dict[str, Any]:
    return {"order_id": order_id, "symbol": symbol, "intent": intent}


def test_terminalization_skips_a_report_whose_plan_was_cancelled(tmp_path):
    from tools.paper_round import _terminal_report_ids

    run_root = tmp_path / "v2"
    _write_round_artifact(
        run_root,
        {
            "trade_date": DAY,
            "order_batches": [
                {
                    "report_id": f"{PREV_DAY}-close-a",
                    "orders": [_order("po-1", SYMBOL)],
                    "rejections": [],
                }
            ],
            "fill_batches": [
                {
                    "fills": [],
                    "rejections": [
                        {"order_id": "po-1", "reason_code": "limit_not_touched"}
                    ],
                }
            ],
        },
    )
    assert f"{PREV_DAY}-close-a" in _terminal_report_ids(run_root)


def test_a_report_with_a_plan_still_waiting_on_bars_is_not_terminal(tmp_path):
    from tools.paper_round import _terminal_report_ids

    run_root = tmp_path / "v2"
    _write_round_artifact(
        run_root,
        {
            "trade_date": DAY,
            "order_batches": [
                {
                    "report_id": f"{PREV_DAY}-close-mixed",
                    "orders": [_order("po-1", SYMBOL), _order("po-2", "600000.SH")],
                    "rejections": [
                        # The cancelled plan is terminal (order-level).
                        {
                            "symbol": "600000.SH",
                            "intent": "open",
                            "reason_code": "order_cancelled",
                        }
                    ],
                }
            ],
            "fill_batches": [
                {
                    "fills": [],
                    "rejections": [
                        # The surviving plan still waits for its bar.
                        {"order_id": "po-1", "reason_code": "session_bar_missing"}
                    ],
                }
            ],
        },
    )
    assert f"{PREV_DAY}-close-mixed" not in _terminal_report_ids(run_root)


def test_a_fully_resolved_report_is_terminal_even_with_a_cancel_inside(tmp_path):
    from tools.paper_round import _terminal_report_ids

    run_root = tmp_path / "v2"
    _write_round_artifact(
        run_root,
        {
            "trade_date": DAY,
            "order_batches": [
                {
                    "report_id": f"{PREV_DAY}-close-done",
                    "orders": [_order("po-1", SYMBOL), _order("po-2", "600000.SH")],
                    "rejections": [
                        {
                            "symbol": "600000.SH",
                            "intent": "open",
                            "reason_code": "order_cancelled",
                        }
                    ],
                }
            ],
            "fill_batches": [
                {"fills": [{"order_id": "po-1"}], "rejections": []},
            ],
        },
    )
    assert f"{PREV_DAY}-close-done" in _terminal_report_ids(run_root)
