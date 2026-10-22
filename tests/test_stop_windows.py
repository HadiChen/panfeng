"""批次 48：5 分钟完成窗口聚合与判定术语（设计 §7.1）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal


from panfeng.stop.windows import (
    MinuteBar,
    PathEvent,
    aggregate_completed_windows,
    evaluate_path,
    filter_session_bars,
    path_buffers,
)


def _bar(
    minutes_after_open: int,
    close: str,
    *,
    low: str | None = None,
    high: str | None = None,
) -> MinuteBar:
    open_time = datetime(2026, 10, 21, 9, 30, tzinfo=timezone(timedelta(hours=8)))
    ts = open_time + timedelta(minutes=minutes_after_open)
    c = Decimal(close)
    return MinuteBar(
        timestamp=ts,
        open=c,
        high=Decimal(high) if high else c,
        low=Decimal(low) if low else c,
        close=c,
        volume=1000,
    )


class TestAggregation:
    def test_five_one_minute_bars_form_one_completed_window(self) -> None:
        bars = [_bar(i, f"10.{30 + i}") for i in range(5)]
        windows = aggregate_completed_windows(bars, window_minutes=5)
        assert len(windows) == 1
        w = windows[0]
        assert w.close == bars[-1].close
        assert w.high == max(b.high for b in bars)
        assert w.low == min(b.low for b in bars)
        assert w.volume == 5000
        assert w.completed is True

    def test_trailing_partial_window_not_completed(self) -> None:
        bars = [_bar(i, "10.30") for i in range(7)]
        windows = aggregate_completed_windows(bars, window_minutes=5)
        assert len(windows) == 2
        assert windows[0].completed is True
        assert windows[1].completed is False

    def test_empty_input_gives_no_windows(self) -> None:
        assert aggregate_completed_windows([], window_minutes=5) == []

    def test_lunch_break_bars_bucket_by_order_not_clock(self) -> None:
        """A 股午间休市：窗口按 bar 顺序连续成组，跨午盘不产生空洞窗口。"""
        bars = [_bar(i, "10.30") for i in range(3)]  # 09:30,31,32
        # 上午 09:33 缺 bar（数据缺口），之后 13:00 起两根
        bars += [
            MinuteBar(
                timestamp=datetime(
                    2026, 10, 21, 13, 0, tzinfo=timezone(timedelta(hours=8))
                ),
                open=Decimal("10.31"),
                high=Decimal("10.32"),
                low=Decimal("10.30"),
                close=Decimal("10.31"),
                volume=800,
            ),
            MinuteBar(
                timestamp=datetime(
                    2026, 10, 21, 13, 1, tzinfo=timezone(timedelta(hours=8))
                ),
                open=Decimal("10.31"),
                high=Decimal("10.33"),
                low=Decimal("10.31"),
                close=Decimal("10.32"),
                volume=900,
            ),
        ]
        windows = aggregate_completed_windows(bars, window_minutes=5)
        assert len(windows) == 1
        assert windows[0].completed is True
        assert windows[0].volume == 3000 + 800 + 900


class TestBuffers:
    def test_breach_buffer_max_of_ticks_and_atr(self) -> None:
        breach, reclaim = path_buffers(
            tick=Decimal("0.01"),
            atr14=Decimal("0.40"),
            breach_atr_factor=Decimal("0.10"),
            reclaim_atr_factor=Decimal("0.05"),
        )
        # breach: max(0.02, 0.04) = 0.04；reclaim: max(0.01, 0.02) = 0.02
        assert breach == Decimal("0.04")
        assert reclaim == Decimal("0.02")

    def test_tick_floor_wins_when_atr_tiny(self) -> None:
        breach, reclaim = path_buffers(
            tick=Decimal("0.01"),
            atr14=Decimal("0.001"),
            breach_atr_factor=Decimal("0.10"),
            reclaim_atr_factor=Decimal("0.05"),
        )
        assert breach == Decimal("0.02")
        assert reclaim == Decimal("0.01")


class TestPathEvaluation:
    STRUCT = Decimal("10.00")

    def _evaluate(
        self, closes: list[str], *, struct: Decimal | None = None
    ) -> list[PathEvent]:
        # 每个窗口给足 5 根 bar（close 相同即可）
        full: list[MinuteBar] = []
        for i, c in enumerate(closes):
            for j in range(5):
                full.append(_bar(i * 5 + j, c))
        windows = aggregate_completed_windows(full, window_minutes=5)
        completed = [w for w in windows if w.completed]
        return evaluate_path(
            completed,
            structural_stop=struct or self.STRUCT,
            breach_buffer=Decimal("0.04"),
            reclaim_buffer=Decimal("0.02"),
        )

    def test_touch_without_break(self) -> None:
        """进入结构位上下 breach_buffer 范围但未有效跌破 → touch。"""
        events = self._evaluate(["10.30", "9.99"])
        kinds = [e.kind for e in events]
        assert kinds == ["touch_structural"]

    def test_break_requires_completed_close_below_buffer(self) -> None:
        events = self._evaluate(["10.30", "9.94"])  # < 10.00 - 0.04
        assert [e.kind for e in events] == ["break_structural"]

    def test_close_inside_buffer_is_touch_not_break(self) -> None:
        """完成窗口收在缓冲带内（9.97 > 10.00-0.04）只是 touch，不是 break。"""
        events = self._evaluate(["10.30", "9.97"])
        assert [e.kind for e in events] == ["touch_structural"]

    def test_reclaim_after_break(self) -> None:
        events = self._evaluate(["10.30", "9.90", "10.05"])  # > 10.00 + 0.02
        assert [e.kind for e in events] == ["break_structural", "reclaim_structural"]

    def test_failed_reclaim(self) -> None:
        """反抽最高价进入结构位缓冲带，但完成窗口仍收在结构位下方。"""
        bars: list[MinuteBar] = []
        for j in range(5):
            bars.append(_bar(j, "10.30"))
        for j in range(5, 10):
            bars.append(_bar(j, "9.90", low="9.88", high="9.92"))
        # 反抽：最高 9.99 进入 [10.00-0.04, 10.00]，但收 9.96（缓冲带内、结构位下方）
        for j in range(10, 15):
            bars.append(_bar(j, "9.96", low="9.94", high="9.99"))
        windows = [
            w
            for w in aggregate_completed_windows(bars, window_minutes=5)
            if w.completed
        ]
        events = evaluate_path(
            windows,
            structural_stop=self.STRUCT,
            breach_buffer=Decimal("0.04"),
            reclaim_buffer=Decimal("0.02"),
        )
        assert [e.kind for e in events] == ["break_structural", "failed_reclaim"]

    def test_reclaim_requires_close_above_reclaim_buffer(self) -> None:
        """收在 10.01（< 10.00+0.02）不算 reclaim。"""
        events = self._evaluate(["10.30", "9.90", "10.01"])
        kinds = [e.kind for e in events]
        assert "reclaim_structural" not in kinds

    def test_events_carry_window_evidence(self) -> None:
        events = self._evaluate(["10.30", "9.94"])
        assert events[0].window_index == 1
        assert events[0].close == Decimal("9.94")
        assert events[0].window_end is not None

    def test_intraday_pierce_without_completed_break_is_not_break(self) -> None:
        """瞬时刺穿（窗口最低价穿线但收回、收盘未破缓冲带）→ 只 touch（§7.1）。"""
        bars: list[MinuteBar] = []
        for j in range(5):
            bars.append(_bar(j, "10.30"))
        for j in range(5, 10):
            bars.append(_bar(j, "10.02", low="9.80", high="10.04"))
        windows = [
            w
            for w in aggregate_completed_windows(bars, window_minutes=5)
            if w.completed
        ]
        events = evaluate_path(
            windows,
            structural_stop=self.STRUCT,
            breach_buffer=Decimal("0.04"),
            reclaim_buffer=Decimal("0.02"),
        )
        assert [e.kind for e in events] == ["touch_structural"]


class TestSessionFilter:
    def test_out_of_session_bars_are_dropped(self) -> None:
        """午休/盘前盘后的 bar 是脏数据，聚合前必须剔除，否则跨时段
        bar 会被静默拼进同一个 5 分钟窗口。"""
        cst = timezone(timedelta(hours=8))

        def at(hh: int, mm: int) -> MinuteBar:
            return MinuteBar(
                timestamp=datetime(2026, 10, 21, hh, mm, tzinfo=cst),
                open=Decimal("10"),
                high=Decimal("10"),
                low=Decimal("10"),
                close=Decimal("10"),
                volume=100,
            )

        bars = [
            at(9, 29),
            at(9, 31),
            at(11, 30),
            at(12, 30),
            at(13, 1),
            at(15, 0),
            at(15, 1),
        ]
        kept = filter_session_bars(bars)
        stamps = [b.timestamp.strftime("%H:%M") for b in kept]
        assert stamps == ["09:31", "11:30", "13:01", "15:00"]


class TestVwapPathEvents:
    STRUCT = Decimal("10.00")

    def _broken_then(self, tail: list[MinuteBar]) -> list[PathEvent]:
        cst = timezone(timedelta(hours=8))
        bars: list[MinuteBar] = []
        # 窗口 0：正常
        for j in range(5):
            bars.append(
                MinuteBar(
                    timestamp=datetime(2026, 10, 21, 9, 31 + j, tzinfo=cst),
                    open=Decimal("10.30"),
                    high=Decimal("10.30"),
                    low=Decimal("10.30"),
                    close=Decimal("10.30"),
                    volume=1000,
                )
            )
        # 窗口 1：跌破
        for j in range(5):
            bars.append(
                MinuteBar(
                    timestamp=datetime(2026, 10, 21, 9, 36 + j, tzinfo=cst),
                    open=Decimal("9.90"),
                    high=Decimal("9.90"),
                    low=Decimal("9.88"),
                    close=Decimal("9.90"),
                    volume=1000,
                )
            )
        bars += tail
        windows = [
            w
            for w in aggregate_completed_windows(bars, window_minutes=5)
            if w.completed
        ]
        return evaluate_path(
            windows,
            structural_stop=self.STRUCT,
            breach_buffer=Decimal("0.04"),
            reclaim_buffer=Decimal("0.02"),
            session_vwap=Decimal("10.05"),
        )

    def test_failed_vwap_reclaim_emitted(self) -> None:
        """反抽 VWAP（最高 >= VWAP）但收回其下 → failed_vwap_reclaim。"""
        cst = timezone(timedelta(hours=8))
        tail = [
            MinuteBar(
                timestamp=datetime(2026, 10, 21, 9, 41 + j, tzinfo=cst),
                open=Decimal("9.95"),
                high=Decimal("10.06"),
                low=Decimal("9.93"),
                close=Decimal("9.98"),
                volume=1000,
            )
            for j in range(5)
        ]
        kinds = [e.kind for e in self._broken_then(tail)]
        # 反抽同时越过结构位缓冲带（9.96）与 VWAP（10.05）：两个失败事实都成立，
        # 结构位事件在前、VWAP 事件在后，状态机按序消费。
        assert kinds == ["break_structural", "failed_reclaim", "failed_vwap_reclaim"]

    def test_new_low_and_failed_reclaim_coexist_in_one_window(self) -> None:
        """同一窗口既创新低又反抽失败：两个事实都留痕，failed_reclaim
        不被 continue_new_low 吞掉（§8.2 路径 2/3 依赖该事实）。"""
        cst = timezone(timedelta(hours=8))
        tail = [
            MinuteBar(
                timestamp=datetime(2026, 10, 21, 9, 41 + j, tzinfo=cst),
                open=Decimal("9.89"),
                high=Decimal("9.99"),  # 反抽进入 [9.96, 10.00]
                low=Decimal("9.85"),
                close=Decimal("9.87"),  # 新低且收在结构位下方
                volume=1000,
            )
            for j in range(5)
        ]
        kinds = [e.kind for e in self._broken_then(tail)]
        assert kinds == ["break_structural", "continue_new_low", "failed_reclaim"]

    def test_no_vwap_no_vwap_events(self) -> None:
        """未提供 session_vwap 时绝不产生 VWAP 事件（宁缺毋假）。"""
        cst = timezone(timedelta(hours=8))
        bars: list[MinuteBar] = []
        for i, c in enumerate(["10.30", "9.90", "9.98"]):
            for j in range(5):
                bars.append(
                    MinuteBar(
                        timestamp=datetime(2026, 10, 21, 9, 31 + i * 5 + j, tzinfo=cst),
                        open=Decimal(c),
                        high=Decimal(c),
                        low=Decimal(c),
                        close=Decimal(c),
                        volume=1000,
                    )
                )
        windows = [
            w
            for w in aggregate_completed_windows(bars, window_minutes=5)
            if w.completed
        ]
        events = evaluate_path(
            windows,
            structural_stop=self.STRUCT,
            breach_buffer=Decimal("0.04"),
            reclaim_buffer=Decimal("0.02"),
        )
        assert all(e.kind != "failed_vwap_reclaim" for e in events)
