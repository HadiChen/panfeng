"""锚定 VWAP（P2-4）：从"事件锚点日"起算的成交量加权均价。

五类锚点日对应五个不同的语义起点 —— 突破日、涨停启动日、平台放量日、重大缺口日、
阶段低点反转日。普通 20 日 VWAP 对"从哪一天开始这根线才算数"没有立场；锚定 VWAP
的全部价值就在这个起点，所以**锚点判据必须显式、可追溯**：

- 锚点判据全部是确定性重算（收盘突破前高、涨停、平台内放量、跳空、阶段低点反转），
  判据参数随结果一起保存；找不到锚点时输出 ``unknown``，绝不退化成普通 VWAP 冒充
  锚定 VWAP。
- 多个锚点同时成立时取**最近**的一个：更早的锚点被后续事件取代是常态，取最近的
  与操作者看图的习惯一致，也让结果可复算。
- 它只是价位参考证据，不进入必需条件、否决条件、硬评分、触发价、失效位、止损线、
  预算或账户动作（与筹码同样的降级纪律）。
"""

from __future__ import annotations

import pandas as pd

from panfeng.indicators.protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

ANCHORED_VWAP_ALGORITHM = "anchored_vwap_event_anchor"
ANCHORED_VWAP_ALGORITHM_VERSION = "1.0.0"

#: 涨停判据（主板 10% 口径，留 0.5% 容差吸收复权舍入）。
LIMIT_UP_PCT = 0.095

#: 重大缺口：开盘价高于前收盘的该比例。
MAJOR_GAP_PCT = 0.03

#: 平台放量：平台内高低差不超过该比例，且量比不低于该值。
PLATFORM_FLAT_PCT = 0.05
PLATFORM_VOLUME_RATIO = 2.0

#: 锚点回看窗口：只在最近的这个窗口内找锚点。
DEFAULT_ANCHOR_LOOKBACK = 60
DEFAULT_PLATFORM_WINDOW = 10
#: 锚点至少要有一段后续区间才可计算 VWAP。
MIN_SESSIONS = 25

ANCHOR_KINDS = (
    "breakout",
    "limit_up_start",
    "platform_volume",
    "major_gap",
    "stage_low_reversal",
)


def _detect_anchor(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    opens: list[float],
    volumes: list[float],
    *,
    anchor_lookback: int,
    platform_window: int,
    breakout_lookback: int,
) -> tuple[int, str] | None:
    """返回 (锚点下标, 锚点类型)；只在最近 anchor_lookback 窗口内找。"""

    count = len(closes)
    start = max(1, count - anchor_lookback)
    best: tuple[int, str] | None = None

    def consider(index: int, kind: str) -> None:
        nonlocal best
        if best is None or index > best[0]:
            best = (index, kind)

    for index in range(start, count):
        prev_close = closes[index - 1]
        if prev_close <= 0:
            continue
        # 突破日：收盘站上此前 breakout_lookback 日最高价（不含当日）。
        if index >= breakout_lookback:
            prior_high = max(highs[index - breakout_lookback : index])
            if closes[index] > prior_high:
                consider(index, "breakout")
        # 涨停启动日。
        if closes[index] >= prev_close * (1.0 + LIMIT_UP_PCT):
            consider(index, "limit_up_start")
        # 重大缺口日。
        if opens[index] >= prev_close * (1.0 + MAJOR_GAP_PCT):
            consider(index, "major_gap")
        # 平台放量日：此前 platform_window 日收盘价高低差不超过
        # PLATFORM_FLAT_PCT，当日量不低于前 platform_window 日均量的
        # PLATFORM_VOLUME_RATIO 倍。
        if index >= platform_window:
            window_high = max(closes[index - platform_window : index])
            window_low = min(closes[index - platform_window : index])
            if (
                window_low > 0
                and (window_high - window_low) / window_low <= PLATFORM_FLAT_PCT
            ):
                prior_volume_mean = (
                    sum(volumes[index - platform_window : index]) / platform_window
                )
                if (
                    prior_volume_mean > 0
                    and volumes[index] >= prior_volume_mean * PLATFORM_VOLUME_RATIO
                ):
                    consider(index, "platform_volume")
        # 阶段低点反转日：低点是近 platform_window 日最低，且当日收阳收涨。
        if index >= platform_window:
            window_low = min(lows[index - platform_window : index + 1])
            if (
                lows[index] == window_low
                and closes[index] > opens[index]
                and closes[index] > prev_close
            ):
                consider(index, "stage_low_reversal")

    return best


def anchored_vwap(
    frame: pd.DataFrame,
    *,
    data_date: str,
    adjustment_mode: str,
    anchor_lookback: int = DEFAULT_ANCHOR_LOOKBACK,
    platform_window: int = DEFAULT_PLATFORM_WINDOW,
    breakout_lookback: int = 20,
) -> IndicatorResult:
    """从最近的事件锚点日起算 VWAP；找不到锚点时 ``unknown``。"""

    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    for name, value in (
        ("anchor_lookback", anchor_lookback),
        ("platform_window", platform_window),
        ("breakout_lookback", breakout_lookback),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")

    parameters = {
        "anchor_lookback": anchor_lookback,
        "platform_window": platform_window,
        "breakout_lookback": breakout_lookback,
        "limit_up_pct": LIMIT_UP_PCT,
        "major_gap_pct": MAJOR_GAP_PCT,
        "platform_flat_pct": PLATFORM_FLAT_PCT,
        "platform_volume_ratio": PLATFORM_VOLUME_RATIO,
    }

    required = {"high", "low", "close", "open", "volume"}
    missing = sorted(required - set(frame.columns))
    if missing:
        # 辅助证据缺输入时降级 unknown 而不是 raise：历史切片来源不一，
        # 个别列缺失不该炸掉整条生产链（与预热不足同一纪律）。digest 对
        # 实际存在的列计算，缺列的 unknown 仍可从哈希反查输入。
        available: list[float] = []
        for column in sorted(required & set(frame.columns)):
            available.extend(
                float(value)
                for value in pd.to_numeric(frame[column], errors="coerce").tolist()
            )
        return unknown_result(
            name="anchored_vwap",
            algorithm=ANCHORED_VWAP_ALGORITHM,
            algorithm_version=ANCHORED_VWAP_ALGORITHM_VERSION,
            parameters=parameters,
            window=len(frame),
            input_digest=slice_digest(available),
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error=f"anchored vwap input missing columns: {missing}",
        )

    highs = pd.to_numeric(frame["high"], errors="coerce").tolist()
    lows = pd.to_numeric(frame["low"], errors="coerce").tolist()
    closes = pd.to_numeric(frame["close"], errors="coerce").tolist()
    opens = pd.to_numeric(frame["open"], errors="coerce").tolist()
    volumes = pd.to_numeric(frame["volume"], errors="coerce").tolist()
    payload: list[float] = []
    for row in zip(opens, highs, lows, closes, volumes, strict=False):
        payload.extend(float(value) for value in row)
    digest = slice_digest(payload)

    def unknown(error: str, confidence: float = 0.0) -> IndicatorResult:
        return unknown_result(
            name="anchored_vwap",
            algorithm=ANCHORED_VWAP_ALGORITHM,
            algorithm_version=ANCHORED_VWAP_ALGORITHM_VERSION,
            parameters=parameters,
            window=len(closes),
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence,
            error=error,
        )

    if any(value != value for value in payload):
        return unknown("anchored vwap input contains missing bars")
    count = len(closes)
    if count < MIN_SESSIONS:
        return unknown(
            f"anchored vwap warm-up short: {count} of {MIN_SESSIONS} sessions",
            confidence=confidence_from_depth(count, MIN_SESSIONS),
        )
    # 零价/负价会让典型价均值失去意义（distance_pct 除零），fail-closed。
    if any(value <= 0 for value in closes):
        return unknown("anchored vwap input contains non-positive prices")

    anchor = _detect_anchor(
        highs,
        lows,
        closes,
        opens,
        volumes,
        anchor_lookback=anchor_lookback,
        platform_window=platform_window,
        breakout_lookback=breakout_lookback,
    )
    if anchor is None:
        return unknown("no qualifying anchor day inside the lookback window")

    anchor_index, anchor_kind = anchor
    window_volumes = volumes[anchor_index:]
    total_weight = sum(float(value) for value in window_volumes)
    if total_weight <= 0:
        return unknown("anchored vwap window has no traded volume")

    typical = [
        (float(hi) + float(lo) + float(cl)) / 3.0
        for hi, lo, cl in zip(
            highs[anchor_index:], lows[anchor_index:], closes[anchor_index:]
        )
    ]
    average = sum(t * w for t, w in zip(typical, window_volumes)) / total_weight
    latest_close = float(closes[-1])
    if average <= 0:
        return unknown("anchored vwap window has no positive typical price")

    return IndicatorResult(
        name="anchored_vwap",
        status=IndicatorStatus.OK,
        algorithm=ANCHORED_VWAP_ALGORITHM,
        algorithm_version=ANCHORED_VWAP_ALGORITHM_VERSION,
        parameters=parameters,
        window=len(window_volumes),
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=now_utc(),
        confidence=confidence_from_depth(len(window_volumes), MIN_SESSIONS),
        values={
            "anchored_vwap": average,
            "distance_pct": (latest_close - average) / average * 100,
            "anchor_kind": anchor_kind,
            # 距最新交易日的天数，而不是 frame 内绝对下标：同一锚点日不会
            # 因为批次预热深度不同而漂移。
            "anchor_bars_ago": count - 1 - anchor_index,
            "anchor_date": (
                # 归一化为 ISO 日期：trade_date 可能是 str 或 Timestamp，
                # 锚点日期不能随输入类型漂移。
                pd.Timestamp(frame["trade_date"].iloc[anchor_index]).date().isoformat()
                if "trade_date" in frame.columns
                else None
            ),
            "sessions": len(window_volumes),
            "latest_close": latest_close,
        },
    )


__all__ = [
    "ANCHORED_VWAP_ALGORITHM",
    "ANCHORED_VWAP_ALGORITHM_VERSION",
    "ANCHOR_KINDS",
    "DEFAULT_ANCHOR_LOOKBACK",
    "LIMIT_UP_PCT",
    "MAJOR_GAP_PCT",
    "MIN_SESSIONS",
    "anchored_vwap",
]
