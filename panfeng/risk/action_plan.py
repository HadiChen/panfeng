"""Research-only canonical action plan projection."""

from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class ActionPlan:
    action: str
    classification: str
    entry_band: tuple[float, float] | None
    no_chase: bool
    pressure: float | None
    invalidation: float | None
    position_precondition: str
    evidence_refs: tuple[str, ...]
    executable: bool
    reason_codes: tuple[str, ...]
    research_only: bool = True


def build_action_plan(
    *,
    action: str,
    classification: str,
    entry_band: tuple[float, float] | None,
    no_chase: bool,
    pressure: float | None,
    invalidation: float | None,
    position_precondition: str,
    evidence_refs: tuple[str, ...],
    blocking_reasons: tuple[str, ...] = (),
) -> ActionPlan:
    reasons = tuple(dict.fromkeys(blocking_reasons))
    executable = not reasons and action != "no_action" and bool(evidence_refs)
    if action in {"open", "add"} and (
        entry_band is None or pressure is None or invalidation is None
    ):
        reasons = tuple(dict.fromkeys(reasons + ("required_action_levels_missing",)))
        executable = False
    if entry_band is not None and entry_band[0] >= entry_band[1]:
        reasons = tuple(dict.fromkeys(reasons + ("invalid_entry_band",)))
        executable = False
    return ActionPlan(
        action,
        classification,
        entry_band,
        no_chase,
        pressure,
        invalidation,
        position_precondition,
        tuple(evidence_refs),
        executable,
        reasons,
    )
