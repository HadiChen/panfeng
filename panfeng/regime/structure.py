"""Ordered structure-stage classifier with explicit legacy adapter."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
import math
from numbers import Real
from typing import Any, cast

from panfeng.contracts import StructureStage
from panfeng.indicators.structure_features import UNKNOWN, slope_state
from panfeng.regime.structure_thresholds import STRUCTURE_THRESHOLDS


#: The row had every required numeric input, but no structure rule matched.
#: Kept distinct from ``missing_required:...`` and ``non_numeric:...`` so a
#: routing gap is not mistaken for a broken data chain.
UNKNOWN_NO_RULE_MATCHED = "unknown_no_rule_matched"


@dataclass(frozen=True)
class StructureDecision:
    stage: StructureStage
    transition: str
    winning_rule: str
    rejected_alternatives: tuple[str, ...]


def classify_structure(
    row: Mapping[str, Any],
    *,
    previous_stage: StructureStage | str | None = None,
    previous_transition: str | None = None,
    previous_trade_date: str | None = None,
    thresholds: Mapping[str, float] | None = None,
) -> StructureDecision:
    required = (
        "trade_date",
        "close",
        "ma5",
        "ma20",
        "ma60",
        "ma5_slope_pct_5d",
        "ma20_slope_pct_5d",
        "ma60_slope_pct_5d",
        "ma_convergence_score",
    )
    # 链路残缺留痕：必填字段缺失/非数值时 stage 仍为 UNKNOWN（fail-closed
    # 行为不变），但 winning_rule 用 ``missing_required:``/``non_numeric:``
    # 前缀把「输入链断了」与「真·无规则匹配」区分开——否则调用方看到
    # unknown 无法判断是数据残缺还是规则未命中（批次 36 池工具踩过）。
    missing = [field for field in required if _missing_required(row.get(field))]
    if missing:
        return StructureDecision(
            stage=StructureStage.UNKNOWN,
            transition="unknown",
            winning_rule=f"missing_required:{missing[0]}",
            rejected_alternatives=(),
        )
    trade_date_text = str(row.get("trade_date"))
    if not _is_iso_date(trade_date_text):
        return StructureDecision(
            stage=StructureStage.UNKNOWN,
            transition="unknown",
            winning_rule="invalid_trade_date",
            rejected_alternatives=(),
        )

    numeric_fields = required[1:]
    resolved = tuple(_number(row.get(field)) for field in numeric_fields)
    non_numeric = [
        field for field, value in zip(numeric_fields, resolved) if value is None
    ]
    if non_numeric:
        return StructureDecision(
            stage=StructureStage.UNKNOWN,
            transition="unknown",
            winning_rule=f"non_numeric:{non_numeric[0]}",
            rejected_alternatives=(),
        )
    (
        close,
        ma5,
        ma20,
        ma60,
        ma5_slope,
        ma20_slope,
        ma60_slope,
        convergence,
    ) = cast(
        tuple[float, float, float, float, float, float, float, float],
        resolved,
    )

    resolved_thresholds: Mapping[str, float] = {
        **STRUCTURE_THRESHOLDS,
        **(thresholds or {}),
    }

    checks = [
        ("hard_breakdown", _is_breakdown(row, close)),
        (
            "trend_extension",
            _is_trend_extension(
                close, ma5, ma20, ma60, ma5_slope, ma20_slope, ma60_slope
            ),
        ),
        (
            "trend_pullback",
            _is_trend_pullback(
                close, ma5, ma20, ma60, ma5_slope, ma20_slope, ma60_slope
            ),
        ),
        (
            "trend_reclaim",
            _is_trend_reclaim(
                row, close, ma5, ma20, ma60, ma5_slope, ma20_slope, ma60_slope
            ),
        ),
        ("prelaunch_turn", _is_prelaunch(close, ma20, ma60, ma5_slope, ma20_slope)),
        (
            "compression_turn",
            _is_compression(
                close,
                ma5,
                ma20,
                ma60,
                ma5_slope,
                ma20_slope,
                ma60_slope,
                convergence,
                row,
                resolved_thresholds,
            ),
        ),
        (
            "base_building",
            _is_base_building(
                close,
                ma20,
                ma60,
                ma5_slope,
                ma20_slope,
                ma60_slope,
                row,
                resolved_thresholds,
            ),
        ),
        (
            "downtrend",
            _is_downtrend(close, ma5, ma20, ma60, ma5_slope, ma20_slope, ma60_slope),
        ),
    ]
    winning_rule = UNKNOWN_NO_RULE_MATCHED
    rejected: list[str] = []
    for index, (rule_name, matched) in enumerate(checks):
        if not matched:
            continue
        winning_rule = rule_name
        rejected = [name for name, _later_matched in checks[index + 1 :]]
        break

    stage = _stage_from_rule(winning_rule)
    transition = _transition(
        stage,
        trade_date=str(row["trade_date"]),
        previous_stage=previous_stage,
        previous_transition=previous_transition,
        previous_trade_date=previous_trade_date,
    )
    return StructureDecision(
        stage=stage,
        transition=transition,
        winning_rule=winning_rule,
        rejected_alternatives=tuple(rejected),
    )


def adapt_structure_stage_to_legacy_sector_stage(
    stage: StructureStage | str,
    *,
    close: object | None = None,
    ma20: object | None = None,
    rsi14: object | None = None,
) -> str:
    resolved = (
        stage if isinstance(stage, StructureStage) else StructureStage(str(stage))
    )
    if resolved is StructureStage.UNKNOWN:
        return "unavailable"
    if resolved in {
        StructureStage.BREAKDOWN,
        StructureStage.DOWNTREND,
        StructureStage.BASE_BUILDING,
    }:
        return "retreat"
    if resolved in {StructureStage.COMPRESSION_TURN, StructureStage.PRELAUNCH_TURN}:
        return "pre_launch"
    if resolved in {StructureStage.TREND_RECLAIM, StructureStage.TREND_PULLBACK}:
        return "right_side_confirmed"
    if _is_legacy_climax(close=close, ma20=ma20, rsi14=rsi14):
        return "acceleration_climax"
    return "right_side_confirmed"


def _is_breakdown(row: Mapping[str, Any], close: float) -> bool:
    """Breakdown: decision-invalidation breach, or a platform broken beyond reclaim.

    Tier 1 (unchanged): close at/below the decision invalidation price
    (= the 20-day closing low) is an immediate hard breakdown.

    Tier 2 (TODO 188 多层级突破位): the dense-chip platform low counts as a
    broken key level only when it cannot be reclaimed - yesterday's close
    already sat below the zone.  A single-day knife through the zone stays
    with the other stages; MA20/MA60 breaches are confirmation/risk evidence,
    not breakdown triggers (persistent MA20 failure is what ``downtrend``
    already claims, and swallowing it would erase that stage).

    Intraday VWAP/path facts belong to setup and risk overlays. They must
    not rewrite the daily price-structure stage.
    """
    invalidation = _number(row.get("invalidation_price"))
    if invalidation is not None and close <= invalidation:
        return True
    zone_low = _number(row.get("chip_dense_zone_low"))
    previous_close = _number(row.get("previous_close"))
    return (
        zone_low is not None
        and previous_close is not None
        and close < zone_low
        and previous_close < zone_low
    )


def _is_downtrend(
    close: float,
    ma5: float,
    ma20: float,
    ma60: float,
    ma5_slope: float,
    ma20_slope: float,
    ma60_slope: float,
) -> bool:
    """Explicit downtrend rule; downtrend is no longer a catch-all.

    Requires the medium/long averages to be falling, the short average to be
    falling (or a rebound too weak to hold MA5), and the price to sit below
    both MA20 and MA60 - i.e. a rebound off the low that cannot reclaim the
    key averages does not leave downtrend.  A row matching no stage at all
    classifies as ``unknown`` instead of silently claiming downtrend.
    """

    ma5_state = slope_state(ma5_slope, window="ma5")
    weak_rebound = ma5_state != "up" and close < ma5
    return (
        slope_state(ma20_slope, window="ma20") == "down"
        and slope_state(ma60_slope, window="ma60") == "down"
        and (ma5_state == "down" or weak_rebound)
        and close < ma20
        and close < ma60
    )


def _is_trend_extension(
    close: float,
    ma5: float,
    ma20: float,
    ma60: float,
    ma5_slope: float,
    ma20_slope: float,
    ma60_slope: float,
) -> bool:
    return (
        close > ma5 > ma20 > ma60
        and slope_state(ma5_slope, window="ma5") == "up"
        and slope_state(ma20_slope, window="ma20") == "up"
        and slope_state(ma60_slope, window="ma60") == "up"
    )


def _is_trend_pullback(
    close: float,
    ma5: float,
    ma20: float,
    ma60: float,
    ma5_slope: float,
    ma20_slope: float,
    ma60_slope: float,
) -> bool:
    """趋势内回踩：MA60 仍在上行的多头趋势里，价格回落到 MA5 下方。

    2026-11-11 结构规则空洞修复：``_is_trend_extension`` 只收
    ``close > ma5``，``_is_trend_reclaim`` 把 MA60 斜率钉在 {flat, down}，
    两条右侧规则互斥，于是「三线斜率全 up + 均线多头排列 + 回踩到 MA5
    下方」静默落 ``unknown``，32 日冻结样本里 56 行因此从未进入条件评估。

    本规则只补分类空洞，不放宽任何门禁：仍要求守住 MA20、均线多头排列、
    三线斜率全 up；跌破 MA20 的深回踩、破位、趋势走坏一律不收。判成
    ``trend_pullback`` 后仍要过 MA_PULLBACK_CONFIRM 的 required/veto/条件。
    """
    return (
        ma5 > ma20 > ma60
        and ma20 < close <= ma5
        and slope_state(ma5_slope, window="ma5") == "up"
        and slope_state(ma20_slope, window="ma20") == "up"
        and slope_state(ma60_slope, window="ma60") == "up"
    )


def _is_trend_reclaim(
    row: Mapping[str, Any],
    close: float,
    ma5: float,
    ma20: float,
    ma60: float,
    ma5_slope: float,
    ma20_slope: float,
    ma60_slope: float,
) -> bool:
    return (
        close >= ma60
        and ma5 > ma20
        and slope_state(ma5_slope, window="ma5") == "up"
        and slope_state(ma20_slope, window="ma20") == "up"
        and slope_state(ma60_slope, window="ma60") in {"flat", "down"}
    )


def _is_prelaunch(
    close: float,
    ma20: float,
    ma60: float,
    ma5_slope: float,
    ma20_slope: float,
) -> bool:
    return (
        close >= ma20
        and close < ma60
        and slope_state(ma5_slope, window="ma5") == "up"
        and slope_state(ma20_slope, window="ma20") in {"up", "flat"}
    )


def _is_compression(
    close: float,
    ma5: float,
    ma20: float,
    ma60: float,
    ma5_slope: float,
    ma20_slope: float,
    ma60_slope: float,
    convergence: float,
    row: Mapping[str, Any],
    thresholds: Mapping[str, float],
) -> bool:
    """Compression turn (TODO 184): 黏合 + MA60 下行斜率放缓 + 价格站回密集区.

    Two convergence tiers: the strict cap stands alone; convergence beyond it
    is only admitted when volume is shrinking (近5日均量 < 前5日均量) - a wide
    "convergence" on expanding volume reads as a consolidation inside a decline,
    not a turn.
    """
    if not (
        close >= min(ma5, ma20)
        and abs(ma5 - ma20)
        <= max(close * thresholds["compression_ma5_ma20_gap_pct"], 1e-9)
        and abs(ma20 - ma60)
        <= max(close * thresholds["compression_ma20_ma60_gap_pct"], 1e-9)
        and slope_state(ma5_slope, window="ma5") == "up"
        and slope_state(ma20_slope, window="ma20") in {"up", "flat"}
        and slope_state(ma60_slope, window="ma60") in {"flat", "down"}
    ):
        return False
    if not _ma60_slope_decelerating(ma60_slope, row, thresholds):
        return False
    if convergence <= thresholds["compression_convergence_max"]:
        return True
    shrink_ratio = _number(row.get("volume_5_vs_prev5_ratio"))
    return (
        convergence <= thresholds["compression_convergence_widened"]
        and shrink_ratio is not None
        and shrink_ratio < thresholds["compression_volume_shrink_max_ratio"]
    )


def _ma60_slope_decelerating(
    ma60_slope: float, row: Mapping[str, Any], thresholds: Mapping[str, float]
) -> bool:
    """MA60 下行斜率放缓 (TODO 184).

    A flat MA60 has already stopped falling.  A falling MA60 must be
    decelerating against yesterday's persisted slope; without history the
    static floor (aligned with the setup evaluator's -0.25 bound) keeps a
    free-falling MA60 out of compression_turn - otherwise a still-accelerating
    decline with clustered averages reads as a bottom.
    """
    if slope_state(ma60_slope, window="ma60") != "down":
        return True
    previous = _number(row.get("ma60_slope_pct_5d_prev"))
    if previous is not None:
        return ma60_slope > previous
    return ma60_slope > thresholds["ma60_slope_fallback_floor"]


def _is_base_building(
    close: float,
    ma20: float,
    ma60: float,
    ma5_slope: float,
    ma20_slope: float,
    ma60_slope: float,
    row: Mapping[str, Any],
    thresholds: Mapping[str, float],
) -> bool:
    """Base building (TODO 183): MA20 走平 + 不再持续新低.

    The oscillation band around MA20 is registered as
    ``base_building_ma20_band_pct``.  "不再持续新低" is enforced against the
    20-day closing low: ``low_20`` is the rolling minimum *including today*,
    so ``close <= low_20`` means today made a fresh low.  Missing ``low_20``
    fails closed - base building is never claimed without the evidence.
    """
    band = thresholds["base_building_ma20_band_pct"]
    low_20 = _number(row.get("low_20"))
    return (
        close >= ma20 * (1.0 - band)
        and close < ma60
        and low_20 is not None
        and close > low_20
        and slope_state(ma20_slope, window="ma20") == "flat"
        and slope_state(ma60_slope, window="ma60") == "down"
        and slope_state(ma5_slope, window="ma5") != "up"
    )


def _stage_from_rule(rule_name: str) -> StructureStage:
    mapping = {
        "hard_breakdown": StructureStage.BREAKDOWN,
        "trend_extension": StructureStage.TREND_EXTENSION,
        "trend_reclaim": StructureStage.TREND_RECLAIM,
        "trend_pullback": StructureStage.TREND_PULLBACK,
        "prelaunch_turn": StructureStage.PRELAUNCH_TURN,
        "compression_turn": StructureStage.COMPRESSION_TURN,
        "base_building": StructureStage.BASE_BUILDING,
        "downtrend": StructureStage.DOWNTREND,
        UNKNOWN_NO_RULE_MATCHED: StructureStage.UNKNOWN,
    }
    return mapping[rule_name]


def _transition(
    stage: StructureStage,
    *,
    trade_date: str,
    previous_stage: StructureStage | str | None,
    previous_transition: str | None,
    previous_trade_date: str | None,
) -> str:
    if stage is StructureStage.UNKNOWN:
        return "unknown"
    if previous_stage is None:
        return "stage_candidate"
    resolved_previous = (
        previous_stage
        if isinstance(previous_stage, StructureStage)
        else StructureStage(str(previous_stage))
    )
    if resolved_previous is not stage:
        return "stage_candidate"
    if previous_transition == "stage_confirmed":
        return "stage_confirmed"
    if previous_transition == "stage_candidate" and previous_trade_date == trade_date:
        return "stage_candidate"
    if previous_trade_date is None:
        return "stage_candidate"
    try:
        previous_day = date.fromisoformat(previous_trade_date)
        current_day = date.fromisoformat(trade_date)
    except ValueError:
        return "stage_candidate"
    if current_day > previous_day:
        return "stage_confirmed"
    return "stage_candidate"


def _missing_required(value: object) -> bool:
    return value is None or value == UNKNOWN


def _number(value: object) -> float | None:
    if (
        value is None
        or value == UNKNOWN
        or isinstance(value, bool)
        or not isinstance(value, Real)
    ):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _is_legacy_climax(
    *, close: object | None, ma20: object | None, rsi14: object | None
) -> bool:
    close_value = _number(close)
    ma20_value = _number(ma20)
    rsi14_value = _number(rsi14)
    if close_value is not None and ma20_value is not None and ma20_value > 0:
        if ((close_value / ma20_value) - 1.0) * 100.0 >= 10.0:
            return True
    return rsi14_value is not None and rsi14_value >= 80.0


def _is_iso_date(value: str) -> bool:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return False
    return parsed.isoformat() == value
