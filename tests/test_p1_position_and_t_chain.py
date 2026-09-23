"""P1-3 position state machine + P1-4 two-leg T, driven by a real lot ledger.

``tests/test_position_state.py`` covers the state machine on its own and
``tests/test_t_execution_state_machine.py`` covers the T legs on their own.
Both hand-build their inputs, which is exactly how a mismatch between the
machine and the ledger can survive: the test passes because the test wrote the
string the machine expected, not because the machine reads what the ledger
stores.

That already happened once.  The core-lot guard compared
``holding_horizon == "long_position"`` while the lot ledger only ever stores
``cycle_position`` / ``swing_position`` / ``tactical_position``, so the guard
never fired against a real position.  The same trap existed for ``role``: lots
are canonicalised to ``core_position``, but the machine compared raw
``"core"``.

So every input in this file is **taken from a real ledger lot**, never typed
by hand.  If the two sides ever drift again, these tests fail.

Covered here:

- **P1-3**  role -> horizon -> structure -> risk -> sector -> action ordering;
  core long lots survive a short-term break; structure failure outranks any
  narrative; replays survive a restart; exits consume only sellable lots.
- **P1-4**  positive T buys then sells existing lots, inverse T sells then buys
  back; a T never touches core; no sellable base means no T.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.portfolio.position_state import (
    EXITED,
    HOLDING,
    MA5_BREAK_WATCH,
    TEMPORARY_EXIT,
    PositionStateInput,
    allows_new_entry,
    next_position_state,
    replay_states,
)
from panfeng.portfolio.t1 import (
    TActionPlan,
    TRejection,
    build_t_action_plan,
)


TZ = ZoneInfo("Asia/Shanghai")
SYMBOL = "600000.SH"


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-21": ("close",),
            "2026-09-22": ("preopen", "intraday", "close"),
            "2026-09-23": ("preopen", "intraday", "close"),
            "2026-09-24": ("preopen", "intraday", "close"),
        }
    )


def buy(
    tx_id: str,
    *,
    day: int = 21,
    role: str,
    strategy_id: str,
    horizon: str,
    quantity: int = 300,
    price: str = "10",
) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=tx_id,
        symbol=SYMBOL,
        side="buy",
        quantity=quantity,
        price=Decimal(price),
        executed_at=ts(day, 10, 0),
        role=role,
        strategy_id=strategy_id,
        reconciliation_source="broker_import",
        account_id="paper-account-001",
        holding_horizon=horizon,
        source_action_id=None,
        fee=Decimal("0"),
    )


def sell(
    tx_id: str,
    *,
    day: int,
    role: str,
    strategy_id: str,
    horizon: str,
    quantity: int,
    price: str = "10",
) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=tx_id,
        symbol=SYMBOL,
        side="sell",
        quantity=quantity,
        price=Decimal(price),
        executed_at=ts(day, 14, 0),
        role=role,
        strategy_id=strategy_id,
        reconciliation_source="broker_import",
        account_id="paper-account-001",
        holding_horizon=horizon,
        source_action_id=None,
        fee=Decimal("0"),
    )


def lot_of(ledger: LotLedger, tx_id: str) -> Any:
    """The persisted lot for ``tx_id``, i.e. the canonical values a lot carries."""
    snapshot = ledger.snapshot_at(ts(23, 15, 0))
    position = snapshot.position(SYMBOL)
    assert position is not None
    # Lots identify themselves by ``lot_id`` spelled "<transaction id>:lot".
    wanted = f"{tx_id}:lot"
    for lot in position.lots:
        if lot.lot_id == wanted:
            return lot
    raise AssertionError(f"no lot for {tx_id}")


def evidence_for(lot: Any, **overrides: Any) -> PositionStateInput:
    """Build state-machine input from **real ledger values**, never literals.

    Role and horizon come off the lot exactly as the ledger stores them, which
    is what makes a role/horizon mismatch between the two components visible.
    """

    fields: dict[str, Any] = {"role": lot.role, "holding_horizon": lot.holding_horizon}
    fields.update(overrides)
    return PositionStateInput(**fields)


# --------------------------------------------------------------------------- #
# P1-3 — position state machine driven by real lots
# --------------------------------------------------------------------------- #


def test_p1_3_core_long_lot_survives_a_short_term_break() -> None:
    """A core lot on a cycle horizon is only watched when MA5 breaks.

    This is the regression for the mismatch this file exists because of: the
    guard used to compare ``long_position``, which no lot ever carries, so a
    real core/cycle lot fell through to ``TEMPORARY_EXIT`` and gave up exactly
    the exposure the thesis is about.
    """

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-core",
            role="core",
            strategy_id="trend_core",
            horizon="cycle_position",
            quantity=300,
        )
    )

    lot = lot_of(ledger, "tx-core")
    # Values straight off the lot -- no literals that could mask a drift.
    assert lot.role == "core_position"
    assert lot.holding_horizon == "cycle_position"

    state = next_position_state(
        HOLDING, evidence_for(lot, ma5_broken=True), trade_date="2026-09-22"
    )
    assert state.current == MA5_BREAK_WATCH
    assert "ma5_broken" in state.trigger_facts


def test_p1_3_trading_lot_on_the_same_break_gives_up_the_mobile_part() -> None:
    """Same evidence, different lots: a trading/swing lot does exit."""

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-trading",
            role="trading",
            strategy_id="swing_trade",
            horizon="swing_position",
            quantity=300,
        )
    )

    lot = lot_of(ledger, "tx-trading")
    state = next_position_state(
        HOLDING, evidence_for(lot, ma5_broken=True), trade_date="2026-09-22"
    )
    assert state.current == TEMPORARY_EXIT
    # Giving up the mobile part is not a licence to open new exposure.
    assert allows_new_entry(TEMPORARY_EXIT) is False


def test_p1_3_structure_failure_outranks_the_role_protection() -> None:
    """The core guard protects against *short-term* damage only.

    Once the price structure itself fails there is nothing left to protect:
    the core guard must not become a way to hold a broken position.
    """

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-core",
            role="core",
            strategy_id="trend_core",
            horizon="cycle_position",
            quantity=300,
        )
    )
    lot = lot_of(ledger, "tx-core")

    state = next_position_state(
        HOLDING,
        evidence_for(
            lot,
            ma5_broken=True,
            structure_invalidated=True,
            structure_repaired=False,
        ),
        trade_date="2026-09-22",
    )
    assert state.current == EXITED
    assert allows_new_entry(EXITED) is False


def test_p1_3_auxiliary_reading_alone_never_moves_a_real_lot() -> None:
    """Intraday confirmation and platform support with no damage keep it held."""

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-core",
            role="core",
            strategy_id="trend_core",
            horizon="cycle_position",
            quantity=300,
        )
    )
    lot = lot_of(ledger, "tx-core")

    state = next_position_state(
        HOLDING,
        evidence_for(lot, intraday_confirmed=True, ma20_or_platform_holding=True),
        trade_date="2026-09-22",
    )
    assert state.current == HOLDING


def test_p1_3_replay_across_sessions_is_restartable() -> None:
    """Driving the same lot through consecutive sessions is reproducible."""

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-core",
            role="core",
            strategy_id="trend_core",
            horizon="cycle_position",
            quantity=300,
        )
    )
    lot = lot_of(ledger, "tx-core")

    steps = [
        ("2026-09-21", evidence_for(lot)),
        ("2026-09-22", evidence_for(lot, ma5_broken=True)),
        ("2026-09-23", evidence_for(lot, ma5_broken=True, structure_invalidated=True)),
    ]
    first = replay_states(HOLDING, steps, lot_references=("tx-core:lot",))
    second = replay_states(HOLDING, steps, lot_references=("tx-core:lot",))

    assert first == second
    assert [step.current for step in first] == [HOLDING, MA5_BREAK_WATCH, EXITED]
    assert all(step.lot_references == ("tx-core:lot",) for step in first)


def test_p1_3_exit_consumes_only_sellable_lots_and_leaves_locked_alone() -> None:
    """Exiting sells what is sellable; today's buy stays locked for tomorrow."""

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-old",
            day=21,
            role="trading",
            strategy_id="swing_trade",
            horizon="swing_position",
            quantity=300,
        )
    )
    ledger.record(
        buy(
            "tx-today",
            day=22,
            role="trading",
            strategy_id="swing_trade",
            horizon="swing_position",
            quantity=200,
        )
    )

    snapshot = ledger.snapshot_at(ts(22, 15, 0))
    position = snapshot.position(SYMBOL)
    assert position is not None
    assert position.sellable_quantity == 300
    assert position.locked_quantity == 200

    # Sell exactly the sellable part; the locked lot cannot be touched today.
    ledger.record(
        sell(
            "tx-exit",
            day=22,
            role="trading",
            strategy_id="swing_trade",
            horizon="swing_position",
            quantity=300,
        )
    )
    after = ledger.snapshot_at(ts(22, 15, 30))
    position_after = after.position(SYMBOL)
    assert position_after is not None
    assert position_after.total_quantity == 200  # only the locked lot remains
    assert position_after.locked_quantity == 200
    assert position_after.sellable_quantity == 0


# --------------------------------------------------------------------------- #
# P1-4 — two-leg T against real lots
# --------------------------------------------------------------------------- #


def _t_position(ledger: LotLedger, at: datetime):
    from panfeng.portfolio.t1 import T1Position

    snapshot = ledger.snapshot_at(at)
    position = snapshot.position(SYMBOL)
    return T1Position(
        SYMBOL,
        position.sellable_quantity if position else 0,
        position.locked_quantity if position else 0,
        snapshot.cash_balance,
    )


def market(*, last_price: str = "10"):
    from panfeng.portfolio.t1 import MarketSession

    return MarketSession(
        symbol=SYMBOL, as_of=ts(22, 14), last_price=Decimal(last_price)
    )


def scenarios():
    from panfeng.portfolio.t1 import NextDayScenario, NextDayScenarios

    def one(kind: str) -> NextDayScenario:
        return NextDayScenario(
            kind,
            trigger=f"{kind} 触发",
            wait="按计划处理",
            cancel="取消条件",
            invalidation="跌破失效位",
            becomes_sellable="次日开盘起可卖",
        )

    return NextDayScenarios(
        gap_up=one("high_open"),
        flat_open=one("flat_open"),
        gap_down=one("low_open"),
    )


def _positive_t_plan(ledger: LotLedger, *, desired: int = 200):
    return build_t_action_plan(
        kind="positive_t",
        state=_t_position(ledger, ts(22, 14)),
        market=market(),
        desired_quantity=desired,
        sellable_core=0,
        entry_band=(Decimal("9.8"), Decimal("10.2")),
        pressure=Decimal("11.0"),
        invalidation=Decimal("9.0"),
        next_day_scenarios=scenarios(),
    )


def test_p1_4_positive_t_buys_first_then_sells_an_existing_lot() -> None:
    """Positive T against a real ledger: buy leg first, sell leg second."""

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-base",
            day=21,
            role="trading",
            strategy_id="swing_trade",
            horizon="swing_position",
            quantity=500,
        )
    )

    plan = _positive_t_plan(ledger, desired=200)
    assert isinstance(plan, TActionPlan)
    assert plan.first_leg.side == "buy"
    assert plan.second_leg.side == "sell"
    # The sell leg only ever sells what was already sellable.
    assert plan.second_leg.quantity <= 500


def test_p1_4_positive_t_buy_lot_is_locked_until_the_next_session() -> None:
    """Recording the buy leg leaves the new lot unsellable for the rest of today."""

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-base",
            day=21,
            role="trading",
            strategy_id="swing_trade",
            horizon="swing_position",
            quantity=500,
        )
    )
    plan = _positive_t_plan(ledger, desired=200)
    assert isinstance(plan, TActionPlan)

    ledger.record(
        buy(
            "tx-t-buy",
            day=22,
            role="trading",
            strategy_id="swing_trade",
            horizon="tactical_position",
            quantity=plan.first_leg.quantity,
        )
    )

    same_day = ledger.snapshot_at(ts(22, 15, 0)).position(SYMBOL)
    assert same_day is not None
    assert same_day.locked_quantity == plan.first_leg.quantity

    next_day = ledger.snapshot_at(ts(23, 10, 0)).position(SYMBOL)
    assert next_day is not None
    assert next_day.sellable_quantity == 500 + plan.first_leg.quantity


def test_p1_4_inverse_t_sells_first_and_buys_back() -> None:
    """Inverse T against real lots: the first leg is the sell, capped by what
    is actually sellable."""

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-mobile",
            day=21,
            role="trading",
            strategy_id="swing_trade",
            horizon="tactical_position",
            quantity=300,
        )
    )

    plan = build_t_action_plan(
        kind="inverse_t",
        state=_t_position(ledger, ts(22, 14)),
        market=market(),
        desired_quantity=200,
        sellable_core=0,
        entry_band=(Decimal("9.8"), Decimal("10.2")),
        pressure=Decimal("11.0"),
        invalidation=Decimal("9.0"),
        next_day_scenarios=scenarios(),
    )
    assert isinstance(plan, TActionPlan)
    assert plan.first_leg.side == "sell"
    assert plan.second_leg.side == "buy"
    assert plan.first_leg.quantity <= 300


def test_p1_4_a_t_never_consumes_the_core_lot() -> None:
    """A core lot must survive a T built over the same symbol."""

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-core",
            day=21,
            role="core",
            strategy_id="trend_core",
            horizon="cycle_position",
            quantity=300,
        )
    )
    ledger.record(
        buy(
            "tx-mobile",
            day=21,
            role="trading",
            strategy_id="swing_trade",
            horizon="tactical_position",
            quantity=300,
        )
    )

    snapshot = ledger.snapshot_at(ts(22, 14, 0))
    position = snapshot.position(SYMBOL)
    assert position is not None

    # Everything sellable is the trading lot; core is declared as off limits.
    plan = build_t_action_plan(
        kind="inverse_t",
        state=_t_position(ledger, ts(22, 14)),
        market=market(),
        desired_quantity=200,
        sellable_core=position.core_quantity,
        entry_band=(Decimal("9.8"), Decimal("10.2")),
        pressure=Decimal("11.0"),
        invalidation=Decimal("9.0"),
        next_day_scenarios=scenarios(),
    )
    assert isinstance(plan, TActionPlan)
    assert plan.first_leg.quantity <= position.trading_quantity

    core_lot = lot_of(ledger, "tx-core")
    assert core_lot.role == "core_position"


def test_p1_4_no_sellable_base_refuses_to_fabricate_a_t() -> None:
    """Only a locked lot: nothing is sellable, so there is no T to plan."""

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-today",
            day=22,
            role="trading",
            strategy_id="swing_trade",
            horizon="tactical_position",
            quantity=300,
        )
    )

    plan = build_t_action_plan(
        kind="positive_t",
        state=_t_position(ledger, ts(22, 14)),
        market=market(),
        desired_quantity=200,
        sellable_core=0,
        entry_band=(Decimal("9.8"), Decimal("10.2")),
        pressure=Decimal("11.0"),
        invalidation=Decimal("9.0"),
        next_day_scenarios=scenarios(),
    )
    assert isinstance(plan, TRejection)
    assert "missing_sellable_base" in plan.reason_codes


# --------------------------------------------------------------------------- #
# Combined: the state machine and the T plan agree about one real position
# --------------------------------------------------------------------------- #


def test_p1_3_and_p1_4_agree_on_one_real_position() -> None:
    """One position, both components reading it.

    A sellable trading lot powers a T; the same evidence that would damage MA5
    moves that lot to a temporary exit, which then forbids opening new size --
    including the T's buy leg.  If the two components disagreed about what is
    sellable, this is where it would show.
    """

    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    ledger.record(
        buy(
            "tx-mobile",
            day=21,
            role="trading",
            strategy_id="swing_trade",
            horizon="tactical_position",
            quantity=300,
        )
    )

    lot = lot_of(ledger, "tx-mobile")

    # Healthy: the lot is sellable and a T can be planned on it.
    position = ledger.snapshot_at(ts(22, 14, 0)).position(SYMBOL)
    assert position is not None
    assert position.sellable_quantity == 300
    healthy_plan = build_t_action_plan(
        kind="inverse_t",
        state=_t_position(ledger, ts(22, 14)),
        market=market(),
        desired_quantity=200,
        sellable_core=0,
        entry_band=(Decimal("9.8"), Decimal("10.2")),
        pressure=Decimal("11.0"),
        invalidation=Decimal("9.0"),
        next_day_scenarios=scenarios(),
    )
    assert isinstance(healthy_plan, TActionPlan)
    assert healthy_plan.executable is True

    # Damaged: the same lot, real ledger values, now breaks MA5.
    damaged = next_position_state(
        HOLDING, evidence_for(lot, ma5_broken=True), trade_date="2026-09-22"
    )
    assert damaged.current == TEMPORARY_EXIT
    # Once the position has given up its mobile part, no new size may open.
    assert allows_new_entry(damaged.current) is False
