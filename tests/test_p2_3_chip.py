"""P2-3 chip distribution + context: production wiring, persistence, and the
core fail-closed contract.

These lock down what batch 9 had left unconnected for chip: the producers
(``panfeng.data.chip_distribution`` + ``panfeng.indicators.chip_context``) were
already computing, but the results were not durably persisted to
``indicator_snapshots``, and the central P2-3 invariant -- chip may never move a
required condition, veto, buy trigger, invalidation, stop, budget, or account
hard action -- was only asserted implicitly.  The tests pin:

- chip distribution builds a dense zone from OHLCV and degrades to ``unknown``
  (with an error, never a fabricated value) on warm-up / missing bars.
- chip context refuses cross-caliber and time-discontinuous comparison, and
  never compares a first run against itself.
- ``chip_levels`` only emits a support/resistance reading when price structure,
  volume and VWAP confirm together; otherwise it is ``unknown`` with no prices.
- chip provenance carries no "main cost" (主力成本) -- only ``algorithmic_estimate``.
- chip columns round-trip through ``indicator_snapshots`` persistence.
- changing chip data (or dropping it to ``unknown``) leaves the setup evaluation
  status, reasons, trigger and invalidation byte-identical; ``chip_support_below``
  is a supporting, non-required, non-veto check.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from panfeng.data.chip_distribution import (
    DENSE_ZONE_LABEL,
    build_chip_distribution,
)
from panfeng.indicators.chip_context import build_chip_context, chip_levels
from panfeng.indicators.protocol import IndicatorStatus
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.strategies.setup_evaluator import SetupType, evaluate_setup


def _ohlcv(n: int = 120, *, seed: int = 3) -> pd.DataFrame:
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
# Producers
# --------------------------------------------------------------------------


def test_chip_distribution_builds_from_ohlcv():
    frame = _ohlcv(120)
    dist = build_chip_distribution(
        frame,
        symbol="000001.SZ",
        source="hithink",
        adjustment_mode="forward",
        data_date="2026-06-01",
    )
    assert dist.status is IndicatorStatus.OK
    assert dist.source == "hithink"
    assert dist.adjustment_mode == "forward"
    assert dist.algorithm_version
    assert dist.input_digest
    # identity is mandatory: missing source / adjustment_mode must be rejected
    with pytest.raises(ValueError):
        build_chip_distribution(
            frame,
            symbol="000001.SZ",
            source="",
            adjustment_mode="forward",
            data_date="2026-06-01",
        )


def test_chip_distribution_unknown_on_short_warmup():
    frame = _ohlcv(5)
    dist = build_chip_distribution(
        frame,
        symbol="000001.SZ",
        source="hithink",
        adjustment_mode="forward",
        data_date="2026-06-01",
    )
    assert dist.status is IndicatorStatus.UNKNOWN
    assert "warm-up" in (dist.error or "")
    # unknown distributions must not carry any value (fail-closed)
    assert dist.bins == ()
    assert dist.total_weight == 0.0


def test_chip_context_rejects_cross_caliber_comparison():
    frame = _ohlcv(120)
    current = build_chip_distribution(
        frame,
        symbol="000001.SZ",
        source="hithink",
        adjustment_mode="forward",
        data_date="2026-06-01",
    )
    # same frame but a different source identity -> the delta is not attributable
    previous = build_chip_distribution(
        frame.iloc[:-1],
        symbol="000001.SZ",
        source="akshare",
        adjustment_mode="forward",
        data_date="2026-05-31",
    )
    with pytest.raises(ValueError, match="same source"):
        build_chip_context(current, previous, latest_close=100.0)


def test_chip_context_rejects_time_discontinuity():
    frame = _ohlcv(120)
    current = build_chip_distribution(
        frame,
        symbol="000001.SZ",
        source="hithink",
        adjustment_mode="forward",
        data_date="2026-06-01",
    )
    # previous observed on/after current -> not a strictly earlier anchor
    previous = build_chip_distribution(
        frame.iloc[:-1],
        symbol="000001.SZ",
        source="hithink",
        adjustment_mode="forward",
        data_date="2026-06-02",
    )
    with pytest.raises(ValueError, match="earlier than current"):
        build_chip_context(current, previous, latest_close=100.0)


def test_chip_context_first_run_is_unknown_not_self_comparison():
    frame = _ohlcv(120)
    current = build_chip_distribution(
        frame,
        symbol="000001.SZ",
        source="hithink",
        adjustment_mode="forward",
        data_date="2026-06-01",
    )
    context = build_chip_context(current, None, latest_close=100.0)
    # no previous -> shift / relative are unknown, not a fabricated "stable"
    assert context.dense_zone_shift == "unknown"
    assert context.previous_data_date is None


def test_chip_levels_require_triple_confirmation():
    frame = _ohlcv(120)
    current = build_chip_distribution(
        frame,
        symbol="000001.SZ",
        source="hithink",
        adjustment_mode="forward",
        data_date="2026-06-01",
    )
    previous = build_chip_distribution(
        frame.iloc[:-1],
        symbol="000001.SZ",
        source="hithink",
        adjustment_mode="forward",
        data_date="2026-05-31",
    )
    context = build_chip_context(current, previous, latest_close=100.0)

    # missing any confirmation -> unknown, no prices emitted
    missing = chip_levels(
        context,
        price_structure_confirmed=True,
        volume_confirmed=False,
        vwap_confirmed=True,
    )
    assert missing.status is IndicatorStatus.UNKNOWN
    assert missing.support is None and missing.resistance is None

    # all three confirm -> a reading, always tagged algorithmic_estimate
    confirmed = chip_levels(
        context,
        price_structure_confirmed=True,
        volume_confirmed=True,
        vwap_confirmed=True,
    )
    assert confirmed.status is IndicatorStatus.OK
    assert confirmed.label == DENSE_ZONE_LABEL
    assert "algorithmic" in confirmed.label


def test_chip_never_carries_main_cost_label():
    # The dense zone is an algorithmic estimate, never a "main cost" (主力成本).
    assert "主力成本" not in DENSE_ZONE_LABEL
    assert "main cost" not in DENSE_ZONE_LABEL.lower()
    assert DENSE_ZONE_LABEL == "algorithmic_estimate"


# --------------------------------------------------------------------------
# Persistence
# --------------------------------------------------------------------------


def _chip_row(thscode: str, trade_date: str) -> dict:
    return {
        "thscode": thscode,
        "trade_date": trade_date,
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
        "structure_stage": "prelaunch_turn",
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
        # --- P2-3 筹码分布 ---
        "chip_status": "ok",
        "chip_source": "hithink",
        "chip_adjustment_mode": "forward",
        "chip_algorithm_version": "1.0.0",
        "chip_input_digest": "sha256:abc",
        "chip_price_low": 90.0,
        "chip_price_high": 110.0,
        "chip_dense_zone_low": 95.0,
        "chip_dense_zone_high": 105.0,
        "chip_dense_zone_share": 0.32,
        "chip_dense_zone_shift": "stable",
        "chip_price_vs_dense_zone": "inside",
        "chip_context_json": json.dumps(
            {
                "chip_distribution": {"status": "ok", "source": "hithink"},
                "chip_context": {"dense_zone_shift": "stable"},
            }
        ),
    }


def test_chip_persists_to_indicator_snapshots_and_round_trips(tmp_path):
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        store.record_indicator_snapshots(
            [_chip_row("000426.SZ", "2026-09-03")],
            computed_at=__import__("datetime").datetime(2026, 9, 3, 15, 30),
        )
        previous = store.read_previous_indicator_snapshot(
            thscode="000426.SZ", before_date="2026-09-04"
        )
        assert previous is not None
        # scalars round-trip
        assert previous["chip_status"] == "ok"
        assert previous["chip_source"] == "hithink"
        assert previous["chip_adjustment_mode"] == "forward"
        assert previous["chip_algorithm_version"] == "1.0.0"
        assert previous["chip_price_low"] == pytest.approx(90.0)
        assert previous["chip_price_high"] == pytest.approx(110.0)
        assert previous["chip_dense_zone_low"] == pytest.approx(95.0)
        assert previous["chip_dense_zone_high"] == pytest.approx(105.0)
        assert previous["chip_dense_zone_share"] == pytest.approx(0.32)
        assert previous["chip_dense_zone_shift"] == "stable"
        assert previous["chip_price_vs_dense_zone"] == "inside"
        # full provenance blob survives as JSON
        blob = json.loads(previous["chip_context_json"])
        assert blob["chip_distribution"]["status"] == "ok"
        assert blob["chip_context"]["dense_zone_shift"] == "stable"


# --------------------------------------------------------------------------
# Core invariant: chip never changes hard actions
# --------------------------------------------------------------------------


def _ma20_reclaim_features(*, with_chip: bool) -> dict:
    features = {
        "close": 10.0,
        "ma20": 9.95,
        "ma60": 105.0,
        "ma20_slope_pct_5d": 0.5,
        "intraday_vwap": 9.9,
        "last_above_intraday_vwap": True,
        "above_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "sector_stage": "pre_launch",
        "volume_price_state": "pullback_volume_ok",
        "invalidation_price": 9.0,
        "trigger_price": 10.0,
    }
    if with_chip:
        features["chip_dense_zone_low"] = 9.5
    return features


def test_chip_support_is_supporting_not_required_or_veto():
    spec = SetupType.MA20_SUPPORT_RECLAIM
    # accessed via the evaluator's spec table through a no-op evaluation route
    evaluation = evaluate_setup(
        spec,
        _ma20_reclaim_features(with_chip=True),
        t1_context={"sellable_quantity": 100},
    )
    chip = next(c for c in evaluation.conditions if c["name"] == "chip_support_below")
    # chip is a supporting, non-required, non-veto check -- it can never drive a
    # hard action on its own.
    assert chip["required"] is False
    assert "chip_support_below" not in evaluation.veto


def _required_conditions(evaluation) -> tuple:
    return tuple(c for c in evaluation.conditions if c["required"])


def test_chip_presence_or_absence_does_not_change_hard_action():
    base = _ma20_reclaim_features(with_chip=False)
    with_chip = _ma20_reclaim_features(with_chip=True)
    t1 = {"sellable_quantity": 100}

    left = evaluate_setup(SetupType.MA20_SUPPORT_RECLAIM, base, t1_context=t1)
    right = evaluate_setup(SetupType.MA20_SUPPORT_RECLAIM, with_chip, t1_context=t1)
    # Only required conditions, veto, trigger, invalidation and the account
    # action are hard.  A non-required supporting chip check may appear/disappear
    # without moving any of those.  (P2-3 验收: 仅改变筹码数据不得改变
    # 必需条件/否决条件/买点触发/失效位/止损线/预算/账户硬动作.)
    assert left.status == right.status
    assert left.reason_codes == right.reason_codes
    assert _required_conditions(left) == _required_conditions(right)
    assert left.trigger_price == right.trigger_price
    assert left.invalidation_price == right.invalidation_price


def test_chip_support_false_does_not_reject():
    # a failed supporting check must not flip a clean setup to reject
    features = _ma20_reclaim_features(with_chip=True)
    features["chip_dense_zone_low"] = 11.0  # close (10.0) below the zone -> False
    evaluation = evaluate_setup(
        SetupType.MA20_SUPPORT_RECLAIM,
        features,
        t1_context={"sellable_quantity": 100},
    )
    assert evaluation.status == "signal"
    assert not any(item.startswith("veto:") for item in evaluation.reason_codes)
