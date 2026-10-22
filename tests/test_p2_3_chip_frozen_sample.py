"""P2-3 acceptance: a frozen, real, replayable chip sample end to end.

The evidence directory ``docs/v2/implementation-plan/end-to-end/evidence/
p2-3-chip-real-sample/`` holds chip artifacts computed by ``replay_chip.py``
from **real persisted daily bars** (hithink/forward, read-only out of the
production DuckDB).  Each artifact embeds its input OHLCV slice, so this test
replays the whole chain offline -- no network, no production database, no
synthetic fixture:

    raw frozen bytes (SHA-256 pinned)
      -> chip distribution + same-caliber context comparison
      -> production ``_chip_fields`` flattening
      -> indicator_snapshots persistence (migration 011 columns)
      -> setup evaluation with the real chip values
      -> hard-action invariance when chip is dropped to unknown

A frozen sample is only evidence if replaying it reproduces it: re-running the
producers over the embedded slice must match the frozen numbers field for field
(the ``calculated_at`` stamp is the one permitted difference), and every file
must still match its pinned SHA-256.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from panfeng.automation.signal_input import _chip_fields
from panfeng.data.chip_distribution import (
    ChipDistribution,
    build_chip_distribution,
)
from panfeng.indicators.chip_context import ChipContext, build_chip_context
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.strategies.setup_evaluator import SetupType, evaluate_setup

EVIDENCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-3-chip-real-sample"
)


def _samples() -> list[tuple[Path, dict[str, Any]]]:
    sums = (EVIDENCE_DIR / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    pinned = {
        line.split()[1]: line.split()[0]
        for line in sums
        if line.strip() and line.split()[1].startswith("chip_")
    }
    assert pinned, "the frozen chip sample manifest must pin at least one file"
    # 目录与清单互检：未被 manifest 固化的 chip_*.json 不能静默逃过重放测试。
    on_disk = {path.name for path in EVIDENCE_DIR.glob("chip_*.json")}
    assert on_disk == set(pinned), f"unpinned or stale samples: {on_disk ^ set(pinned)}"
    samples = []
    for name, digest in sorted(pinned.items()):
        raw = (EVIDENCE_DIR / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest, name
        samples.append((EVIDENCE_DIR / name, json.loads(raw)))
    return samples


def _replay(payload: dict[str, Any]) -> tuple[ChipDistribution, ChipContext | None]:
    frame = pd.DataFrame(payload["input_slice"])
    current = build_chip_distribution(
        frame,
        symbol=payload["symbol"],
        source=payload["source"],
        adjustment_mode=payload["adjustment_mode"],
        data_date=payload["data_date"],
    )
    context = None
    if payload["chip_context"] is not None:
        previous = build_chip_distribution(
            frame.iloc[:-1],
            symbol=payload["symbol"],
            source=payload["source"],
            adjustment_mode=payload["adjustment_mode"],
            data_date=payload["input_slice"][-2]["trade_date"],
        )
        context = build_chip_context(
            current,
            previous,
            latest_close=float(frame["close"].iloc[-1]),
        )
    return current, context


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0].name)
def test_frozen_real_sample_replays_byte_identically(sample):
    path, payload = sample
    current, context = _replay(payload)

    # The frozen numbers reproduce exactly (minus the wall-clock stamp).
    frozen = dict(payload["chip_distribution"])
    replayed = current.to_dict()
    frozen.pop("calculated_at")
    replayed.pop("calculated_at")
    assert replayed == frozen
    # 生产者身份冻结：样本生成时的算法版本必须就是当前代码的版本，
    # 否则这份"冻结样本"验证的已经不是现在的生产者。
    from panfeng.data.chip_distribution import CHIP_ALGORITHM_VERSION

    assert frozen["algorithm_version"] == CHIP_ALGORITHM_VERSION

    if payload["chip_context"] is not None:
        assert context is not None
        assert context.to_dict() == payload["chip_context"]

    # The production-chain flattening matches the frozen dense zone too.
    fields, provenance = _chip_fields(
        pd.DataFrame(payload["input_slice"]),
        code=payload["symbol"],
        data_date=payload["data_date"],
        adjust=payload["adjustment_mode"],
        source=payload["source"],
        latest_close=float(payload["input_slice"][-1]["close"]),
    )
    if current.dense_zones:
        assert fields["chip_dense_zone_low"] == pytest.approx(
            payload["chip_distribution"]["dense_zones"][0]["price_low"]
        )
        assert fields["chip_status"] == "ok"
    else:
        assert fields["chip_status"] == "unknown"
    assert isinstance(provenance, dict)
    chip_provenance = provenance["chip_distribution"]
    assert isinstance(chip_provenance, dict)
    assert chip_provenance["input_digest"] == frozen["input_digest"]


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0].name)
def test_frozen_sample_persists_and_round_trips(tmp_path, sample):
    _, payload = sample
    fields, _ = _chip_fields(
        pd.DataFrame(payload["input_slice"]),
        code=payload["symbol"],
        data_date=payload["data_date"],
        adjust=payload["adjustment_mode"],
        source=payload["source"],
        latest_close=float(payload["input_slice"][-1]["close"]),
    )
    row = {
        "thscode": payload["symbol"],
        "trade_date": payload["data_date"],
        "algorithm_version": "1.0.0",
        "session": "close",
        "close": float(payload["input_slice"][-1]["close"]),
        "ma5": None,
        "ma10": None,
        "ma20": None,
        "ma60": None,
        "ma5_slope_pct_5d": None,
        "ma20_slope_pct_5d": None,
        "ma60_slope_pct_5d": None,
        "ma5_slope_state": "unknown",
        "ma20_slope_state": "unknown",
        "ma60_slope_state": "unknown",
        "ma5_ma20_cross": None,
        "ma20_ma60_cross": None,
        "ma_convergence_score": None,
        "distance_ma5_pct": None,
        "distance_ma20_pct": None,
        "distance_ma60_pct": None,
        "structure_stage": "base_building",
        "structure_transition": "stage_candidate",
        "structure_rule": "base_building",
        "acceleration_risk": "none",
        "macd_dif": None,
        "macd_dea": None,
        "macd_histogram": None,
        "macd_cross": None,
        "macd_above_zero_axis": None,
        "macd_histogram_state": None,
        "rsi6": None,
        "rsi14": None,
        "rsi_state": None,
        "relative_strength": None,
        "macd_divergence_kind": None,
        "rsi_divergence_kind": None,
        "relative_strength_divergence_kind": None,
        "extended_indicators_json": None,
        **fields,
    }
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        store.record_indicator_snapshots(
            [row], computed_at=datetime(2026, 10, 13, 15, 30)
        )
        previous = store.read_previous_indicator_snapshot(
            thscode=payload["symbol"], before_date="2099-01-01"
        )
    assert previous is not None
    assert previous["chip_status"] == fields["chip_status"]
    assert previous["chip_source"] == payload["source"]
    assert previous["chip_input_digest"] == fields["chip_input_digest"]
    if "chip_dense_zone_low" in fields:
        assert previous["chip_dense_zone_low"] == pytest.approx(
            fields["chip_dense_zone_low"]
        )
    blob = json.loads(previous["chip_context_json"])
    assert blob["chip_distribution"]["input_digest"] == fields["chip_input_digest"]
    # chip_context_json 必须与冻结样本逐字段一致（calculated_at 除外）——
    # 摊平结构漂移不能逃过冻结样本验收。provenance 是 to_dict 的子集，
    # 按存储键逐一比对冻结值。
    frozen_distribution = {
        k: v for k, v in payload["chip_distribution"].items() if k != "calculated_at"
    }
    stored_distribution = {
        k: v for k, v in blob["chip_distribution"].items() if k != "calculated_at"
    }
    for key, value in stored_distribution.items():
        if key == "dense_zone_count":
            # provenance 存的是计数，冻结 to_dict 存的是列表 —— 同一事实。
            assert value == len(frozen_distribution["dense_zones"]), key
            continue
        assert value == frozen_distribution[key], key
    if payload["chip_context"] is not None:
        # 生产链在 context 上额外加 status 字段，剔除后与冻结值逐字段一致。
        stored_context = {
            k: v for k, v in blob["chip_context"].items() if k != "status"
        }
        assert stored_context == payload["chip_context"]


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0].name)
def test_real_chip_values_never_change_hard_actions(sample):
    _, payload = sample
    frame = pd.DataFrame(payload["input_slice"])
    fields, _ = _chip_fields(
        frame,
        code=payload["symbol"],
        data_date=payload["data_date"],
        adjust=payload["adjustment_mode"],
        source=payload["source"],
        latest_close=float(frame["close"].iloc[-1]),
    )
    base = {
        "close": 10.0,
        "ma5": 9.9,
        "ma20": 9.95,
        "ma60": 10.5,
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
    with_chip = {**base, **{k: v for k, v in fields.items() if not isinstance(v, dict)}}
    t1 = {"sellable_quantity": 100}
    left = evaluate_setup(SetupType.MA20_SUPPORT_RECLAIM, base, t1_context=t1)
    right = evaluate_setup(SetupType.MA20_SUPPORT_RECLAIM, with_chip, t1_context=t1)
    assert left.status == right.status
    assert left.reason_codes == right.reason_codes
    assert left.trigger_price == right.trigger_price
    assert left.invalidation_price == right.invalidation_price
    # 同口径比较身份随真实数据一起冻结：换口径的比较在 chip_context 被拒。
    assert fields["chip_adjustment_mode"] == payload["adjustment_mode"]


def test_frozen_artifacts_never_claim_main_cost():
    for path in EVIDENCE_DIR.glob("chip_*.json"):
        text = path.read_text(encoding="utf-8")
        assert "主力成本" not in text
        assert "main cost" not in text.lower()
        payload = json.loads(text)
        for zone in payload["chip_distribution"]["dense_zones"]:
            assert zone["label"] == "algorithmic_estimate"
