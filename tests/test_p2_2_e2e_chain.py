"""P2-2 / TODO 494: one real decision traced end to end.

The artifact under ``evidence/p2-2-e2e-chain/`` records a decision the production
chain actually produced (000426.SZ on 2026-10-16, close session) with every
stage's artifact path, content digest, source time and computation time:

raw response -> standardized bars -> RSI / relative strength -> divergence
evidence -> risk overlay -> final decision.

This suite replays the derived stages offline from the embedded input slice and
proves the recorded decision is consistent with them: the divergence evidence
reproduces, the real overlay reproduces the production overlay exactly, the
overlay never vetoes or changes the action, and the final decision agrees with
the overlay outcome. It also pins the point-in-time guard on the real times.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from panfeng.indicators.divergence import (
    relative_strength_divergence,
    rsi_divergence,
)
from panfeng.indicators.features import relative_strength
from panfeng.indicators.momentum import macd_divergence
from panfeng.indicators.rsi import rsi
from panfeng.risk.overlay import apply_risk_overlay

EVIDENCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-2-e2e-chain"
)


def _artifact() -> dict:
    sums = (EVIDENCE_DIR / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    pinned = {line.split()[1]: line.split()[0] for line in sums if line.strip()}
    on_disk = {path.name for path in EVIDENCE_DIR.glob("p2_2_*.json")}
    assert on_disk == set(pinned), f"unpinned or stale: {on_disk ^ set(pinned)}"
    assert len(pinned) == 1, "exactly one end-to-end chain must be traced"
    name = next(iter(sorted(pinned)))
    raw = (EVIDENCE_DIR / name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == pinned[name]
    return json.loads(raw)


ARTIFACT = _artifact()
STAGES = ARTIFACT["stages"]


def _replay() -> dict:
    frame = pd.DataFrame(ARTIFACT["input_slice"])
    close = frame["close"]
    bench = frame["benchmark_close"].astype(float)
    rsi_series = rsi(close, period=14)
    rs_series = relative_strength(close, bench, window=ARTIFACT["rs_window"])
    return {
        "rsi14": float(rsi_series.iloc[-1]),
        "relative_strength": float(rs_series.iloc[-1]),
        "rsi_divergence": rsi_divergence(
            close,
            rsi_series,
            data_date=ARTIFACT["trade_date"],
            adjustment_mode="forward",
        ),
        "macd_divergence": macd_divergence(
            close, data_date=ARTIFACT["trade_date"], adjustment_mode="forward"
        ),
        "relative_strength_divergence": relative_strength_divergence(
            close,
            rs_series,
            data_date=ARTIFACT["trade_date"],
            adjustment_mode="forward",
        ),
    }


def test_raw_response_stage_carries_path_digest_and_source_times():
    raw = STAGES["raw_response"]
    assert raw["raw_path"], "the raw response path must be recorded"
    assert raw["raw_path_exists"] is True
    # The digest recorded by provenance must equal the file's own digest.
    recorded = raw["provenance_raw_content_hash"].split(":")[-1]
    assert raw["raw_path_sha256"] == recorded
    assert raw["fact_raw_content_hash"].startswith("sha256:")
    # Source times: the fact was requested, checked and stamped before use.
    assert raw["fact_requested_at"] <= raw["fact_checked_at"]
    assert raw["fact_checked_at"] == raw["fact_as_of"]
    assert raw["source"] == "hithink"
    assert raw["effective_adjust"] == "forward"


def test_standardized_bars_stage_records_source_and_time():
    bars = STAGES["standardized_bars"]
    assert bars["window_size"] == len(ARTIFACT["input_slice"])
    assert bars["data_date"] == ARTIFACT["trade_date"]
    assert bars["source"] == "hithink" and bars["adjust"] == "forward"
    assert bars["fact_checked_at"] and bars["fact_as_of"]
    assert bars["rows_available"] >= bars["window_size"]


def test_rsi_and_relative_strength_replay_field_for_field():
    replayed = _replay()
    stage = STAGES["rsi_relative_strength"]
    assert replayed["rsi14"] == pytest.approx(stage["rsi14"])
    assert replayed["relative_strength"] == pytest.approx(stage["relative_strength"])
    # A persisted snapshot is recorded with its own computation time.
    assert stage["snapshot_computed_at"], "the snapshot computation time is required"


def test_divergence_evidence_replays_and_matches_the_persisted_snapshot():
    replayed = _replay()
    evidence = STAGES["divergence_evidence"]
    kinds = {
        "macd": replayed["macd_divergence"].values["divergence"],
        "rsi": replayed["rsi_divergence"].values["divergence"],
        "relative_strength": replayed["relative_strength_divergence"].values[
            "divergence"
        ],
    }
    assert kinds == evidence["divergence_kinds"]
    # The production snapshot must agree on the divergence kind even though it
    # was computed at a different moment (values drift, verdicts must not).
    assert kinds == evidence["snapshot_kinds"]


def test_risk_overlay_reproduces_the_production_overlay_exactly():
    overlay = STAGES["risk_overlay"]
    fresh = apply_risk_overlay(overlay["candidate_fields"])
    assert str(fresh.status) == overlay["recomputed"]["status"]
    assert str(fresh.overlay) == overlay["recomputed"]["overlay"]
    assert list(fresh.reason_codes) == overlay["recomputed"]["reason_codes"]
    assert list(fresh.evidence_families) == overlay["recomputed"]["evidence_families"]
    assert fresh.hard_veto == overlay["recomputed"]["hard_veto"]
    assert str(fresh.action_before) == overlay["recomputed"]["action_before"]
    assert str(fresh.action_after) == overlay["recomputed"]["action_after"]
    # The replay must equal what production recorded at decision time. The
    # recorded block additionally carries the production ``generated_at`` stamp,
    # which is a time of the original run rather than a replayable output.
    recorded = {
        key: value
        for key, value in overlay["recorded"].items()
        if key != "generated_at"
    }
    assert overlay["recomputed"] == recorded


def test_overlay_never_vetoes_and_never_changes_the_action():
    overlay = STAGES["risk_overlay"]
    assert overlay["recorded"]["hard_veto"] is False
    assert overlay["recorded"]["action_before"] == overlay["recorded"]["action_after"]


def test_final_decision_agrees_with_the_overlay():
    decision = STAGES["final_decision"]
    overlay = STAGES["risk_overlay"]
    assert decision["resolved_action_type"] == overlay["recorded"]["action_after"]
    assert decision["resolved_classification"] == "watch_only"
    assert decision["candidate_reason_codes"] == overlay["recorded"]["reason_codes"]
    # The decision artifact itself is digest-pinned.
    assert decision["report_sha256"] == decision["report_sha256_on_disk"]
    assert decision["report_sha256"].startswith(
        ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "a", "b", "c", "d", "e", "f")
    )
    assert decision["input_manifest_hash"].startswith("sha256:")


def test_point_in_time_guard_holds_on_the_real_times():
    # The evidence was checked at or before the decision was generated; a
    # decision may never rest on data timestamped after itself.
    checked = STAGES["standardized_bars"]["fact_checked_at"]
    generated = STAGES["final_decision"]["generated_at"]
    assert checked <= generated, f"{checked} > {generated}"
    overlay_generated = STAGES["risk_overlay"]["recorded"]["generated_at"]
    assert overlay_generated == generated
