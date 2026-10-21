"""Position stop-loss state machine (design §7.2/§7.3/§8).

Seven states, judged per holding role/lot against its ``StopPolicy``::

    normal / warning / suspected_breakdown / false_break_reclaimed /
    confirmed_breakdown / disaster_stop / data_insufficient

Hard rules encoded here:

- ``disaster_stop``'s **only** automatic entry is a data-gate-passed
  ``price_disaster`` or ``opening_disaster`` (§7.1/§7.2).  A fast crash that
  has not touched the disaster line only *shortens the confirmation window*
  (``set_fast_crash``); it can never jump straight into disaster (§16 case 6).
- ``false_break_reclaimed`` requires **two consecutive completed reclaim
  windows AND no new 15m/30m lows** (§8.3).  Reclaiming the structural stop
  while still below session VWAP keeps the state but at ``low`` confidence
  with adding forbidden until VWAP repairs (§16 case 3).
- ``confirmed_breakdown`` upgrades on any one of the §8.2 paths: confirmation
  window elapsed without reclaim, failed reclaim + new low, session close
  below the line.
- History is **append-only** with first-trigger time preserved (§7.3): the
  heartbeat must never re-derive state from scratch and lose persistence.
- ``data_insufficient`` freezes judgement; on restore with a mid-stream gap
  the machine keeps the last trusted state and demands human review instead
  of guessing a false break (§7.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from panfeng.stop.windows import PathEvent

STATES = (
    "normal",
    "warning",
    "suspected_breakdown",
    "false_break_reclaimed",
    "confirmed_breakdown",
    "disaster_stop",
    "data_insufficient",
)


@dataclass(frozen=True)
class SessionSnapshot:
    """Data-gate-passed intraday facts for one evaluation point.

    ``*_trusted`` flags are the data gate: an untrusted price can never be a
    ``price_disaster`` (§7.1).  ``None`` price means "no reading at all".
    """

    current_price: Decimal | None
    price_trusted: bool
    opening_price: Decimal | None
    opening_price_trusted: bool
    new_low_15m: bool
    new_low_30m: bool
    above_session_vwap: bool
    session_closed: bool


class StopStateMachine:
    """Single-instance state machine for one (position role, stop_policy)."""

    def __init__(
        self,
        *,
        structural_stop: Decimal,
        disaster_stop: Decimal,
        confirmation_window_minutes: int,
        window_minutes: int,
        holding_horizon: str = "swing_position",
        horizon_structure_intact: bool = True,
    ) -> None:
        if confirmation_window_minutes <= 0:
            raise ValueError("confirmation window must be finite (§8.4)")
        self.structural_stop = structural_stop
        self.disaster_stop = disaster_stop
        self.confirmation_window_minutes = confirmation_window_minutes
        self.window_minutes = window_minutes
        self._fast_confirmation_minutes: int | None = None

        self.state = "normal"
        self.confidence = "high"
        self.add_position_allowed = True
        self.human_review_required = False
        self.data_gap_reason: str | None = None
        self.first_triggered_at: datetime | None = None
        self.last_updated_at: datetime | None = None
        self.history: list[dict[str, Any]] = []

        self._break_since: datetime | None = None
        self._reclaim_streak = 0
        self._failed_reclaim_seen = False
        # 假跌破成立的那次 advance 调用内不允许同拍升级 normal（§7.2：
        # 保持 false_break_reclaimed 直到 VWAP 修复或状态再次恶化）。
        self._just_reclaimed = False
        # 假跌破收回后能否回到 normal，取决于持有周期的结构复核（§3.1/§6）：
        # 机动仓收回结构位即可；波段仓要求波段结构（MA20/平台）未破坏；
        # 核心仓要求核心失效线（MA60/产业假设）未证伪。
        self._holding_allows_normal_return = horizon_structure_intact or (
            holding_horizon == "trading_position"
        )

    # ------------------------------------------------------------------ API
    def set_fast_crash(self, *, confirmation_override_minutes: int) -> None:
        """快速杀跌：只缩短确认窗口（§7.1），阈值须预先写入 stop_policy。"""
        if confirmation_override_minutes <= 0:
            raise ValueError("override must be positive")
        self._fast_confirmation_minutes = min(
            confirmation_override_minutes, self.confirmation_window_minutes
        )

    def mark_data_insufficient(self, *, reason: str) -> None:
        self._transition("data_insufficient", None, evidence=reason)

    def restore_data(self, *, resume_from: str, gap_in_between: bool = False) -> None:
        if resume_from != "last_trusted":
            raise ValueError(f"unknown resume mode: {resume_from}")
        if self.state != "data_insufficient":
            return
        # 回到最后可信风险状态（= 进入 data_insufficient 之前所处的状态，
        # 即 history 中最近一次转入 data_insufficient 的那条记录的 from_state）。
        trusted = "normal"
        for record in reversed(self.history):
            if record["to_state"] == "data_insufficient":
                trusted = record["from_state"]
                break
        self.state = trusted
        if gap_in_between:
            # 中间时序缺失：保留最后可信风险状态并要求人工核验，不猜假跌破（§7.3）。
            self.human_review_required = True

    def advance(
        self,
        *,
        events: list[PathEvent],
        now: datetime,
        snapshot: SessionSnapshot | None = None,
    ) -> str:
        """Consume completed-window events and a session snapshot; return state."""
        if self.state == "data_insufficient":
            return self.state  # 冻结，直到 restore_data

        self._just_reclaimed = False
        for event in events:
            self._consume(event, now, snapshot)

        # 灾难检查在窗口事件之后：disaster 是最高优先级裁决（§十二），
        # 同一次调用里先落路径事件、再让可信灾难价覆盖到 disaster_stop。
        if snapshot is not None and self._is_disaster(snapshot):
            self._transition(
                "disaster_stop", now, evidence="price_disaster/opening_disaster"
            )
            return self.state

        if self.state == "suspected_breakdown":
            self._maybe_confirm(now, snapshot)
        elif self.state == "false_break_reclaimed" and not self._just_reclaimed:
            if (
                snapshot is not None
                and snapshot.above_session_vwap
                and self._holding_allows_normal_return
            ):
                self._transition(
                    "normal", now, evidence="结构位与 VWAP 均修复，周期结构复核通过"
                )

        return self.state

    # -------------------------------------------------------------- internal
    def _is_disaster(self, snap: SessionSnapshot) -> bool:
        if snap.price_trusted and snap.current_price is not None:
            if snap.current_price <= self.disaster_stop:
                return True
        if snap.opening_price_trusted and snap.opening_price is not None:
            if snap.opening_price <= self.disaster_stop:
                return True
        return False

    def _consume(
        self,
        event: PathEvent,
        now: datetime,
        snapshot: SessionSnapshot | None,
    ) -> None:
        kind = event.kind
        if self.state in ("confirmed_breakdown", "disaster_stop"):
            return  # 终态前的路径事件不改变裁决（退出执行由 actions 层跟踪）

        if self.state == "false_break_reclaimed":
            if kind == "break_structural":
                new_low = bool(
                    snapshot and (snapshot.new_low_15m or snapshot.new_low_30m)
                )
                if new_low:
                    self._transition(
                        "confirmed_breakdown",
                        now,
                        evidence="假跌破后再次跌破并创新低（§7.3）",
                    )
                else:
                    self._transition(
                        "suspected_breakdown", now, evidence="假跌破后再次跌破"
                    )
                    self._break_since = now
                    self._reclaim_streak = 0
            return

        if kind == "touch_structural":
            if self.state == "normal":
                self._transition("warning", now, evidence="touch_structural")
        elif kind == "break_structural":
            if self.state in ("normal", "warning"):
                self._transition(
                    "suspected_breakdown", now, evidence="break_structural"
                )
                self._break_since = now
                self._reclaim_streak = 0
                self._failed_reclaim_seen = False
        elif kind == "reclaim_structural":
            if self.state == "warning":
                self._transition("normal", now, evidence="收回预警线")
            elif self.state == "suspected_breakdown":
                no_new_low = snapshot is not None and not (
                    snapshot.new_low_15m or snapshot.new_low_30m
                )
                self._reclaim_streak = self._reclaim_streak + 1 if no_new_low else 0
                if self._reclaim_streak >= 2:
                    above_vwap = bool(snapshot and snapshot.above_session_vwap)
                    self._transition(
                        "false_break_reclaimed",
                        now,
                        evidence="连续两个完成窗口收回且不新低（§8.3）",
                    )
                    self._just_reclaimed = True
                    if not above_vwap:
                        # VWAP 未修复：低置信度，禁止加仓直到修复（§7.2）。
                        self.confidence = "low"
                        self.add_position_allowed = False
        elif kind == "failed_reclaim":
            if self.state == "suspected_breakdown":
                self._failed_reclaim_seen = True
                self._reclaim_streak = 0
        elif kind == "continue_new_low":
            if self.state == "suspected_breakdown":
                self._reclaim_streak = 0
                if self._failed_reclaim_seen:
                    self._transition(
                        "confirmed_breakdown",
                        now,
                        evidence="反抽失败后继续创新低（§8.2 路径 2/3）",
                    )

    def _maybe_confirm(self, now: datetime, snapshot: SessionSnapshot | None) -> None:
        if self._break_since is None:
            return
        window = self._fast_confirmation_minutes or self.confirmation_window_minutes
        if now - self._break_since >= timedelta(minutes=window):
            self._transition(
                "confirmed_breakdown",
                now,
                evidence="超过确认窗口仍未收回（§8.2 路径 1）",
            )
            return
        if (
            snapshot is not None
            and snapshot.session_closed
            and snapshot.price_trusted
            and snapshot.current_price is not None
            and snapshot.current_price < self.structural_stop
        ):
            self._transition(
                "confirmed_breakdown", now, evidence="收盘仍在结构位下方（§8.2 路径 4）"
            )

    def _transition(
        self, to_state: str, now: datetime | None, *, evidence: str
    ) -> None:
        if to_state not in STATES:
            raise ValueError(f"unknown state: {to_state}")
        from_state = self.state
        if now is not None:
            if self.first_triggered_at is None and to_state != "normal":
                self.first_triggered_at = now
            self.last_updated_at = now
        if to_state != "false_break_reclaimed":
            if to_state in ("normal", "warning"):
                self.confidence = "high"
                self.add_position_allowed = True
        self.state = to_state
        self.history.append(
            {
                "from_state": from_state,
                "to_state": to_state,
                "at": now,
                "evidence": evidence,
            }
        )
