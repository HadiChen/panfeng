"""Independent acceleration-risk detection.

Acceleration risk is deliberately *not* a structure stage and never vetoes an
action: it only reduces the cost-effectiveness of adding a new position and
the size of that position (TODO P0-5).  A name can be in ``trend_extension``
and still carry acceleration risk - the stage says where price is, this says
how expensive it is to chase.

Grades:
- ``confirmed``  - extended well beyond MA5 (>= 10%), or extended past the
  suspected band (>= 8%) with an independent corroborating family: RSI
  extremes / close outside the upper Bollinger band, a consecutive-acceleration
  streak, a top divergence at height (price extended AND bearish divergence),
  or tail-end chasing (dual-source-agreed 30m-window volume share past the
  threshold with the last price near the day high).
- ``suspected``  - one family alone: distance past the deadband, RSI extreme
  on its own, a consecutive-acceleration streak on its own, or tail-end
  chasing on its own.
- ``none``       - measurable inputs, none of the thresholds crossed.
- ``unknown``    - the distance input is missing; without it nothing can be
  said, and missing evidence must not silently read as "no risk".

Series evidence (2026-10-12): the consecutive-acceleration streak is counted
upstream from the per-day ``distance_ma5_pct`` feature series (point-in-time,
no future rows); the top-divergence leg reuses the row's bearish-divergence
evidence; tail-end chasing reads the probe 30m window's volume summary
(``window_volume_share`` + ``last_vs_day_high_pct``, dual-source agreed
upstream).  All are additive keyword arguments — absent (``None``) they
contribute nothing, and every pre-existing grade is byte-stable.  Missing
evidence (an old artifact without the window volume summary) is *not
evaluated* rather than faked through these thresholds.
"""

from __future__ import annotations

import math
from numbers import Real

UNKNOWN = "unknown"

#: Distance from MA5 (percent) at which chasing stops being cheap.
SUSPECTED_DISTANCE_MA5_PCT = 8.0
#: Distance (percent) that on its own confirms overheating.
CONFIRMED_DISTANCE_MA5_PCT = 10.0
#: RSI14 level treated as an overheating family on its own.
RSI_OVERHEAT = 80.0
#: Consecutive days of an expanding MA5 distance treated as a streak.
CONSECUTIVE_ACCELERATION_DAYS = 3
#: 30m 窗口成交占全天比达到该值视为尾盘放量（A股尾盘 30 分钟约占全时段 1/8，
#: 显著高于均匀分布才算"抢筹"）。
TAIL_CHASE_VOLUME_SHARE = 0.25
#: 现价距全天高点不超过该百分比视为"高位"（尾盘拉升的另一半证据）。
TAIL_CHASE_NEAR_HIGH_PCT = 2.0


def assess_acceleration_risk(
    *,
    distance_ma5_pct: object,
    rsi14: object = None,
    bollinger_percent_b: object = None,
    consecutive_expansion_days: object = None,
    bearish_divergence: object = None,
    divergence_grade: object = None,
    tail_volume_share: object = None,
    last_vs_day_high_pct: object = None,
) -> str:
    """Grade acceleration risk from daily and point-in-time series evidence."""

    distance = _finite(distance_ma5_pct)
    if distance is None:
        return UNKNOWN
    rsi = _finite(rsi14)
    percent_b = _finite(bollinger_percent_b)
    overheated = (rsi is not None and rsi >= RSI_OVERHEAT) or (
        percent_b is not None and percent_b >= 1.0
    )
    # 序列级证据：连续 N 日 MA5 距离逐日扩大（缺计数即不参与，不伪造）。
    streak_days = _finite(consecutive_expansion_days)
    streak = streak_days is not None and streak_days >= CONSECUTIVE_ACCELERATION_DAYS
    # 高位分歧：价格已处延伸带内且带顶背离证据。bearish_divergence=False 的
    # 含义是"已比较、确认没有"，不构成证据；缺失（None）同样不构成。
    top_divergence = bearish_divergence is True or (
        isinstance(divergence_grade, str)
        and divergence_grade in {"early_warning", "tactical_downgrade"}
    )
    divergence_at_height = top_divergence and distance >= SUSPECTED_DISTANCE_MA5_PCT

    # 尾盘抢筹：尾窗放量 + 现价贴近全天高点（两半证据都在才算），
    # 双源一致性由上游（signal_input）把关，缺任一半即不构成。
    share = _finite(tail_volume_share)
    near_high = _finite(last_vs_day_high_pct)
    tail_chase = (
        share is not None
        and near_high is not None
        and share >= TAIL_CHASE_VOLUME_SHARE
        and near_high >= -TAIL_CHASE_NEAR_HIGH_PCT
    )

    if distance >= CONFIRMED_DISTANCE_MA5_PCT or (
        distance >= SUSPECTED_DISTANCE_MA5_PCT
        and (overheated or streak or divergence_at_height or tail_chase)
    ):
        return "confirmed"
    if (
        distance >= SUSPECTED_DISTANCE_MA5_PCT
        or (rsi is not None and rsi >= RSI_OVERHEAT)
        or streak
        or tail_chase
    ):
        return "suspected"
    return "none"


def _finite(value: object) -> float | None:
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
