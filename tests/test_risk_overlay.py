from panfeng.risk.overlay import apply_risk_overlay


def test_risk_overlay_only_downgrades_or_vetoes_and_deduplicates_families():
    result = apply_risk_overlay(
        {"failed_breakout": True, "ma20_break": True, "sector_retreat": True}
    )
    assert result.status == "downgrade"
    assert result.overlay == "downgrade"
    assert result.evidence_families == ("structure", "sector")


def test_source_conflict_is_hard_veto():
    result = apply_risk_overlay({"source_conflict": True})
    assert result.status == "veto"
    assert result.overlay == "risk_veto"
