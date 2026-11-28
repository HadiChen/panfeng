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
from panfeng.risk.observation_zone import materialise_observation_zones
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


def build_position_state_changes(
    previous: Mapping[str, str] | None,
    recorded: Sequence[object],
) -> dict[str, Any]:
    """批次 43（TODO:448）：相对上一轮的持仓状态变化清单。

    ``previous`` 是上一轮持久化的 symbol→state 映射，``recorded`` 是本轮
    bundle 的 position_states 条目。两个输入就是状态持久化链已有的同源数据，
    这里只做对比呈现，不新增第二个状态生产者。只呈现：changed / entered /
    exited / unchanged_count 不参与任何动作判定。
    """

    previous_map = dict(previous) if previous else {}
    current: dict[str, str] = {}
    changed: list[dict[str, str]] = []
    entered: list[dict[str, str]] = []
    for item in recorded:
        if not isinstance(item, Mapping):
            continue
        symbol = item.get("symbol")
        state = item.get("state")
        if not isinstance(symbol, str) or not isinstance(state, str):
            continue
        current[symbol] = state
        previous_state = previous_map.get(symbol)
        if previous_state is None:
            entered.append({"symbol": symbol, "current_state": state})
        elif previous_state != state:
            changed.append(
                {
                    "symbol": symbol,
                    "previous_state": previous_state,
                    "current_state": state,
                }
            )
    exited = [
        {"symbol": symbol, "previous_state": state}
        for symbol, state in sorted(previous_map.items())
        if symbol not in current
    ]
    unchanged_count = sum(
        1 for symbol, state in current.items() if previous_map.get(symbol) == state
    )
    return {
        "changed": changed,
        "entered": entered,
        "exited": exited,
        "unchanged_count": unchanged_count,
    }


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
    # 批次 43（TODO:426）：触及 MA5/MA20 的显式观察区条目；no_auto_buy 恒真，
    # 决策链无消费方，纯呈现。
    observation_zones: tuple[Mapping[str, Any], ...] = ()
    # 批次 43（TODO:448）：相对上一轮的持仓状态变化清单（changed/entered/
    # exited/unchanged_count），只呈现，不参与任何动作判定。
    position_state_changes: Mapping[str, Any] | None = None
    observation_zones_path: str | None = None
    position_state_changes_path: str | None = None


def _aggregate_market_state(
    rows: object,
    trade_date: str,
) -> dict[str, object]:
    """Project the indicator/state layer's market regime into the bundle.

    The frozen signal input computes ``market_regime`` per row from that row's
    own market benchmark, so every row carries the regime of the market it
    actually trades in.  A run whose rows all share one benchmark still yields
    exactly one regime, and the payload is byte-identical to the single-benchmark
    era.  When benchmarks disagree (沪指 weak 而创业板 range 是正常状态，不是数据
    故障) the payload reports ``mixed`` with the per-benchmark breakdown, so a
    reader can see which market was weak instead of only seeing a conflict.
    """

    if not isinstance(rows, list):
        return {"status": "unknown", "trade_date": trade_date}
    regimes: set[str] = set()
    per_benchmark: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        regime = row.get("market_regime")
        if isinstance(regime, str) and regime:
            regimes.add(regime)
            benchmark = row.get("market_benchmark")
            if isinstance(benchmark, str) and benchmark:
                per_benchmark[benchmark] = regime
    if not regimes:
        return {"status": "unknown", "trade_date": trade_date}
    if len(regimes) == 1:
        return {
            "status": next(iter(regimes)),
            "trade_date": trade_date,
        }
    # Multiple, conflicting market regimes in one run is itself a data-integrity
    # signal when they come from the same benchmark; across different benchmarks
    # it is simply the state of the world.
    if len(set(per_benchmark.values())) <= 1 and per_benchmark:
        return {
            "status": "conflict",
            "trade_date": trade_date,
            "regimes": sorted(regimes),
            "by_benchmark": dict(sorted(per_benchmark.items())),
        }
    payload: dict[str, object] = {
        "status": "mixed",
        "trade_date": trade_date,
        "regimes": sorted(regimes),
    }
    if per_benchmark:
        payload["by_benchmark"] = dict(sorted(per_benchmark.items()))
    return payload


def _aggregate_sector_state(
    rows: object,
    trade_date: str,
) -> dict[str, object]:
    """Project the per-sector stages evaluated by the signal input.

    ``sector_stage`` is computed per sector; the bundle's ``sector_state`` carries
    the full per-sector map so a reader sees every sector the run actually
    evaluated (P0-1 gap 1).
    """

    sectors: dict[str, str] = {}
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            code = row.get("sector_code")
            stage = row.get("sector_stage")
            if isinstance(code, str) and isinstance(stage, str) and code:
                sectors[code] = stage
    if not sectors:
        return {
            "status": "unknown",
            "trade_date": trade_date,
            "sectors": {},
        }
    return {
        "status": "available",
        "trade_date": trade_date,
        "sectors": sectors,
    }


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
    correlation_by_symbol: Mapping[str, str] | None = None,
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
        if frozen_input.trade_date != trade_date:
            raise ValueError("frozen fact input trade_date mismatch")
        # Offline/review replay a frozen input from a *different* original run,
        # so its run_id legitimately differs from this run's run_dir.  Online
        # runs build the frozen input in the same run, so the run_id must match.
        if session not in {"offline", "review"} and frozen_input.run_id != run_dir.name:
            raise ValueError("frozen fact input identity mismatch")
        rows = signal_input_payload.get("rows")
        market_state = _aggregate_market_state(rows, trade_date)
        sector_state = _aggregate_sector_state(rows, trade_date)
        v2_result = run_frozen_v2_pipeline(
            frozen_input=frozen_input,
            generated_at=generated_at,
            output_dir=root / "data" / "reports" / "v2" / run_dir.name,
            candidate_provider=lambda: build_v2_candidates_from_signal_input(
                signal_input_payload,
                mode=session,
                sector_by_symbol=sector_by_symbol,
                correlation_by_symbol=correlation_by_symbol,
                generated_at=generated_at,
            ),
            portfolio_snapshot=portfolio_snapshot,
            budget_context=budget_context,
            budget_policy=budget_policy,
            risk_budget=risk_budget,
            previous_position_states=previous_position_states,
            tradability=tradability,
            market_state=market_state,
            sector_state=sector_state,
        )
        v2_payload = v2_result.bundle.to_dict()
        position_actions = v2_payload.get("position_actions", [])
        integrity = v2_payload.get("data_integrity", {})
        if not isinstance(position_actions, list) or not isinstance(integrity, Mapping):
            raise ValueError("v2 decision artifact sections are invalid")
        recorded = v2_payload.get("position_states", [])
        if not isinstance(recorded, list):
            recorded = []
        # 批次 43：观察区（TODO:426）与状态变化清单（TODO:448）都从这里
        # 已有的同源输入计算——rows 是冻结 signal input，recorded 与
        # previous_position_states 是状态持久化链的两侧。落成 run_dir 内的
        # 冻结工件，报告层只读不重算。
        zones = materialise_observation_zones(rows, trade_date=trade_date)
        changes = build_position_state_changes(previous_position_states, recorded)
        zones_path = run_dir / "observation-zones.json"
        changes_path = run_dir / "position-state-changes.json"
        run_dir.mkdir(parents=True, exist_ok=True)
        zones_path.write_text(
            json.dumps(
                {
                    "trade_date": trade_date,
                    "generated_at": generated_at.isoformat(),
                    "zones": [dict(zone) for zone in zones],
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        changes_path.write_text(
            json.dumps(
                {
                    "trade_date": trade_date,
                    "generated_at": generated_at.isoformat(),
                    **changes,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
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
            observation_zones=zones,
            position_state_changes=changes,
            observation_zones_path=project_relative_path(zones_path, project_root=root),
            position_state_changes_path=project_relative_path(
                changes_path, project_root=root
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
