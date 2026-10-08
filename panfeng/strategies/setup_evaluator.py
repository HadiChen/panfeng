"""Pure setup evaluation with fail-closed gates and explicit reason codes."""

from __future__ import annotations

from dataclasses import dataclass
import math
from collections.abc import Callable, Mapping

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
    conditions: tuple[dict[str, object], ...] = ()
    exit_record: dict[str, object] | None = None

    @property
    def has_signal(self) -> bool:
        return self.status == "signal"

    def to_dict(self) -> dict[str, object]:
        return {
            "setup_type": self.setup.value,
            "status": self.status,
            "trigger_price": self.trigger_price,
            "invalidation_price": self.invalidation_price,
            "no_chase": self.no_chase,
            "reason_codes": list(self.reason_codes),
            "required": list(self.required),
            "supporting": list(self.supporting),
            "veto": list(self.veto),
            "t1_required": self.t1_required,
            "conditions": [dict(item) for item in self.conditions],
            "exit_record": dict(self.exit_record) if self.exit_record else None,
        }


SETUP_SPECS = {
    SetupType.REVERSAL_STARTER: SetupSpec(
        SetupType.REVERSAL_STARTER,
        (
            "close",
            "ma20",
            "structure_stage",
            "ma5_slope_pct_5d",
            "ma20_slope_pct_5d",
            "ma60_slope_pct_5d",
            "invalidation_price",
        ),
        ("relative_strength", "new_low_15m", "new_low_30m", "intraday_vwap"),
        ("risk_veto", "sector_retreat", "price_below_invalidation"),
    ),
    SetupType.MA_PULLBACK_CONFIRM: SetupSpec(
        SetupType.MA_PULLBACK_CONFIRM,
        (
            "close",
            "ma5",
            "ma20",
            "ma5_slope_pct_5d",
            "intraday_vwap",
            "last_above_intraday_vwap",
            "new_low_15m",
            "new_low_30m",
            "invalidation_price",
            "pressure",
        ),
        ("volume_price_state", "sector_sync", "macd_histogram"),
        ("failed_reclaim", "ma20_break", "sector_retreat"),
    ),
    SetupType.MA20_SUPPORT_RECLAIM: SetupSpec(
        SetupType.MA20_SUPPORT_RECLAIM,
        (
            "close",
            "ma20",
            "ma60",
            "ma20_slope_pct_5d",
            "intraday_vwap",
            "last_above_intraday_vwap",
            "new_low_15m",
            "new_low_30m",
            "invalidation_price",
        ),
        ("volume_price_state", "sector_sync", "macd_divergence_state"),
        ("ma20_break", "sector_retreat"),
    ),
    SetupType.TREND_RECLAIM_VWAP: SetupSpec(
        SetupType.TREND_RECLAIM_VWAP,
        (
            "close",
            "intraday_vwap",
            "market_context_direction",
            "ma5_slope_pct_5d",
            "ma20_slope_pct_5d",
            "ma60_slope_pct_5d",
            "new_low_15m",
            "new_low_30m",
            "invalidation_price",
        ),
        ("volume_ratio_5", "anchored_vwap", "sector_sync"),
        ("vwap_failure", "sector_retreat"),
    ),
    SetupType.BREAKOUT_FOLLOW: SetupSpec(
        SetupType.BREAKOUT_FOLLOW,
        (
            "close",
            "prior_high_20",
            "volume_ratio_5",
            "intraday_vwap",
            "market_context_direction",
            "sector_sync",
            "invalidation_price",
        ),
        ("relative_strength", "probe_validation", "volume_price_state"),
        ("failed_breakout", "sector_retreat", "risk_veto"),
    ),
    SetupType.TEMPORARY_EXIT_WATCH: SetupSpec(
        SetupType.TEMPORARY_EXIT_WATCH,
        ("close", "ma5", "ma20", "invalidation_price"),
        ("intraday_vwap", "sector_stage"),
        ("confirmed_swing_escape", "ma20_break"),
    ),
    SetupType.WATCH_OR_REJECT: SetupSpec(
        SetupType.WATCH_OR_REJECT, (), (), ("source_conflict", "missing_core_evidence")
    ),
}


#: Single source of truth for "which structure stage routes to which setup".
#: Both the pipeline router and the strategy registry read this, so routing and
#: declared applicability cannot drift apart.
SETUP_STRUCTURE_MAP: dict[str, "SetupType"] = {
    "compression_turn": SetupType.REVERSAL_STARTER,
    "prelaunch_turn": SetupType.REVERSAL_STARTER,
    "trend_extension": SetupType.BREAKOUT_FOLLOW,
    "trend_reclaim": SetupType.TREND_RECLAIM_VWAP,
    "base_building": SetupType.WATCH_OR_REJECT,
    "downtrend": SetupType.WATCH_OR_REJECT,
    "breakdown": SetupType.WATCH_OR_REJECT,
}

#: Setup types that exist here but are not reachable from any structure stage.
#: They keep their spec and evaluation semantics, but nothing routes to them,
#: so the registry must not present them as active production strategies.
UNROUTED_SETUP_TYPES: frozenset[SetupType] = frozenset(
    set(SETUP_SPECS) - set(SETUP_STRUCTURE_MAP.values())
)


def setup_for_stage(stage: str) -> SetupType:
    """Route a structure stage to its setup, falling back to watch/reject."""
    return SETUP_STRUCTURE_MAP.get(stage, SetupType.WATCH_OR_REJECT)


def structures_for_setup(setup: SetupType) -> tuple[str, ...]:
    """Every structure stage that routes to ``setup``."""
    return tuple(
        stage for stage, target in SETUP_STRUCTURE_MAP.items() if target is setup
    )


def evaluate_setup(
    setup: SetupType | str,
    features: Mapping[str, object],
    *,
    t1_context: Mapping[str, object] | None = None,
) -> SetupEvaluation:
    resolved = setup if isinstance(setup, SetupType) else SetupType(setup)
    spec = SETUP_SPECS[resolved]
    reasons: list[str] = []
    conditions: list[dict[str, object]] = []
    evidence_refs = features.get("evidence_refs", ())
    if not isinstance(evidence_refs, (list, tuple)):
        evidence_refs = ()

    def condition(name: str, passed: bool | None, *, required: bool) -> None:
        state = "unknown" if passed is None else ("passed" if passed else "failed")
        conditions.append(
            {
                "name": name,
                "state": state,
                "required": required,
                "evidence_refs": list(evidence_refs),
                "reason_code": (
                    None if state == "passed" else f"condition_{state}:{name}"
                ),
            }
        )
        if required and passed is False:
            reasons.append(f"condition_failed:{name}")
        elif required and passed is None:
            reasons.append(f"condition_unknown:{name}")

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

    _evaluate_semantics(resolved, features, condition)
    exit_record = _temporary_exit_record(resolved, features, conditions)
    if (
        resolved is SetupType.REVERSAL_STARTER
        and close is not None
        and invalidation is not None
        and close <= invalidation
    ):
        reasons.append("veto:price_below_invalidation")
    if (
        resolved is SetupType.REVERSAL_STARTER
        and features.get("sector_stage") == "retreat"
    ):
        reasons.append("veto:sector_retreat")
    if invalidation is None and resolved is not SetupType.WATCH_OR_REJECT:
        reasons.append("invalidation_missing")
    status = (
        "signal"
        if not reasons
        else (
            "reject"
            if any(
                item.startswith("veto:")
                or item.startswith("condition_failed:")
                or item in {"t1_context_missing", "price_extended_no_chase"}
                for item in reasons
            )
            else "watch"
        )
    )
    if resolved is SetupType.WATCH_OR_REJECT:
        status = "watch"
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
        tuple(conditions),
        exit_record,
    )


def _temporary_exit_record(
    setup: SetupType,
    features: Mapping[str, object],
    conditions: list[dict[str, object]],
) -> dict[str, object] | None:
    """Record why a temporary exit was called and how to come back (P0-6).

    Without this record a撤离 is an unlabeled state: nothing says what broke,
    whether the name keeps its longer-term watch eligibility, or what a
    re-entry must see before it can be considered again.
    """

    if setup is not SetupType.TEMPORARY_EXIT_WATCH:
        return None
    states = {item["name"]: item["state"] for item in conditions}
    distance = _number(features.get("distance_ma5_pct"))
    above_vwap = _bool_or_unknown(features.get("last_above_intraday_vwap"))
    if distance is not None and distance >= 5.0:
        exit_reason = "overextended_above_ma5"
    elif above_vwap is False:
        exit_reason = "vwap_lost"
    else:
        exit_reason = "unknown"
    longer_term_broken = states.get("longer_term_not_broken") == "failed"
    return {
        "exit_reason": exit_reason,
        "observation_eligibility": (
            "longer_term_broken" if longer_term_broken else "eligible_watch"
        ),
        "reentry_condition": (
            "close back above session vwap and no new 15/30-minute low"
        ),
        "hard_invalidation": _number(features.get("invalidation_price")),
    }


def _is_decelerating(current: float, previous: float) -> bool:
    return current > previous


def _evaluate_semantics(
    setup: SetupType,
    features: Mapping[str, object],
    condition: Callable[..., None],
) -> None:
    check = condition
    stage = features.get("structure_stage")
    sector = features.get("sector_stage")
    slope5 = _number(features.get("ma5_slope_pct_5d"))
    slope20 = _number(features.get("ma20_slope_pct_5d"))
    slope60 = _number(features.get("ma60_slope_pct_5d"))
    prev_slope60 = _number(features.get("ma60_slope_pct_5d_prev"))
    close = _number(features.get("close"))
    ma5 = _number(features.get("ma5"))
    ma20 = _number(features.get("ma20"))
    ma60 = _number(features.get("ma60"))
    pressure = _number(features.get("pressure"))
    above_vwap = _bool_or_unknown(features.get("last_above_intraday_vwap"))
    new_low_15m = _bool_or_unknown(features.get("new_low_15m"))
    new_low_30m = _bool_or_unknown(features.get("new_low_30m"))

    if setup is SetupType.REVERSAL_STARTER:
        check(
            "stage_is_turn",
            stage in {"compression_turn", "prelaunch_turn"}
            if stage is not None
            else None,
            required=True,
        )
        check(
            "ma60_slope_decelerating",
            None
            if slope60 is None
            else (
                slope60 > -0.25
                # "下行斜率变缓": with the previous day's slope persisted the
                # turn must be visible as a rising slope, not just a level
                # that is not yet deeply negative.  Without history the static
                # bound is the documented fallback, not a silent weakening.
                and (prev_slope60 is None or _is_decelerating(slope60, prev_slope60))
            ),
            required=True,
        )
        check(
            "ma20_flat_or_up",
            None if slope20 is None else slope20 >= -0.10,
            required=True,
        )
        check("ma5_turning_up", None if slope5 is None else slope5 > 0.0, required=True)
        cluster_ok = (
            None
            if close is None or ma5 is None or ma20 is None or ma60 is None
            else close >= min(ma5, ma20, ma60)
        )
        check("price_in_ma_cluster", cluster_ok, required=True)
        check(
            "sector_not_retreat",
            sector != "retreat" if sector is not None else None,
            required=True,
        )
        check(
            "intraday_not_making_new_low",
            None
            if new_low_15m is None and new_low_30m is None
            else not (new_low_15m is True or new_low_30m is True),
            required=False,
        )
    elif setup is SetupType.MA_PULLBACK_CONFIRM:
        check(
            "ma5_not_down", None if slope5 is None else slope5 >= -0.10, required=True
        )
        check(
            "pullback_near_ma5",
            None
            if close is None or ma5 is None
            else abs(close / ma5 - 1.0) <= 0.02
            or features.get("pullback_confirmed") is True,
            required=True,
        )
        check(
            "intraday_not_making_new_low",
            None
            if new_low_15m is None and new_low_30m is None
            else not (new_low_15m is True or new_low_30m is True),
            required=True,
        )
        check(
            "reclaimed_vwap",
            above_vwap if isinstance(above_vwap, bool) else None,
            required=True,
        )
        check(
            "volume_price_support",
            features.get("volume_price_state")
            in {"pullback_volume_ok", "reclaim_volume_ok"}
            if features.get("volume_price_state") is not None
            else None,
            required=True,
        )
        check(
            "pressure_space",
            None if close is None or pressure is None else pressure > close,
            required=True,
        )
        check(
            "sector_not_retreat",
            sector != "retreat" if sector is not None else None,
            required=False,
        )
    elif setup is SetupType.MA20_SUPPORT_RECLAIM:
        check(
            "ma20_not_down",
            None if slope20 is None else slope20 >= -0.10,
            required=True,
        )
        check(
            "price_near_ma20",
            None if close is None or ma20 is None else close >= ma20 * 0.98,
            required=True,
        )
        check(
            "intraday_not_making_new_low",
            None
            if new_low_15m is None and new_low_30m is None
            else not (new_low_15m is True or new_low_30m is True),
            required=True,
        )
        check(
            "reclaimed_vwap",
            above_vwap if isinstance(above_vwap, bool) else None,
            required=True,
        )
        check(
            "sector_not_retreat",
            sector != "retreat" if sector is not None else None,
            required=True,
        )
        check(
            "support_volume_not_distribution",
            features.get("volume_price_state") != "distribution"
            if features.get("volume_price_state") is not None
            else None,
            required=True,
        )
        if features.get("ma20_break") is True:
            condition("ma20_break_veto", False, required=True)
    elif setup is SetupType.TREND_RECLAIM_VWAP:
        check(
            "trend_structure",
            stage in {"trend_reclaim", "trend_extension"}
            if stage is not None
            else None,
            required=True,
        )
        check(
            "ma5_and_ma20_turn_up",
            None if slope5 is None or slope20 is None else slope5 > 0 and slope20 > 0,
            required=True,
        )
        check(
            "price_at_ma60",
            None if close is None or ma60 is None else close >= ma60,
            required=True,
        )
        check(
            "reclaimed_vwap",
            above_vwap if isinstance(above_vwap, bool) else None,
            required=True,
        )
        check(
            "intraday_not_making_new_low",
            None
            if new_low_15m is None and new_low_30m is None
            else not (new_low_15m is True or new_low_30m is True),
            required=True,
        )
        check(
            "market_tailwind",
            features.get("market_context_direction") == "tailwind"
            if features.get("market_context_direction") is not None
            else None,
            required=True,
        )
        check(
            "sector_sync",
            features.get("sector_sync")
            if isinstance(features.get("sector_sync"), bool)
            else None,
            required=True,
        )
    elif setup is SetupType.BREAKOUT_FOLLOW:
        prior = _number(features.get("prior_high_20"))
        volume = _number(features.get("volume_ratio_5"))
        check(
            "trend_extension_structure",
            stage == "trend_extension" if stage is not None else None,
            required=True,
        )
        check(
            "breakout_holds",
            None if close is None or prior is None else close > prior,
            required=True,
        )
        check(
            "volume_confirms", None if volume is None else volume >= 1.0, required=True
        )
        check(
            "reclaimed_vwap",
            above_vwap if isinstance(above_vwap, bool) else None,
            required=True,
        )
        check(
            "market_tailwind",
            features.get("market_context_direction") == "tailwind"
            if features.get("market_context_direction") is not None
            else None,
            required=True,
        )
        check(
            "sector_sync",
            features.get("sector_sync")
            if isinstance(features.get("sector_sync"), bool)
            else None,
            required=True,
        )
        check(
            "not_overextended",
            None if volume is None else volume <= 3.0,
            required=False,
        )
    elif setup is SetupType.TEMPORARY_EXIT_WATCH:
        distance = _number(features.get("distance_ma5_pct"))
        check(
            "overextended_or_vwap_lost",
            None
            if distance is None and not isinstance(above_vwap, bool)
            else ((distance is not None and distance >= 5.0) or above_vwap is False),
            required=True,
        )
        check(
            "longer_term_not_broken",
            features.get("ma20_break") is not True,
            required=True,
        )
    elif setup is SetupType.WATCH_OR_REJECT:
        check("core_setup_unconfirmed", False, required=False)


def _number(value: object) -> float | None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
    ):
        return None
    return float(value)


def _bool_or_unknown(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _missing(value: object) -> bool:
    return (
        value is None
        or value == "unknown"
        or (isinstance(value, str) and not value.strip())
    )
