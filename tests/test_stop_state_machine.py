"""批次 48：持仓止损状态机（设计 §7.2/§7.3/§8）+ §16 末 9 用例合成对抗测试。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal


from panfeng.stop.state_machine import (
    SessionSnapshot,
    StopStateMachine,
)
from panfeng.stop.windows import PathEvent

CST = timezone(timedelta(hours=8))
T0 = datetime(2026, 10, 21, 9, 35, tzinfo=CST)


def _event(kind: str, index: int, close: str = "9.90") -> PathEvent:
    return PathEvent(
        kind=kind,
        window_index=index,
        window_end=T0 + timedelta(minutes=5 * index),
        close=Decimal(close),
    )


def _machine(window_minutes: int = 30, disaster: str = "9.50") -> StopStateMachine:
    return StopStateMachine(
        structural_stop=Decimal("10.00"),
        disaster_stop=Decimal(disaster),
        confirmation_window_minutes=window_minutes,
        window_minutes=5,
    )


class TestBasicTransitions:
    def test_starts_normal(self) -> None:
        assert _machine().state == "normal"

    def test_normal_to_warning_on_touch(self) -> None:
        m = _machine()
        m.advance(events=[_event("touch_structural", 1)], now=T0)
        assert m.state == "warning"

    def test_normal_to_suspected_on_break(self) -> None:
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        assert m.state == "suspected_breakdown"
        assert m.first_triggered_at is not None

    def test_disaster_from_any_state_via_price(self) -> None:
        m = _machine()
        snap = SessionSnapshot(
            current_price=Decimal("9.45"),  # <= disaster 9.50
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=True,
            new_low_30m=True,
            above_session_vwap=False,
            session_closed=False,
        )
        m.advance(events=[], now=T0, snapshot=snap)
        assert m.state == "disaster_stop"

    def test_untrusted_price_cannot_trigger_disaster(self) -> None:
        """price_disaster/opening_disaster 必须"通过数据门禁"（§7.1）。"""
        m = _machine()
        snap = SessionSnapshot(
            current_price=Decimal("9.00"),
            price_trusted=False,
            opening_price=Decimal("9.00"),
            opening_price_trusted=False,
            new_low_15m=True,
            new_low_30m=True,
            above_session_vwap=False,
            session_closed=False,
        )
        m.advance(events=[], now=T0, snapshot=snap)
        assert m.state != "disaster_stop"

    def test_opening_disaster_does_not_wait_for_windows(self) -> None:
        m = _machine()
        snap = SessionSnapshot(
            current_price=None,
            price_trusted=False,
            opening_price=Decimal("9.40"),
            opening_price_trusted=True,
            new_low_15m=False,
            new_low_30m=False,
            above_session_vwap=False,
            session_closed=False,
        )
        m.advance(events=[], now=T0, snapshot=snap)
        assert m.state == "disaster_stop"


class TestConfirmationWindow:
    def test_suspected_upgrades_after_window_elapsed(self) -> None:
        """路径 1：超过确认窗口仍未收回 → 确认破位。"""
        m = _machine(window_minutes=30)
        m.advance(events=[_event("break_structural", 1)], now=T0)
        assert m.state == "suspected_breakdown"
        later = T0 + timedelta(minutes=31)
        m.advance(events=[], now=later)
        assert m.state == "confirmed_breakdown"

    def test_suspected_holds_inside_window(self) -> None:
        m = _machine(window_minutes=30)
        m.advance(events=[_event("break_structural", 1)], now=T0)
        m.advance(events=[], now=T0 + timedelta(minutes=20))
        assert m.state == "suspected_breakdown"

    def test_fast_crash_shortens_window_only(self) -> None:
        """§7.1/§16：快速杀跌未触灾难线只缩短确认窗口，不直进灾难。"""
        m = _machine(window_minutes=30)
        m.set_fast_crash(confirmation_override_minutes=10)
        m.advance(events=[_event("break_structural", 1)], now=T0)
        m.advance(events=[], now=T0 + timedelta(minutes=11))
        assert m.state == "confirmed_breakdown"
        # 全程未提供灾难价 → 绝不能是 disaster_stop
        assert m.state != "disaster_stop"


class TestFalseBreak:
    def test_two_consecutive_reclaims_no_new_low_gives_false_break(self) -> None:
        """§8.3 必要条件：连续两个完成窗口 reclaim + 15/30m 不新低。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        snap = SessionSnapshot(
            current_price=Decimal("10.10"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=False,
            new_low_30m=False,
            above_session_vwap=True,
            session_closed=False,
        )
        m.advance(
            events=[_event("reclaim_structural", 2, "10.05")], now=T0, snapshot=snap
        )
        assert m.state == "suspected_breakdown"  # 一个窗口还不够
        m.advance(
            events=[_event("reclaim_structural", 3, "10.08")], now=T0, snapshot=snap
        )
        assert m.state == "false_break_reclaimed"

    def test_new_low_blocks_false_break(self) -> None:
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        snap = SessionSnapshot(
            current_price=Decimal("10.10"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=True,  # 仍在新低
            new_low_30m=False,
            above_session_vwap=True,
            session_closed=False,
        )
        for i in (2, 3, 4):
            m.advance(
                events=[_event("reclaim_structural", i, "10.05")], now=T0, snapshot=snap
            )
        assert m.state == "suspected_breakdown"

    def test_reclaim_below_vwap_is_low_confidence(self) -> None:
        """§16 用例 3：收回结构位但仍在 VWAP 下 → 低置信度假跌破。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        snap = SessionSnapshot(
            current_price=Decimal("10.08"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=False,
            new_low_30m=False,
            above_session_vwap=False,  # VWAP 未修复
            session_closed=False,
        )
        m.advance(
            events=[_event("reclaim_structural", 2, "10.05")], now=T0, snapshot=snap
        )
        m.advance(
            events=[_event("reclaim_structural", 3, "10.08")], now=T0, snapshot=snap
        )
        assert m.state == "false_break_reclaimed"
        assert m.confidence == "low"
        assert m.add_position_allowed is False

    def test_false_break_to_normal_on_vwap_repair(self) -> None:
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        low_snap = SessionSnapshot(
            current_price=Decimal("10.08"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=False,
            new_low_30m=False,
            above_session_vwap=False,
            session_closed=False,
        )
        m.advance(
            events=[_event("reclaim_structural", 2, "10.05")], now=T0, snapshot=low_snap
        )
        m.advance(
            events=[_event("reclaim_structural", 3, "10.08")], now=T0, snapshot=low_snap
        )
        repaired = SessionSnapshot(
            current_price=Decimal("10.20"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=False,
            new_low_30m=False,
            above_session_vwap=True,
            session_closed=False,
        )
        m.advance(events=[], now=T0 + timedelta(minutes=5), snapshot=repaired)
        assert m.state == "normal"


class TestConfirmedPaths:
    def test_failed_reclaim_then_new_low_confirms(self) -> None:
        """§8.2 路径 2/3：反抽失败后继续新低 → 确认破位。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        m.advance(events=[_event("failed_reclaim", 2)], now=T0)
        m.advance(events=[_event("continue_new_low", 3)], now=T0)
        assert m.state == "confirmed_breakdown"

    def test_session_close_below_struct_confirms(self) -> None:
        """§8.2 路径 4：收盘仍在结构位下方 → 确认破位。"""
        m = _machine(window_minutes=240)  # 窗口很长，靠收盘路径升级
        m.advance(events=[_event("break_structural", 1)], now=T0)
        snap = SessionSnapshot(
            current_price=Decimal("9.90"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=False,
            new_low_30m=False,
            above_session_vwap=False,
            session_closed=True,
        )
        m.advance(events=[], now=T0 + timedelta(minutes=10), snapshot=snap)
        assert m.state == "confirmed_breakdown"

    def test_false_break_then_break_with_new_low_confirms(self) -> None:
        """§7.3：false_break_reclaimed -> 再次跌破并创新低 -> confirmed。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        snap = SessionSnapshot(
            current_price=Decimal("10.10"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=False,
            new_low_30m=False,
            above_session_vwap=True,
            session_closed=False,
        )
        m.advance(
            events=[_event("reclaim_structural", 2, "10.05")], now=T0, snapshot=snap
        )
        m.advance(
            events=[_event("reclaim_structural", 3, "10.08")], now=T0, snapshot=snap
        )
        assert m.state == "false_break_reclaimed"
        bad_snap = SessionSnapshot(
            current_price=Decimal("9.85"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=True,
            new_low_30m=False,
            above_session_vwap=False,
            session_closed=False,
        )
        m.advance(
            events=[_event("break_structural", 4, "9.85")], now=T0, snapshot=bad_snap
        )
        assert m.state == "confirmed_breakdown"


class TestDataAndHistory:
    def test_data_insufficient_blocks_and_recovers(self) -> None:
        m = _machine()
        m.mark_data_insufficient(reason="分时源冲突")
        assert m.state == "data_insufficient"
        m.advance(events=[_event("break_structural", 1)], now=T0)
        assert m.state == "data_insufficient"  # 冻结
        m.restore_data(resume_from="last_trusted", now=T0 + timedelta(minutes=5))
        m.advance(events=[_event("break_structural", 2)], now=T0)
        assert m.state == "suspected_breakdown"

    def test_data_gap_middle_keeps_last_state_requires_human(self) -> None:
        """§7.3：恢复但中间时序缺失 → 保留最后可信状态 + 人工核验，不猜假跌破。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        m.mark_data_insufficient(reason="分时中断")
        m.restore_data(
            resume_from="last_trusted",
            now=T0 + timedelta(minutes=5),
            gap_in_between=True,
        )
        assert m.state == "suspected_breakdown"
        assert m.human_review_required is True

    def test_history_append_only_and_first_trigger_preserved(self) -> None:
        m = _machine()
        m.advance(events=[_event("touch_structural", 1)], now=T0)
        first = m.first_triggered_at
        m.advance(events=[_event("break_structural", 2)], now=T0 + timedelta(minutes=5))
        assert m.first_triggered_at == first  # 首次触发时间不被覆盖（§7.3/§14）
        kinds = [h["to_state"] for h in m.history]
        assert kinds == ["warning", "suspected_breakdown"]
        # append-only：history 只增不改
        assert m.history[0]["to_state"] == "warning"


class TestDataBoundaryHardening:
    def test_data_insufficient_has_first_trigger_time(self) -> None:
        """§14：关键状态必须有首次触发时间，否则无法判断持续失守。"""
        m = _machine()
        m.mark_data_insufficient(reason="分时源冲突")
        assert m.state == "data_insufficient"
        assert m.first_triggered_at is not None

    def test_restore_is_logged_in_history(self) -> None:
        """恢复走 append-only 转移留痕，不做静默跳变。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        m.mark_data_insufficient(reason="心跳超时", now=T0 + timedelta(minutes=5))
        before = len(m.history)
        m.restore_data(resume_from="last_trusted", now=T0 + timedelta(minutes=10))
        assert m.state == "suspected_breakdown"
        assert len(m.history) == before + 1
        assert m.history[-1]["from_state"] == "data_insufficient"
        assert m.history[-1]["to_state"] == "suspected_breakdown"

    def test_confirmed_state_audits_late_events_not_silent(self) -> None:
        """§7.3：confirmed 保持期内到来的事件留痕，而非被静默吞掉。"""
        m = _machine(window_minutes=30)
        m.advance(events=[_event("break_structural", 1)], now=T0)
        m.advance(events=[], now=T0 + timedelta(minutes=31))
        assert m.state == "confirmed_breakdown"
        before = len(m.history)
        m.advance(
            events=[_event("continue_new_low", 2)], now=T0 + timedelta(minutes=35)
        )
        assert m.state == "confirmed_breakdown"
        assert len(m.history) == before + 1
        assert m.history[-1]["from_state"] == "confirmed_breakdown"
        assert m.history[-1]["to_state"] == "confirmed_breakdown"

    def test_disaster_state_audits_late_snapshot(self) -> None:
        m = _machine()
        snap = SessionSnapshot(
            current_price=Decimal("9.40"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=True,
            new_low_30m=True,
            above_session_vwap=False,
            session_closed=False,
        )
        m.advance(events=[], now=T0, snapshot=snap)
        assert m.state == "disaster_stop"
        before = len(m.history)
        m.advance(events=[], now=T0 + timedelta(minutes=5), snapshot=snap)
        assert m.state == "disaster_stop"
        assert len(m.history) == before + 1


class TestFailedVwapReclaim:
    def test_failed_vwap_reclaim_then_new_low_confirms(self) -> None:
        """§8.2 路径 2：反抽 VWAP 失败后继续新低 → 确认破位。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        m.advance(
            events=[_event("failed_vwap_reclaim", 2)], now=T0 + timedelta(minutes=5)
        )
        assert m.state == "suspected_breakdown"
        m.advance(
            events=[_event("continue_new_low", 3)], now=T0 + timedelta(minutes=10)
        )
        assert m.state == "confirmed_breakdown"

    def test_failed_vwap_reclaim_alone_does_not_confirm(self) -> None:
        """反抽 VWAP 失败本身不升级，必须等到再次走低（§8.2）。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        m.advance(
            events=[_event("failed_vwap_reclaim", 2)], now=T0 + timedelta(minutes=5)
        )
        assert m.state == "suspected_breakdown"


class TestRestoreFallback:
    def test_restore_without_history_record_requires_human(self) -> None:
        """fail-closed（§14）：历史中没有 data_insufficient 记录时，
        不猜测"最后可信状态"，直接要求人工核验。"""
        m = _machine()
        m.mark_data_insufficient(reason="冷启动即数据缺口", now=T0)
        m.history.clear()  # 持久化丢失的极端情形
        m.restore_data(resume_from="last_trusted", now=T0 + timedelta(minutes=5))
        assert m.state == "normal"  # 回退到最保守的初始态
        assert m.human_review_required is True


class TestVolumeConfirmation:
    def test_break_without_volume_expansion_stays_high_confidence(self) -> None:
        """§8.2：放量只是 confirming 证据；跌破未放量不下调置信度——
        "未放量"不是负面证据，宁缺毋假（§3.5：confirming 不构成 required）。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)  # flags 默认 False
        assert m.state == "suspected_breakdown"
        assert m.confidence == "high"

    def test_break_with_volume_expansion_keeps_high_confidence(self) -> None:
        m = _machine()
        event = PathEvent(
            kind="break_structural",
            window_index=1,
            window_end=T0 + timedelta(minutes=5),
            close=Decimal("9.90"),
            breakdown_volume_expanded=True,
        )
        m.advance(events=[event], now=T0)
        assert m.state == "suspected_breakdown"
        assert m.confidence == "high"

    def test_false_break_with_volume_confirmation_keeps_high_confidence(self) -> None:
        """§8.3：VWAP 修复 + 收回放量 → 假跌破保持高置信度。"""
        m = _machine()
        m.advance(events=[_event("break_structural", 1)], now=T0)
        snap = SessionSnapshot(
            current_price=Decimal("10.10"),
            price_trusted=True,
            opening_price=None,
            opening_price_trusted=False,
            new_low_15m=False,
            new_low_30m=False,
            above_session_vwap=True,
            session_closed=False,
        )

        def reclaim(i: int) -> PathEvent:
            return PathEvent(
                kind="reclaim_structural",
                window_index=i,
                window_end=T0 + timedelta(minutes=5 * i),
                close=Decimal("10.06"),
                reclaim_volume_expanded=True,
            )

        m.advance(events=[reclaim(2)], now=T0, snapshot=snap)
        m.advance(events=[reclaim(3)], now=T0, snapshot=snap)
        assert m.state == "false_break_reclaimed"
        assert m.confidence == "high"
