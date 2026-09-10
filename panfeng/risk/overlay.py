"""Pure ordered risk coverage for v2 candidates."""

from __future__ import annotations

from collections.abc import Mapping

from panfeng.contracts import RiskAssessment, RiskDecisionStatus, RiskOverlay


EVIDENCE_FAMILIES = (
    "structure",
    "momentum",
    "volume_price",
    "intraday",
    "sector",
    "risk",
)


def apply_risk_overlay(candidate: Mapping[str, object]) -> RiskAssessment:
    reasons: list[str] = []
    families: list[str] = []
    if (
        candidate.get("source_conflict") is True
        or candidate.get("intraday_diverged") is True
    ):
        reason = (
            "intraday_diverged"
            if candidate.get("intraday_diverged") is True
            else "source_conflict"
        )
        return RiskAssessment(
            status=RiskDecisionStatus.VETO,
            overlay=RiskOverlay.RISK_VETO,
            reason_codes=(reason,),
            evidence_families=(
                "intraday" if reason == "intraday_diverged" else "risk",
            ),
            hard_veto=True,
        )
    for key, family in (
        ("failed_breakout", "structure"),
        ("ma20_break", "structure"),
        ("ma20_reclaim_failure", "structure"),
        ("confirmed_swing_escape", "risk"),
        ("sector_retreat", "sector"),
        ("structure_damage", "structure"),
        ("loss_driven_averaging", "risk"),
        ("momentum_failure", "momentum"),
        ("volume_price_failure", "volume_price"),
        ("intraday_weakness", "intraday"),
    ):
        if candidate.get(key) is True and family not in families:
            families.append(family)
            reasons.append(key)
    if reasons:
        ordered_families = tuple(
            family for family in EVIDENCE_FAMILIES if family in families
        )
        return RiskAssessment(
            status=RiskDecisionStatus.DOWNGRADE,
            overlay=_primary_overlay(reasons),
            reason_codes=tuple(reasons),
            evidence_families=ordered_families,
        )
    return RiskAssessment(
        status=RiskDecisionStatus.NONE,
        overlay=RiskOverlay.NONE,
        reason_codes=(),
        evidence_families=(),
    )


def _primary_overlay(reasons: list[str]) -> RiskOverlay:
    if "confirmed_swing_escape" in reasons or "volume_price_failure" in reasons:
        return RiskOverlay.DISTRIBUTION_WARNING
    if "momentum_failure" in reasons:
        return RiskOverlay.DIVERGENCE_WARNING
    return RiskOverlay.ACCELERATION_RISK


__all__ = ["apply_risk_overlay"]
