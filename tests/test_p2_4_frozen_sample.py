"""P2-4 acceptance: frozen, real, replayable indicator samples.

Mirrors the P2-3 chip frozen-sample pattern: ``evidence/p2-4-indicators-real-data/``
holds bollinger / vcp / anchored-vwap / atr artifacts computed from **real
persisted daily bars** (hithink/forward, read-only out of the production
DuckDB).  Each artifact embeds its input slice, so this suite replays the
producers offline and demands field-for-field reproduction (the
``calculated_at`` stamp is the one permitted difference).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from panfeng.indicators.anchored_vwap import (
    ANCHORED_VWAP_ALGORITHM_VERSION,
    anchored_vwap,
)
from panfeng.indicators.volatility import (
    ATR_ALGORITHM_VERSION,
    ALGORITHM_VERSION as BOLLINGER_ALGORITHM_VERSION,
    atr,
    bollinger,
)
from panfeng.indicators.vcp import (
    VCP_ALGORITHM_VERSION,
    vcp_context,
)

EVIDENCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-4-indicators-real-data"
)


def _samples() -> list[tuple[str, dict]]:
    sums = (EVIDENCE_DIR / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    pinned = {
        line.split()[1]: line.split()[0]
        for line in sums
        if line.strip() and line.split()[1].startswith("p2_4_")
    }
    assert pinned, "the frozen P2-4 manifest must pin at least one sample"
    on_disk = {path.name for path in EVIDENCE_DIR.glob("p2_4_*.json")}
    assert on_disk == set(pinned), f"unpinned or stale samples: {on_disk ^ set(pinned)}"
    samples = []
    for name, digest in sorted(pinned.items()):
        raw = (EVIDENCE_DIR / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest, name
        samples.append((name, json.loads(raw)))
    return samples


def _replay(payload: dict) -> dict[str, Any]:
    frame = pd.DataFrame(payload["input_slice"])
    data_date = payload["data_date"]
    boll = bollinger(frame["close"], data_date=data_date, adjustment_mode="forward")
    vcp = vcp_context(frame, data_date=data_date, adjustment_mode="forward")
    anchored = anchored_vwap(frame, data_date=data_date, adjustment_mode="forward")
    atr_result = atr(
        high=frame["high"],
        low=frame["low"],
        close=frame["close"],
        data_date=data_date,
        adjustment_mode="forward",
    )
    return {
        "bollinger": boll,
        "vcp_context": vcp,
        "anchored_vwap": anchored,
        "atr": atr_result,
    }


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0])
def test_frozen_p2_4_sample_replays_field_for_field(sample):
    name, payload = sample
    replayed = _replay(payload)
    for producer, result in replayed.items():
        frozen = dict(payload[producer])
        fresh = result.to_dict()
        frozen.pop("calculated_at")
        fresh.pop("calculated_at")
        assert frozen["status"] == fresh["status"], (name, producer)
        if frozen["status"] == "ok":
            assert frozen["values"] == fresh["values"], (name, producer)
            assert frozen["input_digest"] == fresh["input_digest"], (name, producer)
        else:
            assert frozen["error"] == fresh["error"], (name, producer)


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0])
def test_frozen_p2_4_sample_producer_versions_are_current(sample):
    _, payload = sample
    assert payload["bollinger"]["algorithm_version"] == BOLLINGER_ALGORITHM_VERSION
    assert payload["vcp_context"]["algorithm_version"] == VCP_ALGORITHM_VERSION
    assert (
        payload["anchored_vwap"]["algorithm_version"] == ANCHORED_VWAP_ALGORITHM_VERSION
    )
    assert payload["atr"]["algorithm_version"] == ATR_ALGORITHM_VERSION


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0])
def test_frozen_p2_4_sample_reports_facts_not_verdicts(sample):
    _, payload = sample
    bollinger_values = payload["bollinger"]["values"]
    # 沿上轨运行不得自动判空：bollinger 只有事实字段，没有顶/判空结论
    assert "top" not in bollinger_values
    assert "verdict" not in bollinger_values
    assert "bandwidth_state" in bollinger_values
    assert "ride_upper_days" in bollinger_values
    # VCP 线索是布尔事实 + 计数，阈值随 provenance 保存
    vcp_values = payload["vcp_context"]["values"]
    assert vcp_values["clues_met"] == sum(
        1
        for key in (
            "ma_convergence",
            "bollinger_squeeze",
            "range_contraction",
            "volume_contraction",
            "breakout_moderate_volume",
        )
        if vcp_values[key]
    )
    # 锚定 VWAP 的锚点身份完整可追溯
    if payload["anchored_vwap"]["status"] == "ok":
        assert payload["anchored_vwap"]["values"]["anchor_kind"] in {
            "breakout",
            "limit_up_start",
            "platform_volume",
            "major_gap",
            "stage_low_reversal",
        }
