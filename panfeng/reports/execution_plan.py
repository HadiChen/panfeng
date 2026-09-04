from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class ExecutionPlan:
    action_type: str
    trigger_price: float | None
    entry_band: tuple[float, float] | None
    no_chase: bool
    pressure: float | None
    invalidation: float | None
    size: int
    sellable_quantity: int
    locked_quantity: int
    intraday_evidence_status: str
    next_day_plan: str
    executable: bool
    reason_codes: tuple[str, ...]
    research_only: bool = True


def project_execution_plan(
    action_plan: object,
    *,
    size: int,
    sellable_quantity: int,
    locked_quantity: int,
    intraday_evidence_status: str,
    next_day_plan: str,
) -> ExecutionPlan:
    values = action_plan
    reasons: list[str] = []
    action = getattr(values, "action", getattr(values, "action_type", "no_action"))
    action = getattr(action, "value", action)
    entry = getattr(values, "entry_band", None)
    executable = bool(getattr(values, "executable", False))
    if not executable:
        reasons.append("action_plan_blocked")
    if intraday_evidence_status != "available":
        executable = False
        reasons.append("intraday_evidence_blocked")
    return ExecutionPlan(
        action,
        getattr(values, "trigger_price", None),
        entry,
        bool(getattr(values, "no_chase", False)),
        getattr(values, "pressure", None),
        getattr(values, "invalidation", None),
        max(0, size),
        max(0, sellable_quantity),
        max(0, locked_quantity),
        intraday_evidence_status,
        next_day_plan,
        executable,
        tuple(dict.fromkeys(reasons)),
    )
