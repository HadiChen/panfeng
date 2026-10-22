"""批次：trend_extension 的"动能未明显衰竭"风险语义钉死（TODO 187）。

量化口径（2026-10-10 推荐）：动能衰竭判据**不进结构分类器**（批次 4 冻结的
边界：背离/加速不得参与阶段抢占），而是作为风险覆盖层的降级证据——
RSI>=80 与 distance_ma5>=8%/10% 已由 `acceleration.py` + `no_chase` 承担，
顶背离由 overlay 的 momentum 族承担。本文件钉住 trend_extension 候选携带
衰竭证据时的行为契约：**只降级、永不否决**——阶段说价格在哪里，衰竭证据
说追进去有多贵；趋势本身不被单一证据宣判终结。
"""

from panfeng.contracts import ActionType, RiskDecisionStatus
from panfeng.risk.overlay import apply_risk_overlay


def _trend_extension_candidate(**overrides):
    candidate = {
        "code": "000426.SZ",
        "structure_stage": "trend_extension",
        "action_type": "open",
        "has_position": False,
        "evidence_refs": ("fact:signal_input:2026-09-03:000426.SZ",),
    }
    candidate.update(overrides)
    return candidate


def test_trend_extension_momentum_exhaustion_downgrades_never_vetoes():
    """顶背离 + 加速确认：两族衰竭证据 → 降级，无持仓的新开仓被砍掉。"""

    result = apply_risk_overlay(
        _trend_extension_candidate(
            bearish_divergence=True,
            acceleration_risk="confirmed",
        )
    )
    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.hard_veto is False
    assert set(result.evidence_families) == {"momentum", "risk"}
    assert result.action_before is ActionType.OPEN
    # 两族证据对无持仓的 open：新增性价比不成立 → no_action。
    assert result.action_after is ActionType.NO_ACTION


def test_trend_extension_single_exhaustion_family_only_softens_size_not_direction():
    """单一衰竭证据：降级但不否决、不砍方向（小仓试错的语义仍在）。"""

    result = apply_risk_overlay(_trend_extension_candidate(bearish_divergence=True))
    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.hard_veto is False
    assert result.evidence_families == ("momentum",)
    assert result.action_after is ActionType.OPEN


def test_trend_extension_without_exhaustion_evidence_is_untouched():
    """无衰竭证据的趋势延伸候选：风险层不置喙。"""

    result = apply_risk_overlay(_trend_extension_candidate())
    assert result.status is RiskDecisionStatus.NONE
    assert result.action_after is ActionType.OPEN


def test_divergence_grade_tactical_downgrade_reads_as_momentum_family():
    """divergence_grade 分级词表（early_warning/tactical_downgrade）同样进 momentum 族。"""

    result = apply_risk_overlay(
        _trend_extension_candidate(divergence_grade="tactical_downgrade")
    )
    assert result.status is RiskDecisionStatus.DOWNGRADE
    assert result.evidence_families == ("momentum",)
