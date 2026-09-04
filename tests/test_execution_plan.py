from panfeng.reports.action_plan import build_action_plan
from panfeng.reports.execution_plan import project_execution_plan


def test_execution_projection_contains_t1_and_next_day_fields():
    action = build_action_plan(
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.5),
        no_chase=False,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=("e1",),
    )
    plan = project_execution_plan(
        action,
        size=200,
        sellable_quantity=500,
        locked_quantity=500,
        intraday_evidence_status="available",
        next_day_plan="high_open",
    )
    assert plan.executable is True
    assert plan.sellable_quantity == 500 and plan.locked_quantity == 500
    assert plan.next_day_plan == "high_open"


def test_blocked_intraday_never_projects_executable():
    action = build_action_plan(
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.5),
        no_chase=False,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=("e1",),
    )
    plan = project_execution_plan(
        action,
        size=200,
        sellable_quantity=0,
        locked_quantity=0,
        intraday_evidence_status="diverged",
        next_day_plan="flat_open",
    )
    assert plan.executable is False
