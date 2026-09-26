"""Unified v2 decision service.

This is the single v2 decision source.  ``run_v2_decision`` loads a frozen
signal-input artifact, resolves the portfolio when bound, runs the frozen v2
pipeline, and projects the per-position actions onto the heartbeat envelope.
No v1 ``scan_records`` logic lives here, and callers must never fall back to a
v1 executable action when this fails: ``available=False`` returns empty actions
and lets the heartbeat degrade.

``tools/heartbeat.py`` and ``tools/v2_decision.py`` both reach the decision
through this module so the decision logic exists in exactly one place.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from panfeng.contracts import ActionType
from panfeng.portfolio.tradability import TradabilityEvidence
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.portfolio.ledger import PortfolioSnapshot
from panfeng.reports.artifacts import project_relative_path
from panfeng.automation.v2_pipeline import (
    build_v2_candidates_from_signal_input,
    frozen_v2_fact_input_from_payload,
    run_frozen_v2_pipeline,
)


def _final_actions(position_actions: Sequence[object]) -> list[Mapping[str, Any]]:
    """Project v2 per-position report rows onto the envelope's final actions.

    v2 emits one ``position_action`` row per candidate, and a row that says
    "do nothing" is still a row.  The envelope's ``final_actions`` means "what
    this run intends to do", and it is bounded by ``MAX_ACTIONS``.  Counting
    ``no_action`` rows as actions would make a quiet day look like a busy one
    and would trip the bound on exactly the days that have nothing to do.

    A row we cannot classify is rejected rather than guessed at: the run
    degrades to ``v2_decision_failed`` instead of publishing a projection
    nobody can explain.
    """
    actions: list[Mapping[str, Any]] = []
    for row in position_actions:
        if not isinstance(row, Mapping):
            raise ValueError("v2 position action is not an object")
        action_type = row.get("action_type")
        if not isinstance(action_type, str):
            raise ValueError("v2 position action has no action_type")
        if action_type == ActionType.NO_ACTION.value:
            continue
        actions.append(row)
    return actions


@dataclass(frozen=True)
class V2DecisionResult:
    """Outcome of a single v2 decision run, ready for the heartbeat envelope."""

    available: bool
    report_actions: list[Mapping[str, Any]]
    decision_status: str
    data_integrity: Mapping[str, Any]
    v2_decision_path: str | None
    v2_decision_conflict_path: str | None
    # The state each held position reached, so the caller can persist it.  This
    # is what turns the next run's ``previous state`` from an assumption into a
    # record, and what makes ``reentry`` reachable at all.
    position_states: tuple[Mapping[str, Any], ...] = ()


def run_v2_decision(
    *,
    final_input_path: Path,
    root: Path,
    trade_date: str,
    session: str,
    run_dir: Path,
    generated_at: datetime,
    portfolio_snapshot: PortfolioSnapshot | None = None,
    budget_context: BudgetContext | None = None,
    budget_policy: BudgetPolicy | None = None,
    risk_budget: Decimal | None = None,
    sector_by_symbol: Mapping[str, str] | None = None,
    previous_position_states: Mapping[str, str] | None = None,
    tradability: Mapping[str, TradabilityEvidence] | None = None,
) -> V2DecisionResult:
    """Run the v2 decision from a frozen signal-input artifact.

    Returns ``available=False`` (with empty actions and a blocked integrity
    record) on any failure so the caller degrades to ``v2_decision_failed``
    instead of reaching for a v1 executable action.
    """
    try:
        signal_input_payload = json.loads(final_input_path.read_text(encoding="utf-8"))
        if not isinstance(signal_input_payload, Mapping):
            raise ValueError("signal input artifact must be an object")
        frozen_input = frozen_v2_fact_input_from_payload(
            signal_input_payload, project_root=root, mode=session
        )
        if frozen_input.run_id != run_dir.name or frozen_input.trade_date != trade_date:
            raise ValueError("frozen fact input identity mismatch")
        v2_result = run_frozen_v2_pipeline(
            frozen_input=frozen_input,
            generated_at=generated_at,
            output_dir=root / "data" / "reports" / "v2" / run_dir.name,
            candidate_provider=lambda: build_v2_candidates_from_signal_input(
                signal_input_payload, sector_by_symbol=sector_by_symbol
            ),
            portfolio_snapshot=portfolio_snapshot,
            budget_context=budget_context,
            budget_policy=budget_policy,
            risk_budget=risk_budget,
            previous_position_states=previous_position_states,
            tradability=tradability,
        )
        v2_payload = v2_result.bundle.to_dict()
        position_actions = v2_payload.get("position_actions", [])
        integrity = v2_payload.get("data_integrity", {})
        if not isinstance(position_actions, list) or not isinstance(integrity, Mapping):
            raise ValueError("v2 decision artifact sections are invalid")
        recorded = v2_payload.get("position_states", [])
        if not isinstance(recorded, list):
            recorded = []
        return V2DecisionResult(
            available=True,
            report_actions=_final_actions(position_actions),
            decision_status=v2_result.bundle.status,
            data_integrity=integrity,
            v2_decision_path=project_relative_path(
                v2_result.json_path, project_root=root
            ),
            v2_decision_conflict_path=None,
            position_states=tuple(
                item for item in recorded if isinstance(item, Mapping)
            ),
        )
    except Exception:
        conflicting_v2_path = (
            root / "data" / "reports" / "v2" / run_dir.name / "report.json"
        )
        return V2DecisionResult(
            available=False,
            report_actions=[],
            decision_status="blocked",
            data_integrity={
                "status": "blocked",
                "reason_codes": ["v2_decision_failed"],
            },
            v2_decision_path=None,
            v2_decision_conflict_path=(
                project_relative_path(conflicting_v2_path, project_root=root)
                if conflicting_v2_path.exists()
                else None
            ),
        )
