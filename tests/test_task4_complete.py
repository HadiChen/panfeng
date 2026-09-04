import pytest

from panfeng.risk.overlay import apply_risk_overlay
from panfeng.strategies.conflict_resolution import ProposedAction, resolve_conflicts
from panfeng.reports.action_plan import build_action_plan


@pytest.mark.parametrize(
    "field",
    [
        "failed_breakout",
        "ma20_break",
        "ma20_reclaim_failure",
        "confirmed_swing_escape",
        "sector_retreat",
        "structure_damage",
        "loss_driven_averaging",
    ],
)
def test_all_required_risk_scenarios_downgrade_without_creating_buy(field):
    result = apply_risk_overlay({field: True})
    assert result.status == "downgrade"
    assert result.overlay != "buy"


def test_intraday_divergence_is_hard_veto():
    result = apply_risk_overlay({"intraday_diverged": True})
    assert result.status == "veto"


def test_evidence_families_are_unique_when_multiple_signals_repeat_family():
    result = apply_risk_overlay(
        {
            "failed_breakout": True,
            "ma20_break": True,
            "structure_damage": True,
            "momentum_failure": True,
            "volume_price_failure": True,
            "intraday_weakness": True,
            "sector_retreat": True,
            "loss_driven_averaging": True,
        }
    )
    assert result.evidence_families == (
        "structure",
        "momentum",
        "volume_price",
        "intraday",
        "sector",
        "risk",
    )


def test_positive_and_inverse_t_conflict_is_explicit():
    with pytest.raises(ValueError, match="unresolved"):
        resolve_conflicts(
            (
                ProposedAction("000001.SZ", "positive_t", "hold"),
                ProposedAction("000001.SZ", "inverse_t", "hold"),
            )
        )


def test_data_integrity_precedes_risk_veto_and_retains_human_override():
    result = resolve_conflicts(
        (
            ProposedAction("000001.SZ", "no_action", "data_integrity"),
            ProposedAction("000001.SZ", "exit", "risk_veto"),
        ),
        human_override="review-1",
    )
    assert result.action.classification == "data_integrity"
    assert result.human_override == "review-1"


def test_action_plan_contains_complete_fields_and_blocks_without_evidence():
    plan = build_action_plan(
        action="open",
        classification="starter_only",
        entry_band=(10.0, 10.5),
        no_chase=True,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=(),
    )
    assert plan.executable is False
    assert plan.entry_band and plan.pressure and plan.invalidation
    assert plan.no_chase is True
