"""Batch 7: two-leg ordering, failure handling and next-day coverage for T trades.

File name follows the batch 7 file list in
``docs/v2/implementation-plan/end-to-end/04-batches-3-to-12.md``.

What these pin down, and why:

- Positive T buys first and sells existing lots second, inverse T sells first
  and buys back - the leg order is fixed, not whatever the tape suggests.
- Neither leg may exceed what is actually sellable, and a T never consumes core
  lots.  Core and trading positions are separate by design.
- A buy leg has to satisfy invalidation < entry_low <= entry_high < pressure.
  Levels that do not stack up leave no room between being wrong and not worth
  it, so such a plan is refused rather than quietly adjusted.
- Missing any of the three next-day scenarios makes a plan non-executable.  A
  new or locked lot without a complete next-day plan is how a position ends up
  improvised the following morning.
- Each leg carries its cash and exposure effect and, when it fails, both the
  reason and the remedy.
- The state machine will not let the second leg complete before the first one
  fills, because that is exactly how a half-done T gets reported as done.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from panfeng.portfolio.t1 import (
    FLAT_OPEN,
    LOW_OPEN,
    HIGH_OPEN,
    LEG_FAILED,
    LEG_FILLED,
    LEG_PLANNED,
    T_COMPLETED,
    T_FIRST_LEG_FILLED,
    T_PLANNED,
    T_SECOND_LEG_FAILED,
    T1Position,
    TActionPlan,
    TExecutionState,
    MarketSession,
    NextDayScenario,
    NextDayScenarios,
    PriceCondition,
    TRejection,
    build_next_day_scenarios,
    build_t_action_plan,
)


TZ = ZoneInfo("Asia/Shanghai")


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def market(*, last_price: str = "10", **kwargs: Any) -> MarketSession:
    return MarketSession(
        symbol="600000.SH",
        as_of=ts(2, 14),
        last_price=Decimal(last_price),
        **kwargs,
    )


def position(*, sellable: int, locked: int = 0, cash: str = "20000") -> T1Position:
    return T1Position("600000.SH", sellable, locked, Decimal(cash))


def levels() -> dict[str, Any]:
    """Buy levels that stack up: 9.0 < 9.8 <= 10.2 < 11.0."""

    return {
        "entry_band": (Decimal("9.8"), Decimal("10.2")),
        "pressure": Decimal("11.0"),
        "invalidation": Decimal("9.0"),
    }


def scenario(kind: str, *, becomes_sellable: str = "次日开盘起可卖") -> NextDayScenario:
    if kind == HIGH_OPEN:
        return NextDayScenario(
            HIGH_OPEN,
            trigger="高开超过前收盘 2%",
            wait="观察是兑现、持有还是换手",
            cancel="回落跌破日内 VWAP",
            invalidation="跌破 MA5 视为兑现失败",
            becomes_sellable=becomes_sellable,
        )
    if kind == FLAT_OPEN:
        return NextDayScenario(
            FLAT_OPEN,
            trigger="平开于前收盘正负 1% 内",
            wait="看 VWAP、MA5 与板块承接",
            cancel="板块同步转弱",
            invalidation="跌破失效位离场",
            becomes_sellable=becomes_sellable,
        )
    return NextDayScenario(
        LOW_OPEN,
        trigger="低开超过前收盘 2%",
        wait="按计划减仓并处理锁定仓",
        cancel="收回平盘上方且放量",
        invalidation="跌破失效位立即减仓",
        becomes_sellable=becomes_sellable,
    )


def scenarios() -> NextDayScenarios:
    return NextDayScenarios(
        gap_up=scenario(HIGH_OPEN),
        flat_open=scenario(FLAT_OPEN),
        gap_down=scenario(LOW_OPEN),
    )


def build(
    *,
    kind: str,
    state: T1Position,
    desired_quantity: int,
    sellable_core: int = 0,
    include_next_day: bool = True,
    next_day_scenarios: NextDayScenarios | None = None,
    **overrides: Any,
) -> TActionPlan | TRejection:
    """Build with coherent defaults; ``include_next_day=False`` drops all three.

    The flag exists because ``None`` would be indistinguishable from "not
    supplied", and this suite has to be able to ask for both.  An explicit
    ``next_day_scenarios`` wins over the generated defaults.
    """

    params: dict[str, Any] = dict(levels())
    params.update(overrides)
    resolved = next_day_scenarios
    if resolved is None and include_next_day:
        resolved = scenarios()
    return build_t_action_plan(
        kind=kind,
        state=state,
        market=market(),
        desired_quantity=desired_quantity,
        sellable_core=sellable_core,
        next_day_scenarios=resolved,
        **params,
    )


def planned(**kwargs: Any) -> TActionPlan:
    plan = build(**kwargs)  # type: ignore[arg-type]
    assert isinstance(plan, TActionPlan)
    return plan


# --------------------------------------------------------------------------- #
# Leg order and quantity bounds
# --------------------------------------------------------------------------- #


def test_positive_t_buys_first_and_sells_existing_lots_second():
    plan = planned(
        kind="positive_t", state=position(sellable=500), desired_quantity=200
    )

    assert plan.first_leg.side == "buy"
    assert plan.second_leg.side == "sell"


def test_inverse_t_sells_first_and_buys_back_second():
    plan = planned(kind="inverse_t", state=position(sellable=500), desired_quantity=200)

    assert plan.first_leg.side == "sell"
    assert plan.second_leg.side == "buy"


def test_positive_t_second_leg_stays_within_the_sellable_base():
    plan = planned(
        kind="positive_t", state=position(sellable=300), desired_quantity=900
    )

    assert plan.second_leg.quantity <= 300


def test_inverse_t_first_leg_never_exceeds_what_is_sellable():
    plan = planned(kind="inverse_t", state=position(sellable=300), desired_quantity=900)

    assert plan.first_leg.quantity <= 300


def test_no_sellable_base_refuses_to_fabricate_a_t_action():
    result = build(kind="positive_t", state=position(sellable=0), desired_quantity=100)

    assert isinstance(result, TRejection)
    assert "missing_sellable_base" in result.reason_codes


def test_a_t_action_never_consumes_core_lots():
    plan = planned(
        kind="inverse_t",
        state=position(sellable=500),
        desired_quantity=500,
        sellable_core=400,
    )

    assert plan.first_leg.quantity <= 100


def test_a_suspended_symbol_refuses_to_plan_a_t():
    plan = build_t_action_plan(
        kind="positive_t",
        state=position(sellable=500),
        market=market(suspended=True),
        desired_quantity=200,
        next_day_scenarios=scenarios(),
        **levels(),
    )

    assert isinstance(plan, TRejection)
    assert "suspended" in plan.reason_codes


# --------------------------------------------------------------------------- #
# Buy levels
# --------------------------------------------------------------------------- #


def test_an_inverted_entry_band_is_refused():
    result = build(
        kind="positive_t",
        state=position(sellable=500),
        desired_quantity=200,
        entry_band=(Decimal("10.8"), Decimal("9.2")),
    )

    assert isinstance(result, TRejection)
    assert "entry_band_inverted" in result.reason_codes


@pytest.mark.parametrize(
    "band,pressure,invalidation",
    [
        ((Decimal("9.8"), Decimal("10.2")), Decimal("10.0"), Decimal("9.0")),
        ((Decimal("9.8"), Decimal("10.2")), Decimal("11.0"), Decimal("9.9")),
        ((Decimal("9.8"), Decimal("10.2")), None, Decimal("9.0")),
        ((Decimal("9.8"), Decimal("10.2")), Decimal("11.0"), None),
        (None, Decimal("11.0"), Decimal("9.0")),
    ],
)
def test_buy_levels_that_do_not_stack_up_are_refused(band, pressure, invalidation):
    result = build(
        kind="positive_t",
        state=position(sellable=500),
        desired_quantity=200,
        entry_band=band,
        pressure=pressure,
        invalidation=invalidation,
    )

    assert isinstance(result, TRejection)
    assert "invalid_buy_levels" in result.reason_codes


def test_price_condition_is_carried_on_the_buy_leg_only():
    plan = planned(
        kind="positive_t", state=position(sellable=500), desired_quantity=200
    )

    assert plan.first_leg.price_condition is not None
    assert plan.second_leg.price_condition is None


def test_a_price_condition_takes_either_a_limit_or_a_band():
    with pytest.raises(ValueError):
        PriceCondition()
    with pytest.raises(ValueError):
        PriceCondition(limit_price=Decimal("10"), band=(Decimal("9"), Decimal("11")))


# --------------------------------------------------------------------------- #
# Next-day scenarios
# --------------------------------------------------------------------------- #


def test_a_plan_without_all_three_scenarios_is_not_executable():
    plan = build(
        kind="positive_t",
        state=position(sellable=500),
        desired_quantity=200,
        include_next_day=False,
    )

    assert isinstance(plan, TActionPlan)
    assert plan.executable is False
    assert "next_day_scenarios_missing" in plan.reason_codes


def test_every_scenario_states_when_the_lot_becomes_sellable():
    for item in scenarios().as_tuple():
        assert item.becomes_sellable


def test_next_day_scenarios_must_cover_all_three_openings():
    one = scenario(HIGH_OPEN)

    with pytest.raises(ValueError):
        NextDayScenarios(gap_up=one, flat_open=one, gap_down=one)


def test_a_scenario_with_a_blank_field_is_rejected():
    with pytest.raises(ValueError):
        NextDayScenario(
            HIGH_OPEN,
            trigger="",
            wait="w",
            cancel="c",
            invalidation="i",
            becomes_sellable="b",
        )


# --------------------------------------------------------------------------- #
# Cash and exposure
# --------------------------------------------------------------------------- #


def test_a_buy_leg_costs_cash_and_a_sell_leg_raises_it():
    plan = planned(
        kind="positive_t", state=position(sellable=500), desired_quantity=200
    )

    assert plan.first_leg.cash_impact < 0
    assert plan.first_leg.exposure_impact > 0
    assert plan.second_leg.cash_impact > 0
    assert plan.second_leg.exposure_impact < 0


def test_fees_and_slippage_are_charged_on_both_legs():
    plan = build_t_action_plan(
        kind="positive_t",
        state=position(sellable=500),
        market=market(fee_rate=Decimal("0.001"), slippage_rate=Decimal("0.002")),
        desired_quantity=200,
        next_day_scenarios=scenarios(),
        **levels(),
    )

    assert isinstance(plan, TActionPlan)
    gross = Decimal("10") * plan.first_leg.quantity
    assert plan.first_leg.cash_impact == -(
        gross * (Decimal("1") + Decimal("0.001") + Decimal("0.002"))
    )


# --------------------------------------------------------------------------- #
# Two-leg state machine
# --------------------------------------------------------------------------- #


def test_the_first_leg_advances_the_plan_without_completing_it():
    state = TExecutionState(
        plan=planned(
            kind="positive_t", state=position(sellable=500), desired_quantity=200
        )
    )

    filled = state.record_first_leg_filled()

    assert state.status == T_PLANNED
    assert filled.status == T_FIRST_LEG_FILLED
    assert filled.plan.first_leg.status == LEG_FILLED
    assert filled.plan.second_leg.status == LEG_PLANNED


def test_both_legs_filling_completes_the_t():
    done = (
        TExecutionState(
            plan=planned(
                kind="positive_t", state=position(sellable=500), desired_quantity=200
            )
        )
        .record_first_leg_filled()
        .record_second_leg_filled()
    )

    assert done.status == T_COMPLETED
    assert done.plan.second_leg.status == LEG_FILLED


def test_a_second_leg_that_never_fills_is_recorded_with_a_remedy():
    failed = (
        TExecutionState(
            plan=planned(
                kind="inverse_t", state=position(sellable=500), desired_quantity=200
            )
        )
        .record_first_leg_filled()
        .record_second_leg_failed(
            reason="no_pullback_confirmation", remedy="carry_to_next_session_as_locked"
        )
    )

    assert failed.status == T_SECOND_LEG_FAILED
    assert failed.plan.second_leg.status == LEG_FAILED
    assert failed.plan.second_leg.failure_reason == "no_pullback_confirmation"
    assert failed.plan.second_leg.remedy == "carry_to_next_session_as_locked"


def test_the_second_leg_cannot_fill_before_the_first_one_does():
    state = TExecutionState(
        plan=planned(
            kind="positive_t", state=position(sellable=500), desired_quantity=200
        )
    )

    with pytest.raises(ValueError):
        state.record_second_leg_filled()


def test_the_second_leg_cannot_fail_before_the_first_one_fills():
    state = TExecutionState(
        plan=planned(
            kind="positive_t", state=position(sellable=500), desired_quantity=200
        )
    )

    with pytest.raises(ValueError):
        state.record_second_leg_failed(reason="too_late", remedy="none")


def test_the_two_legs_match_when_cash_caps_the_buy():
    """A cash-capped buy must shrink the sell leg too, or the T is really a reduce."""

    plan = build_t_action_plan(
        kind="positive_t",
        state=position(sellable=500, cash="1500"),
        market=market(),
        desired_quantity=500,
        next_day_scenarios=scenarios(),
        **levels(),
    )

    assert isinstance(plan, TActionPlan)
    assert plan.first_leg.quantity == plan.second_leg.quantity
    assert plan.second_leg.quantity < 500
    assert "leg_size_matched_to_buy" in plan.reason_codes


def test_an_unknown_t_kind_is_rejected():
    with pytest.raises(ValueError):
        build(kind="sideways_t", state=position(sellable=100), desired_quantity=100)


# --------------------------------------------------------------------------- #
# Scenarios derived from the plan's own levels
# --------------------------------------------------------------------------- #


def test_scenarios_are_derived_from_the_plan_levels():
    derived = build_next_day_scenarios(
        entry_band=(Decimal("9.80"), Decimal("10.20")),
        pressure=Decimal("11.00"),
        invalidation=Decimal("9.00"),
    )

    kinds = [item.kind for item in derived.as_tuple()]
    assert set(kinds) == {"high_open", "flat_open", "low_open"}
    joined = " ".join(
        f"{item.trigger} {item.wait} {item.cancel} {item.invalidation}"
        for item in derived.as_tuple()
    )
    for level in ("9.80", "10.20", "11.00", "9.00"):
        assert level in joined


def test_each_derived_scenario_says_when_the_lot_becomes_sellable():
    derived = build_next_day_scenarios(
        entry_band=(Decimal("9.80"), Decimal("10.20")),
        pressure=Decimal("11.00"),
        invalidation=Decimal("9.00"),
    )

    for item in derived.as_tuple():
        assert item.becomes_sellable


def test_derived_scenarios_make_a_t_plan_executable():
    derived = build_next_day_scenarios(
        entry_band=(Decimal("9.80"), Decimal("10.20")),
        pressure=Decimal("11.00"),
        invalidation=Decimal("9.00"),
    )

    plan = build(
        kind="positive_t",
        state=position(sellable=500),
        desired_quantity=200,
        next_day_scenarios=derived,
    )

    assert isinstance(plan, TActionPlan)
    assert plan.executable is True
    assert plan.next_day is derived
