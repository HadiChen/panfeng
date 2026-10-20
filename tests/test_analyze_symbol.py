"""On-demand single-symbol analysis guards (tools/analyze_symbol.py).

The tool is a research-only bypass channel for symbols outside the trading
watchlist. These tests pin its contract: factual gating, independent-recompute
feature rows, not_applicable sector semantics (never retreat), artifact
structure, and the hard boundary that it never writes the database.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from tools.analyze_symbol import (
    analysis_frame,
    analyze_symbol,
    bar_freshness,
    build_daily_gate,
    build_feature_row,
    compute_features,
    market_regime_snapshot,
    probe_to_gate,
    GATE_CONSUMED_FIELDS,
    render_markdown,
    run_intraday_probe,
    sector_stage_snapshot,
    write_artifacts,
)
from panfeng.data.source_status import observation_issue
from panfeng.strategies.rules import _gate_allowed, scan_symbol

TRADE_DATE = dt.date(2026, 10, 16)
THSCODE = "600001.SH"  # normalize_code("600001") resolves to .SH (6-prefix)


def _synthetic_bars(rows: int = 30) -> pd.DataFrame:
    """Deterministic daily bars; no NaN, enough depth for ma20/rsi14."""

    dates = [dt.date(2026, 9, 1) + dt.timedelta(days=i) for i in range(rows)]
    closes = [10.0 + math.sin(i / 3.0) * 0.4 + i * 0.02 for i in range(rows)]
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [c - 0.05 for c in closes],
            "high": [c + 0.15 for c in closes],
            "low": [c - 0.2 for c in closes],
            "close": closes,
            "volume": [1_000_000 + i * 7_331 for i in range(rows)],
            "turnover": [closes[i] * (1_000_000 + i * 7_331) for i in range(rows)],
            "source": ["hithink"] * rows,
            "adjust": ["forward"] * rows,
            "ingested_at": [dt.datetime(2026, 10, 17, 9, 0)] * rows,
        }
    )
    return frame


def _write_db(
    path: Path,
    *,
    daily_rows: list[tuple] | None = None,
    index_rows: list[tuple] | None = None,
) -> None:
    con = duckdb.connect(str(path))
    try:
        con.execute(
            "CREATE TABLE daily_bars (thscode VARCHAR, trade_date DATE, open DOUBLE, "
            "high DOUBLE, low DOUBLE, close DOUBLE, volume BIGINT, turnover DOUBLE, "
            "source VARCHAR, adjust VARCHAR, timestamp BIGINT, ingested_at TIMESTAMP)"
        )
        con.execute(
            "CREATE TABLE index_daily_bars (thscode VARCHAR, trade_date DATE, "
            "open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, volume BIGINT, "
            "turnover DOUBLE, source VARCHAR, adjust VARCHAR, timestamp BIGINT, "
            "ingested_at TIMESTAMP)"
        )
        con.execute(
            "CREATE TABLE universe_snapshots (as_of_date DATE, manifest_digest VARCHAR, "
            "manifest_json VARCHAR, created_at TIMESTAMP)"
        )
        if daily_rows:
            con.executemany(
                "INSERT INTO daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                daily_rows,
            )
        if index_rows:
            con.executemany(
                "INSERT INTO index_daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                index_rows,
            )
    finally:
        con.close()


def _daily_row(day: dt.date, close: float, *, ingested_at: dt.datetime) -> tuple:
    return (
        THSCODE,
        day,
        close - 0.05,
        close + 0.15,
        close - 0.2,
        close,
        1_000_000,
        close * 1_000_000,
        "hithink",
        "forward",
        0,
        ingested_at,
    )


def _index_row(day: dt.date, close: float) -> tuple:
    return (
        "000001.SH",
        day,
        close - 0.5,
        close + 0.5,
        close - 0.8,
        close,
        100_000_000,
        close * 100_000_000,
        "hithink",
        "forward",
        0,
        dt.datetime(2026, 10, 17, 9, 0),
    )


# ---------------------------------------------------------------------------
# bar freshness (close-window honesty: ingested_at >= 15:05 is a final bar)
# ---------------------------------------------------------------------------


def test_bar_freshness_marks_final_only_after_close_window():
    bars = _synthetic_bars()
    bars.loc[bars.index[-1], "trade_date"] = TRADE_DATE
    bars.loc[bars.index[-1], "ingested_at"] = dt.datetime(2026, 10, 16, 15, 5, 0)

    freshness = bar_freshness(bars, TRADE_DATE)

    assert freshness["status"] == "final"
    assert freshness["trade_date"] == "2026-10-16"


def test_bar_freshness_marks_intraday_partial_before_close_window():
    bars = _synthetic_bars()
    bars.loc[bars.index[-1], "trade_date"] = TRADE_DATE
    bars.loc[bars.index[-1], "ingested_at"] = dt.datetime(2026, 10, 16, 15, 4, 59)

    freshness = bar_freshness(bars, TRADE_DATE)

    assert freshness["status"] == "intraday_partial"
    assert freshness["ingested_at"] == "2026-10-16T15:04:59"


def test_bar_freshness_marks_missing_when_today_row_absent():
    bars = _synthetic_bars()  # last synthetic day is not TRADE_DATE
    freshness = bar_freshness(bars, TRADE_DATE)
    assert freshness["status"] == "missing_today"


def test_analysis_frame_drops_partial_today_row():
    bars = _synthetic_bars()
    bars.loc[bars.index[-1], "trade_date"] = TRADE_DATE
    bars.loc[bars.index[-1], "ingested_at"] = dt.datetime(2026, 10, 16, 12, 30)

    freshness = bar_freshness(bars, TRADE_DATE)
    frame = analysis_frame(bars, freshness)

    assert len(frame) == len(bars) - 1
    assert str(frame["trade_date"].iloc[-1]) != "2026-10-16"


# ---------------------------------------------------------------------------
# feature row: values must equal an independent reference implementation
# ---------------------------------------------------------------------------


def test_feature_row_matches_independent_reference():
    bars = _synthetic_bars()
    features = compute_features(bars)
    row = build_feature_row(
        features,
        code=THSCODE,
        name="测试股",
        market_regime="weak",
        sector_stage="not_applicable",
        source="hithink",
    )

    closes = [float(v) for v in bars["close"]]
    highs = [float(v) for v in bars["high"]]
    lows = [float(v) for v in bars["low"]]
    volumes = [float(v) for v in bars["volume"]]
    ma5 = sum(closes[-5:]) / 5.0
    ma20 = sum(closes[-20:]) / 20.0
    ma60 = sum(closes[-60:]) / 60.0 if len(closes) >= 60 else None

    def wilder_rsi(values: list[float], period: int) -> float:
        gains, losses = [], []
        for prev, cur in zip(values, values[1:]):
            gains.append(max(cur - prev, 0.0))
            losses.append(max(prev - cur, 0.0))
        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period
        for g, loss in zip(gains[period:], losses[period:]):
            avg_gain = (avg_gain * (period - 1) + g) / period
            avg_loss = (avg_loss * (period - 1) + loss) / period
        if avg_loss == 0:
            return 100.0 if avg_gain > 0 else 50.0
        return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)

    assert row["close"] == pytest.approx(closes[-1])
    assert row["ma5"] == pytest.approx(ma5)
    assert row["ma20"] == pytest.approx(ma20)
    if ma60 is not None:
        assert row["ma60"] == pytest.approx(ma60)
    assert row["rsi14"] == pytest.approx(wilder_rsi(closes, 14))
    assert row["rsi6"] == pytest.approx(wilder_rsi(closes, 6))
    assert row["volume_ratio_5"] == pytest.approx(
        volumes[-1] / (sum(volumes[-5:]) / 5.0)
    )
    assert row["volume_5_vs_prev5_ratio"] == pytest.approx(
        (sum(volumes[-5:]) / 5.0) / (sum(volumes[-10:-5]) / 5.0)
    )
    assert row["distance_ma5_pct"] == pytest.approx((closes[-1] / ma5 - 1.0) * 100.0)
    assert row["distance_ma20_pct"] == pytest.approx((closes[-1] / ma20 - 1.0) * 100.0)
    assert row["high_20"] == pytest.approx(max(highs[-20:]))
    assert row["low_20"] == pytest.approx(min(lows[-20:]))
    assert row["prior_high_20"] == pytest.approx(max(highs[-21:-1]))
    assert row["market_regime"] == "weak"
    assert row["sector_stage"] == "not_applicable"
    assert row["source"] == "hithink"


def test_feature_row_needs_a_date_string_for_scan_symbol():
    bars = _synthetic_bars()
    row = build_feature_row(
        compute_features(bars),
        code=THSCODE,
        name="测试股",
        market_regime="weak",
        sector_stage="not_applicable",
        source="hithink",
    )
    candidate = scan_symbol(row, daily_gate=None, intraday_gate=None)
    assert "invalid_trade_date" not in candidate.reason_codes


# ---------------------------------------------------------------------------
# daily gate: facts only, and the timestamp ordering trap from the prototype
# ---------------------------------------------------------------------------


def test_daily_gate_passes_when_facts_present():
    now = dt.datetime(2026, 10, 16, 16, 0, tzinfo=dt.timezone.utc)
    gate = build_daily_gate(source="hithink", trade_date="2026-10-16", checked_at=now)

    assert gate.status == "available"
    assert gate.allowed is True
    for observation in gate.observations:
        assert observation_issue(observation) is None
    assert _gate_allowed(
        gate,
        required_sources=frozenset({"hithink"}),
        expected_data_date="2026-10-16",
    )


def test_daily_gate_blocks_on_data_date_mismatch():
    now = dt.datetime(2026, 10, 16, 16, 0, tzinfo=dt.timezone.utc)
    gate = build_daily_gate(source="hithink", trade_date="2026-10-16", checked_at=now)

    assert not _gate_allowed(
        gate,
        required_sources=frozenset({"hithink"}),
        expected_data_date="2026-10-15",
    )


# ---------------------------------------------------------------------------
# sector layer: not_applicable is not retreat, and rules refuse to judge
# ---------------------------------------------------------------------------


def test_sector_layer_reports_not_applicable():
    snapshot = sector_stage_snapshot()
    assert snapshot["stage"] == "not_applicable"
    assert snapshot["reason"]


def test_rules_refuse_to_judge_without_sector_identity():
    """Records reality: rules need a sector stage; absence is invalid_state."""

    bars = _synthetic_bars()
    row = build_feature_row(
        compute_features(bars),
        code=THSCODE,
        name="测试股",
        market_regime="weak",
        sector_stage="not_applicable",
        source="hithink",
    )
    row["trade_date"] = "2026-10-16"
    now = dt.datetime(2026, 10, 16, 16, 0, tzinfo=dt.timezone.utc)
    gate = build_daily_gate(source="hithink", trade_date="2026-10-16", checked_at=now)

    candidate = scan_symbol(row, daily_gate=gate, intraday_gate=None)

    assert candidate.classification == "reject"
    assert "invalid_state" in candidate.reason_codes


# ---------------------------------------------------------------------------
# intraday probe gate mapping
# ---------------------------------------------------------------------------


def _probe_artifact(validation: dict) -> dict:
    return {"validation": validation, "thscode": THSCODE, "trade_date": "20261016"}


def test_probe_to_gate_available_passes_cross_validation():
    artifact = _probe_artifact(
        {
            "status": "available",
            "allowed_for_signal": True,
            "usable_sources": 2,
            "last_diff_pct": 0.01,
            "high_diff_pct": 0.05,
            "low_diff_pct": 0.04,
        }
    )
    gate = probe_to_gate(artifact, trade_date="2026-10-16")

    assert gate is not None
    assert gate.status == "available"
    assert _gate_allowed(
        gate,
        required_sources=frozenset({"tencent", "akshare"}),
        expected_data_date="2026-10-16",
    )


@pytest.mark.parametrize(
    "validation",
    [
        {"status": "conflict", "allowed_for_signal": False, "usable_sources": 2},
        {"status": "single_source", "allowed_for_signal": False, "usable_sources": 1},
        {"status": "unavailable", "allowed_for_signal": False, "usable_sources": 0},
        {"status": "stale", "allowed_for_signal": False, "usable_sources": 2},
    ],
)
def test_probe_to_gate_blocks_non_available_validation(validation: dict):
    artifact = _probe_artifact(validation)
    gate = probe_to_gate(artifact, trade_date="2026-10-16")

    assert gate is not None
    assert not _gate_allowed(
        gate,
        required_sources=frozenset({"tencent", "akshare"}),
        expected_data_date="2026-10-16",
    )


def test_probe_failure_degrades_to_unavailable(monkeypatch):
    def _boom(*_args, **_kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr("tools.analyze_symbol.fetch_tencent", _boom)
    monkeypatch.setattr("tools.analyze_symbol.fetch_akshare", _boom)

    artifact = run_intraday_probe("600001", "20261016")

    assert artifact["validation"]["status"] == "unavailable"
    assert artifact["validation"]["allowed_for_signal"] is False


# ---------------------------------------------------------------------------
# plan-A: gate permission is driven by consumed fields, not the strict
# cross_validate conjunction (extreme-value noise must not veto by association)
# ---------------------------------------------------------------------------


def _validation_with_field_status(
    *,
    consumed_available: bool,
    high: str = "available",
    low: str = "available",
) -> dict:
    """300418 2026-10-19 close-probe shape: only `high` in conflict."""

    consumed = "available" if consumed_available else "conflict"
    return {
        "status": "conflict"
        if (high != "available" or low != "available" or not consumed_available)
        else "available",
        "allowed_for_signal": False,
        "usable_sources": 2,
        "last_diff_pct": 0.0,
        "high_diff_pct": 0.5985,
        "low_diff_pct": 0.0259,
        "field_status": {
            "last": "available",
            "high": high,
            "low": low,
            "vwap": consumed,
            "last_above_vwap": consumed,
            "new_low_15m": consumed,
            "new_low_30m": consumed,
        },
    }


def test_probe_to_gate_extreme_noise_with_consumed_fields_consistent_allows():
    """Only high exceeds tolerance while every consumed field agrees: allow.

    This is the plan-A red light — the old mapping gated on the strict
    conjunction and vetoed the whole artifact on an unconsumed field.
    """

    artifact = _probe_artifact(_validation_with_field_status(consumed_available=True))
    gate = probe_to_gate(artifact, trade_date="2026-10-16")

    assert gate is not None
    assert _gate_allowed(
        gate,
        required_sources=frozenset({"tencent", "akshare"}),
        expected_data_date="2026-10-16",
    )


@pytest.mark.parametrize(
    "conflicted_field",
    ["vwap", "last_above_vwap", "new_low_15m", "new_low_30m", "last"],
)
def test_probe_to_gate_consumed_field_conflict_still_blocks(conflicted_field: str):
    """A conflicted *consumed* field keeps the gate closed — no relaxation."""

    validation = _validation_with_field_status(consumed_available=True)
    validation["field_status"][conflicted_field] = "conflict"
    artifact = _probe_artifact(validation)
    gate = probe_to_gate(artifact, trade_date="2026-10-16")

    assert gate is not None
    assert not _gate_allowed(
        gate,
        required_sources=frozenset({"tencent", "akshare"}),
        expected_data_date="2026-10-16",
    )


def test_probe_to_gate_without_field_status_falls_back_strict():
    """Old artifacts without field_status keep the strict conjunction."""

    artifact = _probe_artifact(
        {
            "status": "conflict",
            "allowed_for_signal": False,
            "usable_sources": 2,
            "last_diff_pct": 0.0,
            "high_diff_pct": 0.5985,
            "low_diff_pct": 0.0259,
        }
    )
    gate = probe_to_gate(artifact, trade_date="2026-10-16")

    assert gate is not None
    assert not _gate_allowed(
        gate,
        required_sources=frozenset({"tencent", "akshare"}),
        expected_data_date="2026-10-16",
    )


def test_probe_to_gate_single_source_never_allows_even_with_clean_fields():
    """No cross-validation possible: field_status cannot rescue single_source."""

    validation = _validation_with_field_status(consumed_available=True)
    validation["status"] = "single_source"
    validation["usable_sources"] = 1
    artifact = _probe_artifact(validation)
    gate = probe_to_gate(artifact, trade_date="2026-10-16")

    assert gate is not None
    assert not _gate_allowed(
        gate,
        required_sources=frozenset({"tencent", "akshare"}),
        expected_data_date="2026-10-16",
    )


def test_gate_consumed_fields_cover_decision_chain_fields():
    """Semantic alignment guard: the decision chain's consumed fields
    (panfeng.automation.signal_input._INTRADAY_CONSUMED_FIELDS) must all be
    gated here, so the on-demand report can never diverge from production."""

    from panfeng.automation.signal_input import _INTRADAY_CONSUMED_FIELDS

    for field in _INTRADAY_CONSUMED_FIELDS:
        assert field in GATE_CONSUMED_FIELDS, field


# ---------------------------------------------------------------------------
# end-to-end: artifacts, boundaries, verdict fidelity
# ---------------------------------------------------------------------------


def _analysis_db(tmp_path: Path) -> Path:
    """25 daily bars ending on TRADE_DATE (final) + a weak Shanghai index.

    The index needs 60+ bars so ma60 is computable (classify_market_regime
    returns unavailable when ma60 is NaN).
    """

    daily_rows = []
    for i in range(25):
        day = TRADE_DATE - dt.timedelta(days=24 - i)
        daily_rows.append(
            _daily_row(
                day, 10.0 - i * 0.05, ingested_at=dt.datetime(2026, 10, 16, 15, 30)
            )
        )
    index_rows = [
        _index_row(TRADE_DATE - dt.timedelta(days=64 - i), 4000.0 - i * 5.0)
        for i in range(65)
    ]
    db = tmp_path / "test.duckdb"
    _write_db(db, daily_rows=daily_rows, index_rows=index_rows)
    return db


def test_analyze_symbol_writes_artifacts_and_never_writes_db(tmp_path, monkeypatch):
    db = _analysis_db(tmp_path)
    out_dir = tmp_path / "ondemand"

    connect_calls: list[dict] = []
    real_connect = duckdb.connect

    def _spy(*args, **kwargs):
        connect_calls.append(kwargs)
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(duckdb, "connect", _spy)

    payload = analyze_symbol(
        "600001",
        trade_date=TRADE_DATE,
        db_path=db,
        out_dir=out_dir,
        run_probe=False,
    )

    # every connection is read-only: the tool never writes the database
    assert connect_calls, "expected at least one duckdb connection"
    assert all(call.get("read_only") is True for call in connect_calls)

    con = real_connect(str(db), read_only=True)
    try:
        snapshot_count = con.execute(
            "SELECT count(*) FROM universe_snapshots"
        ).fetchone()
        assert snapshot_count is not None and snapshot_count[0] == 0
    finally:
        con.close()

    json_path, md_path = write_artifacts(out_dir, payload)
    assert json_path.is_file() and md_path.is_file()

    stored = json.loads(json_path.read_text(encoding="utf-8"))
    assert stored["schema_version"] == 1
    assert stored["artifact_type"] == "ondemand_symbol_analysis"
    assert stored["research_only"] is True
    assert stored["thscode"] == THSCODE
    assert stored["trade_date"] == "2026-10-16"
    assert stored["layers"]["sector"]["stage"] == "not_applicable"
    assert stored["layers"]["market"]["benchmark"] == "000001.SH"
    assert stored["layers"]["intraday"]["status"] == "skipped"
    assert "buy_point_today" in stored["verdict"]


def test_analyze_symbol_market_layer_uses_shanghai_index(tmp_path):
    db = _analysis_db(tmp_path)
    payload = analyze_symbol(
        "600001",
        trade_date=TRADE_DATE,
        db_path=db,
        out_dir=tmp_path / "out",
        run_probe=False,
    )
    market = payload["layers"]["market"]

    # falling index: close < ma20 < ma60 -> weak
    assert market["regime"] == "weak"
    assert market["evidence"]["close"] < market["evidence"]["ma20"]
    assert market["evidence"]["ma20"] < market["evidence"]["ma60"]


def test_analyze_symbol_verdict_matches_rule_layer(tmp_path):
    db = _analysis_db(tmp_path)
    payload = analyze_symbol(
        "600001",
        trade_date=TRADE_DATE,
        db_path=db,
        out_dir=tmp_path / "out",
        run_probe=False,
    )

    rule_layer = payload["verdict"]["rule_layer"]
    assert payload["verdict"]["reason_codes"] == rule_layer["reason_codes"]
    assert payload["verdict"]["buy_point_today"] == (
        rule_layer["classification"] == "today_actionable"
    )
    # weak market + no sector identity: rules cannot return an executable buy
    assert payload["verdict"]["buy_point_today"] is False


def test_analyze_symbol_sensitivity_matrix_covers_both_axes(tmp_path):
    db = _analysis_db(tmp_path)
    payload = analyze_symbol(
        "600001",
        trade_date=TRADE_DATE,
        db_path=db,
        out_dir=tmp_path / "out",
        run_probe=False,
    )

    matrix = payload["sensitivity"]
    assert {(item["market"], item["sector"]) for item in matrix} == {
        (market, sector)
        for market in ("trend", "range", "weak")
        for sector in (
            "pre_launch",
            "right_side_confirmed",
            "acceleration_climax",
            "retreat",
        )
    }
    # with a weak market every cell must refuse: no buy rule tolerates weak
    assert all(item["classification"] != "today_actionable" for item in matrix)


def test_market_regime_snapshot_unavailable_without_benchmark_history(tmp_path):
    db = tmp_path / "empty.duckdb"
    _write_db(db)
    snapshot = market_regime_snapshot(db, TRADE_DATE)
    assert snapshot["regime"] == "unavailable"


def test_markdown_report_covers_every_layer(tmp_path):
    db = _analysis_db(tmp_path)
    payload = analyze_symbol(
        "600001",
        trade_date=TRADE_DATE,
        db_path=db,
        out_dir=tmp_path / "out",
        run_probe=False,
    )
    text = render_markdown(payload)

    for token in ("市场环境", "板块", "个股形态", "盘中", "结论", "敏感性"):
        assert token in text
    assert "not_applicable" in text


def test_markdown_reports_gate_judgment_and_extreme_noise(tmp_path):
    """The intraday section must separate consumed-field permission from
    extreme-value noise, with the gate verdict spelled out."""

    db = _analysis_db(tmp_path)
    payload = analyze_symbol(
        "600001",
        trade_date=TRADE_DATE,
        db_path=db,
        out_dir=tmp_path / "out",
        run_probe=False,
    )
    payload["layers"]["intraday"] = {
        "status": "conflict",
        "signal_ready": False,
        "gate_allowed": True,
        "gate_reason": (
            "intraday probe validation=conflict; consumed fields "
            "('last', 'vwap', 'last_above_vwap', 'new_low_15m', "
            "'new_low_30m') all available (extreme-value noise reported, "
            "not vetoed)"
        ),
        "validation": {
            "status": "conflict",
            "allowed_for_signal": False,
            "usable_sources": 2,
            "last_diff_pct": 0.0,
            "high_diff_pct": 0.5985,
            "low_diff_pct": 0.0259,
            "field_status": {
                "last": "available",
                "high": "conflict",
                "low": "available",
                "vwap": "available",
                "last_above_vwap": "available",
                "new_low_15m": "available",
                "new_low_30m": "available",
            },
        },
        "probe": {},
    }
    text = render_markdown(payload)

    assert "gate 判定 = **放行**" in text
    assert "极值字段" in text and "只报告不否决" in text
    assert "gate 依据" in text


def test_markdown_explains_invalid_state_as_missing_sector_identity(tmp_path):
    """The attribution must not read like a retreat/data failure."""

    db = _analysis_db(tmp_path)
    payload = analyze_symbol(
        "600001",
        trade_date=TRADE_DATE,
        db_path=db,
        out_dir=tmp_path / "out",
        run_probe=False,
    )
    text = render_markdown(payload)

    assert "invalid_state" in payload["verdict"]["reason_codes"]
    assert "≠ retreat" in text
    assert "无板块映射" in text
