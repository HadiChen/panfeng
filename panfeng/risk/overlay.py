"""Pure ordered risk coverage for v2 candidates."""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping


@dataclass(frozen=True)
class RiskResult:
    status: str
    overlay: str
    reason_codes: tuple[str, ...]
    evidence_families: tuple[str, ...]


EVIDENCE_FAMILIES = (
    "structure",
    "momentum",
    "volume_price",
    "intraday",
    "sector",
    "risk",
)


def apply_risk_overlay(candidate: Mapping[str, object]) -> RiskResult:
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
        return RiskResult(
            "veto",
            "risk_veto",
            (reason,),
            ("intraday" if reason == "intraday_diverged" else "risk",),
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
        return RiskResult("downgrade", "downgrade", tuple(reasons), ordered_families)
    return RiskResult("none", "none", (), ())
