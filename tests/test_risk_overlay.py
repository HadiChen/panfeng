from datetime import datetime, timezone

from panfeng.contracts import (
    ActionType,
    EvidenceStatus,
    RiskDecisionStatus,
    RiskOverlay,
    SourceGate,
)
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


def test_synonymous_intraday_evidence_only_downgrades_once():
    result = apply_risk_overlay(
        {
            "vwap_lost": True,
            "vwap_reclaim_failed": True,
            "closed_below_vwap": True,
        }
    )

    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.evidence_families == ("intraday",)
    assert result.reason_codes == ("vwap_lost",)


def test_hard_invalidation_cannot_be_overridden_by_soft_bullish_evidence():
    result = apply_risk_overlay(
        {
            "hard_invalidation": True,
            "market_tailwind": True,
            "sector_tailwind": True,
            "momentum_positive": True,
            "volume_positive": True,
            "vwap_reclaimed": True,
        }
    )

    assert result.status is RiskDecisionStatus.VETO
    assert result.hard_veto is True
    assert result.reason_codes == ("hard_invalidation",)
    assert result.evidence_families == ("structure",)


def test_single_optional_soft_risk_cannot_create_a_hard_veto():
    result = apply_risk_overlay({"momentum_failure": True})

    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.overlay is RiskOverlay.DIVERGENCE_WARNING
    assert result.hard_veto is False


def test_divergence_acceleration_sector_escape_without_price_damage_only_downgrades():
    # P2-2 / 486, reconciled with the frozen P0-5 boundary: 高位加速 + 板块撤退
    # + 资金逃逸 + 背离 的组合，在没有价格/盘中结构损害（vwap_lost /
    # intraday_weakness / structure_damage）时只降级、不硬否决。acceleration 被
    # 刻意设计为永不否决；硬否决由价格结构破坏 + 板块/逃逸/盘中走弱组合承担
    # (divergence_vwap_sector_veto / divergence_risk_veto)。
    result = apply_risk_overlay(
        {
            "bearish_divergence": True,
            "divergence_grade": "tactical_downgrade",
            "acceleration_risk": "confirmed",
            "sector_retreat": True,
            "capital_escape_state": "suspected",
        }
    )

    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.hard_veto is False
    assert set(result.evidence_families) == {"momentum", "sector", "risk"}


def test_same_tactical_risk_resolves_differently_with_and_without_position():
    flat = apply_risk_overlay(
        {
            "classification": "confirmed_entry",
            "action_type": "open",
            "has_position": False,
            "momentum_failure": True,
        }
    )
    holding = apply_risk_overlay(
        {
            "classification": "confirmed_entry",
            "action_type": "open",
            "has_position": True,
            "momentum_failure": True,
        }
    )

    assert flat.action_before is ActionType.OPEN
    assert flat.action_after is ActionType.OPEN
    assert holding.action_before is ActionType.OPEN
    assert holding.action_after is ActionType.HOLD


def test_risk_overlay_serializes_complete_canonical_audit_fields():
    generated_at = datetime(2026, 9, 17, 10, 0, tzinfo=timezone.utc)
    gate = SourceGate(
        gate_id="risk-gate",
        status=EvidenceStatus.AVAILABLE,
        reason="available",
        evidence_refs=("source:daily",),
    )
    result = apply_risk_overlay(
        {
            "classification": "confirmed_entry",
            "action_type": "open",
            "momentum_failure": True,
            "evidence_refs": ("evidence:macd",),
        },
        source_gate=gate,
        generated_at=generated_at,
    )

    assert result.to_dict() == {
        "object_type": "risk_overlay",
        "status": "downgrade",
        "overlay": "divergence_warning",
        "reason_codes": ["momentum_failure"],
        "evidence_families": ["momentum"],
        "evidence_refs": ["evidence:macd"],
        "hard_veto": False,
        "generated_at": "2026-09-17T10:00:00+00:00",
        "source_gate": gate.to_dict(),
        "action_before": "open",
        "action_after": "open",
        "research_only": True,
    }


def test_cross_family_tactical_risk_blocks_new_entry_but_manages_holding():
    shared = {
        "classification": "confirmed_entry",
        "action_type": "open",
        "momentum_failure": True,
        "vwap_lost": True,
    }

    flat = apply_risk_overlay(shared | {"has_position": False})
    holding = apply_risk_overlay(shared | {"has_position": True})

    assert flat.action_after is ActionType.NO_ACTION
    assert holding.action_after is ActionType.TEMPORARY_EXIT_WATCH


def test_confirmed_intraday_requires_two_families_and_unrepaired_tail():
    unconfirmed = apply_risk_overlay(
        {
            "capital_escape_state": "confirmed_intraday",
            "vwap_lost": True,
            "tail_repaired": False,
        }
    )
    repaired = apply_risk_overlay(
        {
            "capital_escape_state": "confirmed_intraday",
            "vwap_lost": True,
            "volume_price_failure": True,
            "tail_repaired": True,
        }
    )
    confirmed = apply_risk_overlay(
        {
            "capital_escape_state": "confirmed_intraday",
            "vwap_lost": True,
            "volume_price_failure": True,
            "tail_repaired": False,
        }
    )

    assert "capital_escape_confirmed_intraday" not in unconfirmed.reason_codes
    assert "capital_escape_confirmed_intraday" not in repaired.reason_codes
    assert "capital_escape_confirmed_intraday" in confirmed.reason_codes
    assert confirmed.evidence_families == ("volume_price", "intraday", "risk")


def test_claimed_confirmed_swing_without_daily_damage_is_not_a_hard_veto():
    result = apply_risk_overlay({"capital_escape_state": "confirmed_swing"})

    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.hard_veto is False
    assert result.reason_codes == ("capital_escape_unconfirmed_swing",)


def test_top_divergence_vwap_loss_and_sector_retreat_is_hard_veto():
    result = apply_risk_overlay(
        {
            "bearish_divergence": True,
            "vwap_lost": True,
            "sector_retreat": True,
        }
    )

    assert result.status is RiskDecisionStatus.VETO
    assert result.reason_codes == ("divergence_vwap_sector_veto",)
    assert result.evidence_families == ("momentum", "intraday", "sector")


def test_volume_ma20_break_and_failed_reclaim_is_hard_veto():
    result = apply_risk_overlay(
        {
            "ma20_break": True,
            "ma20_reclaim_failure": True,
            "volume_price_failure": True,
        }
    )

    assert result.status is RiskDecisionStatus.VETO
    assert result.reason_codes == ("volume_ma20_reclaim_failure",)


def test_high_position_failed_breakout_is_hard_veto():
    result = apply_risk_overlay({"failed_breakout": True, "high_position": True})

    assert result.status is RiskDecisionStatus.VETO
    assert result.reason_codes == ("high_position_failed_breakout",)


def test_claimed_divergence_risk_veto_without_price_damage_only_downgrades():
    result = apply_risk_overlay({"divergence_grade": "risk_veto"})

    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.hard_veto is False
    assert result.reason_codes == ("divergence_tactical_downgrade",)


def test_divergence_risk_veto_with_price_damage_is_hard_veto():
    result = apply_risk_overlay(
        {"divergence_grade": "risk_veto", "structure_damage": True}
    )

    assert result.status is RiskDecisionStatus.VETO
    assert result.reason_codes == ("divergence_risk_veto",)


def test_platform_neckline_break_and_failed_reclaim_is_hard_veto():
    result = apply_risk_overlay(
        {
            "platform_neckline_break": True,
            "platform_reclaim_failure": True,
        }
    )

    assert result.status is RiskDecisionStatus.VETO
    assert result.reason_codes == ("platform_neckline_invalidated",)


def test_bottom_divergence_never_creates_an_entry_action():
    result = apply_risk_overlay(
        {
            "classification": "watch_only",
            "action_type": "no_action",
            "bullish_divergence": True,
        }
    )

    assert result.status is RiskDecisionStatus.NONE
    assert result.action_after is ActionType.NO_ACTION


def test_single_high_volume_stalling_is_only_a_soft_warning():
    result = apply_risk_overlay({"high_volume_stalling": True})

    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.hard_veto is False
    assert result.evidence_families == ("volume_price",)


def test_top_structure_is_momentum_family_downgrade_never_veto():
    """P0-3 证据词表统一：top_structure 从"有生产无消费"接入风险覆盖层。"""

    result = apply_risk_overlay({"top_structure": True})

    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.hard_veto is False
    assert result.evidence_families == ("momentum",)
    assert result.reason_codes == ("top_structure",)
    # 顶部结构是派发征兆：主 overlay 标签归分布警示。
    assert result.overlay is RiskOverlay.DISTRIBUTION_WARNING


def test_top_structure_plus_high_volume_stalling_are_two_families():
    """顶部结构（动能族）+ 放量滞涨（量价族）= 两族证据 → 砍掉无持仓新增。"""

    result = apply_risk_overlay(
        {"top_structure": True, "high_volume_stalling": True, "action_type": "open"}
    )

    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.evidence_families == ("momentum", "volume_price")
    assert result.action_before is ActionType.OPEN
    assert result.action_after is ActionType.NO_ACTION


def test_top_structure_absent_or_false_is_not_evidence():
    """False 是"已比较、确认没有"；缺键是"没比较"。两者都不触发。"""

    assert apply_risk_overlay({"top_structure": False}).status is (
        RiskDecisionStatus.NONE
    )
    assert apply_risk_overlay({}).status is RiskDecisionStatus.NONE
