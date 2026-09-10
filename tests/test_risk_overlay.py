from panfeng.contracts import RiskDecisionStatus, RiskOverlay
from panfeng.risk.overlay import apply_risk_overlay


def test_risk_overlay_only_downgrades_or_vetoes_and_deduplicates_families():
    result = apply_risk_overlay(
        {"failed_breakout": True, "ma20_break": True, "sector_retreat": True}
    )
    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.overlay is RiskOverlay.ACCELERATION_RISK
    assert result.hard_veto is False
    assert result.evidence_families == ("structure", "sector")


def test_source_conflict_is_hard_veto():
    result = apply_risk_overlay({"source_conflict": True})
    assert result.status is RiskDecisionStatus.VETO
    assert result.overlay is RiskOverlay.RISK_VETO
    assert result.hard_veto is True
