"""Freeze the real isolated-RSI-bearish-divergence sample for TODO 490/492.

Provenance mirrors the 473 frozen samples: 120 forward/hithink daily closes read
read-only out of the production DuckDB.  The chosen slice (002185.SZ ending
2026-07-27) is the isolated scenario TODO 492 demands: the RSI divergence is
genuinely bearish while MACD and relative-strength divergences are both ``none``.

The artifact embeds the input slice, all three producer results, the production
divergence mapping (``signal_input`` semantics) and the real ``apply_risk_overlay``
outcome in both the watch-only and the confirmed-entry scenario, so the replay
test proves offline that a single soft divergence only downgrades.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import duckdb
import pandas as pd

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
)
from panfeng.indicators.rsi import RSI_ALGORITHM_VERSION, rsi
from panfeng.risk.overlay import apply_risk_overlay

EVIDENCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-2-divergence-real-data"
)
SYMBOL = "002185.SZ"
BENCHMARK = "000001.SH"
DATA_DATE = "2026-07-27"
WINDOW = 120
RS_WINDOW = 20


def _load(con: duckdb.DuckDBPyConnection, table: str, code: str, adjust: str):
    return con.execute(
        f"""
        SELECT trade_date, close FROM {table}
        WHERE thscode = ? AND adjust = ? AND source = 'hithink'
        ORDER BY trade_date
        """,
        [code, adjust],
    ).fetchall()


def main() -> None:
    con = duckdb.connect("data/panfeng.duckdb", read_only=True)
    rows = _load(con, "daily_bars", SYMBOL, "forward")
    bench_rows = _load(con, "index_daily_bars", BENCHMARK, "none")
    con.close()

    dates = [row[0] for row in rows]
    closes = [float(row[1]) for row in rows]
    end = dates.index(pd.Timestamp(DATA_DATE).date())
    window_dates = dates[end - WINDOW + 1 : end + 1]
    window_closes = closes[end - WINDOW + 1 : end + 1]
    bench_map = {row[0]: float(row[1]) for row in bench_rows}
    benchmark = [bench_map[d] for d in window_dates]

    close_series = pd.Series(window_closes)
    benchmark_series = pd.Series(benchmark, dtype=float)

    rsi_series = rsi(close_series, period=14)
    rsi_result = rsi_divergence(
        close_series,
        rsi_series,
        data_date=DATA_DATE,
        adjustment_mode="forward",
    )
    macd_result = macd_divergence(
        close_series, data_date=DATA_DATE, adjustment_mode="forward"
    )
    rs_series = relative_strength(close_series, benchmark_series, window=RS_WINDOW)
    rs_result = relative_strength_divergence(
        close_series,
        rs_series,
        data_date=DATA_DATE,
        adjustment_mode="forward",
    )

    # --- production mapping (panfeng/automation/signal_input.py semantics) ---
    divergence_kinds = {
        "macd": macd_result.values["divergence"],
        "rsi": rsi_result.values["divergence"],
        "relative_strength": rs_result.values["divergence"],
    }
    assert divergence_kinds == {
        "macd": "none",
        "rsi": "bearish",
        "relative_strength": "none",
    }, divergence_kinds
    bearish_divergence = any(kind == "bearish" for kind in divergence_kinds.values())
    # Only MACD bearish grades finely; RSI / relative strength alone is a soft
    # early warning (signal_input.py:2646-2651).
    divergence_grade = "early_warning"

    # --- the real overlay, on the real mapped fields ---
    overlay_cases = {}
    for label, candidate in (
        (
            "watch_only",
            {
                "classification": "watch_only",
                "bearish_divergence": bearish_divergence,
                "divergence_grade": divergence_grade,
                "rsi_divergence_kind": divergence_kinds["rsi"],
                "macd_divergence_kind": divergence_kinds["macd"],
                "relative_strength_divergence_kind": divergence_kinds[
                    "relative_strength"
                ],
            },
        ),
        (
            "confirmed_entry_no_position",
            {
                "action_type": "open",
                "bearish_divergence": bearish_divergence,
                "divergence_grade": divergence_grade,
                "rsi_divergence_kind": divergence_kinds["rsi"],
                "macd_divergence_kind": divergence_kinds["macd"],
                "relative_strength_divergence_kind": divergence_kinds[
                    "relative_strength"
                ],
            },
        ),
    ):
        assessment = apply_risk_overlay(candidate)
        overlay_cases[label] = {
            "candidate": candidate,
            "status": str(assessment.status),
            "overlay": str(assessment.overlay),
            "reason_codes": list(assessment.reason_codes),
            "evidence_families": list(assessment.evidence_families),
            "hard_veto": assessment.hard_veto,
            "action_before": str(assessment.action_before),
            "action_after": str(assessment.action_after),
        }

    payload = {
        "sample": "p2_2_rsi_bearish_divergence",
        "symbol": SYMBOL,
        "benchmark": BENCHMARK,
        "data_date": DATA_DATE,
        "adjust": "forward",
        "source": "hithink",
        "input_slice": [
            {
                "trade_date": d.isoformat(),
                "close": c,
                "benchmark_close": b,
            }
            for d, c, b in zip(window_dates, window_closes, benchmark)
        ],
        "rsi_period": 14,
        "rs_window": RS_WINDOW,
        "rsi_algorithm_version": RSI_ALGORITHM_VERSION,
        "rsi_divergence_algorithm_version": RSI_DIVERGENCE_ALGORITHM_VERSION,
        "relative_strength_algorithm_version": RELATIVE_STRENGTH_ALGORITHM_VERSION,
        "relative_strength_divergence_algorithm_version": RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM_VERSION,
        "rsi14": float(rsi_series.iloc[-1]),
        "relative_strength": float(rs_series.iloc[-1]),
        "rsi_divergence": rsi_result.to_dict(),
        "macd_divergence": macd_result.to_dict(),
        "relative_strength_divergence": rs_result.to_dict(),
        "divergence_kinds": divergence_kinds,
        "bearish_divergence": bearish_divergence,
        "divergence_grade": divergence_grade,
        "overlay_cases": overlay_cases,
    }

    name = f"p2_2_rsi_bearish_divergence_{SYMBOL}.json"
    path = EVIDENCE_DIR / name
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    # refresh SHA256SUMS (keep every pinned sample)
    sums_path = EVIDENCE_DIR / "SHA256SUMS"
    lines = []
    for artifact in sorted(EVIDENCE_DIR.glob("p2_2_*.json")):
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        lines.append(f"{digest}  {artifact.name}")
    sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"frozen {name}")
    print(f"kinds={divergence_kinds} grade={divergence_grade}")
    for label, case in overlay_cases.items():
        print(
            f"  overlay[{label}]: {case['status']}/{case['overlay']} "
            f"reasons={case['reason_codes']} "
            f"{case['action_before']}->{case['action_after']} "
            f"hard_veto={case['hard_veto']}"
        )


if __name__ == "__main__":
    main()
