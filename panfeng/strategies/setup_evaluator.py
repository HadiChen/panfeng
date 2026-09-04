"""Pure setup evaluation with fail-closed gates and explicit reason codes."""

from __future__ import annotations

from dataclasses import dataclass
import math
from collections.abc import Mapping

from panfeng.contracts import SetupType


@dataclass(frozen=True)
class SetupSpec:
    setup: SetupType
    required: tuple[str, ...]
    supporting: tuple[str, ...] = ()
    veto: tuple[str, ...] = ()


@dataclass(frozen=True)
class SetupEvaluation:
    setup: SetupType
    status: str
    trigger_price: float | None
    invalidation_price: float | None
    no_chase: bool
    reason_codes: tuple[str, ...]
    required: tuple[str, ...]
    supporting: tuple[str, ...]
    veto: tuple[str, ...]
    t1_required: bool

    @property
    def has_signal(self) -> bool:
        return self.status == "signal"


SETUP_SPECS = {
    SetupType.REVERSAL_STARTER: SetupSpec(
        SetupType.REVERSAL_STARTER,
        ("close", "ma20", "structure_stage"),
        ("relative_strength",),
        ("risk_veto",),
    ),
    SetupType.MA_PULLBACK_CONFIRM: SetupSpec(
        SetupType.MA_PULLBACK_CONFIRM,
        ("close", "ma5", "ma20"),
        ("intraday_vwap",),
        ("failed_reclaim",),
    ),
    SetupType.MA20_SUPPORT_RECLAIM: SetupSpec(
        SetupType.MA20_SUPPORT_RECLAIM,
        ("close", "ma20", "ma60"),
        ("market_context_direction",),
        ("ma20_break",),
    ),
    SetupType.TREND_RECLAIM_VWAP: SetupSpec(
        SetupType.TREND_RECLAIM_VWAP,
        ("close", "intraday_vwap", "market_context_direction"),
        ("volume_ratio_5",),
        ("vwap_failure",),
    ),
    SetupType.BREAKOUT_FOLLOW: SetupSpec(
        SetupType.BREAKOUT_FOLLOW,
        ("close", "prior_high_20", "volume_ratio_5"),
        ("market_context_direction",),
        ("failed_breakout",),
    ),
    SetupType.TEMPORARY_EXIT_WATCH: SetupSpec(
        SetupType.TEMPORARY_EXIT_WATCH,
        ("close", "ma5", "ma20"),
        ("intraday_vwap",),
        ("confirmed_swing_escape",),
    ),
    SetupType.WATCH_OR_REJECT: SetupSpec(
        SetupType.WATCH_OR_REJECT, (), (), ("source_conflict", "missing_core_evidence")
    ),
}


def evaluate_setup(
    setup: SetupType | str,
    features: Mapping[str, object],
    *,
    t1_context: Mapping[str, object] | None = None,
) -> SetupEvaluation:
    resolved = setup if isinstance(setup, SetupType) else SetupType(setup)
    spec = SETUP_SPECS[resolved]
    reasons: list[str] = []
    missing = [field for field in spec.required if _missing(features.get(field))]
    if missing:
        reasons.append("missing_required:" + ",".join(missing))
    for field in spec.veto:
        if features.get(field) is True:
            reasons.append("veto:" + field)
    t1_required = resolved not in {
        SetupType.WATCH_OR_REJECT,
        SetupType.TEMPORARY_EXIT_WATCH,
    }
    if t1_required and (
        t1_context is None or t1_context.get("sellable_quantity") is None
    ):
        reasons.append("t1_context_missing")
    close = _number(features.get("close"))
    trigger = _number(features.get("trigger_price")) or close
    invalidation = _number(features.get("invalidation_price"))
    no_chase = bool(features.get("no_chase", False))
    if no_chase:
        reasons.append("no_chase")
    if close is not None and trigger is not None and close > trigger * 1.03:
        reasons.append("price_extended_no_chase")
        no_chase = True
    if invalidation is None and resolved is not SetupType.WATCH_OR_REJECT:
        reasons.append("invalidation_missing")
    status = (
        "signal"
        if not reasons
        else (
            "reject"
            if any(
                item.startswith("veto:")
                or item in {"t1_context_missing", "price_extended_no_chase"}
                for item in reasons
            )
            else "watch"
        )
    )
    return SetupEvaluation(
        resolved,
        status,
        trigger,
        invalidation,
        no_chase,
        tuple(reasons),
        spec.required,
        spec.supporting,
        spec.veto,
        t1_required,
    )


def _number(value: object) -> float | None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
    ):
        return None
    return float(value)


def _missing(value: object) -> bool:
    return (
        value is None
        or value == "unknown"
        or (isinstance(value, str) and not value.strip())
    )
