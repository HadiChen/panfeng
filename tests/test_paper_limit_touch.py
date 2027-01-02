"""Plan v2: limit-order pricing and touch matching for paper execution.

Pins the trade-price overhaul:

- plan layer: deterministic ``order_price``/``order_style`` per leg —
  open/add clamped to the tick-safe band, profit_reduce at pressure (with
  current-price fallback), stop clearances stay ``market`` (legacy benchmark);
- order layer: a limit leg carries its price, reserves cash/risk at it
  without slippage, refuses a missing price and an invalidation at/above it,
  and legacy orders keep their exact pre-v2 content ids;
- broker: only the previous-close batch (``next_open``) resolves a limit leg
  and only by bar touch (gap-through fills at open, intraday touch fills at
  the limit, a miss is a terminal ``limit_not_touched`` refusal); limit fills
  carry no slippage and record ``fill_model``/``order_price``; close-basis
  limit legs stay on the legacy benchmark path;
- carryover: reports whose limit orders expired unfilled are not rescanned.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any


from panfeng.execution.broker import (
    FILL_BASIS_CLOSE,
    FILL_BASIS_NEXT_OPEN,
    FILL_MODEL_LIMIT,
    FILL_MODEL_LEGACY,
    REASON_LIMIT_NOT_TOUCHED,
    Fill,
    SessionBar,
    match_orders,
)
from panfeng.execution.orders import (
    REASON_ORDER_PRICE_MISSING,
    PaperAccountState,
    PaperOrder,
    build_paper_orders,
)
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.reports.execution_plan import project_execution_plan
from panfeng.risk.action_plan import build_action_plan
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
SYMBOL = "600460.SH"
TRADE_DATE = "2026-10-16"
NEXT_DATE = "2026-10-19"
REPORT_ID = f"{NEXT_DATE}-close-demo"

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
    risk_budget: str = "2000",
    used_risk_budget: str = "0",
    max_positions: int = 3,
    positions: dict[str, Any] | None = None,
) -> PaperAccountState:
    return PaperAccountState(
        account_id="paper-account-001",
        cash_available=Decimal(cash_available),
        cash_reserved=Decimal(cash_reserved),
        risk_budget=Decimal(risk_budget),
        used_risk_budget=Decimal(used_risk_budget),
        max_positions=max_positions,
        positions=positions or {},
    )


# --------------------------------------------------------------------------- #
# plan layer: deterministic order terms
# --------------------------------------------------------------------------- #


def _plan(
    *,
    action: str = "open",
    current_price: float | None = 10.12,
    entry_band: tuple[float, float] | None = (10.0, 10.5),
    pressure: float | None = 11.0,
    invalidation: float | None = 9.5,
    action_source: str | None = None,
):
    plan = build_action_plan(
        action_plan_id="action:600460.SH:execution",
        action=action,
        classification=(
            "confirmed_entry"
            if action in {"open", "add"}
            else ("temporary_exit_watch" if action == "exit" else "hold_manage")
        ),
        entry_band=entry_band,
        no_chase=False,
        pressure=pressure,
        invalidation=invalidation,
        position_precondition="flat",
        evidence_refs=("evidence:entry",),
        blocking_reasons=(),
        generated_at=datetime(2026, 10, 16, 15, tzinfo=TZ),
        as_of=datetime(2026, 10, 16, 14, 55, tzinfo=TZ),
        source="hithink",
        data_date="2026-10-16",
        confidence=0.8,
        current_price=current_price,
    )
    return project_execution_plan(
        plan,
        None,
        size=500 if action in {"open", "add"} else 100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=None,
        strategy_conditions={"required": ("close",)}
        if action in {"open", "add"}
        else None,
        action_source=action_source,
    )


def test_open_clamps_current_price_to_tick_safe_band() -> None:
    execution = _plan(current_price=10.126)
    assert execution.order_style == "limit"
    assert execution.order_validity == "day"
    assert execution.order_price == 10.13

    above = _plan(current_price=99.0)
    assert above.order_price == 10.5  # floor_tick(band_high)
    below = _plan(current_price=1.0)
    assert below.order_price == 10.0  # ceil_tick(band_low)


def test_open_rounds_band_edges_onto_valid_ticks() -> None:
    execution = _plan(current_price=10.003, entry_band=(10.004, 10.5))
    assert execution.order_price == 10.01  # ceil_tick(10.004)


def test_open_with_missing_current_price_has_no_order_price() -> None:
    execution = _plan(current_price=None)
    assert execution.order_style == "limit"
    assert execution.order_price is None


def test_open_with_empty_tick_range_has_no_order_price() -> None:
    execution = _plan(current_price=10.002, entry_band=(10.001, 10.004))
    assert execution.order_price is None


def test_profit_reduce_prices_at_pressure_then_current_price() -> None:
    at_pressure = _plan(
        action="reduce",
        current_price=10.12,
        pressure=10.3,
        action_source="profit_reduce",
    )
    assert at_pressure.order_style == "limit"
    assert at_pressure.order_price == 10.3
    fallback = _plan(
        action="reduce",
        current_price=10.12,
        pressure=None,
        action_source="profit_reduce",
    )
    assert fallback.order_price == 10.12


def test_stop_clearance_is_market_style() -> None:
    stop_exit = _plan(
        action="exit",
        entry_band=None,
        pressure=None,
        invalidation=None,
        action_source="position_stop_exit",
    )
    assert stop_exit.order_style == "market"
    assert stop_exit.order_price is None
    stop_reduce = _plan(
        action="reduce",
        entry_band=None,
        pressure=None,
        invalidation=None,
        action_source="position_stop_reduce",
    )
    assert stop_reduce.order_style == "market"


def test_plan_to_dict_emits_terms_only_when_present() -> None:
    payload = _plan(current_price=10.12).to_dict()
    assert payload["order_style"] == "limit"
    assert payload["order_price"] == 10.12
    assert payload["order_validity"] == "day"
    assert payload["current_price"] == 10.12
    legacy = _plan(action="hold", entry_band=None, pressure=None, invalidation=None)
    assert "order_style" not in legacy.to_dict()


# --------------------------------------------------------------------------- #
# order layer: carrying the limit price
# --------------------------------------------------------------------------- #


def _plan_dict(
    symbol: str = SYMBOL,
    *,
    order_style: str | None = "limit",
    order_price: float | None = 10.12,
    action_type: str = "open",
    entry_band: tuple[float, float] | None = (10.0, 10.5),
    invalidation: float | None = 9.5,
    size: int = 500,
) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "action_type": action_type,
        "order_side": "buy" if action_type in {"open", "add"} else "sell",
        "executable": True,
        "size": size,
        "entry_band": None if entry_band is None else list(entry_band),
        "invalidation": invalidation,
        "trigger_price": 10.12,
        "sellable_quantity": 0,
        "reason_codes": [],
        "research_only": True,
    }
    if order_style is not None:
        plan["order_style"] = order_style
    if order_price is not None:
        plan["order_price"] = order_price
    return {"symbol": symbol, "plan": plan}


def _report(*plans: dict[str, Any]) -> dict[str, Any]:
    symbols = [item["symbol"] for item in plans]
    return {
        "report_id": REPORT_ID,
        "execution_plans": list(plans),
        "strategy_candidates": [
            {
                "symbol": symbol,
                "candidate_id": f"{symbol}:{NEXT_DATE}:demo",
                "role": "trading",
                "strategy_id": "range_pullback",
            }
            for symbol in symbols
        ],
        "account_constraints": {
            "budget_decisions": [
                {
                    "symbol": symbol,
                    "status": "proposed",
                    "proposed_quantity": 500,
                    "reason_codes": [],
                }
                for symbol in symbols
            ],
            "cash_available": "100000",
            "cash_reserved": "10000",
            "risk_budget": "2000",
            "positions": [],
        },
    }


def _build(report: dict[str, Any], **overrides: Any):
    return build_paper_orders(
        report,
        account=overrides.pop("account", _account()),
        policy=overrides.pop("policy", _policy()),
        trade_date=NEXT_DATE,
        session="close",
        created_at=f"{NEXT_DATE}T17:35:00+08:00",
        **overrides,
    )


def test_limit_order_reserves_at_order_price_without_slippage() -> None:
    batch = _build(_report(_plan_dict()))
    assert len(batch.orders) == 1
    order = batch.orders[0]
    assert order.order_style == "limit"
    assert order.order_price == Decimal("10.12")
    # risk at the order price: 500 x (10.12 - 9.5) = 310
    assert order.risk_amount == Decimal("310.0")
    # cash: 500 x 10.12 = 5060 + fee max(5, 5060 x 0.00026 = 1.32) = 5065
    assert order.cash_impact == Decimal("-5065.0")


def test_limit_order_without_price_is_refused() -> None:
    batch = _build(_report(_plan_dict(order_price=None)))
    assert not batch.orders
    assert [r.reason_code for r in batch.rejections] == [REASON_ORDER_PRICE_MISSING]


def test_limit_buy_invalidation_must_sit_below_the_order_price() -> None:
    # 10.12 < band top 10.5, but the invalidation sits at/above the limit.
    batch = _build(_report(_plan_dict(order_price=10.12, invalidation=10.12)))
    assert not batch.orders
    assert [r.reason_code for r in batch.rejections] == ["invalid_invalidation"]


def test_legacy_orders_keep_their_pre_v2_ids() -> None:
    legacy_plan = _plan_dict(order_style=None, order_price=None)
    first = _build(_report(legacy_plan)).orders[0]
    second = _build(_report(legacy_plan)).orders[0]
    assert first.order_id == second.order_id
    assert first.order_style is None and first.order_price is None
    limit = _build(_report(_plan_dict(order_price=10.12))).orders[0]
    assert limit.order_id != first.order_id
    other = _build(_report(_plan_dict(order_price=10.13))).orders[0]
    assert other.order_id != limit.order_id


# --------------------------------------------------------------------------- #
# broker: touch matching on the previous-close (next_open) batch
# --------------------------------------------------------------------------- #


def _limit_order(
    *,
    side: str = "buy",
    intent: str = "open",
    quantity: int = 500,
    order_price: str = "10.12",
    order_style: str = "limit",
) -> PaperOrder:
    return PaperOrder(
        order_id=f"po-limit-{side}-{order_price}",
        account_id="paper-account-001",
        symbol=SYMBOL,
        side=side,
        intent=intent,
        quantity=quantity,
        trade_date=TRADE_DATE,
        session="close",
        created_at=f"{TRADE_DATE}T17:35:00+08:00",
        report_id=f"{TRADE_DATE}-close-demo",
        limit_low=Decimal("10.00") if side == "buy" else None,
        limit_high=Decimal("10.50") if side == "buy" else None,
        reference_price=Decimal("10.20"),
        order_price=Decimal(order_price),
        order_style=order_style,
        invalidation=None if side == "sell" else Decimal("9.50"),
    )


def _bar(
    *, open: str | None, high: str, low: str | None, close: str = "10.30"
) -> SessionBar:
    return SessionBar(
        symbol=SYMBOL,
        trade_date=NEXT_DATE,
        open=None if open is None else Decimal(open),
        high=Decimal(high),
        low=None if low is None else Decimal(low),
        close=Decimal(close),
        prev_close=Decimal("10.00"),
    )


def _match_limit(
    order: PaperOrder, bar: SessionBar, *, account: PaperAccountState | None = None
):
    if order.side == "sell" and account is None:
        from panfeng.execution.orders import PositionState

        account = _account(
            positions={
                SYMBOL: PositionState(
                    symbol=SYMBOL, total_quantity=500, sellable_quantity=500
                )
            }
        )
    return match_orders(
        [order],
        account=account or _account(),
        policy=_policy(),
        bars={SYMBOL: bar},
        trade_date=NEXT_DATE,
        fill_basis=FILL_BASIS_NEXT_OPEN,
        already_filled=frozenset(),
    )


def test_buy_limit_gaps_through_at_the_open() -> None:
    batch = _match_limit(_limit_order(), _bar(open="10.00", high="10.4", low="9.90"))
    assert len(batch.fills) == 1
    fill = batch.fills[0]
    assert fill.price == Decimal("10.00")
    assert fill.market_price == Decimal("10.00")
    assert fill.fill_model == FILL_MODEL_LIMIT
    assert fill.order_price == Decimal("10.12")
    # no slippage: gross 500 x 10.00 = 5000, fee = 5 (floor), cash -5005
    assert fill.gross == Decimal("5000.00")
    assert fill.fee == Decimal("5.00")
    assert fill.cash_impact == Decimal("-5005.00")


def test_buy_limit_fills_at_the_limit_when_touched_intraday() -> None:
    batch = _match_limit(_limit_order(), _bar(open="10.20", high="10.4", low="10.10"))
    fill = batch.fills[0]
    assert fill.price == Decimal("10.12")
    assert fill.gross == Decimal("5060.00")
    # 5060 x 0.00026 = 1.32 < 5 floor
    assert fill.fee == Decimal("5.00")
    assert fill.cash_impact == Decimal("-5065.00")


def test_buy_limit_miss_is_a_terminal_refusal() -> None:
    batch = _match_limit(_limit_order(), _bar(open="10.20", high="10.4", low="10.13"))
    assert not batch.fills
    assert [r.reason_code for r in batch.rejections] == [REASON_LIMIT_NOT_TOUCHED]
    assert batch.rejections[0].detail["order_price"] == Decimal("10.12")


def test_buy_limit_needs_a_readable_low_when_open_is_above() -> None:
    batch = _match_limit(_limit_order(), _bar(open="10.20", high="10.4", low=None))
    assert not batch.fills
    assert [r.reason_code for r in batch.rejections] == ["session_bar_missing"]


def test_sell_limit_gaps_up_at_the_open() -> None:
    batch = _match_limit(
        _limit_order(side="sell", intent="reduce", order_price="10.30"),
        _bar(open="10.40", high="10.5", low="10.2"),
    )
    fill = batch.fills[0]
    assert fill.price == Decimal("10.40")
    assert fill.fill_model == FILL_MODEL_LIMIT
    assert fill.order_price == Decimal("10.30")
    assert fill.gross == Decimal("5200.00")
    assert fill.fee == Decimal("2.60")  # 5200 x 0.0005
    assert fill.cash_impact == Decimal("5197.40")


def test_sell_limit_fills_at_the_limit_and_misses_are_refused() -> None:
    touched = _match_limit(
        _limit_order(side="sell", intent="reduce", order_price="10.30"),
        _bar(open="10.20", high="10.32", low="10.1"),
    )
    assert touched.fills[0].price == Decimal("10.30")
    missed = _match_limit(
        _limit_order(side="sell", intent="reduce", order_price="10.30"),
        _bar(open="10.20", high="10.29", low="10.1"),
    )
    assert not missed.fills
    assert [r.reason_code for r in missed.rejections] == [REASON_LIMIT_NOT_TOUCHED]


def test_close_basis_limit_leg_stays_on_the_legacy_benchmark() -> None:
    order = _limit_order()
    # a close-basis fill needs a same-day order (preopen/intraday decision)
    order = PaperOrder(
        order_id=order.order_id,
        account_id=order.account_id,
        symbol=order.symbol,
        side=order.side,
        intent=order.intent,
        quantity=order.quantity,
        trade_date=NEXT_DATE,
        session="preopen",
        created_at=order.created_at,
        report_id=order.report_id,
        limit_low=order.limit_low,
        limit_high=order.limit_high,
        reference_price=order.reference_price,
        order_price=order.order_price,
        order_style=order.order_style,
        invalidation=order.invalidation,
    )
    account = _account()
    batch = match_orders(
        [order],
        account=account,
        policy=_policy(),
        bars={SYMBOL: _bar(open="10.20", high="10.4", low="10.10", close="10.30")},
        trade_date=NEXT_DATE,
        fill_basis=FILL_BASIS_CLOSE,
        already_filled=frozenset(),
    )
    assert len(batch.fills) == 1
    fill = batch.fills[0]
    # close 10.30 x 1.001 slippage — the touch model is previous-close only
    assert fill.price == Decimal("10.30") * (Decimal("1") + SLIPPAGE)
    assert fill.fill_model == FILL_MODEL_LEGACY
    assert fill.order_price is None


def test_fill_roundtrip_carries_pricing_fields() -> None:
    batch = _match_limit(_limit_order(), _bar(open="10.00", high="10.4", low="9.90"))
    fill = batch.fills[0]
    payload = json.loads(json.dumps(fill.to_dict()))
    assert payload["fill_model"] == FILL_MODEL_LIMIT
    assert (
        payload["order_price"] == "10.00"
        or Decimal(str(payload["order_price"])) == fill.order_price
    )
    restored = Fill.from_dict(payload)
    assert restored == fill
    legacy = Fill.from_dict(
        {k: v for k, v in payload.items() if k not in {"fill_model", "order_price"}}
    )
    assert legacy.fill_model is None and legacy.order_price is None


# --------------------------------------------------------------------------- #
# carryover: an expired limit report is terminal, not re-scanned
# --------------------------------------------------------------------------- #


def _write_report(run_root, day: str, session: str, report: dict[str, Any]) -> None:
    run_dir = run_root / f"{day}-{session}-x"
    run_dir.mkdir(parents=True)
    raw = json.dumps(report, ensure_ascii=False).encode("utf-8")
    (run_dir / "report.json").write_bytes(raw)
    (run_dir / "report.json.sha256").write_text(
        hashlib.sha256(raw).hexdigest(), encoding="utf-8"
    )


def _fillable_report(report_id: str) -> dict[str, Any]:
    return {
        "report_id": report_id,
        "execution_plans": [
            {
                "symbol": SYMBOL,
                "plan": {
                    "action_type": "open",
                    "order_side": "buy",
                    "executable": True,
                    "size": 500,
                    "entry_band": [10.0, 10.5],
                    "invalidation": 9.5,
                    "reason_codes": [],
                    "research_only": True,
                },
            }
        ],
    }


def test_collect_carryover_skips_terminal_limit_not_touched_reports(tmp_path) -> None:
    from panfeng.data.time_context import TradingCalendar
    from tools.paper_round import _collect_carryover

    run_root = tmp_path / "v2"
    ended_id = "2026-10-15-intraday-touched-never"
    pending_id = "2026-10-16-intraday-still-owed"
    _write_report(run_root, "2026-10-15", "intraday", _fillable_report(ended_id))
    _write_report(run_root, "2026-10-16", "intraday", _fillable_report(pending_id))

    # 10-16's round recorded limit_not_touched for the 10-15 report's order.
    paper_dir = run_root / "2026-10-16-paper"
    paper_dir.mkdir(parents=True)
    (paper_dir / "paper_round.json").write_text(
        json.dumps(
            {
                "order_batches": [
                    {
                        "report_id": ended_id,
                        "orders": [{"order_id": "po-expired", "symbol": SYMBOL}],
                    }
                ],
                "fill_batches": [
                    {
                        "rejections": [
                            {
                                "order_id": "po-expired",
                                "reason_code": "limit_not_touched",
                            }
                        ]
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    calendar = TradingCalendar(
        {
            "2026-10-15": ("preopen", "intraday", "close"),
            "2026-10-16": ("preopen", "intraday", "close"),
            "2026-10-19": ("preopen", "intraday", "close"),
        }
    )
    from datetime import date

    collected = _collect_carryover(run_root, calendar, date(2026, 10, 19))
    ids = [report["report_id"] for _, _, report in collected]
    assert ended_id not in ids
    assert pending_id in ids
