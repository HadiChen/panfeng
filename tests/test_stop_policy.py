"""批次 48：止损策略与三级风险线（设计 §5、§6）。"""

from __future__ import annotations

from decimal import Decimal

import pytest


class TestStopPolicy:
    def test_policy_fields_complete(self) -> None:
        from panfeng.stop.policy import StopPolicy

        policy = StopPolicy(
            stop_policy_id="sp-1",
            created_at="2026-10-21T09:00:00+00:00",
            setup_type="trend_pullback",
            holding_horizon="swing_position",
            warning_price=Decimal("10.50"),
            structural_stop=Decimal("10.00"),
            disaster_stop=Decimal("9.60"),
            breach_atr_factor=Decimal("0.10"),
            reclaim_atr_factor=Decimal("0.05"),
            confirmation_window_minutes=30,
            affected_roles=("trading_position",),
            thesis_invalidation="MA20 跌破且平台失守",
        )
        assert policy.structural_stop == Decimal("10.00")

    def test_line_ordering_enforced(self) -> None:
        """warning >= structural > disaster 必须成立，否则拒绝构造。"""
        from panfeng.stop.policy import StopPolicy, StopPolicyError

        with pytest.raises(StopPolicyError):
            StopPolicy(
                stop_policy_id="sp-bad",
                created_at="2026-10-21T09:00:00+00:00",
                setup_type="trend_pullback",
                holding_horizon="swing_position",
                warning_price=Decimal("9.50"),  # 低于结构线，倒挂
                structural_stop=Decimal("10.00"),
                disaster_stop=Decimal("9.60"),
                breach_atr_factor=Decimal("0.10"),
                reclaim_atr_factor=Decimal("0.05"),
                confirmation_window_minutes=30,
                affected_roles=("trading_position",),
                thesis_invalidation="x",
            )

    def test_disaster_above_structural_rejected(self) -> None:
        from panfeng.stop.policy import StopPolicy, StopPolicyError

        with pytest.raises(StopPolicyError):
            StopPolicy(
                stop_policy_id="sp-bad2",
                created_at="2026-10-21T09:00:00+00:00",
                setup_type="trend_pullback",
                holding_horizon="swing_position",
                warning_price=Decimal("10.50"),
                structural_stop=Decimal("10.00"),
                disaster_stop=Decimal("10.20"),
                breach_atr_factor=Decimal("0.10"),
                reclaim_atr_factor=Decimal("0.05"),
                confirmation_window_minutes=30,
                affected_roles=("trading_position",),
                thesis_invalidation="x",
            )

    def test_float_rejected_for_prices(self) -> None:
        """价格一律 Decimal，float 构造即拒绝（防二进制误差进风险线）。"""
        from panfeng.stop.policy import StopPolicy, StopPolicyError

        with pytest.raises(StopPolicyError):
            StopPolicy(
                stop_policy_id="sp-f",
                created_at="2026-10-21T09:00:00+00:00",
                setup_type="trend_pullback",
                holding_horizon="swing_position",
                warning_price=10.50,  # type: ignore[arg-type]
                structural_stop=Decimal("10.00"),
                disaster_stop=Decimal("9.60"),
                breach_atr_factor=Decimal("0.10"),
                reclaim_atr_factor=Decimal("0.05"),
                confirmation_window_minutes=30,
                affected_roles=("trading_position",),
                thesis_invalidation="x",
            )


class TestDisasterStopDerivation:
    def test_disaster_derived_from_atr_clamped(self) -> None:
        from panfeng.stop.policy import derive_disaster_stop

        # structural 10.00, ATR 0.40, k=1.0 → buffer 0.40，夹在 [0.05, 0.60] 内
        assert derive_disaster_stop(
            structural_stop=Decimal("10.00"),
            atr14=Decimal("0.40"),
            k=Decimal("1.0"),
            min_buffer=Decimal("0.05"),
            max_buffer=Decimal("0.60"),
        ) == Decimal("9.60")

    def test_disaster_buffer_clamped_at_max(self) -> None:
        from panfeng.stop.policy import derive_disaster_stop

        assert derive_disaster_stop(
            structural_stop=Decimal("10.00"),
            atr14=Decimal("2.00"),
            k=Decimal("1.0"),
            min_buffer=Decimal("0.05"),
            max_buffer=Decimal("0.60"),
        ) == Decimal("9.40")

    def test_disaster_buffer_clamped_at_min(self) -> None:
        from panfeng.stop.policy import derive_disaster_stop

        assert derive_disaster_stop(
            structural_stop=Decimal("10.00"),
            atr14=Decimal("0.01"),
            k=Decimal("1.0"),
            min_buffer=Decimal("0.05"),
            max_buffer=Decimal("0.60"),
        ) == Decimal("9.95")


class TestPolicyAdjustment:
    def test_adjustment_records_reason_and_values(self) -> None:
        from panfeng.stop.policy import StopPolicyAdjustment, adjust_stop_policy
        from panfeng.stop.policy import StopPolicy

        policy = StopPolicy(
            stop_policy_id="sp-1",
            created_at="2026-10-21T09:00:00+00:00",
            setup_type="trend_pullback",
            holding_horizon="swing_position",
            warning_price=Decimal("10.50"),
            structural_stop=Decimal("10.00"),
            disaster_stop=Decimal("9.60"),
            breach_atr_factor=Decimal("0.10"),
            reclaim_atr_factor=Decimal("0.05"),
            confirmation_window_minutes=30,
            affected_roles=("trading_position",),
            thesis_invalidation="x",
        )
        new_policy, record = adjust_stop_policy(
            policy,
            structural_stop=Decimal("10.30"),
            reason="复权调整：10 送 10 后风险线同步折算",
            adjusted_at="2026-10-22T09:00:00+00:00",
        )
        assert isinstance(record, StopPolicyAdjustment)
        assert record.previous_value == Decimal("10.00")
        assert record.new_value == Decimal("10.30")
        assert new_policy.structural_stop == Decimal("10.30")

    def test_lower_structural_stop_after_entry_rejected(self) -> None:
        """§5 硬规则：持仓后不得因浮亏下移结构失效线。"""
        from panfeng.stop.policy import (
            StopPolicy,
            StopPolicyError,
            adjust_stop_policy,
        )

        policy = StopPolicy(
            stop_policy_id="sp-1",
            created_at="2026-10-21T09:00:00+00:00",
            setup_type="trend_pullback",
            holding_horizon="swing_position",
            warning_price=Decimal("10.50"),
            structural_stop=Decimal("10.00"),
            disaster_stop=Decimal("9.60"),
            breach_atr_factor=Decimal("0.10"),
            reclaim_atr_factor=Decimal("0.05"),
            confirmation_window_minutes=30,
            affected_roles=("trading_position",),
            thesis_invalidation="x",
        )
        with pytest.raises(StopPolicyError, match="下移"):
            adjust_stop_policy(
                policy,
                structural_stop=Decimal("9.80"),
                reason="亏太多了往下挪一挪",
                adjusted_at="2026-10-22T09:00:00+00:00",
            )

    def test_blank_reason_rejected(self) -> None:
        from panfeng.stop.policy import (
            StopPolicy,
            StopPolicyError,
            adjust_stop_policy,
        )

        policy = StopPolicy(
            stop_policy_id="sp-1",
            created_at="2026-10-21T09:00:00+00:00",
            setup_type="trend_pullback",
            holding_horizon="swing_position",
            warning_price=Decimal("10.50"),
            structural_stop=Decimal("10.00"),
            disaster_stop=Decimal("9.60"),
            breach_atr_factor=Decimal("0.10"),
            reclaim_atr_factor=Decimal("0.05"),
            confirmation_window_minutes=30,
            affected_roles=("trading_position",),
            thesis_invalidation="x",
        )
        with pytest.raises(StopPolicyError):
            adjust_stop_policy(
                policy,
                structural_stop=Decimal("10.30"),
                reason="   ",
                adjusted_at="2026-10-22T09:00:00+00:00",
            )


class TestRiskLineResolution:
    def test_planned_invalidation_wins(self) -> None:
        """§5.2 优先级：planned_invalidation > setup 失效位 > 周期均线/结构低点。"""
        from panfeng.stop.lines import resolve_structural_stop

        assert resolve_structural_stop(
            planned_invalidation=Decimal("10.00"),
            setup_invalidation=Decimal("9.80"),
            horizon_reference=Decimal("9.50"),
        ) == Decimal("10.00")

    def test_setup_fallback_then_horizon(self) -> None:
        from panfeng.stop.lines import resolve_structural_stop

        assert resolve_structural_stop(
            planned_invalidation=None,
            setup_invalidation=Decimal("9.80"),
            horizon_reference=Decimal("9.50"),
        ) == Decimal("9.80")
        assert resolve_structural_stop(
            planned_invalidation=None,
            setup_invalidation=None,
            horizon_reference=Decimal("9.50"),
        ) == Decimal("9.50")

    def test_all_missing_is_fail_closed(self) -> None:
        from panfeng.stop.lines import RiskLineError, resolve_structural_stop

        with pytest.raises(RiskLineError):
            resolve_structural_stop(
                planned_invalidation=None,
                setup_invalidation=None,
                horizon_reference=None,
            )
