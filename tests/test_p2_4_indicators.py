"""P2-4 indicator producers: bollinger states, volume-price states, VCP
context, anchored VWAP -- wired into the production chain and persisted.

These pin the half of P2-4 that batch 9 had left unconnected:

- bollinger reports squeeze/expansion facts and ride-upper days but *no verdict*
  (沿上轨运行不得自动判空; the acceleration combination lives in
  ``assess_acceleration_risk``).
- the volume-price state distinguishes 放量突破 and 缩量破 MA5 后 MA20 承接
  alongside the existing forms, and the pullback setup's required
  ``volume_price_support`` accepts both new forms.
- ``vcp_context`` computes the five clues fail-closed (warm-up -> unknown) and
  only ever supports ``compression_turn`` (required=False, missing -> unknown,
  never a fabricated False).
- ``anchored_vwap`` anchors on a real event day and degrades to ``unknown``
  when no anchor qualifies -- never a plain VWAP impersonating an anchored one.
- everything is persisted to ``indicator_snapshots`` and idempotent on re-run.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
import pytest

from panfeng.automation.signal_input import (
    _extended_indicator_fields,
    _volume_price_state,
)
from panfeng.indicators.anchored_vwap import anchored_vwap
from panfeng.indicators.protocol import IndicatorStatus
from panfeng.indicators.vcp import vcp_context
from panfeng.indicators.volatility import bollinger
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.strategies.setup_evaluator import SetupType, evaluate_setup


def _ohlcv(n: int = 120, *, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100.0 + rng.normal(0, 1, n).cumsum()
    close = pd.Series(close).clip(lower=1.0)
    high = (close + rng.uniform(0, 1.5, n)).to_numpy()
    low = (close - rng.uniform(0, 1.5, n)).to_numpy()
    volume = rng.integers(1_000_000, 5_000_000, n).astype(float)
    dates = pd.date_range("2024-01-02", periods=n, freq="B")
    return pd.DataFrame(
        {
            "trade_date": dates,
            "open": close.to_numpy(),
            "high": high,
            "low": low,
            "close": close.to_numpy(),
            "volume": volume,
        }
    )


# --------------------------------------------------------------------------
# Bollinger states
# --------------------------------------------------------------------------


def test_bollinger_reports_states_without_verdict():
    close = _ohlcv(120)["close"]
    result = bollinger(close, data_date="2026-06-01", adjustment_mode="qfq")
    assert result.status is IndicatorStatus.OK
    assert result.values["bandwidth_state"] in {
        "squeeze",
        "expansion",
        "neutral",
        "unknown",
    }
    assert result.values["ride_upper_days"] >= 0
    assert isinstance(result.values["outside_band"], bool)
    # 事实而非结论：没有"判空"字段 —— 组合裁决在 assess_acceleration_risk。
    assert "top" not in result.values
    assert "verdict" not in result.values


def test_bollinger_squeeze_detected_on_narrowing_bands():
    # 60 天宽幅震荡后 12 天极窄波动：带宽相对 10 天前必然收口。
    wide = 100.0 + np.random.default_rng(1).uniform(-4, 4, 60)
    narrow = 100.0 + np.zeros(12)
    close = pd.Series(np.concatenate([wide, narrow]))
    result = bollinger(close, data_date="2026-06-01", adjustment_mode="qfq")
    assert result.values["bandwidth_state"] == "squeeze"


def test_bollinger_unknown_on_warmup_short():
    close = _ohlcv(10)["close"]
    result = bollinger(close, data_date="2026-06-01", adjustment_mode="qfq")
    assert result.status is IndicatorStatus.UNKNOWN
    assert "warm-up" in (result.error or "")


# --------------------------------------------------------------------------
# Volume-price states
# --------------------------------------------------------------------------


def _vp_row(**overrides) -> dict:
    row = {
        "close": 10.0,
        "ma5": 10.1,
        "ma20": 9.5,
        "prior_high_20": 12.0,
        "volume_5_vs_prev5_ratio": 0.9,
        "volume_ratio_5": 0.8,
    }
    row.update(overrides)
    return row


def test_volume_state_breakout_volume():
    # 收盘站上前 20 日高点 + 显著放量 -> breakout_volume（不再是 reclaim）。
    state = _volume_price_state(
        _vp_row(
            close=12.5,
            ma5=11.0,
            prior_high_20=12.0,
            volume_ratio_5=1.8,
            volume_5_vs_prev5_ratio=1.6,
        )
    )
    assert state == "breakout_volume"


def test_volume_state_ma20_reclaim_shrink():
    # 缩量破 MA5 但 MA20 承接 -> ma20_reclaim_shrink。
    state = _volume_price_state(_vp_row(close=9.8, ma5=10.1, ma20=9.5))
    assert state == "ma20_reclaim_shrink"


def test_volume_state_pullback_volume_ok_kept_without_ma20_support():
    # 缩量回落且 MA20 已失守 -> 仍是 pullback_volume_ok（原语义不变）。
    state = _volume_price_state(_vp_row(close=9.8, ma5=10.1, ma20=10.5))
    assert state == "pullback_volume_ok"


def test_volume_state_distribution_and_unknown_unchanged():
    assert (
        _volume_price_state(_vp_row(close=9.0, ma5=10.1, volume_5_vs_prev5_ratio=1.8))
        == "distribution"
    )
    assert _volume_price_state(_vp_row(close=None)) == "unknown"


def test_volume_state_reclaim_volume_normal():
    # 平量收复（0.5~1.0）：收复 MA5 但未放量——五年回测（371 只、2022~2026）
    # 中该量比带 T+20 期望最好（0.9~1.2 平量桶 +0.79%、0.5~0.7 缩量桶
    # +0.61%），原 >=1.0 门槛把健康平量收复落成 unknown、被 required 层拒。
    state = _volume_price_state(_vp_row(close=10.2, ma5=10.1, volume_ratio_5=0.9))
    assert state == "reclaim_volume_normal"


def test_volume_state_reclaim_boundaries_unchanged():
    # >=1.0 仍是 reclaim_volume_ok（原语义不变）；<0.5 量能枯竭仍是 unknown。
    assert (
        _volume_price_state(_vp_row(close=10.2, ma5=10.1, volume_ratio_5=1.0))
        == "reclaim_volume_ok"
    )
    assert (
        _volume_price_state(_vp_row(close=10.2, ma5=10.1, volume_ratio_5=0.4))
        == "unknown"
    )


# --------------------------------------------------------------------------
# VCP context
# --------------------------------------------------------------------------


def test_vcp_context_reports_five_clues():
    frame = _ohlcv(120)
    result = vcp_context(frame, data_date="2026-06-01", adjustment_mode="qfq")
    assert result.status is IndicatorStatus.OK
    clues = {
        "ma_convergence",
        "bollinger_squeeze",
        "range_contraction",
        "volume_contraction",
        "breakout_moderate_volume",
    }
    assert clues <= set(result.values)
    assert all(isinstance(result.values[name], bool) for name in clues)
    assert result.values["clues_met"] == sum(1 for name in clues if result.values[name])
    # 阈值与窗口随结果保存，报告层可以直接引用"为什么这算收口"。
    assert result.parameters["ma_convergence_threshold"]
    assert result.parameters["vcp_confirm_min_clues"]
    assert result.input_digest


def test_vcp_context_unknown_on_warmup_short():
    frame = _ohlcv(30)
    result = vcp_context(frame, data_date="2026-06-01", adjustment_mode="qfq")
    assert result.status is IndicatorStatus.UNKNOWN
    assert "warm-up" in (result.error or "")


def test_vcp_context_is_idempotent():
    frame = _ohlcv(120)
    first = vcp_context(frame, data_date="2026-06-01", adjustment_mode="qfq")
    second = vcp_context(frame, data_date="2026-06-01", adjustment_mode="qfq")
    assert first.values == second.values
    assert first.input_digest == second.input_digest


# --------------------------------------------------------------------------
# Anchored VWAP
# --------------------------------------------------------------------------


def test_anchored_vwap_detects_breakout_anchor():
    flat = np.full(40, 100.0)
    closes = np.concatenate([flat, [110.0]])
    highs = closes + 1.0
    lows = closes - 1.0
    opens = closes.copy()
    volumes = np.full(len(closes), 1_000_000.0)
    frame = pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-02", periods=len(closes), freq="B"),
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        }
    )
    result = anchored_vwap(frame, data_date="2026-06-01", adjustment_mode="qfq")
    assert result.status is IndicatorStatus.OK
    assert result.values["anchor_kind"] == "breakout"
    assert result.values["anchored_vwap"] > 0


def test_anchored_vwap_unknown_without_qualifying_anchor():
    # 无缺口、无涨停、无突破、无平台放量、无阶段低点反转 -> unknown。
    closes = np.linspace(100.0, 101.0, 60)
    frame = pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-02", periods=60, freq="B"),
            "open": closes,
            "high": closes + 0.5,
            "low": closes - 0.5,
            "close": closes,
            "volume": np.full(60, 1_000_000.0),
        }
    )
    result = anchored_vwap(frame, data_date="2026-06-01", adjustment_mode="qfq")
    assert result.status is IndicatorStatus.UNKNOWN
    assert "anchor" in (result.error or "")


def test_anchored_vwap_unknown_on_warmup_short():
    frame = _ohlcv(10)
    result = anchored_vwap(frame, data_date="2026-06-01", adjustment_mode="qfq")
    assert result.status is IndicatorStatus.UNKNOWN


# --------------------------------------------------------------------------
# Production-chain wiring
# --------------------------------------------------------------------------


def test_extended_indicator_fields_p2_4_wiring():
    frame = _ohlcv(120)
    fields = _extended_indicator_fields(
        frame,
        code="000001.SZ",
        data_date="2026-06-01",
        adjust="qfq",
        source="hithink",
    )
    # bollinger 状态族
    assert fields.get("bollinger_bandwidth_state") in {
        "squeeze",
        "expansion",
        "neutral",
        "unknown",
    }
    assert fields.get("bollinger_ride_upper_days") is not None
    # VCP 五线索
    assert fields.get("vcp_clues_met") is not None
    assert fields.get("vcp_ma_convergence") in (True, False)
    # 锚定 VWAP：要么有锚点字段，要么没有（unknown 不写键，绝不冒充）
    if "anchored_vwap" in fields:
        assert fields["anchored_vwap_kind"] in {
            "breakout",
            "limit_up_start",
            "platform_volume",
            "major_gap",
            "stage_low_reversal",
        }
    # provenance 记录了每个新 producer
    provenance = fields["extended_indicators"]
    assert isinstance(provenance, dict)
    for key in ("bollinger", "vcp_context", "anchored_vwap", "top_structure"):
        assert key in provenance


def test_extended_indicator_fields_p2_4_idempotent():
    frame = _ohlcv(120)
    kwargs: dict[str, Any] = dict(
        code="000001.SZ",
        data_date="2026-06-01",
        adjust="qfq",
        source="hithink",
    )
    first = _extended_indicator_fields(frame, **kwargs)
    second = _extended_indicator_fields(frame, **kwargs)
    for key in (
        "bollinger_bandwidth_state",
        "bollinger_ride_upper_days",
        "vcp_clues_met",
        "anchored_vwap",
        "anchored_vwap_kind",
        "volume_price_state",
    ):
        assert first.get(key) == second.get(key), key
    assert first["extended_indicators"] == second["extended_indicators"]


# --------------------------------------------------------------------------
# Persistence
# --------------------------------------------------------------------------


def test_p2_4_columns_persist_and_round_trip(tmp_path):
    from datetime import datetime

    row = {
        "thscode": "000426.SZ",
        "trade_date": "2026-09-03",
        "algorithm_version": "1.0.0",
        "session": "close",
        "close": 100.0,
        "ma5": 99.0,
        "ma10": 98.5,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.30,
        "ma20_slope_pct_5d": 0.02,
        "ma60_slope_pct_5d": -0.25,
        "ma5_slope_state": "up",
        "ma20_slope_state": "flat",
        "ma60_slope_state": "down",
        "ma5_ma20_cross": "above",
        "ma20_ma60_cross": "below",
        "ma_convergence_score": 2.2,
        "distance_ma5_pct": 1.01,
        "distance_ma20_pct": 2.04,
        "distance_ma60_pct": -4.76,
        "structure_stage": "compression_turn",
        "structure_transition": "stage_candidate",
        "structure_rule": "prelaunch_turn",
        "acceleration_risk": "none",
        "macd_dif": 1.2,
        "macd_dea": 1.0,
        "macd_histogram": 0.4,
        "macd_cross": "golden",
        "macd_above_zero_axis": True,
        "macd_histogram_state": "expanding",
        "rsi6": 55.0,
        "rsi14": 60.0,
        "rsi_state": "neutral",
        "relative_strength": 2.5,
        "macd_divergence_kind": "none",
        "rsi_divergence_kind": "bullish",
        "relative_strength_divergence_kind": "none",
        "extended_indicators_json": json.dumps({"macd": {"status": "ok"}}),
        # P2-4
        "bollinger_upper": 104.0,
        "bollinger_lower": 96.0,
        "bollinger_percent_b": 0.62,
        "bollinger_middle": 100.0,
        "bollinger_bandwidth": 0.08,
        "bollinger_bandwidth_state": "squeeze",
        "bollinger_ride_upper_days": 3,
        "bollinger_outside_band": False,
        "vwap_20": 99.5,
        "vwap_distance_pct": 0.5,
        "top_structure": "none",
        "top_structure_position": "mid",
        "top_structure_volume_ratio": 1.1,
        "high_volume_stalling": False,
        "atr": 1.5,
        "atr_pct": 1.5,
        "volume_price_state": "ma20_reclaim_shrink",
        "vcp_clues_met": 4,
        "vcp_ma_convergence": True,
        "vcp_bollinger_squeeze": True,
        "vcp_range_contraction": True,
        "vcp_volume_contraction": False,
        "vcp_breakout_moderate_volume": True,
        "anchored_vwap": 99.8,
        "anchored_vwap_kind": "breakout",
        "anchored_vwap_date": "2026-08-30",
        "anchored_vwap_distance_pct": 0.2,
    }
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        store.record_indicator_snapshots(
            [row], computed_at=datetime(2026, 9, 3, 15, 30)
        )
        previous = store.read_previous_indicator_snapshot(
            thscode="000426.SZ", before_date="2026-09-04"
        )
        assert previous is not None
        assert previous["bollinger_bandwidth_state"] == "squeeze"
        assert previous["bollinger_ride_upper_days"] == 3
        assert previous["bollinger_outside_band"] is False
        assert previous["vwap_20"] == pytest.approx(99.5)
        assert previous["high_volume_stalling"] is False
        assert previous["atr_pct"] == pytest.approx(1.5)
        assert previous["volume_price_state"] == "ma20_reclaim_shrink"
        assert previous["vcp_clues_met"] == 4
        assert previous["vcp_breakout_moderate_volume"] is True
        assert previous["anchored_vwap_kind"] == "breakout"
        assert previous["anchored_vwap_date"] == "2026-08-30"


# --------------------------------------------------------------------------
# Invariants: auxiliary evidence never changes hard actions
# --------------------------------------------------------------------------


def _reversal_features(**overrides) -> dict:
    features = {
        "close": 10.0,
        "ma5": 9.9,
        "ma20": 9.95,
        "ma60": 10.5,
        "ma5_slope_pct_5d": 0.4,
        "ma20_slope_pct_5d": 0.1,
        "ma60_slope_pct_5d": -0.2,
        "structure_stage": "compression_turn",
        "sector_stage": "pre_launch",
        "invalidation_price": 9.0,
        "trigger_price": 10.0,
        "intraday_vwap": 9.9,
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
    }
    features.update(overrides)
    return features


def test_vcp_support_never_changes_hard_action():
    t1 = {"sellable_quantity": 100}
    left = evaluate_setup(
        SetupType.REVERSAL_STARTER, _reversal_features(), t1_context=t1
    )
    right = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _reversal_features(vcp_clues_met=4),
        t1_context=t1,
    )
    assert left.status == right.status
    assert left.reason_codes == right.reason_codes
    assert left.trigger_price == right.trigger_price
    assert left.invalidation_price == right.invalidation_price
    # VCP 只出现在非必需支撑条件里
    vcp_condition = next(
        c for c in right.conditions if c["name"] == "vcp_compression_support"
    )
    assert vcp_condition["required"] is False


def test_vcp_missing_is_unknown_not_false():
    # 字段缺失（预热不足）-> unknown，不得记成"证据反对"。
    evaluation = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _reversal_features(),
        t1_context={"sellable_quantity": 100},
    )
    vcp_condition = next(
        c for c in evaluation.conditions if c["name"] == "vcp_compression_support"
    )
    assert vcp_condition["state"] == "unknown"


def test_volume_price_support_accepts_new_forms():
    t1 = {"sellable_quantity": 100}
    base = dict(_reversal_features())
    base["structure_stage"] = "base_building"
    for state in ("ma20_reclaim_shrink", "breakout_volume"):
        features = _reversal_features(**{**base, "volume_price_state": state})
        evaluation = evaluate_setup(
            SetupType.MA_PULLBACK_CONFIRM, features, t1_context=t1
        )
        condition = next(
            c for c in evaluation.conditions if c["name"] == "volume_price_support"
        )
        assert condition["state"] == "passed", state


def test_volume_price_support_unknown_is_watch_not_reject():
    # "unknown" 是"没证据"，必须记 unknown（watch）而不是 failed（reject）。
    features = _reversal_features(
        structure_stage="base_building", volume_price_state="unknown"
    )
    evaluation = evaluate_setup(
        SetupType.MA_PULLBACK_CONFIRM,
        features,
        t1_context={"sellable_quantity": 100},
    )
    condition = next(
        c for c in evaluation.conditions if c["name"] == "volume_price_support"
    )
    assert condition["state"] == "unknown"
    assert evaluation.status != "reject"
