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


@dataclass(frozen=True)
class PathEvent:
    kind: str  # touch_structural | break_structural | reclaim_structural | failed_reclaim | continue_new_low
    window_index: int
    window_end: datetime
    close: Decimal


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
) -> list[PathEvent]:
    """Classify each completed window against the structural stop.

    Emits at most one event per window, in window order.  Incomplete windows
    are ignored — the state machine must never act on a half-formed window.
    Once broken, a window whose low undercuts the running post-break low adds
    a ``continue_new_low`` marker **in place of** any reclaim classification
    only when the close gives no stronger signal; a window can both make a new
    low and reclaim on close — in that case reclaim wins, because the close is
    the committed fact (§7.1 uses completed closes).
    """
    events: list[PathEvent] = []
    broken = False
    lowest_since_break: Decimal | None = None
    for window in windows:
        if not window.completed:
            continue
        kind: str | None = None
        if not broken:
            if window.close < structural_stop - breach_buffer:
                kind = "break_structural"
                broken = True
                lowest_since_break = window.low
            elif (
                window.low <= structural_stop
                and window.high >= structural_stop - breach_buffer
            ):
                # 价格区间进入结构位上下 breach_buffer 范围，但完成窗口未有效
                # 跌破（含瞬时刺穿收回）：只 touch，wicky 不是破位（§7.1）。
                kind = "touch_structural"
        else:
            assert lowest_since_break is not None
            if window.close > structural_stop + reclaim_buffer:
                kind = "reclaim_structural"
            elif window.low < lowest_since_break:
                kind = "continue_new_low"
                lowest_since_break = window.low
            elif (
                window.high >= structural_stop - breach_buffer
                and window.close <= structural_stop
            ):
                kind = "failed_reclaim"
        if kind is not None:
            events.append(
                PathEvent(
                    kind=kind,
                    window_index=window.index,
                    window_end=window.end,
                    close=window.close,
                )
            )
    return events
