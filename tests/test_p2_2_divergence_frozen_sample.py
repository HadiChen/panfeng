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

TODO 490 / 492 (single soft divergence never changes the hard action) are pinned
by the ``p2_2_rsi_bearish_divergence`` sample: a real isolated bearish RSI
divergence (MACD and relative strength both ``none``) replayed through the real
``apply_risk_overlay`` in both the watch-only and the confirmed-entry scenario.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from panfeng.indicators.divergence import (
    RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM_VERSION,
    RSI_DIVERGENCE_ALGORITHM_VERSION,
    relative_strength_divergence,
    rsi_divergence,
)
from panfeng.indicators.features import relative_strength
from panfeng.indicators.momentum import macd_divergence
from panfeng.indicators.relative_strength_producer import (
    RELATIVE_STRENGTH_ALGORITHM_VERSION,
    relative_strength_indicator,
)
from panfeng.indicators.rsi import RSI_ALGORITHM_VERSION, rsi
from panfeng.risk.overlay import apply_risk_overlay

# Samples that carry all three divergence producers plus the production mapping
# and the real overlay outcome (TODO 490 / 492).
_SCENARIO_KINDS = {"p2_2_rsi_bearish_divergence", "p2_2_divergence_scenario"}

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
    if payload["sample"] == "p2_2_rsi_divergence":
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
    if payload["sample"] == "p2_2_relative_strength_divergence":
        rs_series = relative_strength(
            frame["close"], frame["benchmark_close"], window=payload["rs_window"]
        )
        divergence = relative_strength_divergence(
            frame["close"],
            rs_series,
            data_date=payload["data_date"],
            adjustment_mode=payload["adjustment_mode"],
        )
        indicator = relative_strength_indicator(
            frame["close"],
            frame["benchmark_close"],
            data_date=payload["data_date"],
            adjustment_mode=payload["adjustment_mode"],
        )
        return {
            "relative_strength": float(rs_series.iloc[-1]),
            "relative_strength_indicator": indicator.to_dict(),
            "relative_strength_divergence": divergence.to_dict(),
        }
    if payload["sample"] in _SCENARIO_KINDS:
        # TODO 490/492: a real divergence scenario.  All three producers are
        # replayed so the scenario classification itself is re-derived, not
        # trusted from the frozen metadata.
        rsi_series = rsi(frame["close"], period=payload["rsi_period"])
        rs_series = relative_strength(
            frame["close"], frame["benchmark_close"], window=payload["rs_window"]
        )
        return {
            "rsi14": float(rsi_series.iloc[-1]),
            "relative_strength": float(rs_series.iloc[-1]),
            "rsi_divergence": rsi_divergence(
                frame["close"],
                rsi_series,
                data_date=payload["data_date"],
                adjustment_mode=payload["adjust"],
            ).to_dict(),
            "macd_divergence": macd_divergence(
                frame["close"],
                data_date=payload["data_date"],
                adjustment_mode=payload["adjust"],
            ).to_dict(),
            "relative_strength_divergence": relative_strength_divergence(
                frame["close"],
                rs_series,
                data_date=payload["data_date"],
                adjustment_mode=payload["adjust"],
            ).to_dict(),
        }
    raise AssertionError(f"unknown sample kind: {payload['sample']}")


def _assert_result_matches(name: str, frozen: dict, fresh: dict) -> None:
    frozen = dict(frozen)
    fresh = dict(fresh)
    frozen.pop("calculated_at")
    fresh.pop("calculated_at")
    assert frozen["status"] == fresh["status"], name
    if frozen["status"] == "ok":
        assert frozen["values"] == fresh["values"], name
        assert frozen["input_digest"] == fresh["input_digest"], name
    else:
        assert frozen["error"] == fresh["error"], name


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0])
def test_frozen_p2_2_sample_replays_field_for_field(sample):
    name, payload = sample
    replayed = _replay(payload)

    if payload["sample"] == "p2_2_rsi_divergence":
        assert replayed["rsi14"] == pytest.approx(payload["rsi14"]), name
        _assert_result_matches(
            name, payload["rsi_divergence"], replayed["rsi_divergence"]
        )
    elif payload["sample"] in _SCENARIO_KINDS:
        assert replayed["rsi14"] == pytest.approx(payload["rsi14"]), name
        assert replayed["relative_strength"] == pytest.approx(
            payload["relative_strength"]
        ), name
        for key in (
            "rsi_divergence",
            "macd_divergence",
            "relative_strength_divergence",
        ):
            _assert_result_matches(name, payload[key], replayed[key])
    else:
        assert replayed["relative_strength"] == pytest.approx(
            payload["relative_strength"]
        ), name
        _assert_result_matches(
            name,
            payload["relative_strength_indicator"],
            replayed["relative_strength_indicator"],
        )
        _assert_result_matches(
            name,
            payload["relative_strength_divergence"],
            replayed["relative_strength_divergence"],
        )


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0])
def test_frozen_p2_2_producer_versions_are_current(sample):
    _, payload = sample
    if payload["sample"] == "p2_2_rsi_divergence":
        assert payload["rsi_algorithm_version"] == RSI_ALGORITHM_VERSION
        assert (
            payload["rsi_divergence_algorithm_version"]
            == RSI_DIVERGENCE_ALGORITHM_VERSION
        )
    elif payload["sample"] in _SCENARIO_KINDS:
        assert payload["rsi_algorithm_version"] == RSI_ALGORITHM_VERSION
        assert (
            payload["rsi_divergence_algorithm_version"]
            == RSI_DIVERGENCE_ALGORITHM_VERSION
        )
        assert (
            payload["relative_strength_algorithm_version"]
            == RELATIVE_STRENGTH_ALGORITHM_VERSION
        )
        assert (
            payload["relative_strength_divergence_algorithm_version"]
            == RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM_VERSION
        )
    else:
        assert (
            payload["relative_strength_algorithm_version"]
            == RELATIVE_STRENGTH_ALGORITHM_VERSION
        )
        assert (
            payload["relative_strength_divergence_algorithm_version"]
            == RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM_VERSION
        )


@pytest.mark.parametrize("sample", _samples(), ids=lambda item: item[0])
def test_frozen_p2_2_divergence_is_a_fact_not_a_verdict(sample):
    # The producers only report the divergence fact (none/bearish/bullish + the
    # pivots); they never emit a buy/sell action. Action invariants live in the
    # risk-overlay suite (single soft divergence only downgrades, never vetoes).
    _, payload = sample
    key = (
        "rsi_divergence"
        if payload["sample"] != "p2_2_relative_strength_divergence"
        else "relative_strength_divergence"
    )
    values = payload[key]["values"]
    assert values["divergence"] in {"none", "bearish", "bullish"}
    assert "action" not in values and "verdict" not in values


def _scenario_samples() -> list[tuple[str, dict]]:
    """Every frozen divergence-scenario sample, keyed by its artifact name."""

    found = [
        (name, payload)
        for name, payload in _samples()
        if payload["sample"] in _SCENARIO_KINDS
    ]
    assert found, "at least one divergence scenario sample must be frozen"
    return found


def _scenario_ids() -> list[str]:
    return [name for name, _ in _scenario_samples()]


@pytest.mark.parametrize("sample", _scenario_samples(), ids=lambda item: item[0])
def test_frozen_scenario_kinds_are_reproduced(sample):
    # Every scenario sample must replay to the very kinds it claims. The
    # classification is re-derived from the real slice, never trusted.
    name, payload = sample
    replayed = _replay(payload)
    kinds = {
        "macd": replayed["macd_divergence"]["values"]["divergence"],
        "rsi": replayed["rsi_divergence"]["values"]["divergence"],
        "relative_strength": replayed["relative_strength_divergence"]["values"][
            "divergence"
        ],
    }
    assert payload["divergence_kinds"] == kinds, name
    assert all(kind != "unknown" for kind in kinds.values()), name
    assert any(kind == "bearish" for kind in kinds.values()), name


def test_all_four_todo_492_scenarios_are_frozen():
    # TODO 492: only-RSI (the 490 sample), only-relative-strength, only-MACD and
    # the combination, each on its own real occurrence.
    scenarios = set()
    for _, payload in _scenario_samples():
        kinds = payload["divergence_kinds"]
        bearish = {name for name, kind in kinds.items() if kind == "bearish"}
        if len(bearish) >= 2:
            scenarios.add("combination")
        elif len(bearish) == 1:
            (only,) = bearish
            scenarios.add(f"only_{only}")
    assert scenarios == {
        "only_rsi",
        "only_relative_strength",
        "only_macd",
        "combination",
    }, scenarios


@pytest.mark.parametrize("name", _scenario_ids())
@pytest.mark.parametrize("scenario", ["watch_only", "confirmed_entry_no_position"])
def test_frozen_scenario_overlay_only_downgrades_never_vetoes(name, scenario):
    # TODO 490/492: the real overlay applied to the real mapped fields must
    # downgrade (attach a warning) and must never (a) veto, (b) create an action
    # where none existed, or (c) destroy an existing entry action — whichever
    # producer raised the divergence. A fresh overlay run must reproduce it.
    payload = dict(_scenario_samples())[name]
    frozen = payload["overlay_cases"][scenario]
    assessment = apply_risk_overlay(frozen["candidate"])

    assert str(assessment.status) == frozen["status"] == "downgrade"
    assert str(assessment.overlay) == frozen["overlay"] == "divergence_warning"
    assert (
        list(assessment.reason_codes)
        == frozen["reason_codes"]
        == ["bearish_divergence"]
    )
    assert list(assessment.evidence_families) == ["momentum"]
    assert assessment.hard_veto is False
    assert str(assessment.action_after) == frozen["action_after"]

    if scenario == "watch_only":
        # No action existed and none may be created.
        assert frozen["action_before"] == "no_action"
        assert frozen["action_after"] == "no_action"
    else:
        # A confirmed entry survives a single soft divergence untouched.
        assert frozen["action_before"] == "open"
        assert frozen["action_after"] == "open"
