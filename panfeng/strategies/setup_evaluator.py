"""Pure setup evaluation with fail-closed gates and explicit reason codes."""

from __future__ import annotations

from dataclasses import dataclass
import math
from collections.abc import Callable, Mapping

from panfeng.contracts import SetupType
from panfeng.indicators.vcp import VCP_CONFIRM_MIN_CLUES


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


# Declared veto names (e.g. ``sector_retreat``, ``sector_overheated``,
# ``sector_repair_watch``, ``price_below_invalidation``) serve as the single
# manifest for registry/UI display and are enforced both via boolean flags in
# ``features`` and via explicit ``sector_stage`` / price checks in
# ``evaluate_setup``.
SETUP_SPECS = {
    SetupType.REVERSAL_STARTER: SetupSpec(
        SetupType.REVERSAL_STARTER,
        (
            "close",
            "ma5",
            "ma20",
            "structure_stage",
            "ma5_slope_pct_5d",
            "ma20_slope_pct_5d",
            "ma60_slope_pct_5d",
            "invalidation_price",
        ),
        (
            "relative_strength",
            "new_low_15m",
            "new_low_30m",
            "intraday_vwap",
            "macd_histogram",
            "macd_histogram_prev",
            "volume_ratio_5",
            # TODO 213 remaining helpers: MACD improving near the zero axis or
            # a bullish divergence, and the sector repairing (or a core symbol
            # confirming first -- carried by the sector_sync probe semantics).
            "macd_improve_or_divergence",
            "sector_repair_or_leader",
        ),
        (
            "risk_veto",
            "sector_retreat",
            "sector_repair_watch",
            "sector_overheated",
            "price_below_invalidation",
        ),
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
        ("failed_reclaim", "ma20_break", "sector_retreat", "sector_overheated"),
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
        ("ma20_break", "sector_retreat", "sector_overheated"),
    ),
    SetupType.TREND_RECLAIM_VWAP: SetupSpec(
        SetupType.TREND_RECLAIM_VWAP,
        (
            "close",
            "intraday_vwap",
            "market_context_direction",
            "ma5_slope_pct_5d",
            "ma10_slope_pct_5d",
            "ma20_slope_pct_5d",
            "ma60_slope_pct_5d",
            "new_low_15m",
            "new_low_30m",
            "invalidation_price",
        ),
        ("volume_ratio_5", "anchored_vwap", "sector_sync"),
        ("vwap_failure", "sector_retreat", "sector_overheated"),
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
        (
            "relative_strength",
            "probe_validation",
            "volume_price_state",
            # TODO 223 helpers: relative strength positive and a shallow
            # pullback above the breakout level after the break.
            "relative_strength_positive",
            "shallow_pullback_after_breakout",
        ),
        ("failed_breakout", "sector_retreat", "sector_overheated", "risk_veto"),
    ),
    SetupType.RANGE_PULLBACK: SetupSpec(
        SetupType.RANGE_PULLBACK,
        # range_pullback 的全部准入证据：仅这四个价格字段。缺一即
        # missing_required（fail-closed）。刻意不含 market_tailwind——它
        # 只认 trend，会挡掉震荡市的回踩出口。
        ("close", "ma5", "low", "invalidation_price"),
        (),
        (
            "sector_retreat",
            "sector_overheated",
            "risk_veto",
            "price_below_invalidation",
        ),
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
    # 2026-11-11 结构规则空洞修复：MA60 仍上行时的趋势内回踩，走的是
    # 「回踩确认」而不是「突破跟随」或「VWAP 收复」。这里只改路由，
    # MA_PULLBACK_CONFIRM 的 required/veto/条件门禁一格不放宽。
    "trend_pullback": SetupType.MA_PULLBACK_CONFIRM,
    # Base building *is* the MA20-support context: price holding at/above a
    # flat MA20 while the long average still falls.  Whether the row actually
    # earns the setup is the evaluator's job (VWAP reclaim, no new low,
    # volume, sector) - routing only decides who evaluates it.
    "base_building": SetupType.MA20_SUPPORT_RECLAIM,
    "downtrend": SetupType.WATCH_OR_REJECT,
    "breakdown": SetupType.WATCH_OR_REJECT,
}

_BUY_SETUPS: frozenset[SetupType] = frozenset(
    {
        SetupType.REVERSAL_STARTER,
        SetupType.MA_PULLBACK_CONFIRM,
        SetupType.MA20_SUPPORT_RECLAIM,
        SetupType.TREND_RECLAIM_VWAP,
        SetupType.BREAKOUT_FOLLOW,
        SetupType.RANGE_PULLBACK,
    }
)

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
    """Every structure stage that routes to ``setup``.

    Includes both the unconditional stage map and the context-conditional
    routes below, so the registry's declared applicability covers every way a
    candidate can actually be produced.
    """

    stages = {stage for stage, target in SETUP_STRUCTURE_MAP.items() if target is setup}
    stages |= {stage for (stage, target) in CONTEXTUAL_SETUP_ROUTES if target is setup}
    # 市场级覆盖不挑 stage：只要 predicate 成立，任意 stage 都能产出该 setup。
    # 声明为全 stage，registry 的 applicable_structures 才不会漏报可达路径。
    if any(target is setup for _, target in MARKET_CONTEXT_SETUP_OVERRIDES):
        stages |= set(SETUP_STRUCTURE_MAP)
    return tuple(sorted(stages))


def _is_ma5_pullback_context(features: Mapping[str, object]) -> bool:
    """True when a trend-reclaim row is a pullback to MA5, not a reclaim follow."""

    close = _number(features.get("close"))
    ma5 = _number(features.get("ma5"))
    if close is None or ma5 is None or ma5 <= 0:
        return False
    return abs(close / ma5 - 1.0) <= 0.02


#: Context-conditional routes: a stage's default setup can be narrowed to a
#: more specific one when the row itself carries the distinguishing evidence.
#: The predicate must be deterministic on frozen row values only.
CONTEXTUAL_SETUP_ROUTES: dict[
    tuple[str, SetupType], Callable[[Mapping[str, object]], bool]
] = {
    # A trend reclaim whose price sits back at MA5 is a *pullback confirmation*
    # inside the reclaim, not a VWAP reclaim follow: same stage, different
    # setup, and the row itself says which one applies.
    ("trend_reclaim", SetupType.MA_PULLBACK_CONFIRM): _is_ma5_pullback_context,
}


def _is_range_pullback_context(features: Mapping[str, object]) -> bool:
    """震荡市回踩 MA5：沿用历史盘前预扫的 range_pullback 价格判据。

    历史判据原文（仅作来源说明）：
        market == "range" and low <= ma5 * 1.015 and ma5 <= close <= ma5 * 1.03

    这是市场级出口——震荡市里个股回踩 MA5 的结构在 structure.py 里
    大多落成 unknown/trend_extension，拿不到任何进攻形态。此处只按行内
    冻结值判定，缺任一字段返回 False（fail-closed，不猜、不放宽）；
    板块与风险准入由评估层统一把关，不在此处重复实现。
    """
    if features.get("market_regime") != "range":
        return False
    close = _number(features.get("close"))
    ma5 = _number(features.get("ma5"))
    low = _number(features.get("low"))
    if close is None or ma5 is None or low is None or ma5 <= 0:
        return False
    return low <= ma5 * 1.015 and ma5 <= close <= ma5 * 1.03


#: 市场级覆盖：与具体 stage 无关，只要行内证据满足就在 stage 路由之前接管。
#: 市场级覆盖：恢复历史预扫已有、结构路由未覆盖的市场专属出口（当前仅 range_pullback）。
MARKET_CONTEXT_SETUP_OVERRIDES: tuple[
    tuple[Callable[[Mapping[str, object]], bool], SetupType], ...
] = ((_is_range_pullback_context, SetupType.RANGE_PULLBACK),)


def route_setup(stage: str | None, features: Mapping[str, object]) -> SetupType:
    """Route a row to its setup: market overrides, stage map, then context."""

    for predicate, target in MARKET_CONTEXT_SETUP_OVERRIDES:
        if predicate(features):
            return target
    base = (
        SETUP_STRUCTURE_MAP.get(stage, SetupType.WATCH_OR_REJECT)
        if stage
        else SetupType.WATCH_OR_REJECT
    )
    for (route_stage, target), predicate in CONTEXTUAL_SETUP_ROUTES.items():
        if stage == route_stage and predicate(features):
            return target
    return base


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
        resolved in _BUY_SETUPS
        and features.get("sector_stage") == "acceleration_climax"
        and "veto:sector_overheated" not in reasons
    ):
        reasons.append("veto:sector_overheated")
    if (
        resolved is SetupType.TREND_RECLAIM_VWAP
        and features.get("sector_stage") == "retreat"
        and "veto:sector_retreat" not in reasons
    ):
        reasons.append("veto:sector_retreat")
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
    if (
        resolved is SetupType.REVERSAL_STARTER
        and features.get("sector_stage") == "repair_watch"
        and "veto:sector_repair_watch" not in reasons
    ):
        reasons.append("veto:sector_repair_watch")
    if resolved is SetupType.REVERSAL_STARTER:
        # 批次 39（TODO 735）：持续创新低不接刀——20 日收盘低点仍在下移**且**
        # 昨收就在该下移低点之下/持平（连续新低 regime）。与失效位破位互补：
        # price_below_invalidation 管"当日破位离场"，本 veto 管"下移通道里
        # 压根不进场"；今日反弹站上 MA5 也救不了下移中的低点。
        _invalidation = _number(features.get("invalidation_price"))
        _invalidation_prev = _number(features.get("invalidation_price_prev"))
        _prev_close = _number(features.get("previous_close"))
        if (
            _invalidation is not None
            and _invalidation_prev is not None
            and _prev_close is not None
            and _invalidation < _invalidation_prev
            and _prev_close <= _invalidation_prev
        ):
            reasons.append("veto:persistent_new_lows")
    if resolved in {SetupType.MA_PULLBACK_CONFIRM, SetupType.MA20_SUPPORT_RECLAIM}:
        # TODO 214/215 vetoes, shared by both pullback setups.
        volume_ratio = _number(features.get("volume_ratio_5"))
        ma20_value = _number(features.get("ma20"))
        reclaim_vwap = _bool_or_unknown(features.get("last_above_intraday_vwap"))
        if features.get("sector_stage") == "retreat":
            reasons.append("veto:sector_retreat")
        if reclaim_vwap is False:
            # 反抽不过 VWAP: the reclaim failed - not a watch, a rejection.
            reasons.append("veto:failed_reclaim_vwap")
        if (
            close is not None
            and ma20_value is not None
            and volume_ratio is not None
            and close < ma20_value
            and volume_ratio > 1.5
        ):
            # 放量跌破 MA20: heavy volume through the medium average ends the
            # setup regardless of what the intraday windows did after.
            reasons.append("veto:volume_break_ma20")
    if resolved is SetupType.RANGE_PULLBACK:
        # 与进攻形态一致的保守 veto：板块退潮 / 强风险覆盖 / 收盘破失效位。
        # 沿用历史预扫的保守 veto，并保留评估层通用的硬否决纪律，不放宽。
        if features.get("sector_stage") == "retreat":
            reasons.append("veto:sector_retreat")
        if features.get("risk_veto") is True:
            reasons.append("veto:risk_veto")
        if close is not None and invalidation is not None and close <= invalidation:
            reasons.append("veto:price_below_invalidation")
    if resolved is SetupType.BREAKOUT_FOLLOW:
        # TODO 224 vetoes: a high-position false break (heavy volume that
        # stalls and falls back through the level), a retreating sector, and
        # the explicit strong-risk channel.
        breakout_prior = _number(features.get("prior_high_20"))
        breakout_volume = _number(features.get("volume_ratio_5"))
        if features.get("sector_stage") == "retreat":
            reasons.append("veto:sector_retreat")
        if features.get("risk_veto") is True:
            reasons.append("veto:risk_veto")
        if (
            close is not None
            and breakout_prior is not None
            and close <= breakout_prior
            and breakout_volume is not None
            and breakout_volume >= 1.0
        ):
            # Heavy volume into a close back below the broken level: the
            # breakout failed, this is a rejection rather than a watch.
            reasons.append("veto:failed_breakout")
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


def evaluate_starter_confirmation(
    features: Mapping[str, object],
    *,
    t1_context: Mapping[str, object] | None = None,
) -> SetupEvaluation:
    """Reverse-starter add-on gate (TODO 226).

    A ``starter_only`` probe earns an upgrade to ``confirmed_entry`` only when
    the trigger still holds, MA5 has not turned back down, and the sector gives
    further confirmation.  Missing evidence keeps the probe at starter size -
    it never blocks the first structural position, and it never sizes the
    add-on as if confirmation had happened.
    """

    reasons: list[str] = []
    conditions: list[dict[str, object]] = []
    evidence_refs = features.get("evidence_refs", ())
    if not isinstance(evidence_refs, (list, tuple)):
        evidence_refs = ()

    def condition(name: str, passed: bool | None) -> None:
        state = "unknown" if passed is None else ("passed" if passed else "failed")
        conditions.append(
            {
                "name": name,
                "state": state,
                "required": True,
                "evidence_refs": list(evidence_refs),
                "reason_code": (
                    None if state == "passed" else f"condition_{state}:{name}"
                ),
            }
        )
        if passed is False:
            reasons.append(f"condition_failed:{name}")
        elif passed is None:
            reasons.append(f"condition_unknown:{name}")

    close = _number(features.get("close"))
    trigger = _number(features.get("trigger_price"))
    slope5 = _number(features.get("ma5_slope_pct_5d"))
    invalidation = _number(features.get("invalidation_price"))

    condition(
        "trigger_held",
        None if close is None or trigger is None else close >= trigger,
    )
    condition("ma5_not_returned_down", None if slope5 is None else slope5 > 0.0)
    condition(
        "sector_further_confirmation",
        features.get("sector_sync") is True
        if features.get("sector_sync") is not None
        else None,
    )
    if close is not None and invalidation is not None and close <= invalidation:
        reasons.append("veto:price_below_invalidation")
    status = (
        "signal"
        if not reasons
        else "reject"
        if any(
            item.startswith("veto:") or item.startswith("condition_failed:")
            for item in reasons
        )
        else "watch"
    )
    return SetupEvaluation(
        SetupType.REVERSAL_STARTER,
        status,
        trigger,
        invalidation,
        False,
        tuple(reasons),
        ("close", "trigger_price", "ma5_slope_pct_5d"),
        ("sector_sync",),
        ("price_below_invalidation",),
        True,
        tuple(conditions),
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
            None if _missing_sector_stage(sector) else sector != "retreat",
            required=True,
        )
        check(
            "intraday_not_making_new_low",
            None
            if new_low_15m is None and new_low_30m is None
            else not (new_low_15m is True or new_low_30m is True),
            required=False,
        )
        # 批次 39（TODO 734）：止跌证据是 required——"只在止跌证据出现时输出"。
        # 两条独立证据取"或"：① 收盘站回 MA5（**收盘口径**，盘中触线不算——
        # close == ma5 不成立）；② 20 日收盘低点不再下移且价格在其上方
        # （invalidation_price 即 low_20，前日值由 signal_input 摊平）。两者都
        # 可测且都不成立 → failed → reject；任一缺证据 → unknown → watch。
        invalidation_value = _number(features.get("invalidation_price"))
        invalidation_prev = _number(features.get("invalidation_price_prev"))
        reclaim = None if (close is None or ma5 is None) else close > ma5
        floor_holding = (
            None
            if (
                close is None or invalidation_value is None or invalidation_prev is None
            )
            else (
                invalidation_value >= invalidation_prev and close > invalidation_value
            )
        )
        if reclaim is True or floor_holding is True:
            stop_decline: bool | None = True
        elif reclaim is False and floor_holding is False:
            stop_decline = False
        else:
            stop_decline = None
        check("stop_decline_evidence", stop_decline, required=True)
        # Supporting（TODO 734）：RSI14 触底回升——前值 <35 且当前更高。缺
        # RSI = unknown，不 fail-open；supporting 永不单独否决。
        rsi14_value = _number(features.get("rsi14"))
        rsi14_prev = _number(features.get("rsi14_prev"))
        rsi_bottom_turn = (
            None
            if rsi14_value is None or rsi14_prev is None
            else (rsi14_prev < 35.0 and rsi14_value > rsi14_prev)
        )
        check("rsi_bottom_turn", rsi_bottom_turn, required=False)
        if stage == "compression_turn":
            # P2-4 VCP：只作为 compression_turn 的辅助确认（required=False）。
            # 线索数达到阈值才给 passed；字段缺失（预热不足→unknown）时是
            # unknown 而不是 False —— 缺证据不能被记成"证据反对"。它永远不会
            # 单独生成候选、买点、失效位或账户动作。
            clues_met = _number(features.get("vcp_clues_met"))
            check(
                "vcp_compression_support",
                (None if clues_met is None else clues_met >= VCP_CONFIRM_MIN_CLUES),
                required=False,
            )
        if stage == "prelaunch_turn":
            # TODO 185: prelaunch 的"可试错"语义需要 MACD 或成交改善之一确认。
            # MACD 改善 = 柱状为正或较前日放大（前日柱由 signal_input 摊平）；
            # 成交改善 = 量比 >= 1。判据是"或"：任一改善即确认；两者都缺证据
            # 或无法证伪时 unknown → watch（结构完美的行仍留 candidate，不
            # reject）；两者都可测且都不改善才 failed → reject。
            hist = _number(features.get("macd_histogram"))
            hist_prev = _number(features.get("macd_histogram_prev"))
            volume_ratio = _number(features.get("volume_ratio_5"))
            macd_improving = (
                None
                if hist is None
                else hist > 0.0 or (hist_prev is not None and hist > hist_prev)
            )
            volume_improving = None if volume_ratio is None else volume_ratio >= 1.0
            if macd_improving is True or volume_improving is True:
                improvement = True
            elif macd_improving is False and volume_improving is False:
                improvement = False
            else:
                improvement = None
            check(
                "prelaunch_momentum_or_volume_improving",
                improvement,
                required=True,
            )
        # Supporting (TODO 213 remainder): MACD improving near the zero axis or
        # a bullish divergence, and the sector repairing / a core symbol
        # confirming first.  None of these can substitute for a required gate
        # and none vetoes on its own; missing evidence stays unknown.
        hist_any = _number(features.get("macd_histogram"))
        hist_prev_any = _number(features.get("macd_histogram_prev"))
        macd_improving = (
            None
            if hist_any is None
            else hist_any > 0.0
            or (hist_prev_any is not None and hist_any > hist_prev_any)
        )
        divergence = features.get("bullish_divergence")
        check(
            "macd_improve_or_divergence",
            (True if divergence is True else macd_improving)
            if divergence is not None or macd_improving is not None
            else None,
            required=False,
        )
        check(
            # "板块修复或核心股先行": the row's sector gate carries the
            # same-window core-probe semantics (sector_sync=True requires at
            # least one validated core-symbol probe), so it is the evidence
            # this helper reads; a finer "leader fired first" reading has no
            # row-level producer yet and is declared, not invented.
            "sector_repair_or_leader",
            features.get("sector_sync") is True
            if features.get("sector_sync") is not None
            else None,
            required=False,
        )
    elif setup is SetupType.MA_PULLBACK_CONFIRM:
        ma10 = _number(features.get("ma10"))
        volume_ratio = _number(features.get("volume_ratio_5"))
        macd_hist = _number(features.get("macd_histogram"))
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
        pullback_anchor = ma10 if ma10 is not None else ma5
        check(
            # 回踩不破: the pullback must not have broken the shorter anchor
            # (MA10 when measurable, otherwise MA5).  A dip through it is a
            # pullback that failed, not one being confirmed.
            "pullback_holds_ma10",
            None
            if close is None or pullback_anchor is None
            else close >= pullback_anchor * 0.99,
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
            in {
                "pullback_volume_ok",
                "reclaim_volume_ok",
                # P2-4：缩量破 MA5 后 MA20 承接是建设性回踩形态；放量突破
                # 同样量价配合。两者都不改变"量价支撑"的判定方向。
                "ma20_reclaim_shrink",
                "breakout_volume",
                # 12-14 数据校准：平量收复 MA5（0.5~1.0）——五年回测中该带
                # T+20 期望最好（+0.61%~+0.79%），与 reclaim_volume_ok 同为
                # 量价配合方向。
                "reclaim_volume_normal",
            }
            # 数据不足时 _volume_price_state 返回 "unknown" 字符串：那是
            # "没证据"，必须记 unknown（watch）而不是 failed（reject）——
            # 与本文件其他检查的纪律一致，缺证据不能被记成证据反对。
            if features.get("volume_price_state") not in (None, "unknown")
            else None,
            required=True,
        )
        check(
            "pressure_space",
            None if close is None or pressure is None else pressure > close,
            required=True,
        )
        invalidation_value = _number(features.get("invalidation_price"))
        check(
            # 失效风险合理: the invalidation must sit below price, otherwise
            # the setup would be "confirmed" already inside its own stop.
            "invalidation_below_price",
            None
            if close is None or invalidation_value is None
            else close > invalidation_value,
            required=True,
        )
        check(
            "sector_not_retreat",
            None if _missing_sector_stage(sector) else sector != "retreat",
            required=False,
        )
        # Supporting (TODO 213): none of these can substitute for a required
        # condition, and none can veto on its own.
        check(
            "sector_sync_strength",
            features.get("sector_sync") is True
            if features.get("sector_sync") is not None
            else None,
            required=False,
        )
        check(
            # 12-14 数据校准：健康回踩量能带 0.5~1.2。回踩日量比中位 0.81、
            # 放量 1.2x 通过率仅 6.4%（基线 21.3%）——回踩与放量结构性互斥；
            # 量比分桶显示 0.5~1.2 为正期望带（+0.61%/+0.79%），>1.2 放量桶
            # 最差（-0.59%）、<0.5 枯竭桶 -0.60%。supporting 层不再是"放量"。
            "volume_confirms",
            None if volume_ratio is None else 0.5 <= volume_ratio <= 1.2,
            required=False,
        )
        check(
            # 动能改善: single-day proxy - histogram above zero means the
            # momentum is not deteriorating; a true "improving" reading needs
            # the previous day's histogram, which the row does not carry yet.
            "macd_momentum_positive",
            None if macd_hist is None else macd_hist > 0.0,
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
            None
            if close is None or ma20 is None
            else ma20 * 0.98 <= close <= ma20 * 1.03,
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
            None if _missing_sector_stage(sector) else sector != "retreat",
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
        # Supporting (TODO 216): 缩量回踩、底背离、筹码潜在支撑、核心股先行.
        # A chip reading explains where support *might* sit; it never confirms
        # the stop and never replaces the required evidence above.
        check(
            "pullback_volume_shrink",
            features.get("volume_price_state") == "pullback_volume_ok"
            if features.get("volume_price_state") is not None
            else None,
            required=False,
        )
        check(
            "bullish_divergence",
            features.get("bullish_divergence") is True
            if features.get("bullish_divergence") is not None
            else None,
            required=False,
        )
        chip_low = _number(features.get("chip_dense_zone_low"))
        check(
            "chip_support_below",
            None if chip_low is None or close is None else close >= chip_low,
            required=False,
        )
        check(
            "sector_sync_strength",
            features.get("sector_sync") is True
            if features.get("sector_sync") is not None
            else None,
            required=False,
        )
    elif setup is SetupType.TREND_RECLAIM_VWAP:
        slope10 = _number(features.get("ma10_slope_pct_5d"))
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
            # TODO 220: the medium average must be turning up too -- the
            # reclaim cannot rest on the fast pair alone.
            "ma10_turn_up",
            None if slope10 is None else slope10 > 0,
            required=True,
        )
        check(
            # TODO 220: "站上或回踩确认 MA60" -- holding above, or back within
            # 2% of it while the reclaim is in progress.  A deep fall below
            # the average is not a confirmed reclaim.
            "price_at_ma60",
            None if close is None or ma60 is None else close >= ma60 * 0.98,
            required=True,
        )
        anchored = _number(features.get("vwap_20"))
        check(
            # TODO 220: "VWAP 与 MA60/平台/突破位接近" -- the anchored VWAP
            # (20-day) sitting within 3% of MA60 says price is reclaiming
            # into a level the longer-horizon money already paid; a far-away
            # VWAP means the "reclaim" is chasing.
            "vwap_near_anchor",
            None
            if anchored is None or ma60 is None or ma60 <= 0
            else abs(anchored / ma60 - 1.0) <= 0.03,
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
            # Sector + at-least-one-core-symbol confirmation: the producer
            # (evaluate_sector_sync) only returns synchronized when a
            # validated sector probe AND at least one validated core-symbol
            # probe agree, so this one boolean carries the TODO's "板块指数
            # 和至少一只核心股同步修复".
            "sector_sync",
            features.get("sector_sync")
            if isinstance(features.get("sector_sync"), bool)
            else None,
            required=True,
        )
        check(
            "sector_strong_for_breakout",
            None if _missing_sector_stage(sector) else sector == "right_side_confirmed",
            required=True,
        )
        # Supporting (TODO 218): 成交量健康、MACD 未明显衰竭、锚定 VWAP 同向.
        # These refine the entry, they cannot rescue a failed required gate.
        reclaim_volume = _number(features.get("volume_ratio_5"))
        reclaim_hist = _number(features.get("macd_histogram"))
        check(
            "volume_healthy",
            None if reclaim_volume is None else 0.8 <= reclaim_volume <= 3.0,
            required=False,
        )
        check(
            "macd_not_exhausted",
            None if reclaim_hist is None else reclaim_hist >= 0.0,
            required=False,
        )
        check(
            "anchored_vwap_support",
            None if anchored is None or close is None else close >= anchored,
            required=False,
        )
    elif setup is SetupType.BREAKOUT_FOLLOW:
        prior = _number(features.get("prior_high_20"))
        volume = _number(features.get("volume_ratio_5"))
        strength = _number(features.get("relative_strength"))
        check(
            "trend_extension_structure",
            stage == "trend_extension" if stage is not None else None,
            required=True,
        )
        check(
            # TODO 222 "突破后不快速回落": price still holding above the
            # broken level.  A close back below it is the fast fade, and the
            # veto below turns the heavy-volume version into an explicit one.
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
            "sector_strong_for_breakout",
            None if _missing_sector_stage(sector) else sector == "right_side_confirmed",
            required=True,
        )
        # Supporting (TODO 223): relative strength positive (the row carries
        # no previous-day strength, so "improving" is proxied, declared as
        # such) and the pullback after the break staying shallow.
        check(
            "relative_strength_positive",
            None if strength is None else strength > 0.0,
            required=False,
        )
        check(
            "shallow_pullback_after_breakout",
            None if close is None or prior is None else prior < close <= prior * 1.06,
            required=False,
        )
        check(
            "not_overextended",
            None if volume is None else volume <= 3.0,
            required=False,
        )
    elif setup is SetupType.RANGE_PULLBACK:
        # 沿用历史预扫 range_pullback 判据：市场档位 + MA5 回踩容忍带。
        # 三个条件在这里复述一遍以进证据链（route 已按同一判据覆盖路由）。
        low = _number(features.get("low"))
        regime = features.get("market_regime")
        check(
            "market_is_range",
            regime == "range" if regime is not None else None,
            required=True,
        )
        check(
            "pullback_near_ma5",
            None if low is None or ma5 is None or ma5 <= 0 else low <= ma5 * 1.015,
            required=True,
        )
        check(
            "close_at_ma5_band",
            None
            if close is None or ma5 is None or ma5 <= 0
            else ma5 <= close <= ma5 * 1.03,
            required=True,
        )
        check(
            "sector_ready_for_range_pullback",
            None
            if _missing_sector_stage(sector)
            else sector in {"right_side_confirmed", "repair_watch"},
            required=True,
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


def _missing_sector_stage(value: object) -> bool:
    return (
        value is None
        or value in {"unknown", "unavailable"}
        or (isinstance(value, str) and not value.strip())
    )
