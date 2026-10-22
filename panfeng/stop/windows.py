"""1m -> 5m completed-window aggregation and path-event terminology (design §7.1).

The state machine never judges on raw ticks.  One-minute bars are grouped into
five-bar **windows in bar order** (not wall-clock), because A-share sessions
have a lunch break and occasional missing minutes — a clock-aligned bucket
would invent phantom windows across 11:30-13:00.  Only a window with all five
bars is ``completed``; the state machine acts on completed windows only.

Path events (§7.1, exact definitions):

- ``touch_structural``     — the window's price range entered the
  ``[structural_stop - breach_buffer, structural_stop]`` band but its
  completed close did not break.  An intraday pierce whose completed close
  never breaks is only a touch: a wick is not a breakdown (§7.1).
- ``break_structural``     — completed close < ``structural_stop - breach_buffer``.
- ``reclaim_structural``   — after a break, completed close >
  ``structural_stop + reclaim_buffer``.
- ``failed_reclaim``       — after a break, the window's high reached the band
  but the completed close still sits at/below ``structural_stop``.
- ``continue_new_low``     — after a break, the window's low undercut every
  previous window low since the break (15m/30m new-low in window form).

Buffers (§7.1):

    breach_buffer  = max(2 * tick, ATR14 * breach_atr_factor)
    reclaim_buffer = max(1 * tick, ATR14 * reclaim_atr_factor)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class MinuteBar:
    """一根 1 分钟 K 线。``timestamp`` 为该 bar 的**收盘时刻**（bar-close
    convention）：09:31 的 bar 覆盖 09:30:00-09:31:00。回放切割
    （replay.visible_bars）依赖这一约定——T 时刻的决策只能看到收盘时刻
    不晚于 T 的 bar，否则就是未来函数。
    """

    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


@dataclass(frozen=True)
class CompletedWindow:
    index: int
    start: datetime
    end: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    completed: bool
    # 量能确认（§8.2/§8.3 confirming 证据）：布尔事实由数据门禁判好后传入，
    # None 表示该窗口无可靠量能结论，确认位只能取 False（宁缺毋假）。
    breakdown_volume_expanded: bool | None = None
    reclaim_volume_expanded: bool | None = None
    reclaim_pullback_volume_contracted: bool | None = None


@dataclass(frozen=True)
class PathEvent:
    # touch_structural | break_structural | reclaim_structural | failed_reclaim |
    # failed_vwap_reclaim | continue_new_low
    kind: str
    window_index: int
    window_end: datetime
    close: Decimal
    # confirming 证据随事件走，状态机只用于置信度裁决，不作为 required 条件（§3.5）。
    breakdown_volume_expanded: bool = False
    reclaim_volume_expanded: bool = False
    reclaim_pullback_volume_contracted: bool = False


def aggregate_completed_windows(
    bars: list[MinuteBar], *, window_minutes: int
) -> list[CompletedWindow]:
    """Group consecutive bars into windows of ``window_minutes`` bars each.

    Grouping is by position in the sequence, so lunch breaks and missing
    minutes never produce empty phantom windows; the *caller* is responsible
    for data-gap detection (§14) before trusting the path.
    """
    if window_minutes <= 0:
        raise ValueError("window_minutes must be positive")
    windows: list[CompletedWindow] = []
    for start in range(0, len(bars), window_minutes):
        chunk = bars[start : start + window_minutes]
        windows.append(
            CompletedWindow(
                index=len(windows),
                start=chunk[0].timestamp,
                end=chunk[-1].timestamp,
                open=chunk[0].open,
                high=max(b.high for b in chunk),
                low=min(b.low for b in chunk),
                close=chunk[-1].close,
                volume=sum(b.volume for b in chunk),
                completed=len(chunk) == window_minutes,
            )
        )
    return windows


@dataclass(frozen=True)
class SessionTiming:
    """交易时段边界（clock-time，含午休）。不属于任何时段的 bar 是脏数据，
    必须先剔除再聚合——否则跨日 bar 会被静默拼进同一个 5 分钟窗口。"""

    morning_open: str  # "HH:MM"
    morning_close: str
    afternoon_open: str
    afternoon_close: str


#: A 股连续竞价默认时段（集合竞价 bar 由调用方在数据门禁处另行处理）。
DEFAULT_A_SHARE_TIMING = SessionTiming(
    morning_open="09:30",
    morning_close="11:30",
    afternoon_open="13:00",
    afternoon_close="15:00",
)


def filter_session_bars(
    bars: list[MinuteBar], *, timing: SessionTiming = DEFAULT_A_SHARE_TIMING
) -> list[MinuteBar]:
    """剔除落在交易时段之外的 bar。时段判定纯用 clock-time（bar 收盘时刻），
    与窗口聚合的 bar 序语义互不干扰。午休内的 bar 不是"窗口"，是脏数据。"""
    kept: list[MinuteBar] = []
    for bar in bars:
        hhmm = bar.timestamp.strftime("%H:%M")
        if (
            timing.morning_open < hhmm <= timing.morning_close
            or timing.afternoon_open < hhmm <= timing.afternoon_close
        ):
            kept.append(bar)
    return kept


def path_buffers(
    *,
    tick: Decimal,
    atr14: Decimal,
    breach_atr_factor: Decimal,
    reclaim_atr_factor: Decimal,
) -> tuple[Decimal, Decimal]:
    """``(breach_buffer, reclaim_buffer)`` per §7.1."""
    breach = max(2 * tick, atr14 * breach_atr_factor)
    reclaim = max(tick, atr14 * reclaim_atr_factor)
    return breach, reclaim


def evaluate_path(
    windows: list[CompletedWindow],
    *,
    structural_stop: Decimal,
    breach_buffer: Decimal,
    reclaim_buffer: Decimal,
    session_vwap: Decimal | None = None,
) -> list[PathEvent]:
    """Classify each completed window against the structural stop.

    Emits at most one event per window, in window order.  Incomplete windows
    are ignored — the state machine must never act on a half-formed window.
    Once broken, a window whose low undercuts the running post-break low adds
    a ``continue_new_low`` marker **in place of** any reclaim classification
    only when the close gives no stronger signal; a window can both make a new
    low and reclaim on close — in that case reclaim wins, because the close is
    the committed fact (§7.1 uses completed closes).

    ``session_vwap`` (optional) enables the §8.2 VWAP leg: a post-break window
    whose high reaches session VWAP but closes back below it emits
    ``failed_vwap_reclaim`` — the VWAP counterpart of ``failed_reclaim``
    ("反抽结构位或 VWAP 失败后再次走低").  When a window qualifies for both a
    structural event and the VWAP event, the structural event is emitted first
    and the VWAP event second, so the state machine consumes them in order.
    Without ``session_vwap`` no VWAP event is ever emitted (宁缺毋假).
    """
    events: list[PathEvent] = []
    broken = False
    lowest_since_break: Decimal | None = None
    for window in windows:
        if not window.completed:
            continue
        kinds: list[str] = []
        if not broken:
            if window.close < structural_stop - breach_buffer:
                kinds.append("break_structural")
                broken = True
                lowest_since_break = window.low
            elif (
                window.low <= structural_stop
                and window.high >= structural_stop - breach_buffer
            ):
                # 价格区间进入结构位上下 breach_buffer 范围，但完成窗口未有效
                # 跌破（含瞬时刺穿收回）：只 touch，wicky 不是破位（§7.1）。
                kinds.append("touch_structural")
        else:
            if lowest_since_break is None:
                raise AssertionError("lowest_since_break is None after break")
            if window.close > structural_stop + reclaim_buffer:
                kinds.append("reclaim_structural")
            elif window.low < lowest_since_break:
                kinds.append("continue_new_low")
                lowest_since_break = window.low
            # failed_reclaim 独立判定（不与 continue_new_low 互斥）：新低 + 反抽
            # 失败可以发生在同一窗口，两个事实都必须留痕——状态机的 §8.2
            # 路径 2/3（反抽失败后继续新低）依赖 failed_reclaim 不被吞掉。
            if (
                window.high >= structural_stop - breach_buffer
                and window.close <= structural_stop
                and "reclaim_structural" not in kinds
            ):
                kinds.append("failed_reclaim")
            if (
                session_vwap is not None
                and window.high >= session_vwap
                and window.close < session_vwap
            ):
                # §8.2：反抽 VWAP 失败（与反抽结构位失败对称）。
                # 与结构位事件可同窗口并存，状态机按序消费。
                kinds.append("failed_vwap_reclaim")
        for kind in kinds:
            events.append(
                PathEvent(
                    kind=kind,
                    window_index=window.index,
                    window_end=window.end,
                    close=window.close,
                    breakdown_volume_expanded=bool(window.breakdown_volume_expanded),
                    reclaim_volume_expanded=bool(window.reclaim_volume_expanded),
                    reclaim_pullback_volume_contracted=bool(
                        window.reclaim_pullback_volume_contracted
                    ),
                )
            )
    return events
