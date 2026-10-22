"""批次 48：阶段 4 回放脚手架与禁词对抗（设计 §16 + 项目硬规则）。"""

from __future__ import annotations

import pathlib

import pytest

from panfeng.stop.replay import (
    BASELINE_STRATEGIES,
    EXPERIMENT_MANIFEST_FIELDS,
    ReplayManifest,
    validate_manifest,
)


class TestForbiddenFields:
    def test_forbidden_terms_absent_from_stop_package(self) -> None:
        """换手率/量比/市值不得出现在止损模块任何规则中（与候选池同硬规则）。"""
        stop_dir = pathlib.Path("panfeng/stop")
        for path in stop_dir.glob("*.py"):
            source = path.read_text(encoding="utf-8")
            for forbidden in (
                "turnover_rate",
                "volume_ratio",
                "market_cap",
                "换手率",
                "量比",
                "市值",
                "流通股本",
            ):
                assert forbidden not in source, f"{path}: {forbidden}"

    def test_no_action_state_overwrite_in_stop_package(self) -> None:
        """§2.1：position_action 不得覆盖 v2 原 action_state。"""
        stop_dir = pathlib.Path("panfeng/stop")
        for path in stop_dir.glob("*.py"):
            source = path.read_text(encoding="utf-8")
            assert "action_state =" not in source, path
            assert "action_state=" not in source, path


class TestBaselines:
    def test_five_baselines_registered(self) -> None:
        """§16：固定 2%/3%、收盘破 MA5、收盘破 MA20、纯日线失效。"""
        assert set(BASELINE_STRATEGIES) == {
            "fixed_pct_2",
            "fixed_pct_3",
            "close_below_ma5",
            "close_below_ma20",
            "daily_structure_only",
        }


class TestManifest:
    def test_manifest_fields_match_design(self) -> None:
        """§16 首段字段一个不能少。"""
        required = {
            "experiment_id",
            "symbols",
            "date_range",
            "market_regime",
            "data_sources",
            "adjustment_mode",
            "decision_interval",
            "confirmation_parameters",
            "transaction_cost_model",
            "slippage_model",
            "limit_up_down_rules",
            "suspension_rules",
            "label_horizon",
            "baseline_strategies",
            "acceptance_thresholds",
        }
        assert required == set(EXPERIMENT_MANIFEST_FIELDS)

    def test_empty_acceptance_thresholds_rejected(self) -> None:
        """§16 末：验收阈值必须在运行前登记，禁止看到结果再补。"""
        manifest = ReplayManifest(
            experiment_id="exp-1",
            symbols=("002185.SZ",),
            date_range=("2026-01-01", "2026-06-30"),
            market_regime="range",
            data_sources=("akshare_minute",),
            adjustment_mode="qfq",
            decision_interval="5m",
            confirmation_parameters={"confirmation_window_minutes": 30},
            transaction_cost_model={"commission_bps": 2.5, "stamp_tax_bps": 5},
            slippage_model={"bps": 5},
            limit_up_down_rules={"board": "main"},
            suspension_rules={"skip": True},
            label_horizon={"days": 10},
            baseline_strategies=sorted(BASELINE_STRATEGIES),
            acceptance_thresholds={},
        )
        with pytest.raises(ValueError, match="验收阈值"):
            validate_manifest(manifest)

    def test_thresholds_must_cover_all_five_dimensions(self) -> None:
        """§16 末：至少同时约束五项，禁止只优化一个指标。"""
        manifest = ReplayManifest(
            experiment_id="exp-1",
            symbols=("002185.SZ",),
            date_range=("2026-01-01", "2026-06-30"),
            market_regime="range",
            data_sources=("akshare_minute",),
            adjustment_mode="qfq",
            decision_interval="5m",
            confirmation_parameters={"confirmation_window_minutes": 30},
            transaction_cost_model={"commission_bps": 2.5, "stamp_tax_bps": 5},
            slippage_model={"bps": 5},
            limit_up_down_rules={"board": "main"},
            suspension_rules={"skip": True},
            label_horizon={"days": 10},
            baseline_strategies=sorted(BASELINE_STRATEGIES),
            acceptance_thresholds={"max_wrong_exits": 3},
        )
        with pytest.raises(ValueError, match="max_drawdown"):
            validate_manifest(manifest)

    def test_valid_manifest_passes(self) -> None:
        manifest = ReplayManifest(
            experiment_id="exp-1",
            symbols=("002185.SZ",),
            date_range=("2026-01-01", "2026-06-30"),
            market_regime="range",
            data_sources=("akshare_minute",),
            adjustment_mode="qfq",
            decision_interval="5m",
            confirmation_parameters={"confirmation_window_minutes": 30},
            transaction_cost_model={"commission_bps": 2.5, "stamp_tax_bps": 5},
            slippage_model={"bps": 5},
            limit_up_down_rules={"board": "main"},
            suspension_rules={"skip": True},
            label_horizon={"days": 10},
            baseline_strategies=sorted(BASELINE_STRATEGIES),
            acceptance_thresholds={
                "max_wrong_exits": 3,
                "max_extra_loss_from_confirmation_bps": 150,
                "max_drawdown_pct": 8.0,
                "max_sold_too_early_cost_bps": 300,
                "max_execution_failures": 2,
            },
        )
        validate_manifest(manifest)


class TestNoLookahead:
    def test_replay_window_cutoff_excludes_future_bars(self) -> None:
        """决策时点前数据硬隔离：visible_bars 只含 cutoff 之前的 bar。"""
        from datetime import datetime, timedelta, timezone
        from decimal import Decimal

        from panfeng.stop.replay import visible_bars
        from panfeng.stop.windows import MinuteBar

        cst = timezone(timedelta(hours=8))
        bars = [
            MinuteBar(
                timestamp=datetime(2026, 10, 21, 9, 30, tzinfo=cst)
                + timedelta(minutes=i),
                open=Decimal("10"),
                high=Decimal("10.1"),
                low=Decimal("9.9"),
                close=Decimal("10"),
                volume=100,
            )
            for i in range(10)
        ]
        cutoff = bars[4].timestamp
        visible = visible_bars(bars, cutoff=cutoff)
        assert len(visible) == 5
        assert all(b.timestamp <= cutoff for b in visible)
