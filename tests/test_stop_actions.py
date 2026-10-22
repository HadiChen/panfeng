"""批次 48：状态→持仓动作裁决（设计 §9/§10/§13/§14）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal


from panfeng.stop.actions import (
    HoldingContext,
    RoleHolding,
    decide_position_actions,
)

CST = timezone(timedelta(hours=8))
NOW = datetime(2026, 10, 21, 13, 30, tzinfo=CST)


def _holding(
    *,
    trading_sellable: int = 1000,
    trading_locked: int = 0,
    core_sellable: int = 2000,
    core_locked: int = 0,
) -> HoldingContext:
    return HoldingContext(
        symbol="002185",
        roles=(
            RoleHolding(
                role="trading_position",
                stop_policy_id="sp-t",
                holding_horizon="tactical_position",
                sellable_quantity=trading_sellable,
                locked_quantity=trading_locked,
                structural_stop=Decimal("10.00"),
                disaster_stop=Decimal("9.60"),
            ),
            RoleHolding(
                role="core_position",
                stop_policy_id="sp-c",
                holding_horizon="cycle_position",
                sellable_quantity=core_sellable,
                locked_quantity=core_locked,
                structural_stop=Decimal("9.00"),
                disaster_stop=Decimal("8.50"),
            ),
        ),
    )


class TestStateToAction:
    def test_normal_holds(self) -> None:
        rulings = decide_position_actions(state="normal", holding=_holding(), now=NOW)
        by_role = {r.role: r for r in rulings}
        assert by_role["trading_position"].position_action == "hold_manage"

    def test_warning_stops_adding(self) -> None:
        rulings = decide_position_actions(state="warning", holding=_holding(), now=NOW)
        for ruling in rulings:
            assert ruling.add_allowed is False
            assert ruling.t_allowed is False

    def test_suspected_prepares_reduction_no_t(self) -> None:
        rulings = decide_position_actions(
            state="suspected_breakdown", holding=_holding(), now=NOW
        )
        by_role = {r.role: r for r in rulings}
        assert by_role["trading_position"].position_action == "prepare_reduce_trading"
        for ruling in rulings:
            assert ruling.t_allowed is False
            assert ruling.add_allowed is False

    def test_false_break_cancels_emergency_exit(self) -> None:
        rulings = decide_position_actions(
            state="false_break_reclaimed", holding=_holding(), now=NOW
        )
        for ruling in rulings:
            assert ruling.position_action in ("hold_manage",)
            assert ruling.add_allowed is False  # 不自动加仓（§7.2）

    def test_confirmed_exits_sellable_with_full_exit_fields(self) -> None:
        """§9.1：退出类动作六字段齐全。"""
        rulings = decide_position_actions(
            state="confirmed_breakdown", holding=_holding(), now=NOW
        )
        by_role = {r.role: r for r in rulings}
        trading = by_role["trading_position"]
        assert trading.position_action == "exit_available"
        assert trading.requested_exit_quantity == 1000
        assert trading.executable_quantity == 1000
        assert trading.blocked_quantity == 0
        assert trading.blocked_reason is None
        assert trading.residual_risk is not None
        assert trading.execution_window is not None

    def test_disaster_exits_everything_sellable(self) -> None:
        rulings = decide_position_actions(
            state="disaster_stop", holding=_holding(), now=NOW
        )
        for ruling in rulings:
            assert ruling.position_action == "exit_available"
            assert ruling.requested_exit_quantity == ruling.sellable_quantity


class TestRolesNeverMixed:
    def test_per_role_stops_yield_different_rulings(self) -> None:
        """§9.3：同标的两种角色按各自失效线分别裁决，禁止含糊"卖出"。"""
        rulings = decide_position_actions(
            state="confirmed_breakdown",
            holding=_holding(),
            now=NOW,
            state_by_role={
                "trading_position": "confirmed_breakdown",
                "core_position": "normal",
            },
        )
        by_role = {r.role: r for r in rulings}
        assert by_role["trading_position"].position_action == "exit_available"
        assert by_role["core_position"].position_action == "hold_manage"


class TestT1LockedLots:
    def test_locked_lot_generates_next_day_scenarios(self) -> None:
        """§10.3：锁定仓不能写成"立即止损"，必须输出次日三情景。"""
        holding = _holding(trading_sellable=0, trading_locked=500)
        rulings = decide_position_actions(
            state="disaster_stop", holding=holding, now=NOW
        )
        trading = {r.role: r for r in rulings}["trading_position"]
        assert trading.executable_quantity == 0
        assert trading.blocked_quantity == 500
        assert trading.blocked_reason == "locked_today_buy"
        assert trading.next_day_scenarios is not None
        scenarios = trading.next_day_scenarios
        assert scenarios.gap_up and scenarios.flat_open and scenarios.gap_down
        assert trading.residual_risk is not None

    def test_limit_down_blocked_not_claimed_exited(self) -> None:
        """§9.2：跌停无成交 → 状态保持 + blocked_quantity，不宣称已退出。"""
        rulings = decide_position_actions(
            state="confirmed_breakdown",
            holding=_holding(),
            now=NOW,
            market_blocked_reason="limit_down_no_fill",
        )
        trading = {r.role: r for r in rulings}["trading_position"]
        assert trading.position_action == "exit_available"  # 仍是退出建议
        assert trading.executable_quantity == 0
        assert trading.blocked_quantity == 1000
        assert trading.blocked_reason == "limit_down_no_fill"
        assert trading.exited is False


class TestTMutex:
    def test_positive_t_forbidden_in_suspected(self) -> None:
        """§10.1：疑似破位后禁止以摊低成本名义正T。"""
        rulings = decide_position_actions(
            state="suspected_breakdown", holding=_holding(), now=NOW
        )
        assert all(r.positive_t_allowed is False for r in rulings)

    def test_confirmed_exit_is_not_reverse_t(self) -> None:
        """§10.2：确认破位后的卖出是风险退出，不承诺买回。"""
        rulings = decide_position_actions(
            state="confirmed_breakdown", holding=_holding(), now=NOW
        )
        trading = {r.role: r for r in rulings}["trading_position"]
        assert trading.reverse_t_allowed is False
        assert trading.buyback_commitment is False


class TestDataInsufficientAndConflicts:
    def test_data_insufficient_blocks_everything(self) -> None:
        rulings = decide_position_actions(
            state="data_insufficient", holding=_holding(), now=NOW
        )
        for ruling in rulings:
            assert ruling.position_action == "blocked_no_action"
            assert ruling.t_allowed is False
            assert ruling.add_allowed is False

    def test_disaster_with_ledger_conflict_gives_unknown_quantity(self) -> None:
        """§9.2 冲突三分支：行情可信但账本冲突 → executable=unknown，不猜数量。"""
        rulings = decide_position_actions(
            state="disaster_stop",
            holding=_holding(),
            now=NOW,
            ledger_conflict=True,
        )
        for ruling in rulings:
            assert ruling.executable_quantity == "unknown"
            assert ruling.ledger_conflict is True
