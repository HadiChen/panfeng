"""Batch 7: price levels, no-chase and next-day completeness in the plan projection.

File name follows the batch 7 file list in
``docs/v2/implementation-plan/end-to-end/04-batches-3-to-12.md``.

What these pin down, and why:

- A buy that does not carry coherent levels (invalidation, entry band,
  pressure) is not executable.  Without them there is no answer to "when is
  this wrong" or "when is it no longer worth it".
- A new or locked lot without all three next-day scenarios is not executable.
  The plan has to survive the overnight gap, not just the entry.
- Both kinds of T owe a next-day plan too, because each contains a buy leg.
- Sells do not depend on an entry band, and do not create a new lot, so they
  are not held to the next-day requirement.
- ``no_chase`` survives projection - it is set upstream when price is already
  overextended, and dropping it here would turn a warning back into an order.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from panfeng.portfolio.t1 import (
    FLAT_OPEN,
    HIGH_OPEN,
    LOW_OPEN,
    NextDayScenario,
    NextDayScenarios,
)
from panfeng.reports.execution_plan import project_execution_plan
from panfeng.risk.action_plan import build_action_plan


TZ = ZoneInfo("Asia/Shanghai")


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def scenarios() -> NextDayScenarios:
    def one(kind: str, trigger: str) -> NextDayScenario:
        return NextDayScenario(
            kind,
            trigger=trigger,
            wait="等待确认",
            cancel="板块同步转弱",
            invalidation="跌破失效位离场",
            becomes_sellable="次日开盘起可卖",
        )

    return NextDayScenarios(
        gap_up=one(HIGH_OPEN, "高开超过前收盘 2%"),
        flat_open=one(FLAT_OPEN, "平开于前收盘正负 1% 内"),
        gap_down=one(LOW_OPEN, "低开超过前收盘 2%"),
    )


def action(
    *,
    action: str = "open",
    classification: str = "confirmed_entry",
    entry_band: tuple[float, float] | None = (10.0, 10.5),
    no_chase: bool = False,
    pressure: float | None = 11.0,
    invalidation: float | None = 9.5,
    position_precondition: str = "flat",
    sellable_quantity: int | None = None,
    blocking_reasons: tuple[str, ...] = (),
):
    optional: dict[str, Any] = {}
    if sellable_quantity is not None:
        optional["sellable_quantity"] = sellable_quantity
    return build_action_plan(
        action_plan_id=f"{action}:600000.SH:plan",
        action=action,
        classification=classification,
        entry_band=entry_band,
        no_chase=no_chase,
        pressure=pressure,
        invalidation=invalidation,
        position_precondition=position_precondition,
        evidence_refs=("evidence:entry",),
        blocking_reasons=blocking_reasons,
        **optional,
        generated_at=ts(2, 15),
        as_of=ts(2, 14, 55),
        source="hithink",
        data_date="2026-09-02",
        confidence=0.8,
    )


def project(plan, *, next_day=None, **kwargs):
    return project_execution_plan(
        plan,
        size=kwargs.pop("size", 100),
        sellable_quantity=kwargs.pop("sellable_quantity", 0),
        locked_quantity=kwargs.pop("locked_quantity", 0),
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=next_day,
        **kwargs,
    )


# --------------------------------------------------------------------------- #
# Price levels
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "pressure,invalidation",
    [(None, 9.5), (11.0, None), (None, None)],
)
def test_a_buy_without_complete_levels_is_not_executable(pressure, invalidation):
    plan = project(
        action(pressure=pressure, invalidation=invalidation),
        next_day=scenarios(),
    )

    assert plan.executable is False
    assert "required_action_levels_missing" in plan.reason_codes


def test_an_inverted_entry_band_is_not_executable():
    plan = project(action(entry_band=(10.5, 10.0)), next_day=scenarios())

    assert plan.executable is False
    assert "invalid_entry_band" in plan.reason_codes


# --------------------------------------------------------------------------- #
# Next-day completeness
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("kind", ["open", "add"])
def test_a_buy_without_all_three_scenarios_is_not_executable(kind):
    plan = project(action(action=kind))

    assert plan.executable is False
    assert "next_day_scenarios_missing" in plan.reason_codes


@pytest.mark.parametrize("kind", ["positive_t", "inverse_t"])
def test_a_t_action_without_next_day_scenarios_is_not_executable(kind):
    plan = project(
        action(
            action=kind,
            classification="hold_manage",
            position_precondition="long",
            sellable_quantity=200,
        ),
        size=100,
        sellable_quantity=200,
    )

    assert plan.executable is False
    assert "next_day_scenarios_missing" in plan.reason_codes


def test_a_t_action_with_all_three_scenarios_is_executable():
    plan = project(
        action(
            action="positive_t",
            classification="hold_manage",
            position_precondition="long",
            sellable_quantity=200,
        ),
        size=100,
        sellable_quantity=200,
        next_day=scenarios(),
    )

    assert plan.executable is True


@pytest.mark.parametrize(
    "kind,classification",
    [("reduce", "hold_manage"), ("exit", "temporary_exit_watch")],
)
def test_sells_are_not_held_to_the_next_day_requirement(kind, classification):
    plan = project(
        action(
            action=kind,
            classification=classification,
            entry_band=None,
            pressure=None,
            invalidation=None,
            position_precondition="long",
            sellable_quantity=200,
        ),
        size=100,
        sellable_quantity=200,
    )

    assert plan.executable is True
    assert "next_day_scenarios_missing" not in plan.reason_codes


def test_all_three_scenarios_are_projected():
    plan = project(action(), next_day=scenarios())

    payload = plan.to_dict()
    assert payload["next_day_scenarios"] == ["high_open", "flat_open", "low_open"]


# --------------------------------------------------------------------------- #
# No chase
# --------------------------------------------------------------------------- #


def test_no_chase_survives_projection():
    plan = project(action(no_chase=True), next_day=scenarios())

    assert plan.no_chase is True


def test_a_no_chase_plan_still_carries_its_reason_when_blocked():
    plan = project(
        action(no_chase=True, blocking_reasons=("overextended",)),
        next_day=scenarios(),
    )

    assert plan.executable is False
    assert "overextended" in plan.reason_codes
