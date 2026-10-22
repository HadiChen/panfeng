"""Pure ordered risk coverage for v2 candidates."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime

from panfeng.contracts import (
    ActionType,
    RiskAssessment,
    RiskDecisionStatus,
    RiskOverlay,
    SourceGate,
)


EVIDENCE_FAMILIES = (
    "structure",
    "momentum",
    "volume_price",
    "intraday",
    "sector",
    "risk",
)

_SOFT_RULES = (
    ("failed_breakout", "structure"),
    ("ma20_break", "structure"),
    ("ma20_reclaim_failure", "structure"),
    ("structure_damage", "structure"),
    ("momentum_failure", "momentum"),
    ("bearish_divergence", "momentum"),
    # 顶部结构 = 动能衰竭证据（高位 + 冲高被卖回 + 放量），与背离同族：
    # 阶段不被单一证据宣判终结，这里只降级不否决。
    ("top_structure", "momentum"),
    ("volume_price_failure", "volume_price"),
    ("high_volume_stalling", "volume_price"),
    ("vwap_lost", "intraday"),
    ("vwap_reclaim_failed", "intraday"),
    ("closed_below_vwap", "intraday"),
    ("intraday_weakness", "intraday"),
    ("sector_retreat", "sector"),
    ("relative_sector_weakness", "sector"),
    ("confirmed_intraday_escape", "risk"),
    ("suspected_capital_escape", "risk"),
    ("loss_driven_averaging", "risk"),
)


def apply_risk_overlay(
    candidate: Mapping[str, object],
    *,
    source_gate: SourceGate | None = None,
    generated_at: datetime | None = None,
) -> RiskAssessment:
    """Apply fail-closed risk rules without creating an entry action."""

    action_before = _candidate_action(candidate)
    has_position = candidate.get("has_position") is True
    evidence_refs = _evidence_refs(candidate)
    hard_reason = _hard_veto_reason(candidate)
    if hard_reason is not None:
        reason, families = hard_reason
        return RiskAssessment(
            status=RiskDecisionStatus.VETO,
            overlay=RiskOverlay.RISK_VETO,
            reason_codes=(reason,),
            evidence_families=_ordered_families(families),
            evidence_refs=evidence_refs,
            hard_veto=True,
            generated_at=generated_at,
            source_gate=source_gate,
            action_before=action_before,
            action_after=_action_after_veto(action_before, has_position=has_position),
        )

    family_reasons: dict[str, str] = {}
    for key, family in _SOFT_RULES:
        if candidate.get(key) is True:
            family_reasons.setdefault(family, key)
    divergence_grade = candidate.get("divergence_grade")
    if divergence_grade in {"early_warning", "tactical_downgrade"}:
        family_reasons.setdefault("momentum", f"divergence_{divergence_grade}")
    elif divergence_grade == "risk_veto":
        family_reasons.setdefault("momentum", "divergence_tactical_downgrade")
    capital_escape_state = candidate.get("capital_escape_state")
    if capital_escape_state == "suspected":
        family_reasons.setdefault("risk", "capital_escape_suspected")
    elif capital_escape_state == "confirmed_intraday":
        independently_weak = len(set(family_reasons).difference({"risk"})) >= 2
        if independently_weak and candidate.get("tail_repaired") is False:
            family_reasons.setdefault("risk", "capital_escape_confirmed_intraday")
        else:
            family_reasons.setdefault("risk", "capital_escape_suspected")
    elif capital_escape_state == "confirmed_swing":
        family_reasons.setdefault("risk", "capital_escape_unconfirmed_swing")
    # Independent acceleration grade (P0-5): deliberately a downgrade, never a
    # veto - it makes chasing expensive, it does not claim the trend is over.
    acceleration_risk = candidate.get("acceleration_risk")
    if acceleration_risk == "confirmed":
        family_reasons.setdefault("risk", "acceleration_risk_confirmed")
    elif acceleration_risk == "suspected":
        family_reasons.setdefault("risk", "acceleration_risk_suspected")

    ordered_families = _ordered_families(family_reasons)
    reasons = tuple(family_reasons[family] for family in ordered_families)
    if reasons:
        return RiskAssessment(
            status=RiskDecisionStatus.DOWNGRADE,
            overlay=_primary_overlay(reasons),
            reason_codes=reasons,
            evidence_families=ordered_families,
            evidence_refs=evidence_refs,
            generated_at=generated_at,
            source_gate=source_gate,
            action_before=action_before,
            action_after=_action_after_downgrade(
                action_before,
                has_position=has_position,
                family_count=len(ordered_families),
            ),
        )
    return RiskAssessment(
        status=RiskDecisionStatus.NONE,
        overlay=RiskOverlay.NONE,
        reason_codes=(),
        evidence_families=(),
        evidence_refs=evidence_refs,
        generated_at=generated_at,
        source_gate=source_gate,
        action_before=action_before,
        action_after=action_before,
    )


def _hard_veto_reason(
    candidate: Mapping[str, object],
) -> tuple[str, tuple[str, ...]] | None:
    if candidate.get("intraday_diverged") is True:
        return "intraday_diverged", ("intraday",)
    if candidate.get("source_conflict") is True:
        return "source_conflict", ("risk",)
    if (
        candidate.get("hard_invalidation") is True
        or candidate.get("invalidation_breached") is True
    ):
        return "hard_invalidation", ("structure",)
    if candidate.get("confirmed_swing_escape") is True or (
        candidate.get("capital_escape_state") == "confirmed_swing"
        and (
            candidate.get("structure_damage") is True
            or candidate.get("hard_invalidation") is True
            or candidate.get("invalidation_breached") is True
            or (
                candidate.get("ma20_break") is True
                and candidate.get("ma20_reclaim_failure") is True
            )
            or (
                candidate.get("platform_neckline_break") is True
                and candidate.get("platform_reclaim_failure") is True
            )
        )
    ):
        return "confirmed_swing_escape", ("structure", "risk")
    if (
        candidate.get("ma20_break") is True
        and candidate.get("ma20_reclaim_failure") is True
        and candidate.get("volume_price_failure") is True
    ):
        return "volume_ma20_reclaim_failure", ("structure", "volume_price")
    if (
        candidate.get("platform_neckline_break") is True
        and candidate.get("platform_reclaim_failure") is True
    ):
        return "platform_neckline_invalidated", ("structure",)
    if (
        candidate.get("bearish_divergence") is True
        and (
            candidate.get("vwap_lost") is True
            or candidate.get("intraday_weakness") is True
        )
        and candidate.get("sector_retreat") is True
    ):
        return "divergence_vwap_sector_veto", ("momentum", "intraday", "sector")
    if (
        candidate.get("failed_breakout") is True
        and candidate.get("high_position") is True
    ):
        return "high_position_failed_breakout", ("structure", "risk")
    if (
        candidate.get("divergence_grade") == "risk_veto"
        and candidate.get("structure_damage") is True
    ):
        return "divergence_risk_veto", ("momentum", "risk")
    return None


def _candidate_action(candidate: Mapping[str, object]) -> ActionType:
    raw_action = candidate.get("action_type", candidate.get("action"))
    if raw_action is not None:
        if isinstance(raw_action, ActionType):
            return raw_action
        if isinstance(raw_action, str):
            return ActionType(raw_action)
        raise ValueError("candidate action must be a canonical action string")
    classification = str(candidate.get("classification", "watch_only"))
    return {
        "starter_only": ActionType.OPEN,
        "confirmed_entry": ActionType.OPEN,
        "hold_manage": ActionType.HOLD,
        "temporary_exit_watch": ActionType.TEMPORARY_EXIT_WATCH,
        "reject": ActionType.NO_ACTION,
        "watch_only": ActionType.NO_ACTION,
    }.get(classification, ActionType.NO_ACTION)


def _action_after_downgrade(
    action: ActionType, *, has_position: bool, family_count: int
) -> ActionType:
    if action in {ActionType.OPEN, ActionType.ADD}:
        if family_count >= 2:
            return (
                ActionType.TEMPORARY_EXIT_WATCH
                if has_position
                else ActionType.NO_ACTION
            )
        return ActionType.HOLD if has_position else ActionType.OPEN
    if has_position and action is ActionType.HOLD and family_count >= 2:
        return ActionType.TEMPORARY_EXIT_WATCH
    return action


def _action_after_veto(action: ActionType, *, has_position: bool) -> ActionType:
    if action in {ActionType.EXIT, ActionType.REDUCE}:
        return action
    if has_position:
        return ActionType.TEMPORARY_EXIT_WATCH
    return ActionType.NO_ACTION


def _ordered_families(families: Iterable[str]) -> tuple[str, ...]:
    return tuple(family for family in EVIDENCE_FAMILIES if family in families)


def _evidence_refs(candidate: Mapping[str, object]) -> tuple[str, ...]:
    raw_refs = candidate.get("evidence_refs", ())
    if not isinstance(raw_refs, (list, tuple)):
        return ()
    return tuple(
        dict.fromkeys(ref for ref in raw_refs if isinstance(ref, str) and ref.strip())
    )


def _primary_overlay(reasons: tuple[str, ...]) -> RiskOverlay:
    if any(
        reason
        in {
            "confirmed_swing_escape",
            "volume_price_failure",
            "high_volume_stalling",
            # 顶部结构是派发征兆（高位放量滞涨），与放量滞涨同归分布警示。
            "top_structure",
            "capital_escape_suspected",
            "capital_escape_confirmed_intraday",
        }
        for reason in reasons
    ):
        return RiskOverlay.DISTRIBUTION_WARNING
    if any(
        reason in {"momentum_failure", "bearish_divergence"}
        or reason.startswith("divergence_")
        for reason in reasons
    ):
        return RiskOverlay.DIVERGENCE_WARNING
    return RiskOverlay.ACCELERATION_RISK


__all__ = ["apply_risk_overlay"]
