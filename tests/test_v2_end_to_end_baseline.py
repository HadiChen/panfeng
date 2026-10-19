from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, cast
from zoneinfo import ZoneInfo

from panfeng import contracts
from panfeng.contracts import (
    ActionType,
    Classification,
    DecisionStatus,
    EvidenceStatus,
    RiskOverlay,
    SetupType,
    StructureStage,
    action_plan_json_schema,
)
from panfeng.portfolio.budget import (
    BudgetContext,
    BudgetPolicy,
    BudgetRequest,
    propose_budget,
)
from panfeng.portfolio.t1 import (
    FLAT_OPEN,
    HIGH_OPEN,
    LOW_OPEN,
    NextDayScenario,
    NextDayScenarios,
)
from panfeng.reports.execution_plan import project_execution_plan
from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.risk.action_plan import build_action_plan


TZ = ZoneInfo("Asia/Shanghai")


def _timestamp() -> datetime:
    return datetime(2026, 9, 9, 15, 0, tzinfo=TZ)


def _plan(
    *,
    action: str = "open",
    classification: str = "confirmed_entry",
    entry_band: tuple[float, float] | None = (10.0, 10.5),
    pressure: float | None = 11.0,
    invalidation: float | None = 9.5,
    no_chase: bool = False,
    current_price: float | None = 10.2,
    chase_forbidden_above: float | None = 10.8,
) -> Any:
    return build_action_plan(
        action_plan_id="action:600000.SH:2026-09-09",
        candidate_id="candidate:600000.SH:2026-09-09",
        action=action,
        classification=classification,
        decision_status="ready",
        structure_stage="trend_reclaim",
        setup_type="ma_pullback_confirm",
        risk_overlay="none",
        evidence_status="available",
        generated_at=_timestamp(),
        as_of=_timestamp(),
        source="hithink",
        data_date="2026-09-09",
        confidence=0.8,
        is_hard_constraint=True,
        entry_band=entry_band,
        no_chase=no_chase,
        current_price=current_price,
        chase_forbidden_above=chase_forbidden_above,
        pressure=pressure,
        invalidation=invalidation,
        position_precondition="flat" if action in {"open", "add"} else "long",
        sellable_quantity=500,
        locked_quantity=0,
        evidence_refs=("evidence:entry",),
    )


def test_action_plan_is_the_single_contract_for_risk_budget_and_execution() -> None:
    assert hasattr(contracts, "ActionPlan"), (
        "canonical ActionPlan is missing from panfeng.contracts"
    )
    plan = _plan()

    assert isinstance(plan, contracts.ActionPlan)
    assert plan.action_type is ActionType.OPEN
    assert plan.classification is Classification.CONFIRMED_ENTRY
    assert plan.decision_status is DecisionStatus.READY
    assert plan.structure_stage is StructureStage.TREND_RECLAIM
    assert plan.setup_type is SetupType.MA_PULLBACK_CONFIRM
    assert plan.risk_overlay is RiskOverlay.NONE
    assert plan.evidence_status is EvidenceStatus.AVAILABLE

    budget = propose_budget(
        BudgetRequest(
            symbol="600000.SH",
            action_plan=plan,
            desired_quantity=200,
            price=Decimal("10.2"),
            role="trading",
            strategy_id="trend_follow",
            sector_id="bank",
            correlation_id="financials",
            has_fresh_setup=True,
        ),
        BudgetContext(as_of=_timestamp(), available_cash=Decimal("10000")),
        BudgetPolicy(
            symbol_cap=Decimal("10000"),
            strategy_cap=Decimal("10000"),
            sector_cap=Decimal("10000"),
            correlation_cap=Decimal("10000"),
        ),
    )

    def scenario(kind: str) -> NextDayScenario:
        return NextDayScenario(
            kind,
            trigger="开盘形态确认",
            wait="等待承接确认",
            cancel="板块同步转弱",
            invalidation="跌破失效位离场",
            becomes_sellable="次日开盘起可卖",
        )

    execution = project_execution_plan(
        plan,
        size=budget.proposed_quantity,
        sellable_quantity=500,
        locked_quantity=0,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=NextDayScenarios(
            gap_up=scenario(HIGH_OPEN),
            flat_open=scenario(FLAT_OPEN),
            gap_down=scenario(LOW_OPEN),
        ),
        strategy_conditions={"required": ("close", "ma5")},
    )

    assert budget.status == "proposed"
    assert execution.action_type == "open"
    assert execution.executable is True


def test_buy_action_rejects_invalid_level_order() -> None:
    plan = _plan(invalidation=10.2)

    assert plan.executable is False
    assert "invalid_action_levels" in plan.reason_codes


def test_no_chase_rejects_price_in_forbidden_zone() -> None:
    plan = _plan(
        no_chase=True,
        current_price=10.9,
        chase_forbidden_above=10.8,
    )

    assert plan.executable is False
    assert "chase_forbidden" in plan.reason_codes


def test_exit_without_entry_band_releases_exposure_instead_of_consuming_cash() -> None:
    plan = _plan(
        action="exit",
        classification="temporary_exit_watch",
        entry_band=None,
        pressure=None,
        invalidation=None,
        current_price=10.0,
        chase_forbidden_above=None,
    )

    decision = propose_budget(
        BudgetRequest(
            symbol="600000.SH",
            action_plan=plan,
            desired_quantity=200,
            price=Decimal("10"),
            role="trading",
            strategy_id="trend_follow",
            sector_id="bank",
            correlation_id="financials",
            has_fresh_setup=False,
        ),
        BudgetContext(
            as_of=_timestamp(),
            available_cash=Decimal("0"),
            symbol_exposure={"600000.SH": Decimal("5000")},
            strategy_exposure={"trend_follow": Decimal("5000")},
            sector_exposure={"bank": Decimal("5000")},
            correlation_exposure={"financials": Decimal("5000")},
        ),
        BudgetPolicy(
            symbol_cap=Decimal("0"),
            strategy_cap=Decimal("0"),
            sector_cap=Decimal("0"),
            correlation_cap=Decimal("0"),
        ),
    )

    assert plan.executable is True
    assert decision.status == "proposed"
    assert decision.proposed_quantity == 200
    assert decision.cash_delta == Decimal("2000")
    assert decision.exposure_delta == Decimal("-2000")


def test_decision_bundle_serializes_the_canonical_action_plan_directly() -> None:
    plan = _plan()
    payload = {
        "data_integrity": {"status": "ready", "reason_codes": []},
        "market_state": {"status": "unknown"},
        "sector_state": {"status": "unknown"},
        "strategy_candidates": [],
        "position_actions": [plan],
        "execution_plan": {
            "action_type": "open",
            "executable": True,
        },
        "t1_plan": {"high_open": "hold", "flat_open": "hold", "low_open": "exit"},
        "review_hooks": [],
        "canonical_objects": [
            {
                "object_type": "action_plan",
                "object_id": plan.action_plan_id,
                "version": 2,
            }
        ],
        "source_dates": {"signal": "2026-09-09"},
        "evidence_refs": ["evidence:entry"],
        "transition_history": [],
        "account_constraints": {
            "cash_available": 10000,
            "sellable_quantity": 500,
            "locked_quantity": 0,
        },
    }

    bundle = build_decision_bundle(
        report_id="decision-canonical-action",
        input_manifest_hash="sha256:" + "7" * 64,
        status="ready",
        payload=payload,
    )

    action = bundle.to_dict()["position_actions"][0]
    assert action["object_type"] == "action_plan"
    assert action["action_plan_id"] == plan.action_plan_id
    assert action["action_type"] == "open"


def test_action_plan_json_round_trip_digest_and_schema_are_stable() -> None:
    plan = _plan()
    restored = contracts.ActionPlan.from_dict(plan.to_dict())
    schema = action_plan_json_schema()

    assert restored.to_dict() == plan.to_dict()
    assert restored.digest() == plan.digest()
    assert schema["title"] == "Panfeng v2 ActionPlan"
    assert schema["properties"]["action_type"]["enum"] == [
        item.value for item in ActionType
    ]
    assert "action_plan_id" in schema["required"]


def test_direct_action_plan_cannot_bypass_buy_level_invariant() -> None:
    plan = contracts.ActionPlan(
        action_type=ActionType.OPEN,
        classification=Classification.CONFIRMED_ENTRY,
        decision_status=DecisionStatus.READY,
        structure_stage=StructureStage.TREND_RECLAIM,
        setup_type=SetupType.MA_PULLBACK_CONFIRM,
        risk_overlay=RiskOverlay.NONE,
        evidence_status=EvidenceStatus.AVAILABLE,
        generated_at=_timestamp(),
        as_of=_timestamp(),
        source="hithink",
        data_date="2026-09-09",
        confidence=0.8,
        is_hard_constraint=True,
        evidence_refs=("evidence:entry",),
        executable=True,
        action_plan_id="action:invalid-levels",
        entry_band=(10.0, 10.5),
        pressure=11.0,
        invalidation=10.2,
    )

    assert plan.executable is False
    assert "invalid_action_levels" in plan.reason_codes


def test_executable_buy_requires_identity_complete_levels_and_ready_status() -> None:
    import pytest

    action_plan_constructor = cast(Any, contracts.ActionPlan)
    base: dict[str, Any] = {
        "action_type": ActionType.OPEN,
        "classification": Classification.CONFIRMED_ENTRY,
        "decision_status": DecisionStatus.READY,
        "structure_stage": StructureStage.TREND_RECLAIM,
        "setup_type": SetupType.MA_PULLBACK_CONFIRM,
        "risk_overlay": RiskOverlay.NONE,
        "evidence_status": EvidenceStatus.AVAILABLE,
        "generated_at": _timestamp(),
        "as_of": _timestamp(),
        "source": "hithink",
        "data_date": "2026-09-09",
        "confidence": 0.8,
        "is_hard_constraint": True,
        "evidence_refs": ("evidence:entry",),
        "executable": True,
    }

    with pytest.raises(ValueError, match="executable action requires action_plan_id"):
        action_plan_constructor(**base)
    with pytest.raises(
        ValueError, match="executable buy requires complete action levels"
    ):
        action_plan_constructor(**(base | {"action_plan_id": "action:missing-levels"}))
    with pytest.raises(
        ValueError, match="partial decision status cannot emit executable action"
    ):
        action_plan_constructor(
            **(
                base
                | {
                    "action_plan_id": "action:partial",
                    "decision_status": DecisionStatus.PARTIAL,
                    "entry_band": (10.0, 10.5),
                    "pressure": 11.0,
                    "invalidation": 9.5,
                }
            )
        )


def test_blocked_bundle_rejects_executable_position_action_even_when_projection_is_blocked() -> (
    None
):
    plan = _plan()
    payload = {
        "data_integrity": {"status": "blocked", "reason_codes": ["source_blocked"]},
        "market_state": {"status": "unknown"},
        "sector_state": {"status": "unknown"},
        "strategy_candidates": [],
        "position_actions": [plan],
        "execution_plan": {
            "action_type": "no_action",
            "executable": False,
            "reason_codes": ["source_blocked"],
        },
        "t1_plan": {
            "high_open": "no_action",
            "flat_open": "no_action",
            "low_open": "no_action",
        },
        "review_hooks": [],
        "canonical_objects": [],
        "source_dates": {"signal": "2026-09-09"},
        "evidence_refs": ["evidence:entry"],
        "transition_history": [],
        "account_constraints": {
            "cash_available": 0,
            "sellable_quantity": 0,
            "locked_quantity": 0,
        },
    }

    import pytest

    with pytest.raises(
        ValueError,
        match="blocked/partial report cannot contain an executable position action",
    ):
        build_decision_bundle(
            report_id="blocked-with-executable-action",
            input_manifest_hash="sha256:" + "8" * 64,
            status="blocked",
            payload=payload,
        )


def test_action_plan_from_dict_rejects_wrong_type_unknown_fields_and_missing_id() -> (
    None
):
    payload = _plan().to_dict()

    import pytest

    with pytest.raises(ValueError, match="object_type must be action_plan"):
        contracts.ActionPlan.from_dict(payload | {"object_type": "wrong"})
    with pytest.raises(ValueError, match="unknown fields"):
        contracts.ActionPlan.from_dict(payload | {"forged": True})
    with pytest.raises(ValueError, match="action_plan_id must be a non-empty string"):
        contracts.ActionPlan.from_dict(payload | {"action_plan_id": None})


def test_ready_bundle_rejects_forged_free_action_mapping() -> None:
    payload = {
        "data_integrity": {"status": "ready", "reason_codes": []},
        "market_state": {"status": "unknown"},
        "sector_state": {"status": "unknown"},
        "strategy_candidates": [],
        "position_actions": [
            {"action_type": "open", "executable": True, "forged": True}
        ],
        "execution_plan": {"action_type": "open", "executable": True},
        "t1_plan": {},
        "review_hooks": [],
        "canonical_objects": [
            {"object_type": "action_plan", "object_id": "forged", "version": 2}
        ],
        "source_dates": {"signal": "2026-09-09"},
        "evidence_refs": ["evidence:entry"],
        "transition_history": [],
        "account_constraints": {},
    }

    import pytest

    with pytest.raises(
        ValueError, match="position action is not a canonical ActionPlan"
    ):
        build_decision_bundle(
            report_id="ready-forged-action",
            input_manifest_hash="sha256:" + "a" * 64,
            status="ready",
            payload=payload,
        )


def test_bundle_rejects_idless_direct_action_and_null_canonical_identity() -> None:
    plan = contracts.ActionPlan(
        action_type=ActionType.OPEN,
        classification=Classification.CONFIRMED_ENTRY,
        decision_status=DecisionStatus.READY,
        structure_stage=StructureStage.TREND_RECLAIM,
        setup_type=SetupType.MA_PULLBACK_CONFIRM,
        risk_overlay=RiskOverlay.NONE,
        evidence_status=EvidenceStatus.AVAILABLE,
        generated_at=_timestamp(),
        as_of=_timestamp(),
        source="hithink",
        data_date="2026-09-09",
        confidence=0.8,
        is_hard_constraint=True,
        evidence_refs=("evidence:entry",),
        executable=False,
        entry_band=(10.0, 10.5),
        pressure=11.0,
        invalidation=9.5,
    )
    payload = {
        "data_integrity": {"status": "ready", "reason_codes": []},
        "market_state": {"status": "unknown"},
        "sector_state": {"status": "unknown"},
        "strategy_candidates": [],
        "position_actions": [plan],
        "execution_plan": {"action_type": "open", "executable": True},
        "t1_plan": {},
        "review_hooks": [],
        "canonical_objects": [
            {"object_type": "action_plan", "object_id": None, "version": 2}
        ],
        "source_dates": {"signal": "2026-09-09"},
        "evidence_refs": ["evidence:entry"],
        "transition_history": [],
        "account_constraints": {},
    }

    import pytest

    with pytest.raises(ValueError, match="position action id is required"):
        build_decision_bundle(
            report_id="ready-idless-action",
            input_manifest_hash="sha256:" + "b" * 64,
            status="ready",
            payload=payload,
        )
