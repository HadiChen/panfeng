"""P2-2 acceptance: frozen, real, replayable RSI-divergence sample (TODO 473).

Mirrors the P2-3 / P2-4 frozen-sample pattern: the artifact under
``evidence/p2-2-divergence-real-data/`` is computed from **real persisted daily
bars** (hithink/forward, read-only out of the production DuckDB) and embeds its
input slice, so this suite replays the RSI + RSI-divergence producers offline and
demands field-for-field reproduction (``calculated_at`` is the one permitted
difference).

This closes the "RSI / RSI-divergence has no independent real frozen sample"
half of TODO 473. The relative-strength-divergence half still needs the
``000001.SH`` benchmark series to be persisted first (it is not in
``daily_bars``), and the four-scenario / end-to-end items (492, 494) remain.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from panfeng.indicators.divergence import (
    RSI_DIVERGENCE_ALGORITHM_VERSION,
    rsi_divergence,
)
from panfeng.indicators.rsi import RSI_ALGORITHM_VERSION, rsi

EVIDENCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-2-divergence-real-data"
)


def _samples() -> list[tuple[str, dict]]:
    sums = (EVIDENCE_DIR / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    pinned = {
        line.split()[1]: line.split()[0]
        for line in sums
        if line.strip() and line.split()[1].startswith("p2_2_")
    }
    assert pinned, "the frozen P2-2 manifest must pin at least one sample"
    on_disk = {path.name for path in EVIDENCE_DIR.glob("p2_2_*.json")}
    assert on_disk == set(pinned), f"unpinned or stale samples: {on_disk ^ set(pinned)}"
    samples = []
    for name, digest in sorted(pinned.items()):
        raw = (EVIDENCE_DIR / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest, name
        samples.append((name, json.loads(raw)))
    return samples


def _replay(payload: dict) -> dict[str, Any]:
    frame = pd.DataFrame(payload["input_slice"])
    rsi_series = rsi(frame["close"], period=payload["rsi_period"])
    divergence = rsi_divergence(
        frame["close"],
        rsi_series,
        data_date=payload["data_date"],
        adjustment_mode=payload["adjust"],
    )
    return {
        "rsi14": float(rsi_series.iloc[-1]),
        "rsi_divergence": divergence.to_dict(),
    }


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0])
def test_frozen_p2_2_rsi_divergence_replays_field_for_field(sample):
    name, payload = sample
    replayed = _replay(payload)

    assert replayed["rsi14"] == pytest.approx(payload["rsi14"]), name
    frozen = dict(payload["rsi_divergence"])
    fresh = replayed["rsi_divergence"]
    frozen.pop("calculated_at")
    fresh.pop("calculated_at")
    assert frozen["status"] == fresh["status"], name
    if frozen["status"] == "ok":
        assert frozen["values"] == fresh["values"], name
        assert frozen["input_digest"] == fresh["input_digest"], name
    else:
        assert frozen["error"] == fresh["error"], name


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0])
def test_frozen_p2_2_producer_versions_are_current(sample):
    _, payload = sample
    assert payload["rsi_algorithm_version"] == RSI_ALGORITHM_VERSION
    assert (
        payload["rsi_divergence_algorithm_version"] == RSI_DIVERGENCE_ALGORITHM_VERSION
    )


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0])
def test_frozen_p2_2_divergence_is_a_fact_not_a_verdict(sample):
    # The producer only reports the divergence fact (none/bearish/bullish + the
    # pivots); it never emits a buy/sell action. Action invariants live in the
    # risk-overlay suite (single soft divergence only downgrades, never vetoes).
    _, payload = sample
    values = payload["rsi_divergence"]["values"]
    assert values["divergence"] in {"none", "bearish", "bullish"}
    assert "action" not in values and "verdict" not in values
